"""Pruebas unitarias para el servicio de tarifas versionadas."""

from datetime import datetime
from unittest.mock import MagicMock

import pytest

from app.application.services.tariff_service import TariffService
from app.domain.entities.tariff import TarifaEntry


class FakeTariffPort:
    """Falso de TariffPort para pruebas."""

    def __init__(self, entries=None):
        self._entries = entries or []
        self.created = []
        self.imported = []
        self.deleted = []

    async def get_tarifa_vigente(
        self, tenant_id, tramite, tipo_vehiculo, vigencia=None, fecha=None
    ):
        coincidentes = [
            e for e in self._entries
            if e.tramite == tramite
            and e.tipo_vehiculo == tipo_vehiculo
            and not e.es_borrado
            and (vigencia is None or e.vigencia == vigencia)
        ]
        if not coincidentes:
            return None
        coincidentes.sort(key=lambda e: (e.vigencia or 0, e.version or 0), reverse=True)
        return coincidentes[0]

    async def listar(
        self, tenant_id, vigencia=None, tipo_vehiculo=None, tramite=None,
        limit=100, offset=0,
    ):
        resultado = [e for e in self._entries if not e.es_borrado]
        if vigencia is not None:
            resultado = [e for e in resultado if e.vigencia == vigencia]
        if tipo_vehiculo is not None:
            resultado = [e for e in resultado if e.tipo_vehiculo == tipo_vehiculo]
        if tramite is not None:
            resultado = [e for e in resultado if e.tramite == tramite]
        return resultado[offset : offset + limit]

    async def crear(self, entrada, usuario_id):
        self.created.append(entrada)
        from dataclasses import replace
        entry_copy = replace(entrada, id=len(self._entries) + 1)
        self._entries.append(entry_copy)
        return entry_copy

    async def importar_csv(self, tenant_id, contenido_csv, vigencia, usuario_id):
        self.imported.append((contenido_csv, vigencia, usuario_id))
        return {"insertadas": 1, "errores": []}

    async def comparar_versiones(
        self, tenant_id, tramite, tipo_vehiculo, vigencia_origen, vigencia_destino
    ):
        origen = None
        destino = None
        for e in self._entries:
            if e.tramite == tramite and e.tipo_vehiculo == tipo_vehiculo and not e.es_borrado:
                if e.vigencia == vigencia_origen:
                    origen = e
                if e.vigencia == vigencia_destino:
                    destino = e
        return {
            "tramite": tramite,
            "tipo_vehiculo": tipo_vehiculo,
            "vigencia_origen": vigencia_origen,
            "vigencia_destino": vigencia_destino,
            "encontrado_origen": origen is not None,
            "encontrado_destino": destino is not None,
            "valor_origen": origen.valor if origen else None,
            "valor_destino": destino.valor if destino else None,
            "moneda": origen.moneda if origen else None,
            "diferencia_valor": (destino.valor - origen.valor) if (origen and destino) else None,
            "diferencia_porcentual": None,
            "version_origen": origen.version if origen else None,
            "version_destino": destino.version if destino else None,
        }

    async def eliminar(self, tarifa_id, usuario_id, hard=False):
        self.deleted.append(tarifa_id)
        self._entries = [e for e in self._entries if e.id != tarifa_id]
        return True


class FakeAuditPort:
    def __init__(self):
        self.registered = []

    async def register(self, **kwargs):
        self.registered.append(kwargs)
        return MagicMock(id=1)

    async def list(self, **kwargs):
        return []


@pytest.fixture
def tariff_port():
    return FakeTariffPort()


@pytest.fixture
def audit_port():
    return FakeAuditPort()


@pytest.fixture
def service(tariff_port, audit_port):
    return TariffService(tariff_port=tariff_port, audit_port=audit_port)


class TestTariffService:
    """Pruebas para TariffService."""

    @pytest.mark.asyncio
    async def test_get_tarifa_vigente(self, service, tariff_port):
        """Debe retornar la tarifa más reciente para una vigencia dada."""
        t2026 = TarifaEntry(
            vigencia=2026, tipo_vehiculo="AUTO", tramite="traspaso",
            concepto="Traspaso", valor=250000, version=1, id=1,
        )
        t2027 = TarifaEntry(
            vigencia=2027, tipo_vehiculo="AUTO", tramite="traspaso",
            concepto="Traspaso", valor=283004, version=1, id=2,
        )
        tariff_port._entries = [t2026, t2027]

        resultado = await service.get_tarifa_vigente(
            "giron", "traspaso", "AUTO", vigencia=2027
        )

        assert resultado is not None
        assert resultado.valor == 283004
        assert resultado.vigencia == 2027

    @pytest.mark.asyncio
    async def test_get_tarifa_vigente_no_existe(self, service, tariff_port):
        """Debe retornar None si no hay tarifa para el trámite."""
        resultado = await service.get_tarifa_vigente(
            "giron", "traspaso", "AUTO", vigencia=2027
        )
        assert resultado is None

    @pytest.mark.asyncio
    async def test_crear_tarifa(self, service, tariff_port, audit_port):
        """Debe crear una tarifa y registrar auditoría."""
        resultado = await service.crear(
            vigencia=2027,
            tipo_vehiculo="MOTO",
            tramite="matricula",
            concepto="Matrícula inicial",
            valor=237203,
            moneda="COP",
            fuente=None,
            fecha_publicacion=datetime.utcnow(),
            vigente_desde=datetime.utcnow(),
            vigente_hasta=None,
            version=1,
            es_borrado=False,
            usuario_id=1,
        )

        assert resultado is not None
        assert resultado.vigencia == 2027
        assert resultado.tipo_vehiculo == "MOTO"
        assert len(tariff_port.created) == 1
        assert len(audit_port.registered) == 1
        assert audit_port.registered[0]["accion"] == "crear"
        assert audit_port.registered[0]["entidad"] == "tarifas"

    @pytest.mark.asyncio
    async def test_listar_tarifas(self, service, tariff_port):
        """Debe listar tarifas con filtro por vigencia."""
        t1 = TarifaEntry(
            vigencia=2026, tipo_vehiculo="AUTO", tramite="traspaso",
            concepto="Traspaso", valor=250000, id=1,
        )
        t2 = TarifaEntry(
            vigencia=2027, tipo_vehiculo="AUTO", tramite="traspaso",
            concepto="Traspaso", valor=283004, id=2,
        )
        tariff_port._entries = [t1, t2]

        todas = await service.listar("giron")
        assert len(todas) == 2

        solo_2027 = await service.listar("giron", vigencia=2027)
        assert len(solo_2027) == 1
        assert solo_2027[0].vigencia == 2027

    @pytest.mark.asyncio
    async def test_importar_csv(self, service, tariff_port, audit_port):
        """Debe importar tarifas desde CSV y registrar auditoría."""
        csv_contenido = (
            "tramite,tipo_vehiculo,concepto,valor,moneda,fuente\n"
            "matricula,AUTO,Matrícula,200000,COP,PDF\n"
        )

        resultado = await service.importar_csv(
            tenant_id="giron",
            contenido_csv=csv_contenido,
            vigencia=2027,
            usuario_id=1,
        )

        assert resultado["insertadas"] == 1
        assert len(tariff_port.created) == 1
        assert len(audit_port.registered) == 2  # crear + importar
        assert audit_port.registered[0]["accion"] == "crear"
        assert audit_port.registered[1]["accion"] == "importar"

    @pytest.mark.asyncio
    async def test_comparar_versiones(self, service, tariff_port):
        """Debe comparar versiones entre vigencias."""
        t2026 = TarifaEntry(
            vigencia=2026, tipo_vehiculo="AUTO", tramite="traspaso",
            concepto="Traspaso", valor=250000, version=1,
        )
        t2027 = TarifaEntry(
            vigencia=2027, tipo_vehiculo="AUTO", tramite="traspaso",
            concepto="Traspaso", valor=283004, version=1,
        )
        tariff_port._entries = [t2026, t2027]

        resultado = await service.comparar_versiones(
            "giron", "traspaso", "AUTO", 2026, 2027
        )

        assert resultado["encontrado_origen"] is True
        assert resultado["encontrado_destino"] is True
        assert resultado["valor_origen"] == 250000
        assert resultado["valor_destino"] == 283004
        assert resultado["diferencia_valor"] == 33004
        assert resultado["diferencia_porcentual"] == 13.2

    @pytest.mark.asyncio
    async def test_eliminar_tarifa(self, service, tariff_port, audit_port):
        """Debe eliminar (soft delete) una tarifa y registrar auditoría."""
        t = TarifaEntry(
            vigencia=2026, tipo_vehiculo="AUTO", tramite="traspaso",
            concepto="Traspaso", valor=250000, id=1,
        )
        tariff_port._entries = [t]

        resultado = await service.eliminar(1, 1)

        assert resultado is True
        assert len(tariff_port.deleted) == 1
        assert len(audit_port.registered) == 1
        assert audit_port.registered[0]["accion"] == "eliminar"
