"""Pruebas unitarias para el servicio de calendario de atención."""

from datetime import datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.application.services.calendar_service import CalendarService
from app.domain.entities.calendar import CalendarEntry


class FakeCalendarPort:
    """Falso de CalendarPort para pruebas."""

    def __init__(self, entries=None):
        self._entries = entries or []
        self.created = []
        self.updated = []
        self.deleted = []

    async def get_horario_vigente(self, tenant_id: str, fecha: str):
        """Simula resolución por prioridad: menor número = mayor prioridad."""
        coincidentes = []
        for e in self._entries:
            fi = e.fecha_inicio.strftime("%Y-%m-%d")
            ff = e.fecha_fin.strftime("%Y-%m-%d")
            if fi <= fecha <= ff:
                coincidentes.append(e)
        if not coincidentes:
            return None
        # Ordenar por prioridad ASC, luego por rango más corto
        coincidentes.sort(
            key=lambda e: (e.prioridad, (e.fecha_fin - e.fecha_inicio).days)
        )
        return coincidentes[0]

    async def list(self, tenant_id: str, tipo=None, limit=50, offset=0):
        resultado = self._entries
        if tipo:
            resultado = [e for e in resultado if e.tipo == tipo]
        return resultado[offset : offset + limit]

    async def create(self, entry, usuario_id):
        self.created.append(entry)
        from dataclasses import replace

        entry_copy = replace(entry, id=len(self._entries) + 1)
        self._entries.append(entry_copy)
        return entry_copy

    async def update(self, entry_id, datos, usuario_id):
        self.updated.append((entry_id, datos))
        for e in self._entries:
            if e.id == entry_id:
                return e
        return None

    async def delete(self, entry_id, usuario_id):
        self.deleted.append(entry_id)
        self._entries = [e for e in self._entries if e.id != entry_id]
        return True


class FakeAuditPort:
    """Falso de AuditPort para pruebas."""

    def __init__(self):
        self.registered = []

    async def register(self, **kwargs):
        self.registered.append(kwargs)
        return MagicMock(id=1)

    async def list(self, **kwargs):
        return []


@pytest.fixture
def calendar_port():
    return FakeCalendarPort()


@pytest.fixture
def audit_port():
    return FakeAuditPort()


@pytest.fixture
def service(calendar_port, audit_port):
    return CalendarService(calendar_port=calendar_port, audit_port=audit_port)


class TestCalendarService:
    """Pruebas para CalendarService."""

    @pytest.mark.asyncio
    async def test_get_horario_vigente_regular(self, service, calendar_port):
        """Debe retornar entrada tipo 'regular' para fecha dentro del rango."""
        entry = CalendarEntry(
            fecha_inicio=datetime(2026, 12, 1),
            fecha_fin=datetime(2026, 12, 31),
            tipo="regular",
            prioridad=1,
        )
        calendar_port._entries = [entry]

        resultado = await service.get_horario_vigente("giron", "2026-12-15")

        assert resultado is not None
        assert resultado.tipo == "regular"
        assert resultado.prioridad == 1

    @pytest.mark.asyncio
    async def test_get_horario_vigente_cierre_total(self, service, calendar_port):
        """Debe retornar entrada tipo 'cierre_total' con prioridad alta."""
        regular = CalendarEntry(
            fecha_inicio=datetime(2026, 12, 1),
            fecha_fin=datetime(2026, 12, 31),
            tipo="regular",
            prioridad=1,
        )
        cierre = CalendarEntry(
            fecha_inicio=datetime(2026, 12, 25),
            fecha_fin=datetime(2026, 12, 25),
            tipo="cierre_total",
            prioridad=1,
            mensaje_publico="Cierre por Navidad",
        )
        calendar_port._entries = [regular, cierre]

        resultado = await service.get_horario_vigente("giron", "2026-12-25")

        assert resultado is not None
        assert resultado.tipo == "cierre_total"
        assert resultado.mensaje_publico == "Cierre por Navidad"

    @pytest.mark.asyncio
    async def test_get_horario_vigente_sin_entradas(self, service, calendar_port):
        """Debe retornar None si no hay entradas para la fecha."""
        resultado = await service.get_horario_vigente("giron", "2026-12-15")
        assert resultado is None

    @pytest.mark.asyncio
    async def test_crear_entrada(self, service, calendar_port, audit_port):
        """Debe crear una entrada y registrar auditoría."""
        resultado = await service.crear(
            tipo="festivo",
            fecha_inicio=datetime(2026, 12, 8),
            fecha_fin=datetime(2026, 12, 8),
            hora_inicio="00:00",
            hora_fin="23:59",
            servicios_afectados=["traspaso"],
            mensaje_publico="Festivo",
            nota_interna=None,
            acto_soporte=None,
            prioridad=2,
            vigente_desde=datetime(2026, 12, 1),
            vigente_hasta=None,
            usuario_id=1,
        )

        assert resultado is not None
        assert resultado.tipo == "festivo"
        assert len(calendar_port.created) == 1
        assert len(audit_port.registered) == 1
        assert audit_port.registered[0]["accion"] == "crear"
        assert audit_port.registered[0]["entidad"] == "calendario_atencion"

    @pytest.mark.asyncio
    async def test_listar_entradas(self, service, calendar_port):
        """Debe listar entradas con filtro opcional por tipo."""
        e1 = CalendarEntry(
            fecha_inicio=datetime(2026, 12, 1),
            fecha_fin=datetime(2026, 12, 31),
            tipo="regular",
            id=1,
        )
        e2 = CalendarEntry(
            fecha_inicio=datetime(2026, 12, 25),
            fecha_fin=datetime(2026, 12, 25),
            tipo="festivo",
            id=2,
        )
        calendar_port._entries = [e1, e2]

        todas = await service.listar("giron")
        assert len(todas) == 2

        festivos = await service.listar("giron", tipo="festivo")
        assert len(festivos) == 1
        assert festivos[0].tipo == "festivo"
