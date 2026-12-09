"""Sincroniza filas ya existentes del CRUD con la base documental del chat.

Recorre las tablas estructuradas y publica cada fila como un chunk recuperable
por el chatbot (con embedding), para que el panel de edición sea la fuente de
verdad de lo que responde el modelo.

Por seguridad, por defecto solo sincroniza ``sedes`` y ``canales`` (datos
oficiales reales). Los demás recursos contienen datos de prueba: actívalos de
forma explícita cuando tengan información válida.

Uso:
    python scripts/resync_knowledge.py
    python scripts/resync_knowledge.py --resources sedes,canales,avisos
    python scripts/resync_knowledge.py --resources all
"""

import argparse
import asyncio

from app.application.services.knowledge_render import (
    aviso_a_documento,
    canal_a_documento,
    pico_placa_a_documento,
    sede_a_documento,
    tarifa_a_documento,
)
from app.core.config import get_settings
from app.infrastructure.ai.langchain_factory import create_embedding_provider
from app.infrastructure.database.aviso_repository import AvisoRepositoryAdapter
from app.infrastructure.database.canal_repository import CanalRepositoryAdapter
from app.infrastructure.database.knowledge_sync_repository import (
    KnowledgeSyncRepositoryAdapter,
)
from app.infrastructure.database.pico_placa_repository import PicoPlacaRepositoryAdapter
from app.infrastructure.database.sede_repository import SedeRepositoryAdapter
from app.infrastructure.database.tariff_repository import TariffRepositoryAdapter

_TENANT = "giron"
_USUARIO_SISTEMA = 1
_ALL = ("sedes", "canales", "avisos", "pico_placa", "tarifas")


async def _sync_sedes(sync: KnowledgeSyncRepositoryAdapter) -> int:
    adapter = SedeRepositoryAdapter()
    total = 0
    for sede in await adapter.listar(_TENANT, None):
        if sede.activo:
            await sync.upsert(sede_a_documento(sede), _USUARIO_SISTEMA)
        else:
            await sync.deactivate("sedes", int(sede.id or 0))
        total += 1
    return total


async def _sync_canales(sync: KnowledgeSyncRepositoryAdapter) -> int:
    adapter = CanalRepositoryAdapter()
    total = 0
    for canal in await adapter.listar(_TENANT, None):
        if canal.activo:
            await sync.upsert(canal_a_documento(canal), _USUARIO_SISTEMA)
        else:
            await sync.deactivate("canales", int(canal.id or 0))
        total += 1
    return total


async def _sync_avisos(sync: KnowledgeSyncRepositoryAdapter) -> int:
    adapter = AvisoRepositoryAdapter()
    total = 0
    for aviso in await adapter.listar(_TENANT, None):
        if aviso.activo:
            await sync.upsert(aviso_a_documento(aviso), _USUARIO_SISTEMA)
        else:
            await sync.deactivate("avisos", int(aviso.id or 0))
        total += 1
    return total


async def _sync_pico_placa(sync: KnowledgeSyncRepositoryAdapter) -> int:
    adapter = PicoPlacaRepositoryAdapter()
    total = 0
    for regla in await adapter.listar(activo=None):
        if regla.activo:
            await sync.upsert(pico_placa_a_documento(regla), _USUARIO_SISTEMA)
        else:
            await sync.deactivate("pico_placa", int(regla.id or 0))
        total += 1
    return total


async def _sync_tarifas(sync: KnowledgeSyncRepositoryAdapter) -> int:
    adapter = TariffRepositoryAdapter()
    total = 0
    for tarifa in await adapter.listar(_TENANT, limit=1000):
        if tarifa.es_borrado:
            await sync.deactivate("tarifas", int(tarifa.id or 0))
        else:
            await sync.upsert(tarifa_a_documento(tarifa), _USUARIO_SISTEMA)
        total += 1
    return total


_SINCRONIZADORES = {
    "sedes": _sync_sedes,
    "canales": _sync_canales,
    "avisos": _sync_avisos,
    "pico_placa": _sync_pico_placa,
    "tarifas": _sync_tarifas,
}


def _parse_resources(raw: str) -> list[str]:
    values = [valor.strip() for valor in raw.split(",") if valor.strip()]
    if "all" in values:
        return list(_ALL)
    desconocidos = [valor for valor in values if valor not in _SINCRONIZADORES]
    if desconocidos:
        raise SystemExit(f"Recursos desconocidos: {', '.join(desconocidos)}")
    return values


async def main(resources: list[str]) -> None:
    settings = get_settings()
    embedding = create_embedding_provider(settings.embedding_factory)
    sync = KnowledgeSyncRepositoryAdapter(embedding_provider=embedding)
    for recurso in resources:
        total = await _SINCRONIZADORES[recurso](sync)
        print(f"{recurso}: {total} filas sincronizadas")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Publica filas del CRUD como chunks del chat."
    )
    parser.add_argument(
        "--resources",
        default="sedes,canales",
        help=f"Recursos a sincronizar (coma). 'all' = {', '.join(_ALL)}.",
    )
    args = parser.parse_args()
    asyncio.run(main(_parse_resources(args.resources)))
