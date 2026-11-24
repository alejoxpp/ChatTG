"""Creación y ciclo de vida del motor asíncrono de PostgreSQL.

Provee una fábrica de ``AsyncEngine`` para los adaptadores de base de datos,
permitiendo centralizar la configuración de conexión y pool.
"""

from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.core.config import Settings


def create_database_engine(settings: Settings) -> AsyncEngine:
    """Construye el motor asíncrono de SQLAlchemy para PostgreSQL.

    Args:
        settings (Settings): Configuración validada con la URL de base de datos.

    Returns:
        AsyncEngine: Motor asíncrono con pool preconfigurado para FastAPI.

    Raises:
        sqlalchemy.exc.ArgumentError: Si la URL de conexión es inválida.

    Example:
        >>> engine = create_database_engine(get_settings())
    """
    return create_async_engine(
        settings.db_url.get_secret_value(),
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        pool_timeout=30,
        future=True,
        connect_args={
            "command_timeout": 60,
            "timeout": 30,
        },
    )
