"""Endpoints del panel de edición de información de ChatTG.

Operado por el equipo técnico para actualizar información sin reconstruir
la API. Todos los endpoints requieren autenticación por API key
(header X-Admin-Key) excepto el health check.

Contrato de POST /api/v1/chat/messages no se modifica.
"""

import logging
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import (
    get_audit_adapter,
    get_aviso_service,
    get_calendar_service,
    get_canal_service,
    get_chunk_service,
    get_pico_placa_service,
    get_sede_service,
    get_tariff_service,
    require_admin,
    require_any_authenticated,
    require_editor_or_admin,
)
from app.application.services.aviso_service import AvisoService
from app.application.services.calendar_service import CalendarService
from app.application.services.canal_service import CanalService
from app.application.services.chunk_service import ChunkService
from app.application.services.pico_placa_service import PicoPlacaService
from app.application.services.sede_service import SedeService
from app.application.services.tariff_service import TariffService
from app.core.config import get_settings
from app.domain.entities.chunk import TipoChunk
from app.domain.entities.sede_canal_aviso import TipoCanal
from app.domain.entities.tariff import TipoVehiculo
from app.domain.ports.audit_port import AuditPort
from app.domain.schemas.admin import (
    AvisoCreate,
    AvisoListResponse,
    AvisoResponse,
    AvisoUpdate,
    CalendarEntryCreate,
    CalendarEntryResponse,
    CalendarEntryUpdate,
    CalendarVigenteResponse,
    CanalCreate,
    CanalListResponse,
    CanalResponse,
    CanalUpdate,
    ChunkCreate,
    ChunkListResponse,
    ChunkResponse,
    ChunkUpdate,
    PicoPlacaCreate,
    PicoPlacaListResponse,
    PicoPlacaResponse,
    PicoPlacaUpdate,
    SedeCreate,
    SedeListResponse,
    SedeResponse,
    SedeUpdate,
    TarifaCompareResponse,
    TarifaCreate,
    TarifaImportResponse,
    TarifaResponse,
)

LOGGER = logging.getLogger(__name__)
router = APIRouter(prefix="/admin", tags=["admin"])

_settings = get_settings()


@router.get("/health", status_code=status.HTTP_200_OK)
async def admin_health() -> dict[str, str]:
    """Health check del panel admin (no requiere autenticación)."""
    return {"status": "ok", "service": "chattg-admin"}


@router.get("/auth/verify", status_code=status.HTTP_200_OK)
async def verify_auth(
    session: Annotated[Any, Depends(require_any_authenticated)],
) -> dict[str, Any]:
    """Verifica que la API key sea válida y devuelve información del usuario."""
    return {
        "authenticated": True,
        "user_id": session.user.id,
        "email": session.user.email,
        "rol": session.user.rol,
        "activo": session.user.activo,
    }


@router.get("/audit-log", status_code=status.HTTP_200_OK)
async def list_audit_log(
    auth: Annotated[Any, Depends(require_any_authenticated)],
    audit: Annotated[AuditPort, Depends(get_audit_adapter)],
    entidad: str | None = None,
    accion: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Lista entradas de auditoría con filtros opcionales."""
    entradas = await audit.list(entidad=entidad, accion=accion, limit=limit, offset=offset)
    return {
        "total": len(entradas),
        "offset": offset,
        "limit": limit,
        "entradas": [
            {
                "id": e.id,
                "usuario_id": e.usuario_id,
                "accion": e.accion,
                "entidad": e.entidad,
                "entidad_id": e.entidad_id,
                "fecha": e.fecha.isoformat() if e.fecha else None,
                "ip": e.ip,
            }
            for e in entradas
        ],
    }


@router.get("/users", status_code=status.HTTP_200_OK)
async def list_users(
    admin_session: Annotated[Any, Depends(require_admin)],
) -> dict[str, Any]:
    """Lista usuarios del panel (solo admin)."""
    user = admin_session.user
    return {
        "users": [
            {
                "id": user.id,
                "email": user.email,
                "rol": user.rol,
                "activo": user.activo,
            }
        ]
    }


# ── Calendario de atención ──────────────────────────────────────────────────

@router.get("/calendar", status_code=status.HTTP_200_OK)
async def list_calendar(
    auth: Annotated[Any, Depends(require_any_authenticated)],
    service: Annotated[CalendarService, Depends(get_calendar_service)],
    tipo: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Lista entradas de calendario con filtro opcional por tipo."""
    entradas = await service.listar(
        tenant_id="giron", tipo=tipo, limit=limit, offset=offset
    )
    return {
        "total": len(entradas),
        "offset": offset,
        "limit": limit,
        "items": [
            {
                "id": e.id,
                "tipo": e.tipo,
                "fecha_inicio": e.fecha_inicio.isoformat()
                if e.fecha_inicio
                else None,
                "fecha_fin": e.fecha_fin.isoformat() if e.fecha_fin else None,
                "hora_inicio": e.hora_inicio,
                "hora_fin": e.hora_fin,
                "servicios_afectados": e.servicios_afectados,
                "mensaje_publico": e.mensaje_publico,
                "nota_interna": e.nota_interna,
                "acto_soporte": e.acto_soporte,
                "prioridad": e.prioridad,
                "vigente_desde": e.vigente_desde.isoformat()
                if e.vigente_desde
                else None,
                "vigente_hasta": e.vigente_hasta.isoformat()
                if e.vigente_hasta
                else None,
            }
            for e in entradas
        ],
    }


@router.post("/calendar", status_code=status.HTTP_201_CREATED)
async def crear_calendar(
    admin_session: Annotated[Any, Depends(require_editor_or_admin)],
    service: Annotated[CalendarService, Depends(get_calendar_service)],
    datos: CalendarEntryCreate,
) -> CalendarEntryResponse:
    """Crea una entrada de calendario (editor o admin)."""
    servicios = (
        [s.strip() for s in datos.servicios_afectados.split(",")]
        if datos.servicios_afectados
        else []
    )

    entry = await service.crear(
        tipo=datos.tipo,
        fecha_inicio=datos.fecha_inicio,
        fecha_fin=datos.fecha_fin,
        hora_inicio=datos.hora_inicio,
        hora_fin=datos.hora_fin,
        servicios_afectados=servicios,
        mensaje_publico=datos.mensaje_publico,
        nota_interna=datos.nota_interna,
        acto_soporte=datos.acto_soporte,
        prioridad=datos.prioridad,
        vigente_desde=datos.vigente_desde or datos.fecha_inicio,
        vigente_hasta=datos.vigente_hasta,
        usuario_id=admin_session.user.id,
    )

    return CalendarEntryResponse(
        id=entry.id,
        tipo=entry.tipo,
        fecha_inicio=entry.fecha_inicio,
        fecha_fin=entry.fecha_fin,
        hora_inicio=entry.hora_inicio,
        hora_fin=entry.hora_fin,
        servicios_afectados=entry.servicios_afectados,
        mensaje_publico=entry.mensaje_publico,
        nota_interna=entry.nota_interna,
        acto_soporte=entry.acto_soporte,
        prioridad=entry.prioridad,
        vigente_desde=entry.vigente_desde,
        vigente_hasta=entry.vigente_hasta,
    )


@router.get("/calendar/vigente", status_code=status.HTTP_200_OK)
async def calendario_vigente(
    auth: Annotated[Any, Depends(require_any_authenticated)],
    service: Annotated[CalendarService, Depends(get_calendar_service)],
    fecha: str,
) -> CalendarVigenteResponse:
    """Retorna el horario de calendario vigente para una fecha dada (Bogotá)."""
    entry = await service.get_horario_vigente(tenant_id="giron", fecha=fecha)
    if not entry:
        return CalendarVigenteResponse(
            fecha=fecha,
            es_cierre=False,
        )
    return CalendarVigenteResponse(
        fecha=fecha,
        tipo=entry.tipo,
        fecha_inicio=entry.fecha_inicio.isoformat()
        if entry.fecha_inicio
        else None,
        fecha_fin=entry.fecha_fin.isoformat() if entry.fecha_fin else None,
        hora_inicio=entry.hora_inicio,
        hora_fin=entry.hora_fin,
        mensaje_publico=entry.mensaje_publico,
        nota_interna=entry.nota_interna,
        acto_soporte=entry.acto_soporte,
        prioridad=entry.prioridad,
        es_cierre=entry.tipo in ("cierre_total", "falla_temporal"),
        es_cierre_parcial=entry.tipo == "cierre_parcial",
        es_festivo=entry.tipo == "festivo",
        es_regular=entry.tipo == "regular",
    )


@router.put("/calendar/{entry_id}", status_code=status.HTTP_200_OK)
async def actualizar_calendar(
    entry_id: int,
    admin_session: Annotated[Any, Depends(require_editor_or_admin)],
    service: Annotated[CalendarService, Depends(get_calendar_service)],
    datos: CalendarEntryUpdate,
) -> CalendarEntryResponse:
    """Actualiza una entrada de calendario (editor o admin)."""
    cambios = {k: v for k, v in datos.model_dump().items() if v is not None}
    if "servicios_afectados" in cambios:
        cambios["servicios_afectados"] = [
            s.strip() for s in cambios["servicios_afectados"].split(",") if s.strip()
        ]

    entry = await service.actualizar(
        entry_id=entry_id, datos=cambios, usuario_id=admin_session.user.id
    )
    if not entry:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Entrada de calendario no encontrada",
        )
    return CalendarEntryResponse(
        id=entry.id,
        tipo=entry.tipo,
        fecha_inicio=entry.fecha_inicio,
        fecha_fin=entry.fecha_fin,
        hora_inicio=entry.hora_inicio,
        hora_fin=entry.hora_fin,
        servicios_afectados=entry.servicios_afectados,
        mensaje_publico=entry.mensaje_publico,
        nota_interna=entry.nota_interna,
        acto_soporte=entry.acto_soporte,
        prioridad=entry.prioridad,
        vigente_desde=entry.vigente_desde,
        vigente_hasta=entry.vigente_hasta,
    )


@router.delete("/calendar/{entry_id}", status_code=status.HTTP_200_OK)
async def eliminar_calendar(
    entry_id: int,
    admin_session: Annotated[Any, Depends(require_editor_or_admin)],
    service: Annotated[CalendarService, Depends(get_calendar_service)],
) -> dict[str, Any]:
    """Elimina una entrada de calendario (editor o admin)."""
    eliminada = await service.eliminar(entry_id, admin_session.user.id)
    if not eliminada:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Entrada de calendario no encontrada",
        )
    return {"eliminada": True, "id": entry_id}


# ── Tarifas versionadas ─────────────────────────────────────────────────────


@router.get("/tariffs", status_code=status.HTTP_200_OK)
async def list_tariffs(
    auth: Annotated[Any, Depends(require_any_authenticated)],
    service: Annotated[TariffService, Depends(get_tariff_service)],
    vigencia: int | None = None,
    tipo_vehiculo: str | None = None,
    tramite: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    """Lista tarifas con filtros opcionales por vigencia, tipo de vehículo y trámite."""
    entradas = await service.listar(
        tenant_id="giron",
        vigencia=vigencia,
        tipo_vehiculo=tipo_vehiculo,
        tramite=tramite,
        limit=limit,
        offset=offset,
    )
    return {
        "total": len(entradas),
        "offset": offset,
        "limit": limit,
        "items": [
            {
                "id": e.id,
                "vigencia": e.vigencia,
                "tipo_vehiculo": e.tipo_vehiculo,
                "tramite": e.tramite,
                "concepto": e.concepto,
                "valor": e.valor,
                "moneda": e.moneda,
                "fuente": e.fuente,
                "fecha_publicacion": e.fecha_publicacion.isoformat()
                if e.fecha_publicacion
                else None,
                "vigente_desde": e.vigente_desde.isoformat()
                if e.vigente_desde
                else None,
                "vigente_hasta": e.vigente_hasta.isoformat()
                if e.vigente_hasta
                else None,
                "version": e.version,
                "es_borrado": e.es_borrado,
            }
            for e in entradas
        ],
    }


@router.post("/tariffs", status_code=status.HTTP_201_CREATED)
async def crear_tarifa(
    admin_session: Annotated[Any, Depends(require_editor_or_admin)],
    service: Annotated[TariffService, Depends(get_tariff_service)],
    datos: TarifaCreate,
) -> TarifaResponse:
    """Crea una entrada de tarifa (editor o admin)."""
    from datetime import datetime

    ahora = datetime.utcnow()

    entry = await service.crear(
        vigencia=datos.vigencia,
        tipo_vehiculo=datos.tipo_vehiculo,
        tramite=datos.tramite,
        concepto=datos.concepto,
        valor=datos.valor,
        moneda=datos.moneda,
        fuente=datos.fuente,
        fecha_publicacion=ahora,
        vigente_desde=ahora,
        vigente_hasta=datos.vigente_hasta,
        version=datos.version,
        es_borrado=datos.es_borrado,
        usuario_id=admin_session.user.id,
    )

    return TarifaResponse(
        id=entry.id,
        vigencia=entry.vigencia,
        tipo_vehiculo=entry.tipo_vehiculo,
        tramite=entry.tramite,
        concepto=entry.concepto,
        valor=entry.valor,
        moneda=entry.moneda,
        fuente=entry.fuente,
        fecha_publicacion=entry.fecha_publicacion,
        vigente_desde=entry.vigente_desde,
        vigente_hasta=entry.vigente_hasta,
        version=entry.version,
        es_borrado=entry.es_borrado,
    )


@router.post("/tariffs/import-csv", status_code=status.HTTP_200_OK)
async def importar_tarifas_csv(
    admin_session: Annotated[Any, Depends(require_editor_or_admin)],
    service: Annotated[TariffService, Depends(get_tariff_service)],
    vigencia: int,
    contenido_csv: str,
) -> TarifaImportResponse:
    """Importa tarifas desde un CSV (editor o admin).

    El CSV debe tener columnas: tramite,tipo_vehiculo,concepto,valor,moneda,fuente.
    """
    resultado = await service.importar_csv(
        tenant_id="giron",
        contenido_csv=contenido_csv,
        vigencia=vigencia,
        usuario_id=admin_session.user.id,
    )
    return TarifaImportResponse(
        insertadas=resultado["insertadas"],
        errores=resultado["errores"],
    )


@router.get("/tariffs/compare", status_code=status.HTTP_200_OK)
async def comparar_tarifas(
    auth: Annotated[Any, Depends(require_any_authenticated)],
    service: Annotated[TariffService, Depends(get_tariff_service)],
    tramite: str,
    tipo_vehiculo: str,
    vigencia_origen: int,
    vigencia_destino: int,
) -> TarifaCompareResponse:
    """Compara dos versiones de una tarifa entre vigencias."""
    resultado = await service.comparar_versiones(
        tenant_id="giron",
        tramite=tramite,
        tipo_vehiculo=cast(TipoVehiculo, tipo_vehiculo),
        vigencia_origen=vigencia_origen,
        vigencia_destino=vigencia_destino,
    )
    return TarifaCompareResponse(
        tramite=resultado["tramite"],
        tipo_vehiculo=resultado["tipo_vehiculo"],
        vigencia_origen=resultado["vigencia_origen"],
        vigencia_destino=resultado["vigencia_destino"],
        encontrado_origen=resultado["encontrado_origen"],
        encontrado_destino=resultado["encontrado_destino"],
        valor_origen=resultado.get("valor_origen"),
        valor_destino=resultado.get("valor_destino"),
        moneda=resultado.get("moneda"),
        diferencia_valor=resultado.get("diferencia_valor"),
        diferencia_porcentual=resultado.get("diferencia_porcentual"),
        version_origen=resultado.get("version_origen"),
        version_destino=resultado.get("version_destino"),
    )


@router.delete("/tariffs/{tarifa_id}", status_code=status.HTTP_200_OK)
async def eliminar_tarifa(
    tarifa_id: int,
    admin_session: Annotated[Any, Depends(require_editor_or_admin)],
    service: Annotated[TariffService, Depends(get_tariff_service)],
    hard: bool = False,
) -> dict[str, Any]:
    """Marca una tarifa como borrada (o la borra si ``hard``)."""
    eliminada = await service.eliminar(tarifa_id, admin_session.user.id, hard=hard)
    if not eliminada:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Tarifa no encontrada"
        )
    return {"eliminada": True, "id": tarifa_id}


# ── Sede ─────────────────────────────────────────────────────────────────────

@router.get("/sedes", status_code=status.HTTP_200_OK)
async def list_sedes(
    auth: Annotated[Any, Depends(require_any_authenticated)],
    service: Annotated[SedeService, Depends(get_sede_service)],
    activo: bool | None = None,
) -> SedeListResponse:
    """Lista sedes con filtro opcional por activo."""
    entradas = await service.listar(tenant_id="giron", activo=activo)
    return SedeListResponse(
        total=len(entradas),
        offset=0,
        limit=len(entradas),
        items=[
            SedeResponse(
                id=e.id,
                nombre=e.nombre,
                direccion=e.direccion,
                telefonos=e.telefonos,
                correos=e.correos,
                portal_web=e.portal_web,
                activo=e.activo,
                vigencia_desde=e.vigencia_desde,
                vigencia_hasta=e.vigencia_hasta,
            )
            for e in entradas
        ],
    )


@router.post("/sedes", status_code=status.HTTP_201_CREATED)
async def crear_sede(
    admin_session: Annotated[Any, Depends(require_editor_or_admin)],
    service: Annotated[SedeService, Depends(get_sede_service)],
    datos: SedeCreate,
) -> SedeResponse:
    """Crea una entrada de sede (editor o admin)."""
    creada = await service.crear(
        nombre=datos.nombre,
        direccion=datos.direccion,
        telefonos=datos.telefonos,
        correos=datos.correos,
        portal_web=datos.portal_web,
        activo=datos.activo,
        vigencia_desde=datos.vigencia_desde,
        vigencia_hasta=datos.vigencia_hasta,
        usuario_id=admin_session.user.id,
    )
    return SedeResponse(
        id=creada.id,
        nombre=creada.nombre,
        direccion=creada.direccion,
        telefonos=creada.telefonos,
        correos=creada.correos,
        portal_web=creada.portal_web,
        activo=creada.activo,
        vigencia_desde=creada.vigencia_desde,
        vigencia_hasta=creada.vigencia_hasta,
    )


@router.put("/sedes/{sede_id}", status_code=status.HTTP_200_OK)
async def actualizar_sede(
    sede_id: int,
    admin_session: Annotated[Any, Depends(require_editor_or_admin)],
    service: Annotated[SedeService, Depends(get_sede_service)],
    datos: SedeUpdate,
) -> SedeResponse:
    """Actualiza parcialmente una sede (editor o admin)."""
    cambios = {k: v for k, v in datos.model_dump().items() if v is not None}
    actualizada = await service.actualizar(
        sede_id=sede_id, datos=cambios, usuario_id=admin_session.user.id
    )
    if not actualizada:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Sede no encontrada"
        )
    return SedeResponse(
        id=actualizada.id,
        nombre=actualizada.nombre,
        direccion=actualizada.direccion,
        telefonos=actualizada.telefonos,
        correos=actualizada.correos,
        portal_web=actualizada.portal_web,
        activo=actualizada.activo,
        vigencia_desde=actualizada.vigencia_desde,
        vigencia_hasta=actualizada.vigencia_hasta,
    )


@router.delete("/sedes/{sede_id}", status_code=status.HTTP_200_OK)
async def eliminar_sede(
    sede_id: int,
    admin_session: Annotated[Any, Depends(require_editor_or_admin)],
    service: Annotated[SedeService, Depends(get_sede_service)],
    hard: bool = False,
) -> dict[str, Any]:
    """Desactiva una sede (o la borra de la BD si ``hard``)."""
    eliminada = await service.eliminar(sede_id, admin_session.user.id, hard=hard)
    if not eliminada:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Sede no encontrada"
        )
    return {"eliminada": True, "id": sede_id}


# ── Canales ──────────────────────────────────────────────────────────────────

@router.get("/canales", status_code=status.HTTP_200_OK)
async def list_canales(
    auth: Annotated[Any, Depends(require_any_authenticated)],
    service: Annotated[CanalService, Depends(get_canal_service)],
    activo: bool | None = None,
) -> CanalListResponse:
    """Lista canales con filtros opcionales."""
    entradas = await service.listar(tenant_id="giron", activo=activo, tipo=None)
    return CanalListResponse(
        total=len(entradas),
        offset=0,
        limit=len(entradas),
        items=[
            CanalResponse(
                id=e.id,
                tipo=e.tipo,
                valor=e.valor,
                activo=e.activo,
                vigencia_desde=e.vigencia_desde,
                vigencia_hasta=e.vigencia_hasta,
            )
            for e in entradas
        ],
    )


@router.post("/canales", status_code=status.HTTP_201_CREATED)
async def crear_canal(
    admin_session: Annotated[Any, Depends(require_editor_or_admin)],
    service: Annotated[CanalService, Depends(get_canal_service)],
    datos: CanalCreate,
) -> CanalResponse:
    """Crea un canal de atención (editor o admin)."""
    creada = await service.crear(
        tipo=cast(TipoCanal, datos.tipo),
        valor=datos.valor,
        activo=datos.activo,
        vigencia_desde=datos.vigencia_desde,
        vigencia_hasta=datos.vigencia_hasta,
        usuario_id=admin_session.user.id,
    )
    return CanalResponse(
        id=creada.id,
        tipo=creada.tipo,
        valor=creada.valor,
        activo=creada.activo,
        vigencia_desde=creada.vigencia_desde,
        vigencia_hasta=creada.vigencia_hasta,
    )


@router.put("/canales/{canal_id}", status_code=status.HTTP_200_OK)
async def actualizar_canal(
    canal_id: int,
    admin_session: Annotated[Any, Depends(require_editor_or_admin)],
    service: Annotated[CanalService, Depends(get_canal_service)],
    datos: CanalUpdate,
) -> CanalResponse:
    """Actualiza parcialmente un canal (editor o admin)."""
    cambios = {k: v for k, v in datos.model_dump().items() if v is not None}
    actualizada = await service.actualizar(
        canal_id=canal_id, datos=cambios, usuario_id=admin_session.user.id
    )
    if not actualizada:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Canal no encontrado"
        )
    return CanalResponse(
        id=actualizada.id,
        tipo=actualizada.tipo,
        valor=actualizada.valor,
        activo=actualizada.activo,
        vigencia_desde=actualizada.vigencia_desde,
        vigencia_hasta=actualizada.vigencia_hasta,
    )


@router.delete("/canales/{canal_id}", status_code=status.HTTP_200_OK)
async def eliminar_canal(
    canal_id: int,
    admin_session: Annotated[Any, Depends(require_editor_or_admin)],
    service: Annotated[CanalService, Depends(get_canal_service)],
    hard: bool = False,
) -> dict[str, Any]:
    """Desactiva un canal (o lo borra de la BD si ``hard``)."""
    eliminada = await service.eliminar(canal_id, admin_session.user.id, hard=hard)
    if not eliminada:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Canal no encontrado"
        )
    return {"eliminada": True, "id": canal_id}


# ── Avisos ───────────────────────────────────────────────────────────────────

@router.get("/avisos", status_code=status.HTTP_200_OK)
async def list_avisos(
    auth: Annotated[Any, Depends(require_any_authenticated)],
    service: Annotated[AvisoService, Depends(get_aviso_service)],
    activo: bool | None = None,
) -> AvisoListResponse:
    """Lista avisos con filtros opcionales por activo y fecha."""
    entradas = await service.listar(tenant_id="giron", activo=activo, fecha=None)
    return AvisoListResponse(
        total=len(entradas),
        offset=0,
        limit=len(entradas),
        items=[
            AvisoResponse(
                id=e.id,
                titulo=e.titulo,
                contenido=e.contenido,
                tipo=e.tipo,
                fecha_inicio=e.fecha_inicio,
                fecha_fin=e.fecha_fin,
                canales=e.canales,
                activo=e.activo,
            )
            for e in entradas
        ],
    )


@router.post("/avisos", status_code=status.HTTP_201_CREATED)
async def crear_aviso(
    admin_session: Annotated[Any, Depends(require_editor_or_admin)],
    service: Annotated[AvisoService, Depends(get_aviso_service)],
    datos: AvisoCreate,
) -> AvisoResponse:
    """Crea un aviso (editor o admin)."""
    creada = await service.crear(
        titulo=datos.titulo,
        contenido=datos.contenido,
        tipo=datos.tipo,
        fecha_inicio=datos.fecha_inicio,
        fecha_fin=datos.fecha_fin,
        canales=datos.canales,
        activo=datos.activo,
        usuario_id=admin_session.user.id,
    )
    return AvisoResponse(
        id=creada.id,
        titulo=creada.titulo,
        contenido=creada.contenido,
        tipo=creada.tipo,
        fecha_inicio=creada.fecha_inicio,
        fecha_fin=creada.fecha_fin,
        canales=creada.canales,
        activo=creada.activo,
    )


@router.put("/avisos/{aviso_id}", status_code=status.HTTP_200_OK)
async def actualizar_aviso(
    aviso_id: int,
    admin_session: Annotated[Any, Depends(require_editor_or_admin)],
    service: Annotated[AvisoService, Depends(get_aviso_service)],
    datos: AvisoUpdate,
) -> AvisoResponse:
    """Actualiza parcialmente un aviso (editor o admin)."""
    cambios = {k: v for k, v in datos.model_dump().items() if v is not None}
    actualizada = await service.actualizar(
        aviso_id=aviso_id, datos=cambios, usuario_id=admin_session.user.id
    )
    if not actualizada:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Aviso no encontrado"
        )
    return AvisoResponse(
        id=actualizada.id,
        titulo=actualizada.titulo,
        contenido=actualizada.contenido,
        tipo=actualizada.tipo,
        fecha_inicio=actualizada.fecha_inicio,
        fecha_fin=actualizada.fecha_fin,
        canales=actualizada.canales,
        activo=actualizada.activo,
    )


@router.delete("/avisos/{aviso_id}", status_code=status.HTTP_200_OK)
async def eliminar_aviso(
    aviso_id: int,
    admin_session: Annotated[Any, Depends(require_editor_or_admin)],
    service: Annotated[AvisoService, Depends(get_aviso_service)],
    hard: bool = False,
) -> dict[str, Any]:
    """Desactiva un aviso (o lo borra de la BD si ``hard``)."""
    eliminada = await service.eliminar(aviso_id, admin_session.user.id, hard=hard)
    if not eliminada:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Aviso no encontrado"
        )
    return {"eliminada": True, "id": aviso_id}


# ── Chunks ───────────────────────────────────────────────────────────────────

@router.get("/chunks/{documento_id}", status_code=status.HTTP_200_OK)
async def list_chunks(
    documento_id: str,
    auth: Annotated[Any, Depends(require_any_authenticated)],
    service: Annotated[ChunkService, Depends(get_chunk_service)],
    solo_editado: bool | None = None,
    tipo: str | None = None,
) -> ChunkListResponse:
    """Lista los chunks de un documento con filtros opcionales."""
    entradas = await service.listar(
        documento_id=documento_id,
        solo_editado=solo_editado,
        tipo=cast(TipoChunk | None, tipo),
    )
    return ChunkListResponse(
        total=len(entradas),
        items=[
            ChunkResponse(
                id=e.id,
                documento_id=e.documento_id,
                indice=e.indice,
                contenido=e.contenido,
                tipo=e.tipo,
                editado_en_panel=e.editado_en_panel,
                version=e.version,
                creado_en=e.creado_en,
                actualizado_en=e.actualizado_en,
            )
            for e in entradas
        ],
    )


@router.post("/chunks", status_code=status.HTTP_201_CREATED)
async def crear_chunk(
    admin_session: Annotated[Any, Depends(require_editor_or_admin)],
    service: Annotated[ChunkService, Depends(get_chunk_service)],
    datos: ChunkCreate,
) -> ChunkResponse:
    """Crea un chunk (editor o admin)."""
    creada = await service.crear(
        documento_id=datos.documento_id,
        indice=datos.indice,
        contenido=datos.contenido,
        tipo=cast(TipoChunk, datos.tipo),
        usuario_id=admin_session.user.id,
    )
    return ChunkResponse(
        id=creada.id,
        documento_id=creada.documento_id,
        indice=creada.indice,
        contenido=creada.contenido,
        tipo=creada.tipo,
        editado_en_panel=creada.editado_en_panel,
        version=creada.version,
        creado_en=creada.creado_en,
        actualizado_en=creada.actualizado_en,
    )


@router.put("/chunks/{chunk_id}", status_code=status.HTTP_200_OK)
async def actualizar_chunk(
    chunk_id: int,
    admin_session: Annotated[Any, Depends(require_editor_or_admin)],
    service: Annotated[ChunkService, Depends(get_chunk_service)],
    datos: ChunkUpdate,
) -> ChunkResponse:
    """Actualiza un chunk, marcándolo como editado en panel (editor o admin)."""
    actualizada = await service.actualizar(
        chunk_id=chunk_id,
        contenido=datos.contenido,
        editado_en_panel=(
            datos.editado_en_panel
            if datos.editado_en_panel is not None
            else (True if datos.contenido is not None else None)
        ),
        version=datos.version,
        usuario_id=admin_session.user.id,
    )
    if not actualizada:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Chunk no encontrado"
        )
    return ChunkResponse(
        id=actualizada.id,
        documento_id=actualizada.documento_id,
        indice=actualizada.indice,
        contenido=actualizada.contenido,
        tipo=actualizada.tipo,
        editado_en_panel=actualizada.editado_en_panel,
        version=actualizada.version,
        creado_en=actualizada.creado_en,
        actualizado_en=actualizada.actualizado_en,
    )


@router.delete("/chunks/{chunk_id}", status_code=status.HTTP_200_OK)
async def eliminar_chunk(
    chunk_id: int,
    admin_session: Annotated[Any, Depends(require_editor_or_admin)],
    service: Annotated[ChunkService, Depends(get_chunk_service)],
    hard: bool = False,
) -> dict[str, Any]:
    """Archiva un chunk (o lo borra de la BD si ``hard``)."""
    eliminada = await service.eliminar(chunk_id, admin_session.user.id, hard=hard)
    if not eliminada:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Chunk no encontrado"
        )
    return {"eliminada": True, "id": chunk_id}


# ── Pico y placa ─────────────────────────────────────────────────────────────

@router.get("/pico-placa", status_code=status.HTTP_200_OK)
async def list_pico_placa(
    auth: Annotated[Any, Depends(require_any_authenticated)],
    service: Annotated[PicoPlacaService, Depends(get_pico_placa_service)],
    fecha: str | None = None,
    tipo_vehiculo: str | None = None,
    activo: bool | None = None,
) -> PicoPlacaListResponse:
    """Lista reglas de pico y placa con filtros opcionales."""
    entradas = await service.listar(
        fecha=fecha, tipo_vehiculo=tipo_vehiculo, activo=activo  # type: ignore[arg-type]
    )
    return PicoPlacaListResponse(
        total=len(entradas),
        items=[_pico_placa_response(e) for e in entradas],
    )


@router.get("/pico-placa/vigente", status_code=status.HTTP_200_OK)
async def pico_placa_vigente(
    auth: Annotated[Any, Depends(require_any_authenticated)],
    service: Annotated[PicoPlacaService, Depends(get_pico_placa_service)],
    fecha: str,
    tipo_vehiculo: str = "todos",
) -> PicoPlacaResponse | None:
    """Retorna la regla de pico y placa vigente para una fecha y tipo de vehículo."""
    entrada = await service.get_vigente(
        fecha=fecha, tipo_vehiculo=tipo_vehiculo  # type: ignore[arg-type]
    )
    if not entrada:
        return None
    return _pico_placa_response(entrada)


@router.post("/pico-placa", status_code=status.HTTP_201_CREATED)
async def crear_pico_placa(
    admin_session: Annotated[Any, Depends(require_editor_or_admin)],
    service: Annotated[PicoPlacaService, Depends(get_pico_placa_service)],
    datos: PicoPlacaCreate,
) -> PicoPlacaResponse:
    """Crea una regla de pico y placa (editor o admin)."""
    creada = await service.crear(
        fecha=datos.fecha,
        digitos=datos.digitos,
        tipo_vehiculo=datos.tipo_vehiculo,  # type: ignore[arg-type]
        horario_inicio=datos.horario_inicio,
        horario_fin=datos.horario_fin,
        regla_oficial=datos.regla_oficial,
        vigencia_desde=datos.vigencia_desde,
        usuario_id=admin_session.user.id,
    )
    return _pico_placa_response(creada)


@router.put("/pico-placa/{regla_id}", status_code=status.HTTP_200_OK)
async def actualizar_pico_placa(
    regla_id: int,
    admin_session: Annotated[Any, Depends(require_editor_or_admin)],
    service: Annotated[PicoPlacaService, Depends(get_pico_placa_service)],
    datos: PicoPlacaUpdate,
) -> PicoPlacaResponse:
    """Actualiza una regla de pico y placa (editor o admin)."""
    cambios = {k: v for k, v in datos.model_dump().items() if v is not None}
    actualizada = await service.actualizar(
        regla_id=regla_id, datos=cambios, usuario_id=admin_session.user.id
    )
    if not actualizada:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Regla no encontrada"
        )
    return _pico_placa_response(actualizada)


@router.delete("/pico-placa/{regla_id}", status_code=status.HTTP_200_OK)
async def eliminar_pico_placa(
    regla_id: int,
    admin_session: Annotated[Any, Depends(require_editor_or_admin)],
    service: Annotated[PicoPlacaService, Depends(get_pico_placa_service)],
    hard: bool = False,
) -> dict[str, Any]:
    """Desactiva una regla (o la borra de la BD si ``hard``)."""
    eliminada = await service.eliminar(regla_id, admin_session.user.id, hard=hard)
    if not eliminada:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Regla no encontrada"
        )
    return {"eliminada": True, "id": regla_id}


def _pico_placa_response(entry: Any) -> PicoPlacaResponse:
    """Mapea una PicoPlacaEntry a su esquema de respuesta."""
    return PicoPlacaResponse(
        id=entry.id,
        fecha=entry.fecha,
        digitos=entry.digitos,
        tipo_vehiculo=entry.tipo_vehiculo,
        horario_inicio=entry.horario_inicio,
        horario_fin=entry.horario_fin,
        activo=entry.activo,
        regla_oficial=entry.regla_oficial,
        vigencia_desde=entry.vigencia_desde,
        creado_en=entry.creado_en,
        actualizado_en=entry.actualizado_en,
    )
