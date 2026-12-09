"""Entidad de dominio para chunks de documentos.

Gestiona fragmentos de texto con metadatos para el panel de edición,
control de versiones y bandera `editado_en_panel` para evitar reingestas
sobre ediciones manuales.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

TipoChunk = Literal["texto_legal", "tabla_tarifa", "preambulo"]


@dataclass(frozen=True, slots=True)
class ChunkEntry:
    """Entrada de chunk de documento con control de edición.

    Attributes:
        id (int | None): Identificador único (chunk_id).
        documento_id (str): ID del documento padre (doc_fuente).
        indice (int): Índice del chunk dentro del documento.
        contenido (str): Texto del fragmento (contenido_markdown).
        tipo (TipoChunk): Tipo de chunk (texto_legal, tabla_tarifa, preambulo).
        editado_en_panel (bool): Si fue modificado via panel de edición.
        version (int): Número de versión para concurrency.
        creado_en (datetime): Fecha de creación.
        actualizado_en (datetime): Fecha de última actualización.
    """

    documento_id: str
    indice: int
    contenido: str
    tipo: TipoChunk
    id: int | None = None
    editado_en_panel: bool = False
    version: int = 1
    creado_en: datetime | None = None
    actualizado_en: datetime | None = None
