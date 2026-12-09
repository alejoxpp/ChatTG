"""Configuración de entorno de Alembic para el Proyecto GN.

Provee conexión asíncrona a PostgreSQL usando la URL de Settings y soporta
autogenerate comparando los modelos SQLAlchemy definidos en
app.infrastructure.database.models contra el esquema actual.
"""

from logging.config import fileConfig
from typing import Any

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context

# Configuración de logging del propio Alembic.
config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# Importamos los metadatos de todos los modelos para autogenerate.
from app.infrastructure.database.models import Base  # noqa: E402

target_metadata = Base.metadata

# Sobrescribimos sqlalchemy.url con la URL de la aplicación (Settings).
from app.core.config import get_settings  # noqa: E402

settings = get_settings()
config.set_main_option("sqlalchemy.url", settings.db_url.get_secret_value())


def run_migrations_offline() -> None:
    """Ejecuta migraciones en modo offline (sin conexión a la base de datos).

    Genera scripts SQL sin conectar; útil para revisar cambios antes de
    aplicarlos en producción.
    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """Configura el contexto de Alembic sobre una conexión activa."""
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Ejecuta migraciones en modo online con engine asíncrono de SQLAlchemy."""
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        future=True,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Punto de entrada para migraciones en modo online."""
    import asyncio

    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
