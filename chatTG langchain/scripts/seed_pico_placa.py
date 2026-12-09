"""Carga las reglas oficiales de pico y placa de Girón (rotación 4T-2026).

Datos tomados de la rotación publicada para el cuarto trimestre de 2026
(del 5-oct al 31-dic-2026). Carro y moto comparten los mismos dígitos.

El script:
- Desactiva las reglas de prueba (sin regla oficial o marcadas como "prueba").
- Inserta de forma idempotente las 6 reglas oficiales.
- Sincroniza cada regla con la base documental del chat.

Uso:
    python scripts/seed_pico_placa.py
"""

import asyncio
from datetime import UTC, datetime

from app.application.services.pico_placa_service import PicoPlacaService
from app.core.config import get_settings
from app.infrastructure.ai.langchain_factory import create_embedding_provider
from app.infrastructure.database.knowledge_sync_repository import (
    KnowledgeSyncRepositoryAdapter,
)
from app.infrastructure.database.pico_placa_repository import PicoPlacaRepositoryAdapter

_USUARIO_SISTEMA = 1
_VIGENCIA_DESDE = datetime(2026, 10, 5, tzinfo=UTC)

# (fecha representativa, dígitos, horario_inicio, horario_fin, regla oficial legible)
_ROTACION: tuple[tuple[datetime, str, str, str, str], ...] = (
    (
        datetime(2026, 10, 5, tzinfo=UTC),
        "5 y 6",
        "06:00",
        "20:00",
        "Lunes: no circulan vehículos con placa terminada en 5 o 6.",
    ),
    (
        datetime(2026, 10, 6, tzinfo=UTC),
        "7 y 8",
        "06:00",
        "20:00",
        "Martes: no circulan vehículos con placa terminada en 7 u 8.",
    ),
    (
        datetime(2026, 10, 7, tzinfo=UTC),
        "0 y 9",
        "06:00",
        "20:00",
        "Miércoles: no circulan vehículos con placa terminada en 0 o 9.",
    ),
    (
        datetime(2026, 10, 8, tzinfo=UTC),
        "1 y 2",
        "06:00",
        "20:00",
        "Jueves: no circulan vehículos con placa terminada en 1 o 2.",
    ),
    (
        datetime(2026, 10, 9, tzinfo=UTC),
        "3 y 4",
        "06:00",
        "20:00",
        "Viernes: no circulan vehículos con placa terminada en 3 o 4.",
    ),
    (
        datetime(2026, 12, 12, tzinfo=UTC),
        "7 y 8",
        "09:00",
        "13:00",
        "Sábado 12 de diciembre: no circulan vehículos con placa terminada "
        "en 7 u 8.",
    ),
)


def _es_prueba(regla_oficial: str | None) -> bool:
    """Indica si una regla quedó de pruebas y debe desactivarse."""
    return not regla_oficial or "prueba" in regla_oficial.lower()


async def seed() -> None:
    """Desactiva datos de prueba e inserta la rotación oficial vigente."""
    settings = get_settings()
    repo = PicoPlacaRepositoryAdapter()
    embedding = create_embedding_provider(settings.embedding_factory)
    knowledge = KnowledgeSyncRepositoryAdapter(embedding_provider=embedding)
    service = PicoPlacaService(pico_placa_port=repo, knowledge_port=knowledge)

    desactivadas = 0
    creadas = 0
    actualizadas = 0
    existentes = 0

    activas = await repo.listar(activo=True)
    for regla in activas:
        if _es_prueba(regla.regla_oficial) and regla.id is not None:
            await service.eliminar(int(regla.id), _USUARIO_SISTEMA, hard=False)
            desactivadas += 1

    activas = await repo.listar(activo=True)
    for fecha, digitos, horario_inicio, horario_fin, regla_oficial in _ROTACION:
        dia = fecha.weekday()
        existente = next(
            (
                regla
                for regla in activas
                if regla.fecha.weekday() == dia
                and (regla.digitos or "").strip() == digitos
                and regla.tipo_vehiculo == "todos"
            ),
            None,
        )
        if existente is not None:
            if (
                existente.id is not None
                and (
                    existente.horario_inicio != horario_inicio
                    or existente.horario_fin != horario_fin
                )
            ):
                await service.actualizar(
                    int(existente.id),
                    {
                        "horario_inicio": horario_inicio,
                        "horario_fin": horario_fin,
                    },
                    _USUARIO_SISTEMA,
                )
                actualizadas += 1
            else:
                existentes += 1
            continue
        await service.crear(
            fecha=fecha,
            digitos=digitos,
            tipo_vehiculo="todos",
            horario_inicio=horario_inicio,
            horario_fin=horario_fin,
            regla_oficial=regla_oficial,
            vigencia_desde=_VIGENCIA_DESDE,
            usuario_id=_USUARIO_SISTEMA,
        )
        creadas += 1

    print(f"Reglas de prueba desactivadas: {desactivadas}")
    print(f"Reglas oficiales creadas: {creadas}")
    print(f"Reglas oficiales actualizadas: {actualizadas}")
    print(f"Reglas oficiales ya vigentes: {existentes}")


if __name__ == "__main__":
    asyncio.run(seed())
