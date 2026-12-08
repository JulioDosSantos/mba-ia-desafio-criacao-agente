from __future__ import annotations

import asyncio
import os
import sqlite3
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv
from google.adk.apps import App, ResumabilityConfig
from google.adk.runners import Runner
from google.adk.sessions.sqlite_session_service import SqliteSessionService
from google.genai import types

from .agentes import criar_agente_principal
from .banco import BancoCondominio, normalizar_area
from .regulamento import Regulamento

RAIZ = Path(__file__).resolve().parents[1]
APP_NAME = "residencial_aurora"
USER_ID = "morador"


class SessaoAusente(Exception):
    """Levantada quando o session_id informado nao existe."""


class ConfirmacaoInvalida(Exception):
    """Levantada quando o confirmacao_id nao esta pendente na sessao."""


class RuntimeAurora:
    """Gerencia sessoes persistentes, banco, regulamento e execucao do Runner ADK."""

    def __init__(
        self,
        var_dir: str | Path | None = None,
        dados_dir: str | Path | None = None,
        modelo: str | None = None,
    ) -> None:
        load_dotenv(RAIZ / ".env")
        if not os.environ.get("GOOGLE_API_KEY") and os.environ.get("GEMINI_API_KEY"):
            os.environ["GOOGLE_API_KEY"] = os.environ["GEMINI_API_KEY"]
        os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "FALSE")

        self.var_dir = Path(var_dir) if var_dir else RAIZ / "var"
        self.var_dir.mkdir(parents=True, exist_ok=True)

        dados_base = Path(dados_dir) if dados_dir else RAIZ / "dados"
        self.banco = BancoCondominio(
            self.var_dir / "condominio.sqlite", dados_dir=dados_base
        )
        self.regulamento = Regulamento(dados_base / "regulamento.md")

        self.sessoes_path = self.var_dir / "sessoes.sqlite"
        with sqlite3.connect(self.sessoes_path) as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.commit()

        self.session_service = SqliteSessionService(str(self.sessoes_path))
        root_agent = criar_agente_principal(
            self.banco, self.regulamento, modelo=modelo
        )
        self.app = App(
            name=APP_NAME,
            root_agent=root_agent,
            resumability_config=ResumabilityConfig(is_resumable=True),
        )
        self.runner = Runner(
            app=self.app,
            session_service=self.session_service,
        )
        self._locks: dict[str, asyncio.Lock] = {}

    def _lock_sessao(self, session_id: str) -> asyncio.Lock:
        lock = self._locks.get(session_id)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[session_id] = lock
        return lock

    async def _obter_sessao_ou_erro(self, session_id: str):
        session = await self.session_service.get_session(
            app_name=APP_NAME, user_id=USER_ID, session_id=session_id
        )
        if session is None:
            raise SessaoAusente(f"Sessao nao encontrada: {session_id}")
        return session

    async def criar_sessao(self, apartamento: str) -> str:
        session_id = str(uuid4())
        await self.session_service.create_session(
            app_name=APP_NAME,
            user_id=USER_ID,
            session_id=session_id,
            state={"apartamento": apartamento.strip()},
        )
        return session_id

    @staticmethod
    def _extrair_pendentes(session) -> list[dict]:
        pendentes: dict[str, dict] = {}
        for ev in session.events:
            content = getattr(ev, "content", None)
            parts = getattr(content, "parts", None) or []
            for part in parts:
                fc = getattr(part, "function_call", None)
                if fc is not None and fc.name == "adk_request_confirmation":
                    args = fc.args or {}
                    orig = (
                        args.get("originalFunctionCall")
                        or args.get("original_function_call")
                        or {}
                    )
                    detalhes = dict(orig.get("args") or {})
                    if "area" in detalhes and isinstance(detalhes["area"], str):
                        detalhes["area"] = normalizar_area(detalhes["area"])
                    pendentes[fc.id] = {
                        "id": fc.id,
                        "acao": orig.get("name", ""),
                        "detalhes": detalhes,
                    }
                fr = getattr(part, "function_response", None)
                if fr is not None and fr.name == "adk_request_confirmation":
                    pendentes.pop(fr.id, None)
        return list(pendentes.values())

    @staticmethod
    def _extrair_texto_evento(ev) -> str:
        content = getattr(ev, "content", None)
        if content is None:
            return ""
        role = getattr(content, "role", None)
        if role == "user":
            return ""
        parts = getattr(content, "parts", None) or []
        textos: list[str] = []
        for part in parts:
            if getattr(part, "thought", False):
                continue
            texto = getattr(part, "text", None)
            if texto:
                textos.append(texto)
        return "".join(textos).strip()

    async def enviar_mensagem(self, session_id: str, texto: str) -> dict:
        await self._obter_sessao_ou_erro(session_id)
        async with self._lock_sessao(session_id):
            await self._obter_sessao_ou_erro(session_id)
            mensagem = types.Content(role="user", parts=[types.Part(text=texto)])
            resposta = ""
            async for ev in self.runner.run_async(
                user_id=USER_ID,
                session_id=session_id,
                new_message=mensagem,
            ):
                texto_ev = self._extrair_texto_evento(ev)
                if texto_ev:
                    resposta = texto_ev
            session = await self._obter_sessao_ou_erro(session_id)
            pendentes = self._extrair_pendentes(session)
            return {
                "resposta": resposta,
                "confirmacoes_pendentes": pendentes,
            }

    async def responder_confirmacao(
        self, session_id: str, confirmacao_id: str, confirmado: bool
    ) -> dict:
        await self._obter_sessao_ou_erro(session_id)
        async with self._lock_sessao(session_id):
            session = await self._obter_sessao_ou_erro(session_id)
            pendentes_atuais = self._extrair_pendentes(session)
            ids_pendentes = {item["id"] for item in pendentes_atuais}
            if confirmacao_id not in ids_pendentes:
                raise ConfirmacaoInvalida(
                    f"Confirmacao nao esta pendente na sessao: {confirmacao_id}"
                )

            mensagem = types.Content(
                role="user",
                parts=[
                    types.Part(
                        function_response=types.FunctionResponse(
                            id=confirmacao_id,
                            name="adk_request_confirmation",
                            response={"confirmed": bool(confirmado)},
                        )
                    )
                ],
            )
            resposta = ""
            async for ev in self.runner.run_async(
                user_id=USER_ID,
                session_id=session_id,
                new_message=mensagem,
            ):
                texto_ev = self._extrair_texto_evento(ev)
                if texto_ev:
                    resposta = texto_ev

            session = await self._obter_sessao_ou_erro(session_id)
            pendentes = self._extrair_pendentes(session)
            return {
                "resposta": resposta,
                "confirmacoes_pendentes": pendentes,
            }

    async def listar_eventos(self, session_id: str) -> list[dict]:
        session = await self._obter_sessao_ou_erro(session_id)
        return [ev.model_dump(mode="json", exclude_none=True) for ev in session.events]

    async def aclose(self) -> None:
        await self.runner.close()
