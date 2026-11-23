# Proyecto GN — MVP Tránsito de Girón

Asistente conversacional de trámites de tránsito construido con
**FastAPI + Pydantic v2 + PostgreSQL 16/pgvector + LangChain modular**.
Fase 1: organismo único (Girón). Fase 2: arquitectura multi-tenant
(Cundinamarca y otros organismos).

---

## Árbol del Proyecto

```
proyecto-gn/
├── docker/
│   ├── docker-compose.yml          # PostgreSQL 16 + pgvector + servicio FastAPI
│   └── init_db.sql                 # Extensiones (vector, pg_trgm) y DDL de las 4
│                                   # tablas + índices HNSW/GIN
├── app/
│   ├── main.py                     # Punto de entrada FastAPI, ciclo de vida (lifespan)
│   │                               # y middlewares
│   ├── core/
│   │   ├── config.py               # Pydantic Settings (.env: FAST_MODEL, RAG_MODEL,
│   │   │                           # DB_URL, umbrales)
│   │   ├── exceptions.py           # Excepciones de dominio personalizadas
│   │   └── logging.py              # Configuración de logs estructurados
│   ├── domain/
│   │   ├── entities/               # Entidades puras (Chunk, SessionMemory, ChatTurn)
│   │   ├── schemas/                # Contratos Pydantic (ChatRequest, ChatResponse,
│   │   │                           # QueryClassification)
│   │   └── ports/                  # Interfaces/Protocols (SOLID — ISP y DIP)
│   │       ├── pii_sanitizer.py
│   │       ├── llm_ports.py        # QueryClassifierPort, AnswerGeneratorPort,
│   │       │                       # MemorySummarizerPort
│   │       ├── retriever_port.py   # HybridRetrieverPort, RerankerPort
│   │       └── memory_port.py      # SessionMemoryPort
│   ├── application/
│   │   └── services/
│   │       └── chat_orchestrator.py # Orquestador determinista Nivel 2
│   │                                # (depende solo de domain/ports)
│   ├── infrastructure/
│   │   ├── security/
│   │   │   └── regex_pii_sanitizer.py # Enmascaramiento Ley 1581
│   │   │                              # (cédulas, placas, teléfonos)
│   │   ├── database/
│   │   │   ├── connection.py          # Pool asíncrono (asyncpg / SQLAlchemy async)
│   │   │   ├── pgvector_retriever.py  # Búsqueda híbrida RRF + filtro
│   │   │   │                          # nacional/tenant + Top-6
│   │   │   └── postgres_memory.py     # Persistencia 3 capas + TTL (expires_at)
│   │   └── ai/
│   │       ├── langchain_factory.py   # Fábrica de modelos FAST_MODEL / RAG_MODEL
│   │       │                          # (vendor-agnostic)
│   │       ├── nvidia_factory.py      # Adaptadores NVIDIA para chat y embeddings
│   │       ├── langchain_classifier.py # Cadena 1 (Structured Output Pydantic)
│   │       ├── langchain_rag.py        # Cadena 2 (Grounding estricto + fallback)
│   │       ├── langchain_summarizer.py # Cadena 3 (Resumen asíncrono)
│   │       └── noop_reranker.py        # Implementación pass-through Fase 1
│   └── api/
│       ├── dependencies.py             # Contenedor de Inyección de Dependencias
│       │                               # (FastAPI Depends)
│       └── v1/
│           └── endpoints/
│               └── chat.py             # POST /api/v1/chat/messages + BackgroundTasks
├── scripts/
│   └── ingest_documents.py         # Ingesta PDF/Markdown/TXT, embeddings y pgvector
├── tests/
│   └── unit/
│       └── test_orchestrator_traspaso.py # Tests unitarios con mocks para el caso
│                                         # de traspaso en Girón
├── .env.example
├── pyproject.toml                  # Dependencias + configuración de ruff y mypy
└── README.md
```

---

## Stack Técnico

| Componente | Librería / Tecnología | Versión |
|------------|----------------------|---------|
| API | FastAPI + Uvicorn | `>=0.110` |
| Validación | Pydantic v2 + pydantic-settings | `>=2.6` |
| LLM / embeddings | LangChain + NVIDIA AI Endpoints | `>=1.5` |
| Base de datos | PostgreSQL 16 + pgvector | pg16 |
| ORM asíncrono | SQLAlchemy asyncio + asyncpg | `>=2.0` |
| Búsqueda vectorial | pgvector (HNSW coseno, 1024d) | `>=0.2` |
| Búsqueda léxica | tsvector `spanish` + GIN | nativo |
| Linting | Ruff | `>=0.3` |
| Tipado estático | Mypy strict + pydantic plugin | `>=1.9` |
| Tests | pytest + pytest-asyncio | `>=8.0` |

---

## Decisiones Arquitectónicas

### 1. Orquestación determinista (Python puro — sin LangGraph en Fase 1)

El `ChatOrchestratorService` implementa un flujo de **5 etapas** en Python puro,
desacopladas para migrar a nodos de LangGraph en Fase 2 sin reescribir la lógica:

```
sanitizar → cargar memoria → clasificar → recuperar → validar umbral → generar
```

Cada etapa depende **únicamente de su puerto** (`Protocol`), no de ninguna clase
concreta. Las implementaciones se inyectan en `api/dependencies.py`.

### 2. Búsqueda Híbrida SQL — RRF (Reciprocal Rank Fusion)

Combina recuperación **vectorial densa** (pgvector coseno) y **léxica**
(tsvector `spanish`) mediante FULL OUTER JOIN con puntuación RRF:

```
rrf_score = 1/(60 + pos_vectorial) + 1/(60 + pos_lexical)
```

Filtros obligatorios en cada consulta:
- `tenant_id IN ('nacional', :tenant_id)` — aislamiento multi-tenant
- `vigencia_activa = true` — solo documentos vigentes
- `metadata->>'tramite' = :tramite` — priorización por trámite detectado
- `similarity >= 0.35` — corte anti-alucinación (configurable)

### 3. Memoria Híbrida de 3 Capas (PostgreSQL)

| Capa | Tabla / Campo | Contenido | Cuándo |
|------|--------------|-----------|--------|
| **1 — Ventana** | `chat_messages` | Últimos 4-6 turnos sanitizados | Cada turno |
| **2 — Slots** | `chat_sessions.extracted_slots` JSONB | `{"tramite": "traspaso", "tipo_vehiculo": null}` | Al clasificar |
| **3 — Resumen** | `chat_sessions.session_summary` | Resumen compacto FAST_MODEL | `BackgroundTasks` asíncrono |

El resumen (Capa 3) se genera **después** de enviar la respuesta al ciudadano,
usando `BackgroundTasks` de FastAPI para no bloquear el hilo.

### 4. Seguridad PII — Ley 1581 de 2012 (Habeas Data Colombia)

`RegexPIISanitizer` enmascara **antes** de persistir o enviar al LLM:

| Tipo | Patrón | Reemplazo |
|------|--------|-----------|
| Teléfono colombiano | `+57 300 123 4567` | `[TELEFONO]` |
| Placa vehicular | `ABC12D` / `ABC123` | `[PLACA]` |
| Cédula / documento | 6-10 dígitos | `[CEDULA]` |

> El orden de aplicación importa: teléfonos se detectan antes que cédulas
> para evitar capturas parciales de números con prefijo `+57`.

### 5. Principios SOLID

| Principio | Implementación |
|-----------|---------------|
| **S — SRP** | `RegexPIISanitizer` solo enmascara; `PgVectorHybridRetriever` solo recupera; `ChatOrchestratorService` solo orquesta |
| **O — OCP** | Nuevo proveedor LLM: implementar fábrica externa. Reranker real: `FlashRankReranker(RerankerPort)` sin modificar el orquestador |
| **L — LSP** | `NoOpReranker` y cualquier futuro `FlashRankReranker` son intercambiables sin romper contratos de tipo |
| **I — ISP** | Interfaces mínimas de 1 método: `PIISanitizerPort`, `RerankerPort`, `MemorySummarizerPort` |
| **D — DIP** | `ChatOrchestratorService` depende solo de `Protocol`s del dominio. Las clases concretas se resuelven en `api/dependencies.py` |

---

## Configuración de Entorno

Copia `.env.example` a `.env`, agrega tu clave de NVIDIA API Catalog y verifica
que los modelos estén disponibles para esa clave:

```env
NVIDIA_API_KEY=nvapi-tu-clave
FAST_MODEL=nvidia/nemotron-3.5-lightning-30b-a3b
RAG_MODEL=nvidia/nemotron-3.5-lightning-30b-a3b
EMBEDDING_MODEL=nvidia/nemotron-3.5-embed-1b
LLM_FACTORY=app.infrastructure.ai.nvidia_factory:create_nvidia_chat_model
EMBEDDING_FACTORY=app.infrastructure.ai.nvidia_factory:create_nvidia_embedding_provider
```

El chat usa `nvidia/nemotron-3.5-lightning-30b-a3b`. Para recuperar documentos
se usa el modelo distinto `nvidia/nemotron-3.5-embed-1b`, configurado para
vectores de 1024 dimensiones compatibles con PostgreSQL `vector(1024)`.
`NVIDIA_API_KEY` debe tener una clave válida de NVIDIA API Catalog. El
`.gitignore` local excluye `.env`.

---

## Inicio Rápido

### 1. Levantar PostgreSQL con Docker

```powershell
# Desde proyecto-gn; Docker Desktop debe estar iniciado en modo Linux
docker compose -f docker/docker-compose.yml up -d db
# PostgreSQL disponible en localhost:5432
# init_db.sql ejecutado automáticamente (tablas + índices HNSW/GIN)
```

### 2. Instalar dependencias

```powershell
# Ejecutar desde la carpeta proyecto-gn
python -m venv .venv
.venv\Scripts\Activate.ps1          # Windows
# source .venv/bin/activate         # Linux / macOS
pip install -e ".[dev]"
Copy-Item .env.example .env         # agrega NVIDIA_API_KEY en .env
```

### 3. Ejecutar los tests unitarios

```powershell
pytest tests/unit/ -v
```

Las pruebas unitarias no requieren conexión a PostgreSQL ni llamadas a NVIDIA.

### 4. Lanzar el servidor API

```powershell
# Desde proyecto-gn, después de configurar .env y NVIDIA_API_KEY
uvicorn app.main:app --reload --port 8000
```

- Swagger UI: <http://localhost:8000/docs>
- Endpoint principal: `POST /api/v1/chat/messages`

### 5. Previsualizar e ingerir documentos normativos

```powershell
# Ejecutar desde proyecto-gn: no llama a NVIDIA ni modifica PostgreSQL
python scripts/ingest_documents.py ..\data\documentos\Resolucion_12379_2012.pdf `
  --tenant-id nacional --doc-fuente "Resolución 12379 de 2012" `
  --vigencia 2012 --dry-run

# Ingesta real: requiere PostgreSQL iniciado y NVIDIA_API_KEY configurada en .env
python scripts/ingest_documents.py ..\data\documentos\Resolucion_12379_2012.pdf `
  --tenant-id nacional --doc-fuente "Resolución 12379 de 2012" --vigencia 2012
```

La ingesta real genera los embeddings y los guarda en `document_chunks`. Por
seguridad, los documentos quedan inactivos por defecto; agrega `--active`
solamente después de confirmar su vigencia oficial. Para reingestar una fuente
existente del mismo tenant, agrega `--replace-existing`. El modo `--dry-run`
solo muestra una muestra y el número total de fragmentos.

---

## Esquema de Base de Datos

```sql
-- 4 tablas creadas automáticamente por docker/init_db.sql

tenants            -- Organizamos de tránsito (nacional, giron, ...)
document_chunks    -- Fragmentos Markdown con embedding vector(1024),
                   -- tsvector spanish y metadata JSONB
                   -- Índices: HNSW (coseno), GIN (tsvector), GIN (tramite trgm)
chat_sessions      -- Sesiones con extracted_slots JSONB, session_summary
                   -- y expires_at para TTL
chat_messages      -- Turnos sanitizados (user / assistant) con CASCADE delete
```

---

## Endpoint Principal

```http
POST /api/v1/chat/messages
Content-Type: application/json

{
  "tenant_id": "giron",
  "session_id": "c6481b7b-4aeb-4edf-a82e-8d481d002f3b",
  "channel": "web",
  "message": "¿Qué requisitos y tarifas necesito para el traspaso de un vehículo?"
}
```

**Respuesta:**

```json
{
  "status": "ok",
  "answer": "Para el traspaso en Tránsito de Girón debe presentar...",
  "session_id": "c6481b7b-4aeb-4edf-a82e-8d481d002f3b",
  "sources": [
    "Resolución 12379 de 2012, Art. 12",
    "Tabla de tarifas de Girón"
  ]
}
```

**Estados posibles de `status`:**

| Estado | Significado |
|--------|------------|
| `ok` | Respuesta generada con grounding suficiente (similitud ≥ 0.35) |
| `needs_clarification` | El clasificador necesita más contexto del ciudadano |
| `blocked` | Consulta fuera de dominio o intento de prompt injection |
| `fallback` | No hay evidencia oficial suficiente (ningún chunk supera el umbral) |

---

## Calidad de Código

```powershell
# Linting
ruff check app/ tests/ scripts/

# Formateo
ruff format app/ tests/ scripts/

# Tipado estático (mypy strict)
mypy app/
```

---

## Pendientes antes de producción

- [ ] Configurar una clave NVIDIA y probar llamadas reales de chat y embeddings
- [ ] Validar vigencia, procedencia y cobertura de cada documento antes de activarlo
- [ ] Ejecutar una consulta RAG de extremo a extremo con PostgreSQL y documentos activos

## Roadmap — Fase 2

- [ ] Añadir tenant `cundinamarca` en tabla `tenants`
- [ ] Reemplazar `NoOpReranker` por `FlashRankReranker` (implementar `RerankerPort`)
- [ ] Migrar etapas del orquestador a nodos LangGraph (ya desacopladas)
- [ ] Tests de integración con PostgreSQL en contenedor (testcontainers-python)
- [ ] Endpoint `GET /api/v1/health` con estado de BD y modelos
- [ ] Panel de administración para ingesta y gestión de vigencias

---

## Licencia

MIT — Proyecto académico / Seminario de Agentes de IA.
