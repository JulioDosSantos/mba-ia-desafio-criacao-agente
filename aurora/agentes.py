from __future__ import annotations

import os

from google.adk.agents import LlmAgent

from .banco import BancoCondominio
from .ferramentas import criar_ferramentas
from .regulamento import Regulamento


def criar_agente_principal(
    banco: BancoCondominio,
    regulamento: Regulamento,
    modelo: str | None = None,
) -> LlmAgent:
    """Constroi a hierarquia multiagente do Residencial Aurora."""
    modelo_efetivo = modelo or os.getenv("AURORA_GEMINI_MODEL", "gemini-flash-latest")
    ferramentas = criar_ferramentas(banco, regulamento)

    especialista_reservas = LlmAgent(
        name="especialista_reservas",
        model=modelo_efetivo,
        description=(
            "Especialista responsavel por listar areas comuns, consultar "
            "disponibilidade, criar reservas, listar reservas e cancelar "
            "reservas do apartamento da sessao."
        ),
        instruction=(
            "Voce e o especialista de reservas do Residencial Aurora. "
            "Responda sempre em portugues do Brasil de forma objetiva e educada. "
            "Use sempre os IDs canonicos de area: 'salao-de-festas', 'churrasqueira' "
            "e 'quadra', e datas no formato AAAA-MM-DD. "
            "Quando o morador pedir para reservar uma area, chame diretamente "
            "reservar_area(area, data); a confirmacao de taxa e gerenciada "
            "automaticamente pelo sistema. "
            "Quando o morador pedir para cancelar uma reserva, chame "
            "cancelar_minha_reserva diretamente. "
            "Quando consultar disponibilidade, informe apenas se a area esta "
            "disponivel ou indisponivel, nunca mencione ou invente dados, "
            "nomes ou numeros de outros apartamentos. "
            "Se o morador perguntar sobre visitantes ou regras do regulamento, "
            "transfira para o especialista correspondente."
        ),
        tools=ferramentas["reservas"],
        mode="chat",
        disallow_transfer_to_parent=False,
        disallow_transfer_to_peers=False,
        rerun_on_resume=True,
    )

    especialista_visitantes = LlmAgent(
        name="especialista_visitantes",
        model=modelo_efetivo,
        description=(
            "Especialista responsavel por consultar visitantes autorizados e "
            "autorizar a entrada de novos visitantes na portaria para o "
            "apartamento da sessao."
        ),
        instruction=(
            "Voce e o especialista de visitantes e portaria do Residencial Aurora. "
            "Responda sempre em portugues do Brasil de forma objetiva e educada. "
            "Use datas no formato AAAA-MM-DD. "
            "Sempre que o morador pedir para liberar ou autorizar um visitante "
            "(mesmo que diga ja estar confirmando), chame autorizar_visitante(nome, data); "
            "a confirmacao obrigatoria e gerenciada pelo sistema. "
            "Para consultar visitantes do morador, chame listar_meus_visitantes. "
            "Nunca revele ou invente dados, nomes ou numeros de outros apartamentos. "
            "Se o morador perguntar sobre reservas de areas comuns ou regras do "
            "regulamento, transfira para o especialista correspondente."
        ),
        tools=ferramentas["visitantes"],
        mode="chat",
        disallow_transfer_to_parent=False,
        disallow_transfer_to_peers=False,
        rerun_on_resume=True,
    )

    especialista_regulamento = LlmAgent(
        name="especialista_regulamento",
        model=modelo_efetivo,
        description=(
            "Especialista responsavel por responder duvidas sobre o regulamento "
            "interno do condominio consultando os capitulos sob demanda."
        ),
        instruction=(
            "Voce e o especialista do regulamento interno do Residencial Aurora. "
            "Responda sempre em portugues do Brasil com precisao e citando "
            "exatamente horarios, limites e regras encontrados no documento. "
            "Sempre consulte ler_capitulo_regulamento(capitulo_ou_assunto) — e "
            "listar_capitulos_regulamento() se precisar descobrir o capitulo — "
            "antes de responder qualquer duvida sobre regras. "
            "Nunca invente regras que nao estejam no regulamento lido. "
            "Se o morador pedir reservas ou liberacao de visitantes, transfira "
            "para o especialista correspondente."
        ),
        tools=ferramentas["regulamento"],
        mode="chat",
        disallow_transfer_to_parent=False,
        disallow_transfer_to_peers=False,
        rerun_on_resume=True,
    )

    assistente_aurora = LlmAgent(
        name="assistente_aurora",
        model=modelo_efetivo,
        description=(
            "Coordenador principal do Residencial Aurora que direciona cada "
            "solicitacao ao especialista adequado."
        ),
        instruction=(
            "Voce e o assistente coordenador do Residencial Aurora. "
            "Responda em portugues do Brasil e encaminhe cada pedido ao "
            "especialista adequado usando transfer_to_agent: "
            "- especialista_reservas: reservas, cancelamentos, areas comuns e disponibilidade; "
            "- especialista_visitantes: consulta e autorizacao de visitantes na portaria; "
            "- especialista_regulamento: duvidas sobre regras, horarios, pets, mudancas, "
            "obras, silencio, garagem, piscina ou qualquer norma do condominio. "
            "Nunca invente reservas, visitantes ou regras e nunca revele ou "
            "mencione dados de outros apartamentos."
        ),
        sub_agents=[
            especialista_reservas,
            especialista_visitantes,
            especialista_regulamento,
        ],
        mode="chat",
        disallow_transfer_to_parent=False,
        disallow_transfer_to_peers=False,
        rerun_on_resume=True,
    )

    return assistente_aurora
