from __future__ import annotations

from collections.abc import Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, StrictBool

from .runtime import ConfirmacaoInvalida, RuntimeAurora, SessaoAusente


class CriarSessaoRequest(BaseModel):
    apartamento: str


class EnviarMensagemRequest(BaseModel):
    texto: str


class ResponderConfirmacaoRequest(BaseModel):
    id: str
    confirmado: StrictBool


def criar_app(fabrica: Callable[[], RuntimeAurora] = RuntimeAurora) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.runtime = fabrica()
        try:
            yield
        finally:
            await app.state.runtime.aclose()

    app = FastAPI(title="Residencial Aurora API", lifespan=lifespan)

    @app.exception_handler(SessaoAusente)
    async def tratar_sessao_ausente(_request: Request, exc: SessaoAusente):
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(ConfirmacaoInvalida)
    async def tratar_confirmacao_invalida(
        _request: Request, exc: ConfirmacaoInvalida
    ):
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.post("/sessoes", status_code=201)
    async def criar_sessao(body: CriarSessaoRequest, request: Request) -> dict:
        session_id = await request.app.state.runtime.criar_sessao(body.apartamento)
        return {"session_id": session_id}

    @app.post("/sessoes/{session_id}/mensagens")
    async def enviar_mensagem(
        session_id: str, body: EnviarMensagemRequest, request: Request
    ) -> dict:
        return await request.app.state.runtime.enviar_mensagem(
            session_id, body.texto
        )

    @app.post("/sessoes/{session_id}/confirmacoes")
    async def responder_confirmacao(
        session_id: str, body: ResponderConfirmacaoRequest, request: Request
    ) -> dict:
        return await request.app.state.runtime.responder_confirmacao(
            session_id, body.id, body.confirmado
        )

    @app.get("/sessoes/{session_id}/eventos")
    async def listar_eventos(session_id: str, request: Request) -> list[dict]:
        return await request.app.state.runtime.listar_eventos(session_id)

    @app.get("/apartamentos/{apartamento}/reservas")
    async def listar_reservas_apartamento(
        apartamento: str, request: Request
    ) -> list[dict]:
        return request.app.state.runtime.banco.listar_reservas_apartamento(
            apartamento
        )

    @app.get("/apartamentos/{apartamento}/visitantes")
    async def listar_visitantes_apartamento(
        apartamento: str, request: Request
    ) -> list[dict]:
        return request.app.state.runtime.banco.listar_visitantes_apartamento(
            apartamento
        )

    return app


app = criar_app()
