"""Servicio de aplicación para tarifas versionadas.

Coordina la consulta de tarifas vigentes, importación CSV y comparación de
versiones. Depende solo de puertos del dominio.
"""

import csv
import io
import logging
from datetime import UTC, datetime
from typing import Any

from app.application.services.knowledge_render import tarifa_a_documento
from app.domain.entities.knowledge import KnowledgeDocument
from app.domain.entities.tariff import TarifaEntry, TipoVehiculo
from app.domain.ports.audit_port import AuditPort
from app.domain.ports.knowledge_sync_port import KnowledgeSyncPort
from app.domain.ports.tariff_port import TariffPort

LOGGER = logging.getLogger(__name__)


class TariffService:
    """Caso de uso para gestión de tarifas versionadas."""

    def __init__(
        self,
        tariff_port: TariffPort,
        audit_port: AuditPort | None = None,
        knowledge_port: KnowledgeSyncPort | None = None,
    ) -> None:
        self._tariff = tariff_port
        self._audit = audit_port
        self._knowledge = knowledge_port

    async def _publicar(self, documento: KnowledgeDocument, usuario_id: int) -> None:
        if self._knowledge is None:
            return
        try:
            await self._knowledge.upsert(documento, usuario_id)
        except Exception:  # noqa: BLE001
            LOGGER.exception("No se pudo publicar %s en el chat", documento.entidad)

    async def _desactivar(self, entidad_id: int) -> None:
        if self._knowledge is None:
            return
        try:
            await self._knowledge.deactivate("tarifas", entidad_id)
        except Exception:  # noqa: BLE001
            LOGGER.exception("No se pudo desactivar la tarifa %s", entidad_id)

    async def _purgar(self, entidad_id: int) -> None:
        if self._knowledge is None:
            return
        try:
            await self._knowledge.purge("tarifas", entidad_id)
        except Exception:  # noqa: BLE001
            LOGGER.exception("No se pudo purgar la tarifa %s", entidad_id)

    async def get_tarifa_vigente(
        self,
        tenant_id: str,
        tramite: str,
        tipo_vehiculo: TipoVehiculo,
        vigencia: int | None = None,
        fecha: str | None = None,
    ) -> TarifaEntry | None:
        """Retorna la tarifa vigente para un trámite y tipo de vehículo."""
        return await self._tariff.get_tarifa_vigente(
            tenant_id=tenant_id,
            tramite=tramite,
            tipo_vehiculo=tipo_vehiculo,
            vigencia=vigencia,
            fecha=fecha,
        )

    async def listar(
        self,
        tenant_id: str,
        vigencia: int | None = None,
        tipo_vehiculo: str | None = None,
        tramite: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[TarifaEntry]:
        """Lista tarifas con filtros opcionales."""
        return await self._tariff.listar(
            tenant_id=tenant_id,
            vigencia=vigencia,
            tipo_vehiculo=tipo_vehiculo,  # type: ignore[arg-type]
            tramite=tramite,
            limit=limit,
            offset=offset,
        )

    async def crear(
        self,
        vigencia: int,
        tipo_vehiculo: str,
        tramite: str,
        concepto: str,
        valor: int,
        moneda: str,
        fuente: str | None,
        fecha_publicacion: datetime | None,
        vigente_desde: datetime,
        vigente_hasta: datetime | None,
        version: int,
        es_borrado: bool,
        usuario_id: int,
    ) -> TarifaEntry:
        """Crea una entrada de tarifa y registra auditoría."""
        entrada = TarifaEntry(
            vigencia=vigencia,
            tipo_vehiculo=tipo_vehiculo,  # type: ignore[arg-type]
            tramite=tramite,
            concepto=concepto,
            valor=valor,
            moneda=moneda,
            fuente=fuente,
            fecha_publicacion=fecha_publicacion,
            vigente_desde=vigente_desde,
            vigente_hasta=vigente_hasta,
            version=version,
            es_borrado=es_borrado,
        )
        creada = await self._tariff.crear(entrada, usuario_id)

        if self._audit:
            await self._audit.register(
                accion="crear",
                entidad="tarifas",
                entidad_id=str(creada.id),
                usuario_id=usuario_id,
                datos_despues={
                    "vigencia": creada.vigencia,
                    "tipo_vehiculo": creada.tipo_vehiculo,
                    "tramite": creada.tramite,
                    "concepto": creada.concepto,
                    "valor": creada.valor,
                },
            )

        LOGGER.info(
            "Tarifa creada: tramite=%s tipo_vehiculo=%s vigencia=%s valor=%s",
            creada.tramite,
            creada.tipo_vehiculo,
            creada.vigencia,
            creada.valor,
        )
        await self._publicar(tarifa_a_documento(creada), usuario_id)
        return creada

    async def importar_csv(
        self,
        tenant_id: str,
        contenido_csv: str,
        vigencia: int,
        usuario_id: int,
    ) -> dict[str, Any]:
        """Importa tarifas desde un archivo CSV.

        El CSV debe tener columnas: tramite,tipo_vehiculo,concepto,valor,moneda,fuente.
        """
        insertadas = 0
        errores = []

        reader = csv.DictReader(io.StringIO(contenido_csv))
        for idx, fila in enumerate(reader, start=2):
            try:
                tramite = fila["tramite"].strip()
                tipo_vehiculo = fila["tipo_vehiculo"].strip().upper()
                concepto = fila["concepto"].strip()
                valor = int(fila["valor"].strip().replace(",", "").replace(".", ""))
                moneda = fila.get("moneda", "COP").strip() or "COP"
                fuente = fila.get("fuente", "").strip() or None

                if tipo_vehiculo not in ("AUTO", "MOTO", "MAQ", "SEMI"):
                    raise ValueError(f"Tipo de vehículo inválido: {tipo_vehiculo}")

                await self.crear(
                    vigencia=vigencia,
                    tipo_vehiculo=tipo_vehiculo,
                    tramite=tramite,
                    concepto=concepto,
                    valor=valor,
                    moneda=moneda,
                    fuente=fuente,
                    fecha_publicacion=datetime.now(UTC),
                    vigente_desde=datetime.now(UTC),
                    vigente_hasta=None,
                    version=1,
                    es_borrado=False,
                    usuario_id=usuario_id,
                )
                insertadas += 1
            except Exception as exc:
                errores.append({"fila": idx, "error": str(exc)})

        if self._audit:
            await self._audit.register(
                accion="importar",
                entidad="tarifas",
                entidad_id=f"csv_vigencia_{vigencia}",
                usuario_id=usuario_id,
                datos_despues={
                    "insertadas": insertadas,
                    "errores": len(errores),
                },
            )

        LOGGER.info(
            "Import CSV tarifas: vigencia=%s insertadas=%s errores=%s",
            vigencia,
            insertadas,
            len(errores),
        )

        return {"insertadas": insertadas, "errores": errores}

    async def comparar_versiones(
        self,
        tenant_id: str,
        tramite: str,
        tipo_vehiculo: TipoVehiculo,
        vigencia_origen: int,
        vigencia_destino: int,
    ) -> dict[str, Any]:
        """Compara dos versiones de una tarifa entre vigencias."""
        origen = await self._tariff.get_tarifa_vigente(
            tenant_id=tenant_id,
            tramite=tramite,
            tipo_vehiculo=tipo_vehiculo,
            vigencia=vigencia_origen,
        )
        destino = await self._tariff.get_tarifa_vigente(
            tenant_id=tenant_id,
            tramite=tramite,
            tipo_vehiculo=tipo_vehiculo,
            vigencia=vigencia_destino,
        )

        if not origen:
            return {
                "tramite": tramite,
                "tipo_vehiculo": tipo_vehiculo,
                "vigencia_origen": vigencia_origen,
                "vigencia_destino": vigencia_destino,
                "encontrado_origen": False,
                "encontrado_destino": destino is not None,
                "diferencia_valor": None,
            }

        if not destino:
            return {
                "tramite": tramite,
                "tipo_vehiculo": tipo_vehiculo,
                "vigencia_origen": vigencia_origen,
                "vigencia_destino": vigencia_destino,
                "encontrado_origen": True,
                "encontrado_destino": False,
                "diferencia_valor": None,
            }

        diferencia_valor = destino.valor - origen.valor
        diferencia_porcentual = (
            (diferencia_valor / origen.valor * 100) if origen.valor != 0 else 0
        )

        return {
            "tramite": tramite,
            "tipo_vehiculo": tipo_vehiculo,
            "vigencia_origen": vigencia_origen,
            "vigencia_destino": vigencia_destino,
            "encontrado_origen": True,
            "encontrado_destino": True,
            "valor_origen": origen.valor,
            "valor_destino": destino.valor,
            "moneda": origen.moneda,
            "diferencia_valor": diferencia_valor,
            "diferencia_porcentual": round(diferencia_porcentual, 2),
            "version_origen": origen.version,
            "version_destino": destino.version,
        }

    async def eliminar(
        self, tarifa_id: int, usuario_id: int, hard: bool = False
    ) -> bool:
        """Marca una tarifa como borrada (o la borra si ``hard``) y audita."""
        resultado = await self._tariff.eliminar(tarifa_id, usuario_id, hard=hard)

        if self._audit and resultado:
            await self._audit.register(
                accion="eliminar_definitivo" if hard else "eliminar",
                entidad="tarifas",
                entidad_id=str(tarifa_id),
                usuario_id=usuario_id,
            )

        if resultado:
            if hard:
                await self._purgar(tarifa_id)
            else:
                await self._desactivar(tarifa_id)
        return resultado
