"""Pruebas unitarias para el servicio de chunks de documentos."""

from dataclasses import replace
from unittest.mock import MagicMock

import pytest

from app.application.services.chunk_service import ChunkService
from app.domain.entities.chunk import ChunkEntry


class FakeChunkPort:
    """Falso de ChunkPort para pruebas."""

    def __init__(self, entries=None):
        self._entries = entries or []
        self.created = []
        self.updated = []
        self.deleted = []

    async def listar(self, documento_id, solo_editado=None, tipo=None):
        resultado = [e for e in self._entries if e.documento_id == documento_id]
        if solo_editado is not None:
            resultado = [e for e in resultado if e.editado_en_panel == solo_editado]
        if tipo is not None:
            resultado = [e for e in resultado if e.tipo == tipo]
        return sorted(resultado, key=lambda e: e.indice)

    async def obtener(self, chunk_id):
        for e in self._entries:
            if e.id == chunk_id:
                return e
        return None

    async def crear(self, documento_id, indice, contenido, tipo, usuario_id):
        self.created.append(
            {
                "documento_id": documento_id,
                "indice": indice,
                "contenido": contenido,
                "tipo": tipo,
                "usuario_id": usuario_id,
            }
        )
        entry = ChunkEntry(
            documento_id=documento_id,
            indice=indice,
            contenido=contenido,
            tipo=tipo,
            id=len(self._entries) + 1,
        )
        self._entries.append(entry)
        return entry

    async def actualizar(
        self,
        chunk_id,
        contenido=None,
        editado_en_panel=None,
        version=None,
        usuario_id=None,
    ):
        for i, e in enumerate(self._entries):
            if e.id == chunk_id:
                cambios = {}
                if contenido is not None:
                    cambios["contenido"] = contenido
                if editado_en_panel is not None:
                    cambios["editado_en_panel"] = editado_en_panel
                if version is not None:
                    cambios["version"] = version
                actualizada = replace(e, **cambios)
                self._entries[i] = actualizada
                self.updated.append(chunk_id)
                return actualizada
        return None

    async def eliminar(self, chunk_id, usuario_id, hard=False):
        self.deleted.append(chunk_id)
        self._entries = [e for e in self._entries if e.id != chunk_id]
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
def chunk_port():
    return FakeChunkPort()


@pytest.fixture
def audit_port():
    return FakeAuditPort()


@pytest.fixture
def service(chunk_port, audit_port):
    return ChunkService(chunk_port=chunk_port, audit_port=audit_port)


class TestChunkService:
    """Pruebas para ChunkService."""

    @pytest.mark.asyncio
    async def test_listar_chunks(self, service, chunk_port):
        """Debe listar los chunks de un documento ordenados por índice."""
        chunk_port._entries = [
            ChunkEntry(documento_id="doc1", indice=2, contenido="B", tipo="texto_legal", id=2),
            ChunkEntry(documento_id="doc1", indice=1, contenido="A", tipo="texto_legal", id=1),
            ChunkEntry(documento_id="doc2", indice=1, contenido="C", tipo="texto_legal", id=3),
        ]

        resultado = await service.listar("doc1")

        assert len(resultado) == 2
        assert resultado[0].indice == 1
        assert resultado[1].indice == 2

    @pytest.mark.asyncio
    async def test_listar_solo_editado(self, service, chunk_port):
        """Debe filtrar solo los chunks editados en panel."""
        chunk_port._entries = [
            ChunkEntry(
                documento_id="doc1", indice=1, contenido="A", tipo="texto_legal",
                editado_en_panel=True, id=1,
            ),
            ChunkEntry(
                documento_id="doc1", indice=2, contenido="B", tipo="texto_legal",
                editado_en_panel=False, id=2,
            ),
        ]

        resultado = await service.listar("doc1", solo_editado=True)

        assert len(resultado) == 1
        assert resultado[0].id == 1

    @pytest.mark.asyncio
    async def test_obtener_chunk(self, service, chunk_port):
        """Debe obtener un chunk por su ID."""
        chunk_port._entries = [
            ChunkEntry(documento_id="doc1", indice=1, contenido="A", tipo="texto_legal", id=7)
        ]

        resultado = await service.obtener(7)

        assert resultado is not None
        assert resultado.id == 7

    @pytest.mark.asyncio
    async def test_obtener_inexistente(self, service):
        """Debe retornar None si el chunk no existe."""
        assert await service.obtener(999) is None

    @pytest.mark.asyncio
    async def test_crear_chunk(self, service, chunk_port, audit_port):
        """Debe crear un chunk y registrar auditoría."""
        resultado = await service.crear(
            documento_id="doc1",
            indice=1,
            contenido="Contenido nuevo",
            tipo="texto_legal",
            usuario_id=1,
        )

        assert resultado is not None
        assert resultado.documento_id == "doc1"
        assert resultado.editado_en_panel is False
        assert len(chunk_port.created) == 1
        assert len(audit_port.registered) == 1
        assert audit_port.registered[0]["accion"] == "crear"
        assert audit_port.registered[0]["entidad"] == "chunks"

    @pytest.mark.asyncio
    async def test_actualizar_chunk(self, service, chunk_port, audit_port):
        """Debe actualizar el contenido y marcar editado_en_panel."""
        chunk_port._entries = [
            ChunkEntry(documento_id="doc1", indice=1, contenido="Viejo", tipo="texto_legal", id=1)
        ]

        resultado = await service.actualizar(
            chunk_id=1,
            contenido="Nuevo",
            editado_en_panel=True,
            usuario_id=1,
        )

        assert resultado is not None
        assert resultado.contenido == "Nuevo"
        assert resultado.editado_en_panel is True
        assert len(chunk_port.updated) == 1
        assert len(audit_port.registered) == 1
        assert audit_port.registered[0]["accion"] == "editar"

    @pytest.mark.asyncio
    async def test_actualizar_inexistente(self, service):
        """Debe retornar None al actualizar un chunk inexistente."""
        resultado = await service.actualizar(chunk_id=999, contenido="X", usuario_id=1)
        assert resultado is None

    @pytest.mark.asyncio
    async def test_eliminar_chunk(self, service, chunk_port, audit_port):
        """Debe eliminar un chunk y registrar auditoría."""
        chunk_port._entries = [
            ChunkEntry(documento_id="doc1", indice=1, contenido="A", tipo="texto_legal", id=1)
        ]

        resultado = await service.eliminar(1, 1)

        assert resultado is True
        assert len(chunk_port.deleted) == 1
        assert len(audit_port.registered) == 1
        assert audit_port.registered[0]["accion"] == "eliminar"
