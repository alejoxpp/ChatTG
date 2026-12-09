# ChatTG - Proyecto GN (Tránsito de Girón)

Asistente conversacional institucional de trámites y tarifas de tránsito construido con **FastAPI + Pydantic v2 + PostgreSQL 16/pgvector + LangChain modular + Ollama local (`llama3.1:8b` + `bge-m3`)**.

- **Alcance multi-tenant:** `tenant_id IN ('nacional', :tenant_id) AND vigencia_activa = true` (Fase 1: `giron` + normativa nacional `nacional`).
- **Cumplimiento Ley 1581 (Habeas Data):** PII enmascarada antes de persistir (`[PLACA_OCULTA]`, `[CEDULA_OCULTA]`, `[TELEFONO_OCULTO]`), nunca enviada al LLM ni repetida al ciudadano.
- **Fidelidad normativa y tarifaria:** basado en la **Resolución 20233040017145 de 2023** y el **Tarifario Oficial de Tránsito de Girón** (`AUTO`, `MOTO`, `MAQ`, `SEMI`), con trato institucional de "usted".

## Arquitectura

Estructura Clean/Hexagonal: puertos (`Protocol`) en `app/domain/ports/`, adaptadores en `app/infrastructure/`, servicios en `app/application/services/`. Persistencia con SQL raw (sin ORM) sobre PostgreSQL 16 + pgvector; migraciones con Alembic.

```text
app/
  api/                 # Endpoints FastAPI + dependencias (DI)
  application/         # Casos de uso/orquestación
  core/                # Config, logging, excepciones
  domain/              # Entidades, schemas, puertos y reglas puras
  infrastructure/      # DB (pgvector/memoria), IA (LangChain/Ollama), seguridad
  static/              # Consola web y panel admin
data/                  # Fuentes oficiales y procesados
docker/                # docker-compose, Dockerfile, init_db.sql
scripts/               # Ingesta, seeds y utilidades
tests/unit/            # Pruebas unitarias (sin BD/LLM real)
```

## Stack técnico

| Componente | Tecnología |
|---|---|
| API | FastAPI + Uvicorn |
| Validación | Pydantic v2 + pydantic-settings |
| LLM / Embeddings | LangChain + Ollama local (`llama3.1:8b`, `bge-m3` 1024d) |
| Base de datos | PostgreSQL 16 + `pgvector` + `pg_trgm` |
| Búsqueda | Híbrida RRF (vector HNSW + léxica `tsvector`/`ILIKE`) |
| Calidad | pytest, ruff, mypy |

## Inicio rápido (Docker)

```powershell
docker compose -f docker/docker-compose.yml up -d --build
```

- Consola web: http://localhost:8000/
- Panel de edición (CRUD): http://localhost:8000/admin
- OpenAPI: http://localhost:8000/docs
- Health: http://localhost:8000/health

> Nota: el compose no monta el código como volumen; tras cambios de código hay que reconstruir `api`.

## Panel de edición (CRUD) y sincronización al chat

El panel `/admin` permite gestionar la información que responde el chatbot. Cada alta/edición/baja se sincroniza (write-through) a `document_chunks` para que el RAG la use sin pasos manuales.

- **Autenticación:** header `X-Admin-Key` (por defecto `gn-transito-giron-2026`; configurar `ADMIN_API_KEY`).
- **Roles:** `admin` / `editor` / `solo_lectura` (crear/editar/eliminar requiere editor o admin).
- **Recursos:** sedes, canales, avisos, calendario, tarifas, pico y placa y chunks.
- **Borrado:** `Eliminar` = soft delete (`activo=false`) y desactiva el chunk; `Borrar BD` = hard delete (`DELETE`) y purga el chunk. Rutas admin bajo `/api/v1/admin/*` (tarifas: `/tariffs`).

Scripts útiles:

```powershell
# Cargar sede/canales oficiales (idempotente)
docker exec docker-api-1 python scripts/seed_sede_canal.py

# Cargar pico y placa oficial (rotación vigente) y sincronizar chunks
docker exec docker-api-1 python scripts/seed_pico_placa.py

# Re-sincronizar filas existentes del CRUD -> chunks (default: sedes,canales)
docker exec docker-api-1 python scripts/resync_knowledge.py
docker exec docker-api-1 python scripts/resync_knowledge.py --resources all
```

## Flujo del chat (resumen)

`ChatOrchestratorService` ejecuta una secuencia determinista:
1. Sanitiza PII (Ley 1581) y aplica guardia anti-inyección/jurisdicción.
2. Resuelve atajos deterministas (meta-conversacional, pico y placa desde tabla, temas sin cobertura).
3. Carga memoria de sesión, clasifica intención y recupera evidencia híbrida (pgvector + léxico) con filtros multi-tenant.
4. Genera respuesta fundamentada con validación de grounding; si no hay evidencia suficiente, responde fallback sin inventar.

El endpoint principal se mantiene congelado:

```http
POST /api/v1/chat/messages
{
  "tenant_id": "giron",
  "session_id": "c6481b7b-4aeb-4edf-a82e-8d481d002f3b",
  "channel": "web_widget",
  "message": "¿Cuánto cuesta el traspaso de una moto en Girón?"
}
```

Estados: `ok`, `needs_clarification`, `blocked`, `fallback`.

## Configuración (.env)

Variables clave (ver `.env.example`): `DB_URL`, `OLLAMA_BASE_URL` (`http://host.docker.internal:11434` en Docker), `FAST_MODEL`/`RAG_MODEL` (`llama3.1:8b`), `EMBEDDING_MODEL` (`bge-m3`), `MIN_SIMILARITY`, `RETRIEVAL_LIMIT`, `MEMORY_WINDOW`, `SESSION_TTL_DAYS`, `TENANT_DEFAULT`, `ADMIN_API_KEY`.

## Pruebas y calidad

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit --ignore=tests/unit/test_nvidia_factory.py --ignore=tests/unit/test_new_documents_ingestion.py -q
.\.venv\Scripts\python.exe -m ruff check app/ tests/ scripts/
.\.venv\Scripts\python.exe -m mypy app/
```
