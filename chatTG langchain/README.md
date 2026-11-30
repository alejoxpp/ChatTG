# ChatTG — Proyecto GN (Tránsito de Girón v1.1)

Asistente conversacional institucional de trámites y tarifas de tránsito construido con **FastAPI + Pydantic v2 + PostgreSQL 16/pgvector + LangChain modular + Ollama local (`llama3.1:8b` + `bge-m3`)**.

- **Alcance multi-tenant:** `tenant_id IN ('nacional', :tenant_id) AND vigencia_activa = true` (Fase 1: `giron` + normativa nacional `nacional`, extensible a otros organismos como `cundinamarca`).
- **Cumplimiento Ley 1581 (Habeas Data):** PII enmascarada antes de persistir (`[PLACA_OCULTA]`, `[CEDULA_OCULTA]`, `[TELEFONO_OCULTO]`), nunca enviada al LLM ni repetida al ciudadano.
- **Fidelidad normativa y tarifaria:** basado exclusivamente en la **Resolución `20233040017145` de 2023** (Ministerio de Transporte) y el **Tarifario Oficial de Tránsito de Girón** (`AUTO`, `MOTO`, `MAQ`, `SEMI`), con trato institucional constante de **"usted"**.

---

## Estructura del Proyecto

```text
chatTG langchain/
├── app/
│   ├── main.py                              # Entrada FastAPI, lifespan (PostgreSQL),
│   │                                        # middleware X-Request-ID, handlers HTTP y GET /
│   ├── static/
│   │   └── index.html                       # Consola web interactiva de pruebas (/)
│   ├── core/
│   │   ├── config.py                        # Pydantic Settings (.env, modelos, umbrales, TTL)
│   │   ├── exceptions.py                    # Excepciones tipadas (ConfigurationError, DatabaseConnectionError, etc.)
│   │   └── logging.py                       # Logging estructurado sin exposición de PII
│   ├── domain/
│   │   ├── entities/chat.py                 # Entidades inmutables (Chunk, ChatTurn, SessionMemory)
│   │   ├── schemas/chat.py                  # Contratos Pydantic (ChatRequest, ChatResponse,
│   │   │                                    # QueryClassification, AnswerContext, TramiteKey, VehicleClassKey)
│   │   ├── ports/                           # Interfaces/Protocols (SOLID — ISP y DIP)
│   │   │   ├── pii_sanitizer.py             # PIISanitizerPort
│   │   │   ├── llm_ports.py                 # QueryClassifierPort, AnswerGeneratorPort, MemorySummarizerPort
│   │   │   ├── retriever_port.py            # QueryEmbeddingPort, HybridRetrieverPort, RerankerPort
│   │   │   ├── memory_port.py               # SessionMemoryPort
│   │   │   └── services.py                  # Re-exportación de puertos de servicio
│   │   └── services/                        # Reglas puras de dominio (sin dependencias externas)
│   │       ├── jurisdiction_guard.py        # Detección de jurisdicción externa e intención de tarifa
│   │       ├── prompt_injection_guard.py    # Barrera 1 determinista anti-inyección (S-01 a S-05)
│   │       └── voice_profile.py             # TenantVoiceProfile (trato "usted") + señales conversacionales (style_hint)
│   ├── application/
│   │   └── services/
│   │       └── chat_orchestrator.py         # Orquestador determinista de extremo a extremo (solo depende de ports)
│   ├── infrastructure/
│   │   ├── security/
│   │   │   └── regex_pii_sanitizer.py       # Enmascaramiento Ley 1581 + strip_pii_tags_for_llm
│   │   ├── database/
│   │   │   ├── connection.py                # Pool asíncrono SQLAlchemy + asyncpg
│   │   │   ├── pgvector_retriever.py        # Búsqueda híbrida RRF + ILIKE OCR + prioridad tarifaria determinista
│   │   │   └── postgres_memory.py           # Memoria híbrida de 3 capas + TTL (expires_at)
│   │   └── ai/
│   │       ├── langchain_factory.py         # Fábrica vendor-agnostic por import path (LLM_FACTORY / EMBEDDING_FACTORY)
│   │       ├── ollama_factory.py            # Adaptadores Ollama local (ChatOllama + OllamaEmbeddings bge-m3 1024d)
│   │       ├── nvidia_factory.py            # Adaptadores NVIDIA API Catalog (alternativa intercambiable)
│   │       ├── langchain_classifier.py      # Clasificador rápido (FAST_MODEL + corrección/fallback por keywords)
│   │       ├── langchain_rag.py             # Generador RAG (RAG_MODEL + anti-alucinación + respaldo)
│   │       ├── langchain_summarizer.py      # Resumen asíncrono de sesión (FAST_MODEL)
│   │       ├── output_formatter.py          # Limpieza Markdown/HTML, formato WhatsApp/Web, siglas y corrección de tuteo
│   │       ├── token_guard.py               # Presupuesto de entrada RAG (MAX_RAG_INPUT_TOKENS) con recorte priorizado
│   │       └── noop_reranker.py             # Reranker pass-through para Fase 1 (LSP/OCP)
│   └── api/
│       ├── dependencies.py                  # Contenedor DI con Depends(...)
│       └── v1/endpoints/chat.py             # POST /api/v1/chat/messages + BackgroundTasks
├── data/
│   ├── documentos/                          # Fuentes oficiales originales
│   │   ├── 20233040017145.pdf               # Resolución 20233040017145 de 2023 (MinTransporte)
│   │   └── reporte_tarifas.pdf              # Tarifario Oficial de Tránsito de Girón
│   └── processed/                           # Markdown limpio y caché OCR generados por los parsers
│       ├── res_20233040017145_limpio.md
│       ├── tarifas_giron_limpio.md
│       └── .ocr_cache_20233040017145.json
├── docker/
│   ├── docker-compose.yml                   # PostgreSQL 16 (pgvector) + servicio API
│   ├── Dockerfile                           # Imagen Python 3.11-slim para FastAPI
│   └── init_db.sql                          # Extensiones (vector, pg_trgm), 4 tablas e índices HNSW/GIN
├── scripts/
│   ├── ingest_documents.py                  # Chunking estructural + embeddings (1024d) + carga en pgvector
│   └── parsers/
│       ├── resolucion_mt_parser.py          # Parser de la Resolución 20233040017145 de 2023
│       └── tarifas_giron_parser.py          # Parser del Tarifario Oficial de Girón
├── tests/
│   ├── conftest.py
│   └── unit/                                # Suite unitaria sin BD ni llamadas externas a LLMs
├── .env / .env.example
├── pyproject.toml                           # Dependencias, pytest, ruff y mypy strict
└── README.md
```

---

## Stack Técnico

| Componente | Librería / Tecnología | Detalle |
|---|---|---|
| API | FastAPI + Uvicorn | `>=0.110` |
| Validación | Pydantic v2 + pydantic-settings | `>=2.6` |
| LLM / Embeddings | `langchain-core` + `langchain-ollama` (`llama3.1:8b`, `bge-m3`) | Intercambiable vía fábrica (`nvidia_factory.py` disponible) |
| Base de datos | PostgreSQL 16 + `pgvector` + `pg_trgm` | pg16 |
| ORM asíncrono | SQLAlchemy asyncio + `asyncpg` | `>=2.0` |
| Búsqueda híbrida | `pgvector` (HNSW coseno, 1024d) + `tsvector` (`spanish` GIN) + `ILIKE` | RRF + boost por trámite/tarifas |
| Linting / Tipado | Ruff + Mypy (`strict = true`) | `>=0.3` / `>=1.9` |
| Tests | `pytest` + `pytest-asyncio` | `>=8.0` |

---

## Cómo Funciona el Agente (Flujo de 7 Etapas)

`ChatOrchestratorService` (`app/application/services/chat_orchestrator.py`) ejecuta una secuencia determinista en Python puro:

1. **Sanitización PII (Ley 1581):**
   - `RegexPIISanitizer` enmascara placas, cédulas y teléfonos (`[PLACA_OCULTA]`, `[CEDULA_OCULTA]`, `[TELEFONO_OCULTO]`) antes de guardar en `chat_messages`.
   - `strip_pii_tags_for_llm` limpia esos corchetes antes de enviar el texto a los modelos y embeddings.
2. **Barrera 1 y Guardia de Jurisdicción:**
   - `PromptInjectionGuard` bloquea intentos de prompt injection (`S-01` a `S-05`) sin invocar LLMs.
   - `jurisdiction_guard` detecta consultas dirigidas a otro organismo de tránsito (ej. Bogotá, Bucaramanga) y responde con el perfil institucional de `TenantVoiceProfile`.
3. **Memoria híbrida de 3 capas (`PostgresSessionMemory`):**
   - **Ventana (`chat_messages`):** últimos `MEMORY_WINDOW` turnos sanitizados.
   - **Slots (`chat_sessions.extracted_slots`):** trámite y clase vehicular (`AUTO`, `MOTO`, `MAQ`, `SEMI`) persistidos entre turnos.
   - **Resumen (`chat_sessions.session_summary`):** resumen compacto opcional en segundo plano (`ENABLE_ASYNC_SUMMARY`).
4. **Clasificación (`LangChainQueryClassifier` — `FAST_MODEL`):**
   - Evalúa `in_domain`, `prompt_injection`, `needs_clarification`, `tramite` (12 llaves unificadas), `tipo_vehiculo`, `asks_for_price`, `asks_for_requirements`, `topic_changed` y `rewritten_query`.
   - Desambigua `"licencia de tránsito"` (no la confunde con `licencia_conduccion`) y enruta `"error de digitación"` / `"revocatoria"` a `general_runt`.
   - Aplica cortocircuito `M-01` cuando el ciudadano pregunta un precio pero falta la clase vehicular (`AUTO`, `MOTO`, `MAQ`, `SEMI`).
5. **Recuperación híbrida (`PgVectorHybridRetriever`):**
   - Combina búsqueda densa (`bge-m3`, 1024d) y léxica (`to_tsquery('spanish')` + `build_substring_patterns` con `ILIKE` sin tildes para rescatar palabras pegadas por OCR como `Erroresdedigitacion` en el Art. `5.1.12`).
   - Fusiona con **RRF**, aplica `tramite_boost` (`0.015`), prioridad determinista de `tabla_tarifa` cuando `asks_for_price=True` (`tariff_guaranteed`), y filtro obligatorio `tenant_id IN ('nacional', :tenant_id) AND vigencia_activa = true`.
6. **Reranking y presupuesto de tokens:**
   - `NoOpReranker` aplica `RETRIEVAL_LIMIT` (actualmente `4`).
   - `apply_rag_token_budget` recorta primero historial antiguo y luego chunks de menor prioridad si supera `MAX_RAG_INPUT_TOKENS` (`3400`), reservando contexto para `OLLAMA_NUM_CTX` (`4096`).
7. **Generación RAG fundamentada y limpieza (`LangChainAnswerGenerator` + `output_formatter`):**
   - `detect_conversational_signals` genera `style_hint` según tono sensible (`sucesion`, `hurto`, `error_entidad`) y forma de pregunta.
   - Solo inyecta el aviso de tarifa ausente cuando `asks_for_price=True` y no hay `tabla_tarifa`.
   - `detect_ungrounded_artifacts` verifica URLs, líneas `018000` y montos `$ COP` contra la evidencia recuperada.
   - `clean_chat_output` elimina `#`, `---`, HTML, placeholders filtrados, normaliza siglas (`RUNT`, `SIMIT`, `SOAT`, etc.), convierte negritas entre canales (`**texto**` en web, `*texto*` en WhatsApp) y corrige tuteo residual a `"usted"`.

---

## Configuración de Entorno (`.env`)

Variables principales para Ollama local (con la API en Docker apuntando al host):

```env
DB_URL=postgresql+asyncpg://gn:gn@localhost:5432/proyecto_gn

OLLAMA_BASE_URL=http://host.docker.internal:11434
OLLAMA_NUM_CTX=4096
OLLAMA_KEEP_ALIVE=15m
OLLAMA_TIMEOUT_SECONDS=240.0
LLM_TIMEOUT_SECONDS=240.0
FAST_MODEL=llama3.1:8b
RAG_MODEL=llama3.1:8b
RAG_TEMPERATURE=0.0
FAST_MODEL_MAX_TOKENS=256
RAG_MAX_TOKENS=700
MAX_RAG_INPUT_TOKENS=3400
LLM_FACTORY=app.infrastructure.ai.ollama_factory:create_ollama_chat_model

EMBEDDING_MODEL=bge-m3
EMBEDDING_FACTORY=app.infrastructure.ai.ollama_factory:create_ollama_embedding_provider

MIN_SIMILARITY=0.20
MIN_LEXICAL_SCORE=0.005
RETRIEVAL_LIMIT=4
MEMORY_WINDOW=6
SESSION_TTL_DAYS=30
TENANT_DEFAULT=giron
ENABLE_ASYNC_SUMMARY=false
```

---

## Inicio Rápido con Docker

```powershell
# Levantar PostgreSQL (pgvector) y reconstruir/iniciar la API
docker compose -f docker/docker-compose.yml up -d --build
```

- **Consola Web de Chat:** <http://localhost:8000/>
- **Documentación OpenAPI (Swagger):** <http://localhost:8000/docs>

---

## Pruebas y Calidad de Código

```powershell
# Ejecutar suite unitaria (excluyendo módulos con dependencias opcionales locales)
.\.venv\Scripts\python.exe -m pytest tests/unit --ignore=tests/unit/test_nvidia_factory.py --ignore=tests/unit/test_new_documents_ingestion.py -q

# Linter y tipado estático
.\.venv\Scripts\python.exe -m ruff check app/ tests/ scripts/
.\.venv\Scripts\python.exe -m mypy app/
```

---

## Contrato del Endpoint Principal

```http
POST /api/v1/chat/messages
Content-Type: application/json

{
  "tenant_id": "giron",
  "session_id": "c6481b7b-4aeb-4edf-a82e-8d481d002f3b",
  "channel": "web_widget",
  "message": "¿Cuánto cuesta el traspaso de una moto en Girón?"
}
```

| Estado (`status`) | Significado |
|---|---|
| `ok` | Respuesta generada con evidencia oficial (`Resolución 20233040017145 de 2023` y/o `Tarifario Oficial de Tránsito de Girón`) |
| `needs_clarification` | Falta identificar el trámite o la clase vehicular (`AUTO`, `MOTO`, `MAQ`, `SEMI`) |
| `blocked` | Consulta fuera de dominio, jurisdicción externa o intento de prompt injection |
| `fallback` | Sin evidencia suficiente o error/timeout del modelo generador |
