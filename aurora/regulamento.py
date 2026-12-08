from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]

_PADRAO_CAPITULO = re.compile(r"^## Capítulo ([IVXLCDM]+):\s*(.+)$")
_STOPWORDS = {
    "a",
    "ao",
    "aos",
    "as",
    "com",
    "como",
    "da",
    "das",
    "de",
    "do",
    "dos",
    "e",
    "em",
    "na",
    "nas",
    "no",
    "nos",
    "o",
    "os",
    "ou",
    "para",
    "por",
    "que",
    "se",
    "sem",
    "sobre",
    "um",
    "uma",
    "capitulo",
    "cap",
    "art",
    "artigo",
}


def _normalizar_texto(texto: str) -> str:
    sem_acentos = "".join(
        ch
        for ch in unicodedata.normalize("NFKD", texto)
        if not unicodedata.combining(ch)
    )
    return re.sub(r"\s+", " ", sem_acentos.lower()).strip()


def _tokenizar(texto: str) -> list[str]:
    norm = _normalizar_texto(texto)
    tokens = re.findall(r"[a-z0-9]+", norm)
    return [t for t in tokens if len(t) >= 2 and t not in _STOPWORDS]


@dataclass(frozen=True)
class Capitulo:
    numero: str
    titulo: str
    texto: str
    numero_norm: str
    titulo_norm: str
    tokens_titulo: frozenset[str]
    tokens_texto: frozenset[str]


class Regulamento:
    """Leitor estruturado do Regulamento Interno do Residencial Aurora."""

    def __init__(self, caminho: str | Path | None = None) -> None:
        self.caminho = Path(caminho) if caminho is not None else RAIZ / "dados" / "regulamento.md"
        self._capitulos: list[Capitulo] = self._carregar_capitulos()

    def _carregar_capitulos(self) -> list[Capitulo]:
        conteudo = self.caminho.read_text(encoding="utf-8")
        linhas = conteudo.splitlines()

        capitulos: list[Capitulo] = []
        numero_atual: str | None = None
        titulo_atual: str | None = None
        linhas_atuais: list[str] = []

        def finalizar() -> None:
            if numero_atual is None or titulo_atual is None:
                return
            texto = "\n".join(linhas_atuais).strip()
            capitulos.append(
                Capitulo(
                    numero=numero_atual,
                    titulo=titulo_atual,
                    texto=texto,
                    numero_norm=_normalizar_texto(numero_atual),
                    titulo_norm=_normalizar_texto(titulo_atual),
                    tokens_titulo=frozenset(_tokenizar(titulo_atual)),
                    tokens_texto=frozenset(_tokenizar(texto)),
                )
            )

        for linha in linhas:
            match = _PADRAO_CAPITULO.match(linha.strip())
            if match:
                finalizar()
                numero_atual = match.group(1).strip()
                titulo_atual = match.group(2).strip()
                linhas_atuais = [linha]
            elif numero_atual is not None:
                linhas_atuais.append(linha)

        finalizar()
        return capitulos

    def listar_capitulos(self) -> list[dict[str, str]]:
        return [
            {"capitulo": cap.numero, "titulo": cap.titulo}
            for cap in self._capitulos
        ]

    def ler_capitulo(self, consulta: str) -> dict[str, Any]:
        if not isinstance(consulta, str) or not consulta.strip():
            return {"erro": "Capítulo não encontrado."}

        norm = _normalizar_texto(consulta)
        sem_prefixo = re.sub(r"^(?:capitulo|cap\.?)\s+", "", norm).strip()

        # 1. Correspondência exata por numeral romano (ex: "IV", "capitulo iv")
        for cap in self._capitulos:
            if norm == cap.numero_norm or sem_prefixo == cap.numero_norm:
                return {
                    "capitulo": cap.numero,
                    "titulo": cap.titulo,
                    "texto": cap.texto,
                }

        # 2. Correspondência exata pelo título normalizado
        for cap in self._capitulos:
            if norm == cap.titulo_norm or sem_prefixo == cap.titulo_norm:
                return {
                    "capitulo": cap.numero,
                    "titulo": cap.titulo,
                    "texto": cap.texto,
                }

        # 3. Pontuação por tokens relevantes: título (peso 5) e texto (peso 1)
        tokens_consulta = _tokenizar(consulta)
        if not tokens_consulta:
            return {"erro": "Capítulo não encontrado."}

        melhor_cap: Capitulo | None = None
        melhor_pontuacao = 0

        for cap in self._capitulos:
            pontuacao = 0
            for token in tokens_consulta:
                if token in cap.tokens_titulo:
                    pontuacao += 5
                if token in cap.tokens_texto:
                    pontuacao += 1
            if pontuacao > melhor_pontuacao:
                melhor_pontuacao = pontuacao
                melhor_cap = cap

        if melhor_cap is None or melhor_pontuacao == 0:
            return {"erro": "Capítulo não encontrado."}

        return {
            "capitulo": melhor_cap.numero,
            "titulo": melhor_cap.titulo,
            "texto": melhor_cap.texto,
        }
