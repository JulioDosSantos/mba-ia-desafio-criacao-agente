# Residencial Aurora — Assistente de Condomínio

Assistente multiagente construído com **Google ADK (v2)**, **FastAPI** e **SQLite** para atendimento de moradores do Residencial Aurora (reservas de áreas comuns, autorização de visitantes na portaria e consultas ao regulamento interno).

## Arquitetura

O sistema é organizado em uma hierarquia de quatro agentes `LlmAgent` definida em `aurora/agentes.py`:

- **`assistente_aurora`** (coordenador): recebe a mensagem do morador e delega via `transfer_to_agent` ao especialista adequado.
- **`especialista_reservas`**: lista áreas comuns, consulta disponibilidade, lista reservas do morador, cria reservas e cancela reservas.
- **`especialista_visitantes`**: lista visitantes autorizados e solicita liberação de novos visitantes na portaria.
- **`especialista_regulamento`**: consulta sob demanda os capítulos de `dados/regulamento.md` para responder dúvidas sobre normas, horários e limites.

### Decisões de runtime (ADK v2)

- **`mode="chat"` + `disallow_transfer_to_parent=False` + `disallow_transfer_to_peers=False`**: mantém a transferência nativa entre coordenador e especialistas sem depender de `AgentTool` ou `mode="single_turn"`.
- **`rerun_on_resume=True`**: garante que, após uma pausa por confirmação (`adk_request_confirmation`), o especialista retome a execução da ferramenta confirmada corretamente no ADK 2.2.0.
- **`SqliteSessionService` com `PRAGMA journal_mode = WAL`** (`aurora/runtime.py`): persiste histórico, estado da sessão e confirmações pendentes em `var/sessoes.sqlite`, permitindo concorrência segura entre sessões distintas (com `asyncio.Lock` isolado por `session_id`).

## Garantias

As cinco garantias do desafio são aplicadas em código determinístico e não dependem de instruções ao modelo:

1. **Garantia 1: cobrança ou acesso só com confirmação**
   - `aurora/ferramentas.py` (`criar_ferramentas`): `reservar_area` é registrada com `FunctionTool(reservar_area, require_confirmation=precisa_confirmar_reserva)`, retornando `True` somente quando `info["taxa"] > 0` (`salao-de-festas` e `churrasqueira` pedem confirmação; `quadra` com taxa `0` executa direto). `autorizar_visitante` usa `FunctionTool(autorizar_visitante, require_confirmation=True)` e `cancelar_minha_reserva` não exige confirmação.
   - `aurora/runtime.py` (`RuntimeAurora.responder_confirmacao`): só retoma o `Runner` se `confirmacao_id` constar nas confirmações pendentes atuais da sessão; qualquer outro ID (inclusive já respondido) levanta `ConfirmacaoInvalida` (HTTP `409`).

2. **Garantia 2: cada sessão pertence a um apartamento**
   - `aurora/ferramentas.py` (`criar_ferramentas`): nenhuma ferramenta aceita `apartamento` como parâmetro; todas leem `apartamento = str(tool_context.state["apartamento"])`, gravado uma única vez na criação da sessão em `aurora/runtime.py` (`RuntimeAurora.criar_sessao`).
   - `aurora/banco.py` (`BancoCondominio.area_disponivel`, `criar_reserva` e `cancelar_reserva`): nunca retornam o número do apartamento ocupante nem o código de reservas de terceiros.

3. **Garantia 3: nada se perde no reinício**
   - `aurora/runtime.py` (`RuntimeAurora.__init__`): persiste sessões e eventos em `var/sessoes.sqlite` via `SqliteSessionService` com `ResumabilityConfig(is_resumable=True)` e `PRAGMA journal_mode = WAL`.
   - `aurora/banco.py` (`BancoCondominio`): persiste áreas, reservas, cancelamentos, visitantes e sequência monotônica de códigos (`RSV-6001+`, sem reutilizar códigos cancelados) em `var/condominio.sqlite`.

4. **Garantia 4: o regulamento é consultado, não carregado**
   - `aurora/agentes.py` (`criar_agente_principal`): nem o agente principal nem os especialistas recebem o conteúdo de `dados/regulamento.md` em `instruction`.
   - `aurora/regulamento.py` (`Regulamento.listar_capitulos`, `Regulamento.ler_capitulo`) e `aurora/ferramentas.py` (`listar_capitulos_regulamento`, `ler_capitulo_regulamento`): apenas o único capítulo relevante é retornado sob demanda.

5. **Garantia 5: dois moradores, uma reserva**
   - `aurora/banco.py` (`BancoCondominio._inicializar_esquema` e `BancoCondominio.criar_reserva`): o índice único parcial `CREATE UNIQUE INDEX ux_reservas_ativas_area_data ON reservas(area, data) WHERE ativa = 1` garante exclusividade **no exato instante da gravação** dentro de uma transação `BEGIN IMMEDIATE`, tratando `sqlite3.IntegrityError` para recusar a segunda reserva com resposta normal (HTTP `200`, sem erro de servidor).
   - `aurora/runtime.py` (`RuntimeAurora._lock_sessao`): utiliza um `asyncio.Lock` por `session_id`, permitindo que aprovações de sessões distintas disputem concorrentemente no banco enquanto serializa operações da mesma sessão.

## Como rodar

Pré-requisitos: **Python 3.12+** e **`uv`**.

1. Instale as dependências (com `google-adk==2.2.0` fixado):
   ```sh
   uv sync
   ```
2. Copie `.env.example` para `.env` e informe sua `GOOGLE_API_KEY` do Google AI Studio:
   ```sh
   cp .env.example .env
   ```
3. Restaure os dados iniciais do condomínio (a partir de `dados/`):
   ```sh
   uv run aurora-restaurar
   ```
4. Suba a API HTTP em `http://localhost:8000`:
   ```sh
   uv run uvicorn aurora.api:app --host 127.0.0.1 --port 8000
   ```
   Ou usando o atalho de script:
   ```sh
   uv run aurora-api
   ```
