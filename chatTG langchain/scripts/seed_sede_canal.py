"""Carga las sedes y canales oficiales de Tránsito de Girón en sus tablas.

Toma los datos ya verificados del documento "Sede, Horarios y Canales de
Atención — Tránsito de Girón" (vigencia 2026) y los inserta de forma
idempotente en las tablas estructuradas ``sedes`` y ``canales`` para que se
gestionen desde el panel de edición.

Uso:
    python scripts/seed_sede_canal.py
"""

import asyncio
import json
from datetime import UTC, datetime

from sqlalchemy import text

from app.core.config import get_settings
from app.infrastructure.database.connection import create_database_engine

VIGENCIA_DESDE = datetime(2026, 1, 1, tzinfo=UTC)

SEDE_OFICIAL: dict[str, object] = {
    "nombre": "Secretaría de Tránsito y Transporte de Girón",
    "direccion": (
        "Km 6 Autopista Girón – Bucaramanga, 200 mts. adelante de Cenfer."
    ),
    "telefonos": ["(607) 6917272", "+57 310 2445169"],
    "correos": [
        "info@transitodegiron.com.co",
        "transito@giron-santander.gov.co",
        "dir.transito@giron-santander.gov.co",
        "movilidadvial@giron-santander.gov.co",
    ],
    "portal_web": "https://transitodegiron.com.co/",
}

CANALES_OFICIALES: list[tuple[str, str]] = [
    ("web", "https://transitodegiron.com.co/"),
    ("telefono", "(607) 6917272"),
    ("telefono", "+57 310 2445169"),
    ("email", "info@transitodegiron.com.co"),
    ("email", "transito@giron-santander.gov.co"),
    (
        "presencial",
        "Km 6 Autopista Girón – Bucaramanga, 200 mts. adelante de Cenfer.",
    ),
]


async def seed() -> None:
    """Inserta la sede y los canales oficiales evitando duplicados."""
    settings = get_settings()
    engine = create_database_engine(settings)
    ahora = datetime.now(UTC)
    created_sede = 0
    created_canales = 0
    try:
        async with engine.begin() as conn:
            existen_sede = await conn.execute(
                text("SELECT 1 FROM sedes WHERE nombre = :nombre"),
                {"nombre": SEDE_OFICIAL["nombre"]},
            )
            if existen_sede.fetchone() is None:
                await conn.execute(
                    text(
                        "INSERT INTO sedes (nombre, direccion, telefonos, correos, "
                        "portal_web, activo, vigencia_desde, vigencia_hasta, "
                        "creado_en, actualizado_en) VALUES ("
                        ":nombre, :direccion, CAST(:telefonos AS jsonb), "
                        "CAST(:correos AS jsonb), :portal_web, TRUE, "
                        ":vigencia_desde, NULL, :creado_en, :actualizado_en)"
                    ),
                    {
                        "nombre": SEDE_OFICIAL["nombre"],
                        "direccion": SEDE_OFICIAL["direccion"],
                        "telefonos": json.dumps(
                            SEDE_OFICIAL["telefonos"], ensure_ascii=False
                        ),
                        "correos": json.dumps(
                            SEDE_OFICIAL["correos"], ensure_ascii=False
                        ),
                        "portal_web": SEDE_OFICIAL["portal_web"],
                        "vigencia_desde": VIGENCIA_DESDE,
                        "creado_en": ahora,
                        "actualizado_en": ahora,
                    },
                )
                created_sede = 1

            for tipo, valor in CANALES_OFICIALES:
                existe = await conn.execute(
                    text(
                        "SELECT 1 FROM canales "
                        "WHERE tipo = :tipo AND valor = :valor"
                    ),
                    {"tipo": tipo, "valor": valor},
                )
                if existe.fetchone() is not None:
                    continue
                await conn.execute(
                    text(
                        "INSERT INTO canales (tipo, valor, activo, "
                        "vigencia_desde, vigencia_hasta, creado_en, actualizado_en) "
                        "VALUES (:tipo, :valor, TRUE, :vigencia_desde, NULL, "
                        ":creado_en, :actualizado_en)"
                    ),
                    {
                        "tipo": tipo,
                        "valor": valor,
                        "vigencia_desde": VIGENCIA_DESDE,
                        "creado_en": ahora,
                        "actualizado_en": ahora,
                    },
                )
                created_canales += 1
    finally:
        await engine.dispose()

    print(f"Sedes insertadas: {created_sede}")
    print(f"Canales insertados: {created_canales}")


if __name__ == "__main__":
    asyncio.run(seed())
