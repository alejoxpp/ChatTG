"""Configuración tipada y centralizada del Proyecto GN — Tránsito de Girón.

Carga todos los parámetros operativos desde variables de entorno usando Pydantic
v2 y ``pydantic-settings``. Separa configuración de código para facilitar
el despliegue multi-entorno y la sustitución de proveedores sin modificar
la lógica de negocio (Open/Closed).

Notas de dominio:
    - ``FAST_MODEL`` se usa para clasificación de trámites y resumen asíncrono.
    - ``RAG_MODEL`` se usa exclusivamente para generación fundamentada en normas.
    - Los umbrales de similitud y recuperación controlan la calidad del grounding
      sobre la Resolución 12379 de 2012 y tarifas locales de organismos de tránsito.
"""

from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuración principal del servicio de tránsito cargada desde entorno.

    Centraliza parámetros de base de datos (PostgreSQL/pgvector), modelos LLM
    (FAST/RAG), fábricas vendor-agnostic, umbrales RAG y políticas de memoria
    y TTL de sesión para la Fase 1 (Tránsito de Girón).

    Attributes:
        app_name (str): Nombre del servicio expuesto en FastAPI y los logs.
        environment (str): Entorno activo: ``development``, ``staging`` o
            ``production``. Controla comportamientos de seguridad y verbosidad.
        api_prefix (str): Prefijo base para rutas versionadas (ej. ``/api/v1``).
        db_url (SecretStr): URL de conexión asíncrona a PostgreSQL con pgvector.
            Se oculta en logs y excepciones para evitar exposición de credenciales.
        fast_model (str): Identificador del modelo rápido para clasificación de
            trámites de tránsito y resumen asíncrono de sesión (Capa 3).
        rag_model (str): Identificador del modelo de generación para respuestas
            fundamentadas en normas y tarifas oficiales de tránsito.
        llm_factory (str): Ruta importable ``paquete.modulo:funcion`` que retorna
            un ``BaseChatModel`` compatible con langchain-core. Permite cambiar
            de Groq a OpenAI o cualquier otro proveedor sin modificar la lógica.
        embedding_factory (str): Ruta importable ``paquete.modulo:funcion`` que
            retorna un objeto con ``embed_query`` compatible con pgvector (1024d).
        embedding_model (str): Modelo NVIDIA usado para indexar y consultar
            embeddings multilingües con 1024 dimensiones.
        min_similarity (float): Umbral mínimo de similitud coseno para aceptar un
            fragmento como evidencia válida. Fragmentos por debajo de este valor
            se descartan para evitar alucinación normativa. Valor recomendado: 0.35.
        retrieval_limit (int): Número máximo de fragmentos recuperados por consulta
            (Top-K). En Fase 1 el límite es 6 para equilibrar contexto y latencia.
        memory_window (int): Cantidad de turnos recientes a mantener en la ventana
            deslizante (Capa 1 de memoria). Rango válido: 4-6.
        session_ttl_days (int): Días de vigencia de una sesión antes de expirar.
            Controla el TTL de ``chat_sessions.expires_at`` (Ley 1581).
        tenant_default (str): Tenant activo para la Fase 1 cuando no se indica
            explícitamente. Valor fijo: ``giron``.
        fallback_message (str): Mensaje predeterminado cuando ningún fragmento
            supera el umbral de similitud. Debe mencionar la autoridad competente.
        log_level (str): Nivel de logging estructurado del servicio.
            Valores válidos: ``DEBUG``, ``INFO``, ``WARNING``, ``ERROR``.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── Identidad del servicio ─────────────────────────────────────────────────
    app_name: str = "ChatTG — Tránsito de Girón"
    environment: str = "development"
    api_prefix: str = "/api/v1"

    # ── Base de datos PostgreSQL + pgvector ────────────────────────────────────
    db_url: SecretStr = SecretStr(
        "postgresql+asyncpg://gn:gn@localhost:5432/proyecto_gn"
    )

    # ── Modelos LLM (vendor-agnostic via fábrica importable) ───────────────────
    fast_model: str = "provider:model-fast"
    rag_model: str = "provider:model-rag"
    llm_factory: str = ""
    embedding_factory: str = ""
    embedding_model: str = "nvidia/nemotron-3.5-embed-1b"
    nvidia_api_key: SecretStr = SecretStr("")

    # ── Umbrales de recuperación RAG ───────────────────────────────────────────
    min_similarity: float = Field(
        default=0.20,
        ge=0.0,
        le=1.0,
        description="Umbral mínimo de similitud coseno para evidencia normativa válida.",
    )
    min_lexical_score: float = Field(
        default=0.005,
        ge=0.0,
        description="Umbral mínimo de relevancia léxica (ts_rank_cd) para candidatos dispersos.",
    )
    tramite_boost_weight: float = Field(
        default=0.015,
        ge=0.0,
        le=0.1,
        description="Bono suave sobre rrf_score para desempatar a favor del trámite clasificado.",
    )
    retrieval_limit: int = Field(
        default=4,
        ge=1,
        le=6,
        description="Máximo de fragmentos recuperados por consulta (Top-K, Fase 1).",
    )
    max_rag_input_tokens: int = Field(
        default=3400,
        ge=500,
        description="Presupuesto máximo de tokens de entrada para el modelo RAG.",
    )
    llm_timeout_seconds: float = Field(
        default=180.0,
        ge=5.0,
        description="Tiempo máximo de espera (segundos) para llamadas a modelos LLM.",
    )
    ollama_timeout_seconds: float = Field(
        default=180.0,
        ge=5.0,
        description="Timeout HTTP (segundos) para peticiones a Ollama local.",
    )
    ollama_base_url: str = Field(
        default="http://localhost:11434",
        description="URL base del servidor local de Ollama.",
    )
    ollama_num_ctx: int = Field(
        default=4096,
        ge=2048,
        description="Ventana de contexto (num_ctx) para modelos Ollama.",
    )
    ollama_keep_alive: str = Field(
        default="15m",
        description="Tiempo que Ollama mantiene cargado el modelo en memoria.",
    )
    rag_temperature: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Temperatura de generación RAG (0.0 recomendado para cero alucinación).",
    )
    fast_model_max_tokens: int = Field(
        default=256,
        ge=64,
        description="Límite máximo de tokens generados por FAST_MODEL (JSON compacto).",
    )
    rag_max_tokens: int = Field(
        default=600,
        ge=100,
        description="Límite máximo de tokens generados por respuesta RAG.",
    )

    # ── Memoria de sesión ──────────────────────────────────────────────────────
    memory_window: int = Field(
        default=6,
        ge=4,
        le=6,
        description="Tamaño de la ventana deslizante de mensajes (Capa 1, 4-6 turnos).",
    )
    session_ttl_days: int = Field(
        default=30,
        ge=1,
        description="Días de vigencia de las sesiones (control TTL — Ley 1581).",
    )
    enable_async_summary: bool = Field(
        default=False,
        description="Habilita el resumen asíncrono en segundo plano al finalizar cada turno.",
    )

    # ── Dominio de tránsito ────────────────────────────────────────────────────
    tenant_default: str = Field(
        default="giron",
        description="Organismo de tránsito activo en Fase 1.",
    )
    fallback_message: str = Field(
        default=(
            "No encontré información oficial suficiente para responder esta consulta. "
            "Le recomiendo acudir directamente al organismo de tránsito competente "
            "o consultar la normativa vigente en el RUNT."
        ),
        description="Respuesta predeterminada cuando no hay evidencia suficiente.",
    )

    # ── CORS para incrustación del widget en portales externos ─────────────────
    cors_origins: list[str] = Field(
        default=[
            "https://transitodegiron.com.co",
            "https://www.transitodegiron.com.co",
            "http://127.0.0.1:8000",
            "http://localhost:8000",
        ],
        description="Orígenes permitidos por CORSMiddleware para el widget embebible.",
    )

    # ── Observabilidad ─────────────────────────────────────────────────────────
    log_level: str = "INFO"

    # ── Autenticación y autorización del panel admin ───────────────────────────
    admin_api_key: SecretStr = SecretStr(
        "gn-transito-giron-2026"
    )
    admin_api_key_header: str = "X-Admin-Key"

    # ── TTL de preguntas sin respuesta ─────────────────────────────────────────
    unanswered_question_ttl_days: int = Field(
        default=30,
        ge=1,
        description="Días de vigencia de una pregunta sin respuesta antes de expirar.",
    )

    @field_validator("api_prefix")
    @classmethod
    def normalize_api_prefix(cls, value: str) -> str:
        """Normaliza el prefijo de API para garantizar la barra inicial.

        Args:
            value (str): Prefijo recibido desde la variable de entorno o default.

        Returns:
            str: Prefijo con formato ``/segmento`` (ej. ``/api/v1``).

        Raises:
            ValueError: Si el valor resultante es vacío tras normalización.

        Example:
            >>> Settings.normalize_api_prefix("api/v1")
            '/api/v1'
            >>> Settings.normalize_api_prefix("/api/v1")
            '/api/v1'
        """
        normalized = "/" + value.strip("/")
        if normalized == "/":
            raise ValueError("api_prefix no puede estar vacío.")
        return normalized

    @field_validator("environment")
    @classmethod
    def validate_environment(cls, value: str) -> str:
        """Valida que el entorno sea uno de los valores permitidos.

        Args:
            value (str): Valor recibido desde la variable ``ENVIRONMENT``.

        Returns:
            str: Entorno normalizado en minúsculas.

        Raises:
            ValueError: Si el entorno no es ``development``, ``staging`` o
                ``production``.

        Example:
            >>> Settings.validate_environment("production")
            'production'
        """
        allowed = {"development", "staging", "production"}
        normalized = value.lower().strip()
        if normalized not in allowed:
            raise ValueError(
                f"ENVIRONMENT debe ser uno de: {', '.join(sorted(allowed))}. "
                f"Recibido: '{value}'."
            )
        return normalized

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        """Valida y normaliza el nivel de logging.

        Args:
            value (str): Nivel recibido desde la variable ``LOG_LEVEL``.

        Returns:
            str: Nivel en mayúsculas normalizado.

        Raises:
            ValueError: Si el nivel no es uno de los estándares de ``logging``.

        Example:
            >>> Settings.validate_log_level("debug")
            'DEBUG'
        """
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        normalized = value.upper().strip()
        if normalized not in allowed:
            raise ValueError(
                f"LOG_LEVEL debe ser uno de: {', '.join(sorted(allowed))}. "
                f"Recibido: '{value}'."
            )
        return normalized


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Retorna la instancia única de configuración validada (singleton).

    Usa ``lru_cache`` para garantizar que las variables de entorno se leen y
    validan una sola vez al arrancar el proceso. En tests, invalida la caché
    con ``get_settings.cache_clear()`` antes de inyectar configuración diferente.

    Returns:
        Settings: Configuración validada cargada desde ``.env`` o entorno.

    Raises:
        pydantic.ValidationError: Si alguna variable de entorno tiene un valor
            inválido (ej. ``MIN_SIMILARITY`` fuera del rango [0.0, 1.0]).

    Example:
        >>> settings = get_settings()
        >>> settings.tenant_default
        'giron'
        >>> settings.retrieval_limit
        6
    """
    return Settings()
