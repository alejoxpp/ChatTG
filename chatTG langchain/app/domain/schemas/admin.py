"""Esquemas Pydantic para el panel admin (calendario, tarifas, sede, canal, aviso, chunk)."""

from datetime import datetime

from pydantic import BaseModel, Field

# ── Calendario de atención ───────────────────────────────────────────────────


class CalendarEntryCreate(BaseModel):
    """Esquema para crear una entrada de calendario."""
    tipo: str = Field(
        default="regular",
        description="regular, festivo, cierre_parcial, cierre_total, "
        "horario_especial, jornada_extraordinaria, falla_temporal",
    )
    fecha_inicio: datetime
    fecha_fin: datetime
    hora_inicio: str | None = None
    hora_fin: str | None = None
    servicios_afectados: str | None = Field(
        None, description="Servicios separados por coma; vacío = todos"
    )
    mensaje_publico: str | None = None
    nota_interna: str | None = None
    acto_soporte: str | None = None
    prioridad: int = 1
    vigente_desde: datetime | None = None
    vigente_hasta: datetime | None = None


class CalendarEntryUpdate(BaseModel):
    """Esquema de actualización parcial para una entrada de calendario."""
    tipo: str | None = Field(
        None,
        description="Tipo: cierre_total, cierre_parcial, festivo, horario_especial",
    )
    fecha_inicio: datetime | None = None
    fecha_fin: datetime | None = None
    hora_inicio: str | None = None
    hora_fin: str | None = None
    servicios_afectados: str | None = Field(
        None, description="Lista separada por comas"
    )
    mensaje_publico: str | None = None
    nota_interna: str | None = None
    acto_soporte: str | None = None
    prioridad: int | None = None
    vigente_desde: datetime | None = None
    vigente_hasta: datetime | None = None


class CalendarEntryResponse(BaseModel):
    """Esquema de respuesta para una entrada de calendario."""
    id: int
    tipo: str
    fecha_inicio: datetime
    fecha_fin: datetime
    hora_inicio: str | None = None
    hora_fin: str | None = None
    servicios_afectados: list[str] = Field(default_factory=list)
    mensaje_publico: str | None = None
    nota_interna: str | None = None
    acto_soporte: str | None = None
    prioridad: int
    vigente_desde: datetime | None = None
    vigente_hasta: datetime | None = None


class CalendarVigenteResponse(BaseModel):
    """Esquema de respuesta para el calendario vigente en una fecha."""
    fecha: str
    tipo: str | None = None
    fecha_inicio: str | None = None
    fecha_fin: str | None = None
    hora_inicio: str | None = None
    hora_fin: str | None = None
    mensaje_publico: str | None = None
    nota_interna: str | None = None
    acto_soporte: str | None = None
    prioridad: int | None = None
    es_cierre: bool = False
    es_cierre_parcial: bool = False
    es_festivo: bool = False
    es_regular: bool = False


# ── Tarifas versionadas ──────────────────────────────────────────────────────


class TarifaCreate(BaseModel):
    """Esquema para crear una tarifa."""
    vigencia: int
    tipo_vehiculo: str = Field(..., description="AUTO, MOTO, MAQ, SEMI")
    tramite: str
    concepto: str
    valor: int
    moneda: str = "COP"
    fuente: str | None = None
    vigente_hasta: datetime | None = None
    version: int = 1
    es_borrado: bool = False


class TarifaResponse(BaseModel):
    """Esquema de respuesta para una tarifa."""
    id: int
    vigencia: int
    tipo_vehiculo: str
    tramite: str
    concepto: str
    valor: int
    moneda: str
    fuente: str | None = None
    fecha_publicacion: datetime | None = None
    vigente_desde: datetime | None = None
    vigente_hasta: datetime | None = None
    version: int
    es_borrado: bool


class TarifaImportResponse(BaseModel):
    """Esquema de respuesta para importación CSV de tarifas."""
    insertadas: int
    errores: list[str] = Field(default_factory=list)


class TarifaCompareResponse(BaseModel):
    """Esquema de respuesta para comparación de tarifas entre vigencias."""
    tramite: str
    tipo_vehiculo: str
    vigencia_origen: int
    vigencia_destino: int
    encontrado_origen: bool
    encontrado_destino: bool
    valor_origen: int | None = None
    valor_destino: int | None = None
    moneda: str | None = None
    diferencia_valor: int | None = None
    diferencia_porcentual: float | None = None
    version_origen: int | None = None
    version_destino: int | None = None


# ── Sede ─────────────────────────────────────────────────────────────────────


class SedeCreate(BaseModel):
    """Esquema para crear una sede."""
    nombre: str = Field(..., min_length=1, max_length=200)
    direccion: str | None = Field(None, max_length=500)
    telefonos: list[str] = Field(default_factory=list)
    correos: list[str] = Field(default_factory=list)
    portal_web: str | None = Field(None, max_length=500)
    activo: bool = True
    vigencia_desde: datetime
    vigencia_hasta: datetime | None = None


class SedeUpdate(BaseModel):
    """Esquema de actualización parcial para una sede."""
    nombre: str | None = Field(None, min_length=1, max_length=200)
    direccion: str | None = Field(None, max_length=500)
    telefonos: list[str] | None = None
    correos: list[str] | None = None
    portal_web: str | None = Field(None, max_length=500)
    activo: bool | None = None
    vigencia_desde: datetime | None = None
    vigencia_hasta: datetime | None = None


class SedeResponse(BaseModel):
    """Esquema de respuesta para sede."""
    id: int
    nombre: str
    direccion: str | None = None
    telefonos: list[str] = Field(default_factory=list)
    correos: list[str] = Field(default_factory=list)
    portal_web: str | None = None
    activo: bool
    vigencia_desde: datetime
    vigencia_hasta: datetime | None = None

    model_config = {"from_attributes": True}


class CanalCreate(BaseModel):
    """Esquema para crear un canal de atención."""
    tipo: str = Field(..., description="Tipo de canal: web, whatsapp, telefono, email, presencial")
    valor: str = Field(..., min_length=1, max_length=500)
    activo: bool = True
    vigencia_desde: datetime
    vigencia_hasta: datetime | None = None


class CanalUpdate(BaseModel):
    """Esquema de actualización parcial para un canal."""
    tipo: str | None = None
    valor: str | None = Field(None, min_length=1, max_length=500)
    activo: bool | None = None
    vigencia_desde: datetime | None = None
    vigencia_hasta: datetime | None = None


class CanalResponse(BaseModel):
    """Esquema de respuesta para canal."""
    id: int
    tipo: str
    valor: str
    activo: bool
    vigencia_desde: datetime
    vigencia_hasta: datetime | None = None

    model_config = {"from_attributes": True}


class AvisoCreate(BaseModel):
    """Esquema para crear un aviso."""
    titulo: str = Field(..., min_length=1, max_length=500)
    contenido: str = Field(..., min_length=1)
    tipo: str = Field(default="general", description="Tipo: general, urgente, informativo")
    fecha_inicio: datetime
    fecha_fin: datetime
    canales: list[str] = Field(default_factory=list)
    activo: bool = True


class AvisoUpdate(BaseModel):
    """Esquema de actualización parcial para un aviso."""
    titulo: str | None = Field(None, min_length=1, max_length=500)
    contenido: str | None = Field(None, min_length=1)
    tipo: str | None = None
    fecha_inicio: datetime | None = None
    fecha_fin: datetime | None = None
    canales: list[str] | None = None
    activo: bool | None = None


class AvisoResponse(BaseModel):
    """Esquema de respuesta para aviso."""
    id: int
    titulo: str
    contenido: str
    tipo: str
    fecha_inicio: datetime
    fecha_fin: datetime
    canales: list[str]
    activo: bool

    model_config = {"from_attributes": True}


class SedeListResponse(BaseModel):
    """Respuesta lista de sedes."""
    total: int
    offset: int
    limit: int
    items: list[SedeResponse]


class CanalListResponse(BaseModel):
    """Respuesta lista de canales."""
    total: int
    offset: int
    limit: int
    items: list[CanalResponse]


class AvisoListResponse(BaseModel):
    """Respuesta lista de avisos."""
    total: int
    offset: int
    limit: int
    items: list[AvisoResponse]


class ChunkCreate(BaseModel):
    """Esquema para crear un chunk."""
    documento_id: str = Field(..., min_length=1, max_length=200)
    indice: int = Field(..., ge=0)
    contenido: str = Field(..., min_length=1)
    tipo: str = Field(
        default="texto_legal", description="Tipo: texto_legal, tabla_tarifa, preambulo"
    )


class ChunkUpdate(BaseModel):
    """Esquema para actualizar un chunk."""
    contenido: str | None = Field(None, min_length=1)
    editado_en_panel: bool | None = None
    version: int | None = Field(None, ge=1)


class ChunkResponse(BaseModel):
    """Esquema de respuesta para chunk."""
    id: int
    documento_id: str
    indice: int
    contenido: str
    tipo: str
    editado_en_panel: bool
    version: int
    creado_en: datetime | None = None
    actualizado_en: datetime | None = None

    model_config = {"from_attributes": True}


class ChunkListResponse(BaseModel):
    """Respuesta lista de chunks."""
    total: int
    items: list[ChunkResponse]


# ── Pico y placa ─────────────────────────────────────────────────────────────


class PicoPlacaCreate(BaseModel):
    """Esquema para crear una regla de pico y placa."""
    fecha: datetime
    digitos: str | None = Field(None, max_length=20, description='Ej. "1,2"')
    tipo_vehiculo: str = Field(
        default="todos", description="todos, AUTO, MOTO, MAQ, SEMI"
    )
    horario_inicio: str | None = Field(None, max_length=10)
    horario_fin: str | None = Field(None, max_length=10)
    regla_oficial: str | None = None
    vigencia_desde: datetime | None = None


class PicoPlacaUpdate(BaseModel):
    """Esquema para actualizar una regla de pico y placa."""
    fecha: datetime | None = None
    digitos: str | None = Field(None, max_length=20)
    tipo_vehiculo: str | None = None
    horario_inicio: str | None = Field(None, max_length=10)
    horario_fin: str | None = Field(None, max_length=10)
    activo: bool | None = None
    regla_oficial: str | None = None
    vigencia_desde: datetime | None = None


class PicoPlacaResponse(BaseModel):
    """Esquema de respuesta para una regla de pico y placa."""
    id: int
    fecha: datetime
    digitos: str | None = None
    tipo_vehiculo: str
    horario_inicio: str | None = None
    horario_fin: str | None = None
    activo: bool
    regla_oficial: str | None = None
    vigencia_desde: datetime | None = None
    creado_en: datetime | None = None
    actualizado_en: datetime | None = None

    model_config = {"from_attributes": True}


class PicoPlacaListResponse(BaseModel):
    """Respuesta lista de reglas de pico y placa."""
    total: int
    items: list[PicoPlacaResponse]
