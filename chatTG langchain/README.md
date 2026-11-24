# ChatTG — Proyecto GN (MVP Tránsito de Girón)

Asistente conversacional de trámites de tránsito construido con **FastAPI + Pydantic v2 + PostgreSQL 16/pgvector + LangChain modular**.  
**Fase 1:** organismo único (`giron`) + normativa nacional (`nacional`).  
**Fase 2:** arquitectura multi-tenant (`cundinamarca` y otros organismos) y migración de etapas a nodos de LangGraph.

---

## Estructura del Proyecto

```text
chatTG langchain/
├── app/
│   ├── main.py                         # Entrada FastAPI, lifespan (PostgreSQL),
│   │                                   # handlers HTTP y ruta GET / (consola web)
│   ├── static/
│   │   └── index.html                  # Consola web de pruebas del chat (/)
│   ├── core/
│   │   ├── config.py                   # Pydantic Settings (.env, modelos, umbrales, TTL)
│   │   ├── exceptions.py               # Excepciones de dominio (DatabaseConnectionError, etc.)
│   │   └── logging.py                  # Logging estructurado sin exposición de PII
│   ├── domain/
│   │   ├── entities/chat.py            # Entidades inmutables (Chunk, ChatTurn, SessionMemory)
│   │   ├── schemas/chat.py             # Contratos Pydantic (ChatRequest, ChatResponse,
│   │   │                               # QueryClassification, AnswerContext)
│   │   └── ports/                      # Interfaces/Protocols (SOLID — ISP y DIP)
│   │       ├── pii_sanitizer.py        # PIISanitizerPort
│   │       ├── llm_ports.py            # QueryClassifierPort, AnswerGeneratorPort, MemorySummarizerPort
│   │       ├── retriever_port.py       # QueryEmbeddingPort, HybridRetrieverPort, RerankerPort
│   │       ├── memory_port.py          # SessionMemoryPort
│   │       └── services.py             # Re-exportación de puertos de servicio
│   ├── application/
│   │   └── services/
│   │       └── chat_orchestrator.py    # Orquestador determinista Nivel 2 (solo depende de ports)
│   ├── infrastructure/
│   │   ├── security/
│   │   │   └── regex_pii_sanitizer.py  # Enmascaramiento Ley 1581 (teléfonos, placas, cédulas)
│   │   ├── database/
│   │   │   ├── connection.py           # Pool asíncrono SQLAlchemy + asyncpg
│   │   │   ├── pgvector_retriever.py   # Búsqueda híbrida RRF + filtro nacional/tenant + Top-6
│   │   │   └── postgres_memory.py      # Memoria híbrida de 3 capas + TTL (expires_at)
│   │   └── ai/
│   │       ├── langchain_factory.py    # Fábrica vendor-agnostic de chat y embeddings
│   │       ├── nvidia_factory.py       # Adaptadores NVIDIA (ChatNVIDIA temperature=0.0,
│   │       │                           # max_tokens=1500; NvidiaEmbeddingAdapter 1024d)
│   │       ├── langchain_classifier.py # Clasificador rápido (FAST_MODEL + fallback por keywords)
│   │       ├── langchain_rag.py        # Generador RAG (RAG_MODEL + clean_chat_output + respaldo)
│   │       ├── langchain_summarizer.py # Resumen asíncrono de sesión (FAST_MODEL)
│   │       ├── token_guard.py          # Presupuesto de entrada RAG (<= 3.800 tokens)
│   │       └── noop_reranker.py        # Reranker pass-through para Fase 1 (LSP/OCP)
│   └── api/
│       ├── dependencies.py             # Contenedor DI con Depends(...)
│       └── v1/endpoints/chat.py        # POST /api/v1/chat/messages + BackgroundTasks
├── data/
│   └── documentos/
│       ├── 01_tramites_tarifas_giron.txt   # Manual oficial de trámites y tarifas en Girón
│       └── Resolucion_12379_2012.pdf       # Resolución nacional 12379 de 2012 (MinTransporte)
├── docker/
│   ├── docker-compose.yml              # PostgreSQL 16 (pgvector) + servicio API
│   ├── Dockerfile                      # Imagen Python 3.11-slim para FastAPI
│   └── init_db.sql                     # Extensiones (vector, pg_trgm), 4 tablas e índices HNSW/GIN
├── scripts/
│   └── ingest_documents.py             # Chunking estructural Markdown-Aware + embeddings + pgvector
├── tests/
│   ├── conftest.py
│   └── unit/
│       ├── test_document_ingestion.py
│       ├── test_langchain_classifier.py
│       ├── test_nvidia_factory.py
│       └── test_orchestrator_traspaso.py
├── .env.example
├── pyproject.toml                      # Dependencias, pytest, ruff y mypy strict
└── README.md
```

---

## Stack Técnico

| Componente | Librería / Tecnología | Versión |
|------------|----------------------|---------|
| API | FastAPI + Uvicorn | `>=0.110` |
| Validación | Pydantic v2 + pydantic-settings | `>=2.6` |
| LLM / Embeddings | `langchain-core` + `langchain-nvidia-ai-endpoints` | `>=0.2` / `>=1.5` |
| Base de datos | PostgreSQL 16 + `pgvector` + `pg_trgm` | pg16 |
| ORM asíncrono | SQLAlchemy asyncio + `asyncpg` | `>=2.0` |
| Búsqueda vectorial | `pgvector` (HNSW coseno, 1024d) | `>=0.2` |
| Búsqueda léxica | `tsvector` (`spanish`) + GIN | nativo |
| Linting / Tipado | Ruff + Mypy (`strict = true`) | `>=0.3` / `>=1.9` |
| Tests | `pytest` + `pytest-asyncio` | `>=8.0` |

---

## Cómo Funciona el Agente (Arquitectura y Flujo)

### 1. Orquestación determinista (`ChatOrchestratorService`)

El agente ejecuta una secuencia determinista de **7 etapas** en Python puro (sin lógica de negocio dentro de LangChain), facilitando pruebas unitarias y futura migración a nodos de `StateGraph` en LangGraph (Fase 2):

1. **Sanitización PII de entrada (Ley 1581):** `RegexPIISanitizer` enmascara teléfonos (`[TELEFONO]`), placas (`[PLACA]`) y cédulas (`[CEDULA]`) antes de persistir o invocar cualquier LLM.
2. **Carga de memoria híbrida (3 capas):** `PostgresSessionMemory` recupera la ventana deslizante de turnos recientes (`chat_messages`), `extracted_slots` y `session_summary`.
3. **Clasificación estructurada (`FAST_MODEL`):** `LangChainQueryClassifier` evalúa `in_domain`, `prompt_injection`, `needs_clarification`, `tramite`, `slots` y `rewritten_query` (con detección temprana por regex ante inyecciones y fallback determinista por palabras clave si el modelo no retorna JSON válido).
4. **Guardrails deterministas:**
   - Si `prompt_injection=True` o `in_domain=False` → retorna `status="blocked"` inmediatamente sin consultar `pgvector` ni invocar `RAG_MODEL`.
   - Si `needs_clarification=True` → actualiza slots y retorna `status="needs_clarification"`.
5. **Recuperación híbrida (`PgVectorHybridRetriever`) + respaldo local:**
   - Consulta PostgreSQL combinando similitud coseno (`embedding vector(1024)`) y búsqueda léxica (`tsvector` en español) fusionados con **RRF (Reciprocal Rank Fusion)**:
     ```text
     rrf_score = 1 / (60 + pos_vectorial) + 1 / (60 + pos_lexical)
     ```
   - Filtros obligatorios: `tenant_id IN ('nacional', :tenant_id)`, `vigencia_activa = true`, priorización por `metadata->>'tramite'`, y corte híbrido (`similarity >= 0.20` o `lexical_score >= 0.005`), devolviendo máximo **Top-6** fragmentos.
   - Si `pgvector` falla o no retorna resultados, el orquestador activa el respaldo local (`_buscar_en_documentos`) sobre `data/documentos/`, dividiendo por secciones completas en `.txt`/`.md` y páginas en `.pdf`, y convirtiéndolos a entidades `Chunk`.
6. **Reranking (`NoOpReranker`) y presupuesto de tokens (`token_guard`):**
   - `NoOpReranker` aplica el límite Top-6 sin llamadas pagas en Fase 1 (intercambiable en Fase 2 vía `RerankerPort`).
   - `apply_rag_token_budget` garantiza que la entrada a `RAG_MODEL` no supere `3800` tokens, recortando primero turnos antiguos de la ventana y luego chunks de menor ranking, sin recortar nunca el *system prompt* ni la pregunta del ciudadano.
7. **Generación RAG fundamentada y limpieza visual (`LangChainAnswerGenerator`):**
   - Invoca `RAG_MODEL` (`temperature=0.0`, `max_tokens=1500`) con reglas estrictas anti-alucinación.
   - `clean_chat_output` elimina encabezados `#`, separadores `---`, etiquetas `<br>`/HTML y URLs entre `< >`. Si el modelo retorna contenido vacío, genera un respaldo legible a partir de los extractos oficiales recuperados.
   - Sanitiza la salida, persiste el turno en `chat_messages` y programa la actualización asíncrona de `session_summary` en `BackgroundTasks` (`try/except` no bloqueante).

### 2. Memoria Híbrida de 3 Capas (PostgreSQL)

| Capa | Tabla / Campo | Contenido | Cuándo |
|------|--------------|-----------|--------|
| **1 — Ventana** | `chat_messages` | Últimos 4–6 turnos sanitizados | Cada turno |
| **2 — Slots** | `chat_sessions.extracted_slots` (JSONB) | `{"tramite": "traspaso", "tipo_vehiculo": null}` | Al clasificar |
| **3 — Resumen** | `chat_sessions.session_summary` | Resumen compacto (`FAST_MODEL`) | `BackgroundTasks` asíncrono |

### 3. Seguridad PII — Ley 1581 de 2012 (Habeas Data Colombia)

| Tipo | Patrón ejemplo | Reemplazo |
|------|----------------|-----------|
| Teléfono móvil | `+57 300 123 4567` | `[TELEFONO]` |
| Placa vehicular | `ABC12D` / `ABC123` | `[PLACA]` |
| Cédula / documento | 6–10 dígitos | `[CEDULA]` |

---

## Configuración de Entorno

Copia `.env.example` a `.env` y configura tu clave de NVIDIA API Catalog:

```env
DB_URL=postgresql+asyncpg://gn:gn@localhost:5432/proyecto_gn
NVIDIA_API_KEY=nvapi-tu-clave
FAST_MODEL=nvidia/nemotron-3.5-lightning-30b-a3b
RAG_MODEL=nvidia/nemotron-3.5-lightning-30b-a3b
EMBEDDING_MODEL=nvidia/nemotron-3.5-embed-1b
LLM_FACTORY=app.infrastructure.ai.nvidia_factory:create_nvidia_chat_model
EMBEDDING_FACTORY=app.infrastructure.ai.nvidia_factory:create_nvidia_embedding_provider
MIN_SIMILARITY=0.20
MIN_LEXICAL_SCORE=0.005
RETRIEVAL_LIMIT=6
MEMORY_WINDOW=6
SESSION_TTL_DAYS=30
```

---

## Inicio Rápido con Docker (Recomendado)

El stack oficial está en `docker/docker-compose.yml` (levanta PostgreSQL 16 con `pgvector`, ejecuta `docker/init_db.sql` automáticamente y construye la API con el frontend integrado).

### 1. Levantar base de datos y API

```powershell
docker compose -f docker/docker-compose.yml up -d --build
```

*(Asegúrate de que el puerto `5432` no esté ocupado por una instalación nativa de PostgreSQL en Windows).*

### 2. Ingestar los documentos normativos en `pgvector`

```powershell
docker compose -f docker/docker-compose.yml exec -e PYTHONPATH=/app api python scripts/ingest_documents.py data/documentos/01_tramites_tarifas_giron.txt --vigencia 2012 --tenant-id giron --doc-fuente "Tramites y Tarifas Giron" --active --replace-existing
docker compose -f docker/docker-compose.yml exec -e PYTHONPATH=/app api python scripts/ingest_documents.py data/documentos/Resolucion_12379_2012.pdf --vigencia 2012 --tenant-id giron --doc-fuente "Resolucion 12379 de 2012" --active --replace-existing
```

### 3. Abrir el frontend de pruebas y Swagger

- **Consola Web de Chat:** <http://localhost:8000/>
- **Documentación OpenAPI (Swagger):** <http://localhost:8000/docs>

---

## Desarrollo Local y Pruebas

### Instalar dependencias en `.venv`

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

### Ejecutar tests unitarios (sin BD ni llamadas externas)

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

### Linter y tipado estático

```powershell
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
  "message": "¿Cómo se hace el traspaso de un automóvil en Girón?"
}
```

**Estados posibles de `status`:**

| Estado | Significado |
|--------|------------|
| `ok` | Respuesta generada con evidencia oficial (`pgvector` o respaldo local en `data/documentos/`) |
| `needs_clarification` | El clasificador requiere más contexto del ciudadano |
| `blocked` | Consulta fuera de dominio o intento de prompt injection |
| `fallback` | No se encontró evidencia suficiente para responder con seguridad |

---

## Roadmap — Fase 2

- [ ] Añadir tenant `cundinamarca` en tabla `tenants` compartiendo normativa nacional (`nacional`)
- [ ] Reemplazar `NoOpReranker` por un reranker real implementando `RerankerPort`
- [ ] Migrar las etapas de `ChatOrchestratorService` a nodos de `StateGraph` en LangGraph con `PostgresSaver`
- [ ] Añadir tests de integración con PostgreSQL/pgvector en contenedor
- [ ] Endpoint `GET /api/v1/health` con verificación de BD y proveedores

---

## Licencia

MIT — Proyecto académico / Seminario de Agentes de IA.
