"""Genera documentos indexables (lo que responde el chat) desde el CRUD.

Cada función convierte una entidad editada en el panel en un
``KnowledgeDocument`` con un encabezado estable que el recuperador híbrido puede
indexar léxica y semánticamente, de modo que el panel se convierta en la fuente
de verdad de las respuestas del chatbot.
"""

from datetime import UTC, datetime
from typing import Any

from app.domain.entities.knowledge import KnowledgeDocument
from app.domain.entities.pico_placa import PicoPlacaEntry
from app.domain.entities.sede_canal_aviso import AvisoEntry, CanalEntry, SedeEntry
from app.domain.entities.tariff import TarifaEntry

_TENANT = "giron"


def _vigencia(value: datetime | None) -> int:
    return value.year if value is not None else datetime.now(UTC).year


def _fmt(value: datetime | None) -> str:
    return value.isoformat() if value is not None else ""


def _join(values: list[str]) -> str:
    return ", ".join(valor for valor in values if valor)


def sede_a_documento(sede: SedeEntry) -> KnowledgeDocument:
    """Construye el documento indexable de una sede oficial."""
    lineas = [f"# Sede oficial: {sede.nombre}", ""]
    if sede.direccion:
        lineas.append(f"- Dirección: {sede.direccion}")
    if sede.telefonos:
        lineas.append(f"- Teléfonos: {_join(sede.telefonos)}")
    if sede.correos:
        lineas.append(f"- Correos: {_join(sede.correos)}")
    if sede.portal_web:
        lineas.append(f"- Portal web: {sede.portal_web}")
    if sede.vigencia_desde:
        lineas.append(f"- Vigente desde: {_fmt(sede.vigencia_desde)}")
    if sede.vigencia_hasta:
        lineas.append(f"- Vigente hasta: {_fmt(sede.vigencia_hasta)}")

    contenido = (
        "[Norma: Sede y canales oficiales de tránsito de Girón | Alcance: giron | "
        f"Vigencia: {_vigencia(sede.vigencia_desde)} | Sección: Sede | "
        "Origen: panel]\n\n"
        "Información oficial de la sede para consultas de tránsito: dirección, "
        "horarios, teléfonos, correos y canales de atención.\n\n"
        + "\n".join(lineas)
    )
    return KnowledgeDocument(
        entidad="sedes",
        entidad_id=int(sede.id or 0),
        doc_fuente="panel:sedes",
        titulo=sede.nombre,
        contenido=contenido,
        tipo_chunk="texto_legal",
        metadata={"origen": "panel", "nombre": sede.nombre},
        vigencia=_vigencia(sede.vigencia_desde),
        activo=sede.activo,
    )


def canal_a_documento(canal: CanalEntry) -> KnowledgeDocument:
    """Construye el documento indexable de un canal de atención oficial."""
    contenido = (
        "[Norma: Sede y canales oficiales de tránsito de Girón | Alcance: giron | "
        f"Vigencia: {_vigencia(canal.vigencia_desde)} | Sección: Canales de atención | "
        "Origen: panel]\n\n"
        "# Canal oficial de atención para trámites de tránsito en Girón\n"
        f"- Tipo: {canal.tipo}\n"
        f"- Dato de contacto: {canal.valor}\n"
        "- Uso: consultas, PQR, trámites y servicios en línea de tránsito"
    )
    return KnowledgeDocument(
        entidad="canales",
        entidad_id=int(canal.id or 0),
        doc_fuente="panel:canales",
        titulo=f"Canal {canal.tipo}: {canal.valor}",
        contenido=contenido,
        tipo_chunk="texto_legal",
        metadata={"origen": "panel", "tipo": canal.tipo, "valor": canal.valor},
        vigencia=_vigencia(canal.vigencia_desde),
        activo=canal.activo,
    )


def aviso_a_documento(aviso: AvisoEntry) -> KnowledgeDocument:
    """Construye el documento indexable de un aviso oficial."""
    lineas = [
        f"# Aviso oficial: {aviso.titulo}",
        f"- Tipo: {aviso.tipo}",
    ]
    if aviso.fecha_inicio or aviso.fecha_fin:
        lineas.append(
            f"- Vigencia: {_fmt(aviso.fecha_inicio)} a {_fmt(aviso.fecha_fin)}"
        )
    if aviso.canales:
        lineas.append(f"- Canales: {_join(aviso.canales)}")

    contenido = (
        "[Norma: Avisos oficiales de tránsito de Girón | Alcance: giron | "
        f"Vigencia: {_vigencia(aviso.fecha_inicio)} | Sección: Avisos | "
        "Origen: panel]\n\n" + "\n".join(lineas) + f"\n\n{aviso.contenido}"
    )
    return KnowledgeDocument(
        entidad="avisos",
        entidad_id=int(aviso.id or 0),
        doc_fuente="panel:avisos",
        titulo=aviso.titulo,
        contenido=contenido,
        tipo_chunk="texto_legal",
        metadata={"origen": "panel", "tipo": aviso.tipo},
        vigencia=_vigencia(aviso.fecha_inicio),
        activo=aviso.activo,
    )


def pico_placa_a_documento(regla: PicoPlacaEntry) -> KnowledgeDocument:
    """Construye el documento indexable de una regla de pico y placa."""
    dias = (
        "Lunes",
        "Martes",
        "Miércoles",
        "Jueves",
        "Viernes",
        "Sábado",
        "Domingo",
    )
    dia = dias[regla.fecha.weekday()]
    lineas = [
        "# Pico y placa oficial en Girón (rotación)",
        f"- Día: {dia}",
        f"- Dígitos restringidos: {regla.digitos or 'no aplica'}",
        f"- Tipo de vehículo: {regla.tipo_vehiculo}",
    ]
    if regla.horario_inicio or regla.horario_fin:
        lineas.append(
            f"- Horario: {regla.horario_inicio or ''} - {regla.horario_fin or ''}"
        )
    if regla.regla_oficial:
        lineas.append(f"- Regla oficial: {regla.regla_oficial}")

    contenido = (
        "[Norma: Pico y placa de Girón | Alcance: giron | "
        f"Vigencia: {_vigencia(regla.fecha)} | Sección: Pico y placa | "
        "Origen: panel]\n\n" + "\n".join(lineas)
    )
    return KnowledgeDocument(
        entidad="pico_placa",
        entidad_id=int(regla.id or 0),
        doc_fuente="panel:pico_placa",
        titulo=f"Pico y placa {dia}",
        contenido=contenido,
        tipo_chunk="texto_legal",
        metadata={
            "origen": "panel",
            "dia": dia,
            "digitos": regla.digitos,
            "tipo_vehiculo": regla.tipo_vehiculo,
        },
        vigencia=_vigencia(regla.fecha),
        activo=regla.activo,
    )


def tarifa_a_documento(tarifa: TarifaEntry) -> KnowledgeDocument:
    """Construye el documento indexable de una tarifa versionada."""
    metadata: dict[str, Any] = {
        "doc_fuente": "Tarifario Oficial de Tránsito de Girón",
        "tenant_id": _TENANT,
        "vigencia": tarifa.vigencia,
        "tramite": tarifa.tramite,
        "clase_vehiculo": tarifa.tipo_vehiculo,
        "concepto": tarifa.concepto,
        "valor": tarifa.valor,
        "moneda": tarifa.moneda,
        "origen": "panel",
    }
    contenido = (
        "[Norma: Tarifario Oficial Tránsito de Girón | Alcance: giron | "
        f"Vigencia: {tarifa.vigencia} | Trámite: {tarifa.tramite} | "
        f"Clase: {tarifa.tipo_vehiculo} | Tipo: tabla_tarifa | Origen: panel]\n"
        "Nota: Tarifa oficial de tránsito de Girón.\n\n"
        "| Trámite | Clase Vehicular | Valor Total |\n"
        "| :--- | :--- | :--- |\n"
        f"| {tarifa.tramite} | {tarifa.tipo_vehiculo} | "
        f"{tarifa.valor} {tarifa.moneda} |"
    )
    return KnowledgeDocument(
        entidad="tarifas",
        entidad_id=int(tarifa.id or 0),
        doc_fuente="panel:tarifas",
        titulo=f"{tarifa.tramite} {tarifa.tipo_vehiculo}",
        contenido=contenido,
        tipo_chunk="tabla_tarifa",
        metadata=metadata,
        vigencia=tarifa.vigencia,
        activo=not tarifa.es_borrado,
    )
