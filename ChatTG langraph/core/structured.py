"""core/structured.py — Modelos Pydantic para salidas estructuradas de Tránsito.

Define los esquemas de validación de salida usados por el nodo de reporte
y liquidaciones de trámites vehiculares en ChatTG (Tránsito de Girón).
"""

from pydantic import BaseModel, Field


class RequisitoItem(BaseModel):
    """Requisito individual de un trámite."""
    item: int = Field(description="Número de orden del requisito")
    descripcion: str = Field(description="Detalle del requisito exigido por la norma")
    obligatorio: bool = Field(default=True, description="Si es requisito indispensable")
    entidad_emisora: str = Field(default="RUNT / SIMIT", description="Entidad o registro que valida el requisito")


class TramiteTransito(BaseModel):
    """Modelo para un trámite de tránsito oficial."""
    nombre: str = Field(description="Nombre del trámite (ej. Traspaso de vehículo automotor)")
    categoria: str = Field(description="Categoría: VEHICULAR, LICENCIAS, REGISTRO, CONTRAVENCIONAL")
    tipo_vehiculo: str = Field(description="Automóvil, Motocicleta, Servicio Público o Maquinaria")
    tarifa_cop: float = Field(description="Tarifa oficial en pesos colombianos (COP)")
    requisitos: list[str] = Field(description="Lista de requisitos según Resolución 12379 de 2012")
    tiempo_estimado_dias: int = Field(default=3, description="Días hábiles estimados para expedición")
    base_legal: str = Field(default="Resolución 12379 de 2012", description="Normativa aplicable")


class AlertaTransito(BaseModel):
    """Alerta o prevención legal/financiera para el ciudadano."""
    area: str = Field(description="Área afectada: SIMIT, RUNT, IMPUESTOS, RTM, SOAT")
    descripcion: str = Field(description="Descripción concreta de la alerta o restricción")
    accion_recomendada: str = Field(description="Acción que el ciudadano debe realizar para subsanar")


class ReporteLiquidacionTramite(BaseModel):
    """Liquidación detallada y reporte estructurado de un trámite en Tránsito de Girón."""
    tramite: str = Field(description="Nombre del trámite solicitado")
    tipo_vehiculo: str = Field(description="Tipo de vehículo involucrado")
    tarifa_derechos_transito: float = Field(description="Costo de derechos de tránsito de Girón en COP")
    retencion_fuente_estimada: str = Field(
        default="1% sobre el avalúo comercial del vehículo (a pagar en banco)",
        description="Retención en la fuente aplicable a traspasos"
    )
    requisitos_exigidos: list[str] = Field(default_factory=list, description="Lista de requisitos obligatorios")
    alertas: list[AlertaTransito] = Field(default_factory=list, description="Alertas preventivas para el usuario")
    recomendaciones: list[str] = Field(default_factory=list, description="Instrucciones para radicar el trámite")


# Compatibilidad y reportes ejecutivos generales
class ReporteEjecutivo(BaseModel):
    """Reporte general consolidado."""
    resumen_ejecutivo: str = Field(description="Resumen ejecutivo del estado o trámite")
    alertas: list[AlertaTransito] = Field(default_factory=list)
    oportunidades: list[str] = Field(default_factory=list)
    recomendaciones: list[str] = Field(default_factory=list)
