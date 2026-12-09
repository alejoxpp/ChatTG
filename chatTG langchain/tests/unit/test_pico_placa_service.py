"""Pruebas unitarias para el servicio de pico y placa."""

from dataclasses import replace
from datetime import datetime
from unittest.mock import MagicMock

import pytest

from app.application.services.pico_placa_service import PicoPlacaService
from app.domain.entities.pico_placa import PicoPlacaEntry


class FakePicoPlacaPort:
    """Falso de PicoPlacaPort para pruebas."""

    def __init__(self, entries=None):
        self._entries = entries or []
        self.created = []
        self.updated = []
        self.deleted = []

    async def listar(self, fecha=None, tipo_vehiculo=None, activo=None):
        resultado = list(self._entries)
        if fecha is not None:
            resultado = [
                e for e in resultado if e.fecha.strftime("%Y-%m-%d") == fecha
            ]
        if tipo_vehiculo is not None:
            resultado = [e for e in resultado if e.tipo_vehiculo == tipo_vehiculo]
        if activo is not None:
            resultado = [e for e in resultado if e.activo == activo]
        return resultado

    async def get_vigente(self, fecha, tipo_vehiculo):
        coincidentes = [
            e
            for e in self._entries
            if e.fecha.strftime("%Y-%m-%d") == fecha
            and e.activo
            and e.tipo_vehiculo in (tipo_vehiculo, "todos")
        ]
        if not coincidentes:
            return None
        coincidentes.sort(
            key=lambda e: (e.tipo_vehiculo == tipo_vehiculo), reverse=True
        )
        return coincidentes[0]

    async def crear(self, entrada, usuario_id):
        self.created.append(entrada)
        entry_copy = replace(entrada, id=len(self._entries) + 1)
        self._entries.append(entry_copy)
        return entry_copy

    async def actualizar(self, regla_id, datos, usuario_id):
        for i, e in enumerate(self._entries):
            if e.id == regla_id:
                actualizada = replace(e, **datos)
                self._entries[i] = actualizada
                self.updated.append(regla_id)
                return actualizada
        return None

    async def eliminar(self, regla_id, usuario_id, hard=False):
        self.deleted.append(regla_id)
        for i, e in enumerate(self._entries):
            if e.id == regla_id:
                self._entries[i] = replace(e, activo=False)
                return True
        return False


class FakeAuditPort:
    def __init__(self):
        self.registered = []

    async def register(self, **kwargs):
        self.registered.append(kwargs)
        return MagicMock(id=1)

    async def list(self, **kwargs):
        return []


@pytest.fixture
def pico_placa_port():
    return FakePicoPlacaPort()


@pytest.fixture
def audit_port():
    return FakeAuditPort()


@pytest.fixture
def service(pico_placa_port, audit_port):
    return PicoPlacaService(pico_placa_port=pico_placa_port, audit_port=audit_port)


class TestPicoPlacaService:
    """Pruebas para PicoPlacaService."""

    @pytest.mark.asyncio
    async def test_listar(self, service, pico_placa_port):
        """Debe listar reglas con filtro por tipo de vehículo."""
        pico_placa_port._entries = [
            PicoPlacaEntry(
                fecha=datetime(2027, 1, 5), digitos="1,2", tipo_vehiculo="AUTO", id=1
            ),
            PicoPlacaEntry(
                fecha=datetime(2027, 1, 5), digitos="3,4", tipo_vehiculo="MOTO", id=2
            ),
        ]

        todas = await service.listar()
        assert len(todas) == 2

        autos = await service.listar(tipo_vehiculo="AUTO")
        assert len(autos) == 1
        assert autos[0].digitos == "1,2"

    @pytest.mark.asyncio
    async def test_get_vigente_exacto(self, service, pico_placa_port):
        """Debe preferir la regla del tipo exacto sobre 'todos'."""
        pico_placa_port._entries = [
            PicoPlacaEntry(
                fecha=datetime(2027, 1, 5), digitos="5,6", tipo_vehiculo="todos", id=1
            ),
            PicoPlacaEntry(
                fecha=datetime(2027, 1, 5), digitos="1,2", tipo_vehiculo="AUTO", id=2
            ),
        ]

        resultado = await service.get_vigente("2027-01-05", "AUTO")

        assert resultado is not None
        assert resultado.tipo_vehiculo == "AUTO"
        assert resultado.digitos == "1,2"

    @pytest.mark.asyncio
    async def test_get_vigente_no_existe(self, service):
        """Debe retornar None si no hay regla para la fecha."""
        assert await service.get_vigente("2027-01-05", "AUTO") is None

    @pytest.mark.asyncio
    async def test_crear(self, service, pico_placa_port, audit_port):
        """Debe crear una regla y registrar auditoría."""
        resultado = await service.crear(
            fecha=datetime(2027, 1, 5),
            digitos="1,2",
            tipo_vehiculo="AUTO",
            horario_inicio="06:00",
            horario_fin="20:00",
            regla_oficial="Resolución 123",
            vigencia_desde=datetime(2027, 1, 1),
            usuario_id=1,
        )

        assert resultado is not None
        assert resultado.digitos == "1,2"
        assert len(pico_placa_port.created) == 1
        assert len(audit_port.registered) == 1
        assert audit_port.registered[0]["accion"] == "crear"
        assert audit_port.registered[0]["entidad"] == "pico_placa"

    @pytest.mark.asyncio
    async def test_actualizar(self, service, pico_placa_port, audit_port):
        """Debe actualizar una regla y registrar auditoría."""
        pico_placa_port._entries = [
            PicoPlacaEntry(
                fecha=datetime(2027, 1, 5), digitos="1,2", tipo_vehiculo="AUTO", id=1
            )
        ]

        resultado = await service.actualizar(1, {"digitos": "7,8"}, usuario_id=1)

        assert resultado is not None
        assert resultado.digitos == "7,8"
        assert len(pico_placa_port.updated) == 1
        assert audit_port.registered[0]["accion"] == "editar"

    @pytest.mark.asyncio
    async def test_actualizar_inexistente(self, service):
        """Debe retornar None al actualizar una regla inexistente."""
        assert await service.actualizar(999, {"digitos": "9"}, usuario_id=1) is None

    @pytest.mark.asyncio
    async def test_eliminar(self, service, pico_placa_port, audit_port):
        """Debe desactivar una regla y registrar auditoría."""
        pico_placa_port._entries = [
            PicoPlacaEntry(
                fecha=datetime(2027, 1, 5), digitos="1,2", tipo_vehiculo="AUTO", id=1
            )
        ]

        resultado = await service.eliminar(1, 1)

        assert resultado is True
        assert len(pico_placa_port.deleted) == 1
        assert audit_port.registered[0]["accion"] == "eliminar"
