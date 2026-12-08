from __future__ import annotations

from pathlib import Path

import uvicorn

from .banco import BancoCondominio

RAIZ = Path(__file__).resolve().parents[1]


def restaurar() -> None:
    """Remove sessoes antigas e recria o banco do condominio a partir de dados/."""
    var_dir = RAIZ / "var"
    var_dir.mkdir(parents=True, exist_ok=True)

    for nome in ("sessoes.sqlite", "sessoes.sqlite-wal", "sessoes.sqlite-shm"):
        caminho = var_dir / nome
        if caminho.exists():
            caminho.unlink()

    banco = BancoCondominio(var_dir / "condominio.sqlite")
    banco.restaurar()
    print(
        f"Ambiente restaurado em {var_dir}: "
        "sessoes limpas e condominio.sqlite recriado."
    )


def subir() -> None:
    """Sobe a API HTTP do Residencial Aurora na porta 8000."""
    uvicorn.run("aurora.api:app", host="127.0.0.1", port=8000)
