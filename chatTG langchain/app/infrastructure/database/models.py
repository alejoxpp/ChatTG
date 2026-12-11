"""Modelos SQLAlchemy para el esquema de base de datos del Proyecto GN.

Define todas las tablas existentes (tenants, document_chunks, chat_sessions,
chat_messages) y las nuevas tablas del panel de edición (admin_users,
audit_log, calendario_atencion, sedes, canales, avisos, tarifas, pico_placa,
preguntas_sin_respuesta, borradores_contenido, temas_pendientes).

Estos modelos son usados por Alembic para autogenerate y para referencia de
esquema. El acceso a datos en la aplicación sigue usando raw SQL con
SQLAlchemy ``text()``, pero los modelos aquí garantizan que el esquema
versionado por Alembic coincida con la realidad de PostgreSQL.
"""

import uuid
from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BIGINT,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Clase base declarativa para todos los modelos del Proyecto GN."""


class Tenant(Base):
    """Tabla tenants — organismos de tránsito."""

    __tablename__ = "tenants"

    tenant_id: Mapped[str] = mapped_column(Text, primary_key=True)
    nombre: Mapped[str] = mapped_column(Text, nullable=False)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )


class DocumentChunk(Base):
    """Tabla document_chunks — fragmentos de norma, tarifa y preámbulo."""

    __tablename__ = "document_chunks"

    chunk_id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        Text, ForeignKey("tenants.tenant_id"), nullable=False
    )
    vigencia: Mapped[int] = mapped_column(Integer, nullable=False)
    vigencia_activa: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="true"
    )
    doc_fuente: Mapped[str] = mapped_column(Text, nullable=False)
    tipo_chunk: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default="texto_legal"
    )
    contenido_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(Vector(1024), nullable=False)
    tsv_contenido: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_db: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}::jsonb", name="metadata"
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    estado_publicacion: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="publicado"
    )
    editado_en_panel: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    publicado_en: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    archivado_en: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    metadatos_editor: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}::jsonb"
    )

    __table_args__ = (
        CheckConstraint(
            "tipo_chunk IN ('texto_legal', 'tabla_tarifa', 'preambulo')",
            name="document_chunks_tipo_chunk_check",
        ),
        CheckConstraint(
            "estado_publicacion IN ('borrador', 'publicado', 'archivado')",
            name="document_chunks_estado_publicacion_check",
        ),
        Index(
            "ix_document_chunks_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        Index("ix_document_chunks_tsv", "tsv_contenido", postgresql_using="gin"),
        Index(
            "ix_document_chunks_metadata_trgm",
            "metadata",
            postgresql_using="gin",
            postgresql_ops={"metadata": "gin_trgm_ops"},
        ),
        Index("ix_document_chunks_tenant_active", "tenant_id", "vigencia_activa"),
    )


class ChatSession(Base):
    """Tabla chat_sessions — sesiones de conversación."""

    __tablename__ = "chat_sessions"

    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[str] = mapped_column(
        Text, ForeignKey("tenants.tenant_id"), nullable=False
    )
    extracted_slots: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}::jsonb"
    )
    session_summary: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    expires_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (Index("ix_chat_sessions_expires_at", "expires_at"),)


class ChatMessage(Base):
    """Tabla chat_messages — mensajes de conversación."""

    __tablename__ = "chat_messages"

    message_id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("chat_sessions.session_id", ondelete="CASCADE"),
        nullable=False,
    )
    tenant_id: Mapped[str] = mapped_column(
        Text, ForeignKey("tenants.tenant_id"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="chat_messages_role_check"),
        Index("ix_chat_messages_session_created", "session_id", "created_at"),
    )


class AdminUser(Base):
    """Tabla admin_users — usuarios del panel de edición con roles."""

    __tablename__ = "admin_users"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    rol: Mapped[str] = mapped_column(String(30), nullable=False, server_default="solo_lectura")
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    creado_en: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        CheckConstraint(
            "rol IN ('admin', 'editor', 'solo_lectura')", name="admin_users_rol_check"
        ),
    )


class AuditLog(Base):
    """Tabla audit_log — registro de acciones del panel de edición."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    usuario_id: Mapped[int | None] = mapped_column(
        BIGINT, ForeignKey("admin_users.id"), nullable=True
    )
    accion: Mapped[str] = mapped_column(String(50), nullable=False)
    entidad: Mapped[str] = mapped_column(String(50), nullable=False)
    entidad_id: Mapped[str] = mapped_column(String(100), nullable=False)
    datos_antes: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    datos_despues: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    fecha: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )


class CalendarioAtencion(Base):
    """Tabla calendario_atencion — horarios, festivos, cierres y excepciones."""

    __tablename__ = "calendario_atencion"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    tipo: Mapped[str] = mapped_column(String(30), nullable=False)
    fecha_inicio: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    fecha_fin: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    hora_inicio: Mapped[str | None] = mapped_column(String(10), nullable=True)
    hora_fin: Mapped[str | None] = mapped_column(String(10), nullable=True)
    servicios_afectados: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    mensaje_publico: Mapped[str | None] = mapped_column(Text, nullable=True)
    nota_interna: Mapped[str | None] = mapped_column(Text, nullable=True)
    acto_soporte: Mapped[str | None] = mapped_column(String(100), nullable=True)
    prioridad: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    vigente_desde: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    vigente_hasta: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    creado_en: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        CheckConstraint(
            "tipo IN ('regular', 'festivo', 'cierre_parcial', 'cierre_total', "
            "'horario_especial', 'jornada_extraordinaria', 'falla_temporal')",
            name="calendario_atencion_tipo_check",
        ),
        Index("ix_calendario_atencion_fechas", "fecha_inicio", "fecha_fin"),
        Index("ix_calendario_atencion_tipo", "tipo"),
    )


class Sede(Base):
    """Tabla sedes — información de la sede con vigencia."""

    __tablename__ = "sedes"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    nombre: Mapped[str] = mapped_column(String(255), nullable=False)
    direccion: Mapped[str | None] = mapped_column(Text, nullable=True)
    telefonos: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    correos: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    portal_web: Mapped[str | None] = mapped_column(String(500), nullable=True)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    vigencia_desde: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    vigencia_hasta: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    creado_en: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class Canal(Base):
    """Tabla canales — canales de atención oficiales."""

    __tablename__ = "canales"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    tipo: Mapped[str] = mapped_column(String(20), nullable=False)
    valor: Mapped[str] = mapped_column(String(500), nullable=False)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    vigencia_desde: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    vigencia_hasta: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    creado_en: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        CheckConstraint(
            "tipo IN ('web', 'whatsapp', 'telefono', 'email', 'presencial')",
            name="canales_tipo_check",
        ),
    )


class Aviso(Base):
    """Tabla avisos — avisos con vigencia y canales asociados."""

    __tablename__ = "avisos"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    titulo: Mapped[str] = mapped_column(String(255), nullable=False)
    contenido: Mapped[str] = mapped_column(Text, nullable=False)
    tipo: Mapped[str] = mapped_column(String(30), nullable=False, server_default="general")
    fecha_inicio: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    fecha_fin: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    canales: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    creado_en: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class Tarifa(Base):
    """Tabla tarifas — tabla versionada de tarifas."""

    __tablename__ = "tarifas"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    vigencia: Mapped[int] = mapped_column(Integer, nullable=False)
    tipo_vehiculo: Mapped[str] = mapped_column(String(10), nullable=False)
    tramite: Mapped[str] = mapped_column(String(50), nullable=False)
    concepto: Mapped[str] = mapped_column(String(255), nullable=False)
    valor: Mapped[int] = mapped_column(Integer, nullable=False)
    moneda: Mapped[str] = mapped_column(String(10), nullable=False, server_default="COP")
    fuente: Mapped[str | None] = mapped_column(String(255), nullable=True)
    fecha_publicacion: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    vigente_desde: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    vigente_hasta: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    es_borrado: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    creado_en: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        Index("ix_tarifas_vigencia", "vigencia"),
        Index("ix_tarifas_tipo_tramite", "tipo_vehiculo", "tramite"),
    )


class PicoPlaca(Base):
    """Tabla pico_placa — regla de pico y placa con vigencia."""

    __tablename__ = "pico_placa"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    fecha: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    digitos: Mapped[str | None] = mapped_column(String(20), nullable=True)
    tipo_vehiculo: Mapped[str] = mapped_column(String(10), nullable=False, server_default="todos")
    horario_inicio: Mapped[str | None] = mapped_column(String(10), nullable=True)
    horario_fin: Mapped[str | None] = mapped_column(String(10), nullable=True)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    regla_oficial: Mapped[str | None] = mapped_column(Text, nullable=True)
    vigencia_desde: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    creado_en: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (Index("ix_pico_placa_fecha", "fecha"),)


class PreguntaSinRespuesta(Base):
    """Tabla preguntas_sin_respuesta — bandeja con TTL."""

    __tablename__ = "preguntas_sin_respuesta"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    pregunta_sanitizada: Mapped[str] = mapped_column(Text, nullable=False)
    canal: Mapped[str] = mapped_column(String(40), nullable=False, server_default="web")
    fecha: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    ttl_expira: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    respondida: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    respuesta: Mapped[str | None] = mapped_column(Text, nullable=True)
    respondido_por: Mapped[int | None] = mapped_column(
        BIGINT, ForeignKey("admin_users.id"), nullable=True
    )
    respondido_en: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    creado_en: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        Index("ix_preguntas_sin_respuesta_ttl", "ttl_expira"),
        Index("ix_preguntas_sin_respuesta_respondida", "respondida"),
    )


class BorradorContenido(Base):
    """Tabla borradores_contenido — flujo borrador > publicado > archivado."""

    __tablename__ = "borradores_contenido"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    tipo_entidad: Mapped[str] = mapped_column(String(30), nullable=False)
    entidad_id: Mapped[str] = mapped_column(String(100), nullable=False)
    contenido_nuevo: Mapped[str] = mapped_column(Text, nullable=False)
    metadatos: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}::jsonb"
    )
    estado: Mapped[str] = mapped_column(String(20), nullable=False, server_default="borrador")
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    publicado_por: Mapped[int | None] = mapped_column(
        BIGINT, ForeignKey("admin_users.id"), nullable=True
    )
    publicado_en: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    creado_en: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        CheckConstraint(
            "estado IN ('borrador', 'publicado', 'archivado')",
            name="borradores_contenido_estado_check",
        ),
        Index("ix_borradores_entidad", "tipo_entidad", "entidad_id"),
        Index("ix_borradores_estado", "estado"),
    )


class TemaPendiente(Base):
    """Tabla temas_pendientes — temas sin cobertura detectados por el chat."""

    __tablename__ = "temas_pendientes"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    tema: Mapped[str] = mapped_column(String(255), nullable=False)
    frecuencia: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    estado: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="detectado"
    )
    detectado_en: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    cubierto_en: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    creado_en: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        CheckConstraint(
            "estado IN ('detectado', 'en_revision', 'cubierto')",
            name="temas_pendientes_estado_check",
        ),
        Index("ix_temas_pendientes_estado", "estado"),
        Index("ix_temas_pendientes_frecuencia", "frecuencia"),
    )
