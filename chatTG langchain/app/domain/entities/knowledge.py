"""Entidad de sincronización entre el CRUD y la base documental del chat.

Representa un fragmento indexable (`document_chunks`) generado a partir de una
fila editada en el panel, de modo que lo guardado en el CRUD sea exactamente lo
que el recuperador híbrido entrega al modelo.
"""

from dataclasses import dataclass
from typing import Any

from app.domain.entities.chunk import TipoChunk


@dataclass(frozen=True, slots=True)
class KnowledgeDocument:
    """Documento que el chat podrá recuperar, generado desde el CRUD.

    Attributes:
        entidad (str): Nombre de la entidad de origen (sedes, canales, ...).
        entidad_id (int): Identificador de la fila de origen.
        doc_fuente (str): Documento lógico en ``document_chunks``.
        titulo (str): Título legible del contenido.
        contenido (str): Texto indexado por el recuperador híbrido.
        tipo_chunk (TipoChunk): Tipo de fragmento (texto_legal, tabla_tarifa).
        metadata (dict[str, Any]): Metadatos extra (tramite, clase_vehiculo...).
        tenant_id (str): Organismo; por defecto ``giron``.
        vigencia (int | None): Año de vigencia; ``None`` usa el año actual.
        activo (bool): Si debe quedar visible para el chat.
    """

    entidad: str
    entidad_id: int
    doc_fuente: str
    titulo: str
    contenido: str
    tipo_chunk: TipoChunk
    metadata: dict[str, Any]
    tenant_id: str = "giron"
    vigencia: int | None = None
    activo: bool = True
