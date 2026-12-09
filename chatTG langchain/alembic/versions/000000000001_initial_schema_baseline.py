"""initial_schema_baseline

Revision ID: 000000000001
Revises:
Create Date: 2026-12-04 15:00:00.000000

Migración base que añade las tablas del panel de edición y extiende
document_chunks con columnas de versionado y estado de publicación.

Las tablas existentes (tenants, document_chunks, chat_sessions, chat_messages)
ya están creadas por docker/init_db.sql; esta migración no las toca.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "000000000001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── Extensiones pgvector y pg_trgm ───────────────────────────────────────
    # pgvector se instala vía docker/init_db.sql en entornos con Docker.
    # En desarrollo local puede no estar disponible; no bloqueamos la migración.
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector') THEN
                BEGIN
                    CREATE EXTENSION IF NOT EXISTS vector;
                EXCEPTION WHEN OTHERS THEN
                    RAISE NOTICE 'Extensión vector no disponible (se espera en Docker vía init_db.sql)';
                END;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm') THEN
                BEGIN
                    CREATE EXTENSION IF NOT EXISTS pg_trgm;
                EXCEPTION WHEN OTHERS THEN
                    RAISE NOTICE 'Extensión pg_trgm no disponible';
                END;
            END IF;
        END $$;
        """
    )

    # ── document_chunks: crear tabla si no existe ────────────────────────────
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'document_chunks') THEN
                IF EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector') THEN
                    CREATE TABLE IF NOT EXISTS document_chunks (
                        chunk_id BIGSERIAL PRIMARY KEY,
                        tenant_id TEXT NOT NULL REFERENCES tenants (tenant_id),
                        vigencia INTEGER NOT NULL,
                        vigencia_activa BOOLEAN NOT NULL DEFAULT TRUE,
                        doc_fuente TEXT NOT NULL,
                        tipo_chunk TEXT NOT NULL CHECK (tipo_chunk IN ('texto_legal', 'tabla_tarifa', 'preambulo')),
                        contenido_markdown TEXT NOT NULL,
                        embedding vector(1024) NOT NULL,
                        tsv_contenido TSVECTOR GENERATED ALWAYS AS (
                            to_tsvector('spanish', coalesce(contenido_markdown, ''))
                        ) STORED,
                        metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
                        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    );
                ELSE
                    RAISE NOTICE 'Tabla document_chunks no creada: extensión vector no disponible';
                END IF;
            END IF;
        END $$;
        """
    )

    # ── document_chunks: columnas de versionado y estado ─────────────────────
    # Solo se añaden si la tabla existe.
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'document_chunks') THEN
                IF NOT EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_name = 'document_chunks' AND column_name = 'version'
                ) THEN
                    ALTER TABLE document_chunks ADD COLUMN version INTEGER NOT NULL DEFAULT 1;
                END IF;
                IF NOT EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_name = 'document_chunks' AND column_name = 'estado_publicacion'
                ) THEN
                    ALTER TABLE document_chunks ADD COLUMN estado_publicacion VARCHAR(20) NOT NULL DEFAULT 'publicado';
                END IF;
                IF NOT EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_name = 'document_chunks' AND column_name = 'editado_en_panel'
                ) THEN
                    ALTER TABLE document_chunks ADD COLUMN editado_en_panel BOOLEAN NOT NULL DEFAULT FALSE;
                END IF;
                IF NOT EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_name = 'document_chunks' AND column_name = 'publicado_en'
                ) THEN
                    ALTER TABLE document_chunks ADD COLUMN publicado_en TIMESTAMPTZ;
                END IF;
                IF NOT EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_name = 'document_chunks' AND column_name = 'archivado_en'
                ) THEN
                    ALTER TABLE document_chunks ADD COLUMN archivado_en TIMESTAMPTZ;
                END IF;
                IF NOT EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_name = 'document_chunks' AND column_name = 'metadatos_editor'
                ) THEN
                    ALTER TABLE document_chunks ADD COLUMN metadatos_editor JSONB NOT NULL DEFAULT '{}'::jsonb;
                END IF;

                -- Check constraint (idempotente)
                IF NOT EXISTS (
                    SELECT 1 FROM pg_constraint
                    WHERE conname = 'document_chunks_estado_publicacion_check'
                      AND conrelid = 'document_chunks'::regclass
                ) THEN
                    ALTER TABLE document_chunks
                        ADD CONSTRAINT document_chunks_estado_publicacion_check
                        CHECK (estado_publicacion IN ('borrador', 'publicado', 'archivado'));
                END IF;

                -- Índices (idempotentes)
                IF NOT EXISTS (
                    SELECT 1 FROM pg_indexes WHERE indexname = 'ix_document_chunks_embedding'
                ) THEN
                    CREATE INDEX ix_document_chunks_embedding ON document_chunks USING hnsw (embedding vector_cosine_ops);
                END IF;
                IF NOT EXISTS (
                    SELECT 1 FROM pg_indexes WHERE indexname = 'ix_document_chunks_tsv'
                ) THEN
                    CREATE INDEX ix_document_chunks_tsv ON document_chunks USING gin (tsv_contenido);
                END IF;
                IF NOT EXISTS (
                    SELECT 1 FROM pg_indexes WHERE indexname = 'ix_document_chunks_metadata_trgm'
                ) THEN
                    CREATE INDEX ix_document_chunks_metadata_trgm ON document_chunks USING gin (metadata gin_trgm_ops);
                END IF;
                IF NOT EXISTS (
                    SELECT 1 FROM pg_indexes WHERE indexname = 'ix_document_chunks_tenant_active'
                ) THEN
                    CREATE INDEX ix_document_chunks_tenant_active ON document_chunks (tenant_id, vigencia_activa);
                END IF;
            END IF;
        END $$;
        """
    )

    # ── admin_users ──────────────────────────────────────────────────────────
    op.create_table(
        "admin_users",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column(
            "rol",
            sa.String(length=30),
            nullable=False,
            server_default="solo_lectura",
        ),
        sa.Column("activo", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column(
            "creado_en",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "actualizado_en",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="admin_users_pkey"),
        sa.CheckConstraint(
            "rol IN ('admin', 'editor', 'solo_lectura')",
            name="admin_users_rol_check",
        ),
    )
    op.create_index(
        op.f("ix_admin_users_email"), "admin_users", ["email"], unique=True
    )

    # ── audit_log ────────────────────────────────────────────────────────────
    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("usuario_id", sa.BigInteger(), nullable=True),
        sa.Column("accion", sa.String(length=50), nullable=False),
        sa.Column("entidad", sa.String(length=50), nullable=False),
        sa.Column("entidad_id", sa.String(length=100), nullable=False),
        sa.Column("datos_antes", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("datos_despues", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("ip", sa.String(length=45), nullable=True),
        sa.Column(
            "fecha",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="audit_log_pkey"),
        sa.ForeignKeyConstraint(
            ["usuario_id"],
            ["admin_users.id"],
            name="audit_log_usuario_id_fkey",
        ),
    )

    # ── calendario_atencion ──────────────────────────────────────────────────
    op.create_table(
        "calendario_atencion",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("tipo", sa.String(length=30), nullable=False),
        sa.Column(
            "fecha_inicio", sa.TIMESTAMP(timezone=True), nullable=False
        ),
        sa.Column(
            "fecha_fin", sa.TIMESTAMP(timezone=True), nullable=False
        ),
        sa.Column("hora_inicio", sa.String(length=10), nullable=True),
        sa.Column("hora_fin", sa.String(length=10), nullable=True),
        sa.Column(
            "servicios_afectados",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("mensaje_publico", sa.Text(), nullable=True),
        sa.Column("nota_interna", sa.Text(), nullable=True),
        sa.Column("acto_soporte", sa.String(length=100), nullable=True),
        sa.Column(
            "prioridad", sa.Integer(), nullable=False, server_default="1"
        ),
        sa.Column(
            "vigente_desde",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("vigente_hasta", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "creado_en",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "actualizado_en",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="calendario_atencion_pkey"),
        sa.CheckConstraint(
            "tipo IN ('regular', 'festivo', 'cierre_parcial', 'cierre_total', "
            "'horario_especial', 'jornada_extraordinaria', 'falla_temporal')",
            name="calendario_atencion_tipo_check",
        ),
    )
    op.create_index(
        op.f("ix_calendario_atencion_fechas"),
        "calendario_atencion",
        ["fecha_inicio", "fecha_fin"],
    )
    op.create_index(
        op.f("ix_calendario_atencion_tipo"), "calendario_atencion", ["tipo"]
    )

    # ── sedes ────────────────────────────────────────────────────────────────
    op.create_table(
        "sedes",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("nombre", sa.String(length=255), nullable=False),
        sa.Column("direccion", sa.Text(), nullable=True),
        sa.Column(
            "telefonos", postgresql.JSONB(astext_type=sa.Text()), nullable=True
        ),
        sa.Column(
            "correos", postgresql.JSONB(astext_type=sa.Text()), nullable=True
        ),
        sa.Column("portal_web", sa.String(length=500), nullable=True),
        sa.Column("activo", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column(
            "vigencia_desde",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("vigencia_hasta", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "creado_en",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "actualizado_en",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="sedes_pkey"),
    )

    # ── canales ──────────────────────────────────────────────────────────────
    op.create_table(
        "canales",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("tipo", sa.String(length=20), nullable=False),
        sa.Column("valor", sa.String(length=500), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column(
            "vigencia_desde",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("vigencia_hasta", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "creado_en",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "actualizado_en",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="canales_pkey"),
        sa.CheckConstraint(
            "tipo IN ('web', 'whatsapp', 'telefono', 'email', 'presencial')",
            name="canales_tipo_check",
        ),
    )

    # ── avisos ───────────────────────────────────────────────────────────────
    op.create_table(
        "avisos",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("titulo", sa.String(length=255), nullable=False),
        sa.Column("contenido", sa.Text(), nullable=False),
        sa.Column(
            "tipo", sa.String(length=30), nullable=False, server_default="general"
        ),
        sa.Column(
            "fecha_inicio", sa.TIMESTAMP(timezone=True), nullable=False
        ),
        sa.Column(
            "fecha_fin", sa.TIMESTAMP(timezone=True), nullable=False
        ),
        sa.Column(
            "canales", postgresql.JSONB(astext_type=sa.Text()), nullable=True
        ),
        sa.Column("activo", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column(
            "creado_en",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "actualizado_en",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="avisos_pkey"),
    )

    # ── tarifas ──────────────────────────────────────────────────────────────
    op.create_table(
        "tarifas",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("vigencia", sa.Integer(), nullable=False),
        sa.Column("tipo_vehiculo", sa.String(length=10), nullable=False),
        sa.Column("tramite", sa.String(length=50), nullable=False),
        sa.Column("concepto", sa.String(length=255), nullable=False),
        sa.Column("valor", sa.Integer(), nullable=False),
        sa.Column(
            "moneda", sa.String(length=10), nullable=False, server_default="COP"
        ),
        sa.Column("fuente", sa.String(length=255), nullable=True),
        sa.Column(
            "fecha_publicacion",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "vigente_desde",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("vigente_hasta", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "es_borrado", sa.Boolean(), nullable=False, server_default="false"
        ),
        sa.Column(
            "creado_en",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "actualizado_en",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="tarifas_pkey"),
    )
    op.create_index(
        op.f("ix_tarifas_vigencia"), "tarifas", ["vigencia"]
    )
    op.create_index(
        op.f("ix_tarifas_tipo_tramite"), "tarifas", ["tipo_vehiculo", "tramite"]
    )

    # ── pico_placa ───────────────────────────────────────────────────────────
    op.create_table(
        "pico_placa",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column(
            "fecha", sa.TIMESTAMP(timezone=True), nullable=False
        ),
        sa.Column("digitos", sa.String(length=20), nullable=True),
        sa.Column(
            "tipo_vehiculo",
            sa.String(length=10),
            nullable=False,
            server_default="todos",
        ),
        sa.Column("horario_inicio", sa.String(length=10), nullable=True),
        sa.Column("horario_fin", sa.String(length=10), nullable=True),
        sa.Column("activo", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("regla_oficial", sa.Text(), nullable=True),
        sa.Column(
            "vigencia_desde",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "creado_en",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "actualizado_en",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="pico_placa_pkey"),
    )
    op.create_index(op.f("ix_pico_placa_fecha"), "pico_placa", ["fecha"])

    # ── preguntas_sin_respuesta ──────────────────────────────────────────────
    op.create_table(
        "preguntas_sin_respuesta",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("pregunta_sanitizada", sa.Text(), nullable=False),
        sa.Column(
            "canal", sa.String(length=40), nullable=False, server_default="web"
        ),
        sa.Column(
            "fecha",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "ttl_expira", sa.TIMESTAMP(timezone=True), nullable=False
        ),
        sa.Column(
            "respondida", sa.Boolean(), nullable=False, server_default="false"
        ),
        sa.Column("respuesta", sa.Text(), nullable=True),
        sa.Column("respondido_por", sa.BigInteger(), nullable=True),
        sa.Column("respondido_en", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "creado_en",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "actualizado_en",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="preguntas_sin_respuesta_pkey"),
        sa.ForeignKeyConstraint(
            ["respondido_por"],
            ["admin_users.id"],
            name="preguntas_sin_respuesta_respondido_por_fkey",
        ),
    )
    op.create_index(
        op.f("ix_preguntas_sin_respuesta_ttl"),
        "preguntas_sin_respuesta",
        ["ttl_expira"],
    )
    op.create_index(
        op.f("ix_preguntas_sin_respuesta_respondida"),
        "preguntas_sin_respuesta",
        ["respondida"],
    )

    # ── borradores_contenido ─────────────────────────────────────────────────
    op.create_table(
        "borradores_contenido",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("tipo_entidad", sa.String(length=30), nullable=False),
        sa.Column("entidad_id", sa.String(length=100), nullable=False),
        sa.Column("contenido_nuevo", sa.Text(), nullable=False),
        sa.Column(
            "metadatos",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "estado",
            sa.String(length=20),
            nullable=False,
            server_default="borrador",
        ),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("publicado_por", sa.BigInteger(), nullable=True),
        sa.Column("publicado_en", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "creado_en",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "actualizado_en",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="borradores_contenido_pkey"),
        sa.CheckConstraint(
            "estado IN ('borrador', 'publicado', 'archivado')",
            name="borradores_contenido_estado_check",
        ),
        sa.ForeignKeyConstraint(
            ["publicado_por"],
            ["admin_users.id"],
            name="borradores_contenido_publicado_por_fkey",
        ),
    )
    op.create_index(
        op.f("ix_borradores_entidad"),
        "borradores_contenido",
        ["tipo_entidad", "entidad_id"],
    )
    op.create_index(
        op.f("ix_borradores_estado"), "borradores_contenido", ["estado"]
    )

    # ── temas_pendientes ─────────────────────────────────────────────────────
    op.create_table(
        "temas_pendientes",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("tema", sa.String(length=255), nullable=False),
        sa.Column(
            "frecuencia", sa.Integer(), nullable=False, server_default="1"
        ),
        sa.Column(
            "estado",
            sa.String(length=20),
            nullable=False,
            server_default="detectado",
        ),
        sa.Column(
            "detectado_en",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("cubierto_en", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "creado_en",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "actualizado_en",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="temas_pendientes_pkey"),
        sa.CheckConstraint(
            "estado IN ('detectado', 'en_revision', 'cubierto')",
            name="temas_pendientes_estado_check",
        ),
    )
    op.create_index(
        op.f("ix_temas_pendientes_estado"), "temas_pendientes", ["estado"]
    )
    op.create_index(
        op.f("ix_temas_pendientes_frecuencia"),
        "temas_pendientes",
        ["frecuencia"],
    )


def downgrade() -> None:
    # ── Elimina índices y tablas nuevas en orden inverso ────────────────────
    op.drop_index(
        op.f("ix_temas_pendientes_frecuencia"), table_name="temas_pendientes"
    )
    op.drop_index(op.f("ix_temas_pendientes_estado"), table_name="temas_pendientes")
    op.drop_table("temas_pendientes")

    op.drop_index(op.f("ix_borradores_estado"), table_name="borradores_contenido")
    op.drop_index(op.f("ix_borradores_entidad"), table_name="borradores_contenido")
    op.drop_table("borradores_contenido")

    op.drop_index(
        op.f("ix_preguntas_sin_respuesta_respondida"),
        table_name="preguntas_sin_respuesta",
    )
    op.drop_index(
        op.f("ix_preguntas_sin_respuesta_ttl"), table_name="preguntas_sin_respuesta"
    )
    op.drop_table("preguntas_sin_respuesta")

    op.drop_index(op.f("ix_pico_placa_fecha"), table_name="pico_placa")
    op.drop_table("pico_placa")

    op.drop_index(op.f("ix_tarifas_tipo_tramite"), table_name="tarifas")
    op.drop_index(op.f("ix_tarifas_vigencia"), table_name="tarifas")
    op.drop_table("tarifas")

    op.drop_table("avisos")

    op.drop_table("canales")

    op.drop_table("sedes")

    op.drop_index(op.f("ix_calendario_atencion_tipo"), table_name="calendario_atencion")
    op.drop_index(
        op.f("ix_calendario_atencion_fechas"), table_name="calendario_atencion"
    )
    op.drop_table("calendario_atencion")

    op.drop_table("audit_log")

    op.drop_index(op.f("ix_admin_users_email"), table_name="admin_users")
    op.drop_table("admin_users")

    # ── document_chunks: elimina índices y columnas nuevas ───────────────────
    op.drop_index("ix_document_chunks_tenant_active", table_name="document_chunks")
    op.drop_index(
        "ix_document_chunks_metadata_trgm", table_name="document_chunks"
    )
    op.drop_index("ix_document_chunks_tsv", table_name="document_chunks")
    op.drop_index("ix_document_chunks_embedding", table_name="document_chunks")
    op.drop_constraint(
        "document_chunks_estado_publicacion_check",
        "document_chunks",
        type_="check",
    )
    op.drop_column("document_chunks", "metadatos_editor")
    op.drop_column("document_chunks", "archivado_en")
    op.drop_column("document_chunks", "publicado_en")
    op.drop_column("document_chunks", "editado_en_panel")
    op.drop_column("document_chunks", "estado_publicacion")
    op.drop_column("document_chunks", "version")
