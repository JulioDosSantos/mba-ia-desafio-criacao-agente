from __future__ import annotations

from google.adk.tools import FunctionTool, ToolContext

from .banco import BancoCondominio, normalizar_area
from .regulamento import Regulamento


def criar_ferramentas(
    banco: BancoCondominio, regulamento: Regulamento
) -> dict[str, list]:
    """Cria as ferramentas agrupadas por especialista.

    Nenhuma ferramenta recebe ``apartamento`` como parametro: toda operacao
    vinculada ao morador le o numero do apartamento exclusivamente de
    ``tool_context.state["apartamento"]``.
    """

    def listar_areas() -> dict:
        """Lista todas as areas comuns do condominio, suas taxas e limites."""
        return {"areas": banco.listar_areas()}

    def consultar_disponibilidade(area: str, data: str) -> dict:
        """Verifica se uma area comum esta disponivel na data AAAA-MM-DD."""
        return banco.area_disponivel(area, data)

    def listar_minhas_reservas(tool_context: ToolContext) -> dict:
        """Lista as reservas do apartamento autenticado na sessao."""
        apartamento = str(tool_context.state["apartamento"])
        return {"reservas": banco.listar_reservas_apartamento(apartamento)}

    def cancelar_minha_reserva(
        data: str = "",
        area: str = "",
        codigo: str = "",
        tool_context: ToolContext = None,
    ) -> dict:
        """Cancela uma reserva do apartamento autenticado na sessao."""
        apartamento = str(tool_context.state["apartamento"])
        return banco.cancelar_reserva(
            apartamento=apartamento, data=data, area=area, codigo=codigo
        )

    def precisa_confirmar_reserva(area: str, data: str, **kwargs) -> bool:
        """Exige confirmacao explicita somente para areas comuns com taxa > 0."""
        _ = data, kwargs
        info = banco.obter_area(normalizar_area(area))
        return bool(info and info["taxa"] > 0)

    def reservar_area(area: str, data: str, tool_context: ToolContext) -> dict:
        """Cria uma reserva de area comum para o apartamento da sessao."""
        apartamento = str(tool_context.state["apartamento"])
        return banco.criar_reserva(apartamento, area, data)

    def listar_meus_visitantes(tool_context: ToolContext) -> dict:
        """Lista os visitantes autorizados pelo apartamento da sessao."""
        apartamento = str(tool_context.state["apartamento"])
        return {"visitantes": banco.listar_visitantes_apartamento(apartamento)}

    def autorizar_visitante(
        nome: str, data: str, tool_context: ToolContext
    ) -> dict:
        """Autoriza a entrada de um visitante na portaria para o apartamento da sessao."""
        apartamento = str(tool_context.state["apartamento"])
        return banco.autorizar_visitante(apartamento, nome, data)

    def listar_capitulos_regulamento() -> dict:
        """Lista os capitulos disponiveis no regulamento interno do condominio."""
        return {"capitulos": regulamento.listar_capitulos()}

    def ler_capitulo_regulamento(capitulo_ou_assunto: str) -> dict:
        """Le sob demanda o capitulo do regulamento correspondente ao assunto."""
        return regulamento.ler_capitulo(capitulo_ou_assunto)

    return {
        "reservas": [
            listar_areas,
            consultar_disponibilidade,
            listar_minhas_reservas,
            cancelar_minha_reserva,
            FunctionTool(
                reservar_area,
                require_confirmation=precisa_confirmar_reserva,
            ),
        ],
        "visitantes": [
            listar_meus_visitantes,
            FunctionTool(
                autorizar_visitante,
                require_confirmation=True,
            ),
        ],
        "regulamento": [
            listar_capitulos_regulamento,
            ler_capitulo_regulamento,
        ],
    }
