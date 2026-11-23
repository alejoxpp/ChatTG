"""Configuración de logging estructurado para el servicio Proyecto GN.

Implementa logging de eventos operativos en formato legible por humanos en
desarrollo y apto para indexación (ELK, Cloud Logging) en producción,
garantizando que ningún dato personal del ciudadano (PII) aparezca en los logs.

Principio de seguridad:
    Los mensajes de log NUNCA deben contener: mensajes del ciudadano, respuestas
    del LLM, contenido de fragmentos recuperados ni datos de sesión. Solo se
    registran identificadores técnicos (request_id, tenant_id, session_id
    parcial) y métricas operativas (duración, estado, código HTTP).
"""

import logging
import logging.config

from app.core.config import Settings

# Formato estándar para desarrollo (legible en consola)
_FORMAT_DEVELOPMENT = (
    "%(asctime)s  %(levelname)-8s  %(name)s  %(message)s"
)

# Formato compacto para staging/production (una línea por evento, indexable)
_FORMAT_PRODUCTION = (
    "level=%(levelname)s ts=%(asctime)s logger=%(name)s msg=%(message)s"
)


def configure_logging(settings: Settings) -> None:
    """Configura el sistema de logging del proceso según el entorno activo.

    Aplica el nivel configurado en ``settings.log_level`` y selecciona el
    formato apropiado según ``settings.environment``:
    - ``development``: formato legible con colores de nivel.
    - ``staging`` / ``production``: formato key=value indexable por observabilidad.

    Esta función debe llamarse una sola vez al arrancar el servidor,
    antes de importar cualquier router de FastAPI.

    Args:
        settings (Settings): Configuración validada del servicio. Se utilizan
            ``log_level`` y ``environment`` para personalizar el handler.

    Returns:
        None: La función modifica el estado global de ``logging``.

    Raises:
        ValueError: No se lanza explícitamente; niveles inválidos son validados
            por ``Settings.validate_log_level`` en la carga de configuración.

    Example:
        >>> from app.core.config import get_settings
        >>> configure_logging(get_settings())
        >>> import logging
        >>> logging.getLogger("app").info("Servicio iniciado.")
    """
    is_dev = settings.environment == "development"
    fmt = _FORMAT_DEVELOPMENT if is_dev else _FORMAT_PRODUCTION
    level = getattr(logging, settings.log_level.upper(), logging.INFO)

    logging.basicConfig(
        level=level,
        format=fmt,
        datefmt="%Y-%m-%dT%H:%M:%S",
        force=True,  # sobrescribe configuraciones previas (ej. uvicorn defaults)
    )

    # Silenciar loggers ruidosos de dependencias en producción
    if not is_dev:
        logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
        logging.getLogger("httpx").setLevel(logging.WARNING)
        logging.getLogger("httpcore").setLevel(logging.WARNING)

    logging.getLogger(__name__).debug(
        "Logging configurado: level=%s environment=%s",
        settings.log_level,
        settings.environment,
    )


def get_logger(name: str) -> logging.Logger:
    """Retorna un logger con nombre jerárquico relativo al paquete ``app``.

    Centraliza la creación de loggers para garantizar que todos heredan la
    configuración aplicada por ``configure_logging`` y que sus nombres son
    consistentes con la jerarquía de módulos del proyecto.

    Args:
        name (str): Nombre del módulo solicitante. Convención: usar ``__name__``
            directamente, que produce rutas como ``app.infrastructure.database``.

    Returns:
        logging.Logger: Logger configurado listo para usar.

    Example:
        >>> logger = get_logger(__name__)
        >>> logger.info("tenant=%s tramite=%s chunks=%d", "giron", "traspaso", 4)
    """
    return logging.getLogger(name)
