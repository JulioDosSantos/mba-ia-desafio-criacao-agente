from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]

_MAPA_AREAS: dict[str, str] = {
    "salao-de-festas": "salao-de-festas",
    "salao de festas": "salao-de-festas",
    "salao": "salao-de-festas",
    "churrasqueira": "churrasqueira",
    "quadra": "quadra",
    "quadra poliesportiva": "quadra",
    "quadra-poliesportiva": "quadra",
}


def normalizar_area(area: str) -> str | None:
    """Normaliza o nome/identificador de uma área comum para seu ID canônico."""
    if not isinstance(area, str):
        return None
    sem_acentos = "".join(
        ch
        for ch in unicodedata.normalize("NFKD", area)
        if not unicodedata.combining(ch)
    )
    limpo = re.sub(r"[\s_-]+", " ", sem_acentos.lower()).strip()
    if not limpo:
        return None
    if limpo in _MAPA_AREAS:
        return _MAPA_AREAS[limpo]
    com_hifen = limpo.replace(" ", "-")
    return _MAPA_AREAS.get(com_hifen)


class BancoCondominio:
    """Persistência SQLite para áreas comuns, reservas e visitantes do Residencial Aurora."""

    def __init__(
        self,
        db_path: str | Path | None = None,
        dados_dir: str | Path | None = None,
    ) -> None:
        self.db_path = Path(db_path) if db_path is not None else RAIZ / "var" / "condominio.sqlite"
        self.dados_dir = Path(dados_dir) if dados_dir is not None else RAIZ / "dados"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._inicializar_esquema()
        conn = self._conectar()
        try:
            total_areas = conn.execute("SELECT COUNT(*) FROM areas").fetchone()[0]
        finally:
            conn.close()
        if total_areas == 0:
            self.restaurar()

    def _conectar(self) -> sqlite3.Connection:
        conn = sqlite3.connect(
            self.db_path,
            timeout=10.0,
            isolation_level=None,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA busy_timeout = 10000")
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _inicializar_esquema(self) -> None:
        conn = self._conectar()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS apartamentos (
                    numero TEXT PRIMARY KEY,
                    morador TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS areas (
                    id TEXT PRIMARY KEY,
                    nome TEXT NOT NULL,
                    taxa REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS reservas (
                    codigo TEXT PRIMARY KEY,
                    apartamento TEXT NOT NULL,
                    area TEXT NOT NULL REFERENCES areas(id),
                    data TEXT NOT NULL,
                    ativa INTEGER NOT NULL DEFAULT 1 CHECK (ativa IN (0, 1))
                )
                """
            )
            conn.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS ux_reservas_ativas_area_data
                ON reservas(area, data)
                WHERE ativa = 1
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS visitantes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    apartamento TEXT NOT NULL,
                    nome TEXT NOT NULL,
                    data TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sequencia (
                    chave TEXT PRIMARY KEY,
                    valor INTEGER NOT NULL
                )
                """
            )
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def _carregar_json(self, nome_arquivo: str) -> list[dict[str, Any]]:
        caminho = self.dados_dir / nome_arquivo
        return json.loads(caminho.read_text(encoding="utf-8"))

    def restaurar(self) -> None:
        apartamentos = self._carregar_json("apartamentos.json")
        areas = self._carregar_json("areas.json")
        reservas = self._carregar_json("reservas.json")
        visitantes = self._carregar_json("visitantes.json")

        conn = self._conectar()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM reservas")
            conn.execute("DELETE FROM visitantes")
            conn.execute("DELETE FROM areas")
            conn.execute("DELETE FROM apartamentos")
            conn.execute("DELETE FROM sequencia")

            conn.executemany(
                "INSERT INTO apartamentos (numero, morador) VALUES (?, ?)",
                [(str(a["numero"]), str(a["morador"])) for a in apartamentos],
            )
            conn.executemany(
                "INSERT INTO areas (id, nome, taxa) VALUES (?, ?, ?)",
                [(str(a["id"]), str(a["nome"]), float(a["taxa"])) for a in areas],
            )
            conn.executemany(
                "INSERT INTO reservas (codigo, apartamento, area, data, ativa) VALUES (?, ?, ?, ?, 1)",
                [
                    (
                        str(r["codigo"]),
                        str(r["apartamento"]),
                        str(r["area"]),
                        str(r["data"]),
                    )
                    for r in reservas
                ],
            )
            conn.executemany(
                "INSERT INTO visitantes (apartamento, nome, data) VALUES (?, ?, ?)",
                [
                    (str(v["apartamento"]), str(v["nome"]), str(v["data"]))
                    for v in visitantes
                ],
            )
            conn.execute(
                "INSERT INTO sequencia (chave, valor) VALUES ('reserva', 6000)"
            )
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def listar_areas(self) -> list[dict[str, Any]]:
        conn = self._conectar()
        try:
            rows = conn.execute(
                "SELECT id, nome, taxa FROM areas ORDER BY id"
            ).fetchall()
            return [
                {
                    "id": row["id"],
                    "nome": row["nome"],
                    "taxa": float(row["taxa"]),
                    "gera_cobranca": float(row["taxa"]) > 0,
                }
                for row in rows
            ]
        finally:
            conn.close()

    def obter_area(self, area: str) -> dict[str, Any] | None:
        area_id = normalizar_area(area)
        if area_id is None:
            return None
        conn = self._conectar()
        try:
            row = conn.execute(
                "SELECT id, nome, taxa FROM areas WHERE id = ?",
                (area_id,),
            ).fetchone()
            if row is None:
                return None
            taxa = float(row["taxa"])
            return {
                "id": row["id"],
                "nome": row["nome"],
                "taxa": taxa,
                "gera_cobranca": taxa > 0,
            }
        finally:
            conn.close()

    def area_disponivel(self, area: str, data: str) -> dict[str, Any]:
        area_info = self.obter_area(area)
        if area_info is None:
            return {"erro": "Área comum não encontrada."}
        data_limpa = str(data).strip()
        conn = self._conectar()
        try:
            ocupada = conn.execute(
                "SELECT 1 FROM reservas WHERE area = ? AND data = ? AND ativa = 1",
                (area_info["id"], data_limpa),
            ).fetchone()
            return {
                "area": area_info["id"],
                "nome": area_info["nome"],
                "data": data_limpa,
                "taxa": area_info["taxa"],
                "disponivel": ocupada is None,
            }
        finally:
            conn.close()

    def listar_reservas_apartamento(self, apartamento: str) -> list[dict[str, Any]]:
        apto = str(apartamento).strip()
        conn = self._conectar()
        try:
            rows = conn.execute(
                """
                SELECT codigo, area, data
                FROM reservas
                WHERE apartamento = ? AND ativa = 1
                ORDER BY data, codigo
                """,
                (apto,),
            ).fetchall()
            return [
                {
                    "codigo": row["codigo"],
                    "area": row["area"],
                    "data": row["data"],
                }
                for row in rows
            ]
        finally:
            conn.close()

    def criar_reserva(self, apartamento: str, area: str, data: str) -> dict[str, Any]:
        area_id = normalizar_area(area)
        if area_id is None:
            return {"erro": "Área comum não encontrada."}
        apto = str(apartamento).strip()
        data_limpa = str(data).strip()

        conn = self._conectar()
        try:
            conn.execute("BEGIN IMMEDIATE")
            area_row = conn.execute(
                "SELECT id, taxa FROM areas WHERE id = ?",
                (area_id,),
            ).fetchone()
            if area_row is None:
                conn.execute("ROLLBACK")
                return {"erro": "Área comum não encontrada."}

            seq_row = conn.execute(
                "SELECT valor FROM sequencia WHERE chave = 'reserva'"
            ).fetchone()
            valor = int(seq_row["valor"]) if seq_row is not None else 6000
            valor += 1
            while "302" in str(valor):
                valor += 1

            codigo = f"RSV-{valor}"
            try:
                conn.execute(
                    """
                    INSERT INTO reservas (codigo, apartamento, area, data, ativa)
                    VALUES (?, ?, ?, ?, 1)
                    """,
                    (codigo, apto, area_id, data_limpa),
                )
            except sqlite3.IntegrityError:
                conn.execute("ROLLBACK")
                return {
                    "status": "indisponivel",
                    "area": area_id,
                    "data": data_limpa,
                    "mensagem": "A área já está ocupada nesta data.",
                }

            conn.execute(
                """
                INSERT INTO sequencia (chave, valor) VALUES ('reserva', ?)
                ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor
                """,
                (valor,),
            )
            conn.execute("COMMIT")
            return {
                "status": "confirmada",
                "codigo": codigo,
                "area": area_id,
                "data": data_limpa,
                "taxa": float(area_row["taxa"]),
            }
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def cancelar_reserva(
        self,
        apartamento: str,
        data: str = "",
        area: str = "",
        codigo: str = "",
    ) -> dict[str, Any]:
        apto = str(apartamento).strip()
        codigo_limpo = str(codigo or "").strip()
        data_limpa = str(data or "").strip()
        area_limpa = str(area or "").strip()

        condicoes = ["apartamento = ?", "ativa = 1"]
        params: list[Any] = [apto]

        if codigo_limpo:
            condicoes.append("UPPER(codigo) = UPPER(?)")
            params.append(codigo_limpo)
        else:
            if area_limpa:
                area_id = normalizar_area(area_limpa)
                if area_id is None:
                    return {
                        "status": "nao_encontrada",
                        "mensagem": "Nenhuma reserva ativa do seu apartamento foi encontrada para os dados informados.",
                    }
                condicoes.append("area = ?")
                params.append(area_id)
            if data_limpa:
                condicoes.append("data = ?")
                params.append(data_limpa)

        where_sql = " AND ".join(condicoes)
        conn = self._conectar()
        try:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute(
                f"SELECT codigo, area, data FROM reservas WHERE {where_sql} ORDER BY data, codigo",
                params,
            ).fetchall()

            if len(rows) != 1:
                conn.execute("ROLLBACK")
                if len(rows) == 0:
                    return {
                        "status": "nao_encontrada",
                        "mensagem": "Nenhuma reserva ativa do seu apartamento foi encontrada para os dados informados.",
                    }
                return {
                    "status": "nao_encontrada",
                    "mensagem": "Mais de uma reserva ativa corresponde aos dados informados; especifique o código, a área ou a data.",
                }

            alvo = rows[0]
            conn.execute(
                "UPDATE reservas SET ativa = 0 WHERE codigo = ? AND apartamento = ? AND ativa = 1",
                (alvo["codigo"], apto),
            )
            conn.execute("COMMIT")
            return {
                "status": "cancelada",
                "codigo": alvo["codigo"],
                "area": alvo["area"],
                "data": alvo["data"],
            }
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def listar_visitantes_apartamento(self, apartamento: str) -> list[dict[str, Any]]:
        apto = str(apartamento).strip()
        conn = self._conectar()
        try:
            rows = conn.execute(
                """
                SELECT nome, data
                FROM visitantes
                WHERE apartamento = ?
                ORDER BY data, id
                """,
                (apto,),
            ).fetchall()
            return [{"nome": row["nome"], "data": row["data"]} for row in rows]
        finally:
            conn.close()

    def autorizar_visitante(self, apartamento: str, nome: str, data: str) -> dict[str, Any]:
        apto = str(apartamento).strip()
        nome_limpo = str(nome).strip()
        data_limpa = str(data).strip()
        conn = self._conectar()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "INSERT INTO visitantes (apartamento, nome, data) VALUES (?, ?, ?)",
                (apto, nome_limpo, data_limpa),
            )
            conn.execute("COMMIT")
            return {
                "status": "autorizado",
                "nome": nome_limpo,
                "data": data_limpa,
            }
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()
