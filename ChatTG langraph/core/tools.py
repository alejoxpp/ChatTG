"""core/tools.py — Herramientas oficiales para ChatTG (Tránsito de Girón).

Provee herramientas ejecutables para cálculo de liquidaciones, consulta de requisitos
legales (Resolución 12379 de 2012), tarifas oficiales de Girón, clima y utilidades.
"""

import math
import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests
from langchain_core.tools import tool

from core.rag import obtener_motor
from core.transito_specs import TARIFAS_GIRON, REQUISITOS_TRAMITES, responder_consulta_tarifa

PROJECT_DIR = Path(__file__).resolve().parents[1]
DOCUMENTOS_DIR = Path(os.getenv("DOCUMENTOS_DIR", "data/documentos"))
if not DOCUMENTOS_DIR.is_absolute():
    DOCUMENTOS_DIR = PROJECT_DIR / DOCUMENTOS_DIR


@tool
def calculadora(expresion: str) -> str:
    """Evalúa expresiones matemáticas sencillas (para liquidaciones y sumas)."""
    try:
        contexto = {
            "sqrt": math.sqrt,
            "log": math.log,
            "pi": math.pi,
            "e": math.e,
            "abs": abs,
            "round": round,
            "sin": math.sin,
            "cos": math.cos,
            "tan": math.tan,
        }
        return f"{expresion} = {eval(expresion, {'__builtins__': {}}, contexto)}"
    except Exception as error:
        return f"Error al calcular: {error}"


@tool
def fecha_hora_actual(zona: str = "America/Bogota") -> str:
    """Devuelve la fecha y hora oficial en Colombia (útil para vigencias de trámites)."""
    try:
        now = datetime.now(ZoneInfo(zona))
        return now.strftime(f"%A %d de %B de %Y, %H:%M en {zona}")
    except Exception:
        return datetime.now().strftime("%A %d de %B de %Y, %H:%M")


@tool
def consultar_clima(ciudad: str = "Giron") -> str:
    """Consulta el clima actual de Girón u otra ciudad de Colombia."""
    api_key = os.getenv("OPENWEATHER_API_KEY", "")
    if not api_key or "TU_CLAVE" in api_key:
        return "La herramienta de clima no está configurada (falta OPENWEATHER_API_KEY)."
    try:
        response = requests.get(
            "https://api.openweathermap.org/data/2.5/weather",
            params={"q": ciudad, "appid": api_key, "units": "metric", "lang": "es"},
            timeout=10,
        )
        if response.status_code == 404:
            return f"Ciudad '{ciudad}' no encontrada."
        response.raise_for_status()
        data = response.json()
        return (
            f"{data['name']}, {data['sys']['country']}: {data['main']['temp']:.1f}°C, "
            f"{data['weather'][0]['description']}, humedad {data['main']['humidity']}%"
        )
    except Exception as error:
        return f"Error al consultar el clima: {error}"


@tool
def buscar_documentos(pregunta: str) -> str:
    """Busca en la normativa de tránsito (Resolución 12379 de 2012) y tarifas de Girón."""
    motor = obtener_motor()
    texto, fuentes = motor.buscar(pregunta)
    if not texto:
        return "No se encontró información relevante en los documentos de tránsito disponibles."
    return texto + "\n\nFuentes consultadas: " + ", ".join(fuentes)


@tool
def liquidar_tramite(tramite: str, tipo_vehiculo: str = "automovil") -> str:
    """Liquida la tarifa oficial de un trámite en la Secretaría de Tránsito de Girón.

    Args:
        tramite: Tipo de trámite (traspaso, expedicion_licencia, renovacion_licencia, duplicado, prenda, cancelacion).
        tipo_vehiculo: automovil, moto, publico o maquinaria.
    """
    consulta = f"tarifa {tramite} {tipo_vehiculo}"
    resp = responder_consulta_tarifa(consulta)
    if resp:
        return resp[0]
    return f"Trámite '{tramite}' para '{tipo_vehiculo}' no encontrado en la tabla oficial de Girón."


@tool
def consultar_requisitos(tramite: str) -> str:
    """Consulta los requisitos legales obligatorios de un trámite según la Resolución 12379 de 2012."""
    tramite_clean = tramite.lower().strip()
    for key, valor in REQUISITOS_TRAMITES.items():
        if key in tramite_clean:
            return valor
    return (
        f"Requisitos para '{tramite}': consulte el Formulario Único Nacional (FUN), "
        "documento de identidad, estar a paz y salvo en el SIMIT, e inscripción en el RUNT."
    )


@tool
def analizar_tramites(
    agrupar_por: str = "categoria",
    metrica: str = "tarifa",
    producto: str = "",
    mes: str = "",
) -> str:
    """Analiza las tarifas y trámites vehiculares de Tránsito de Girón.
    
    Permite consultar costos, categorías y requisitos comparativos.
    """
    if mes:
        return "El registro histórico no desglosa trámites por mes puntual, pero los valores vigentes aplican para el año actual."
    if producto:
        for k, v in TARIFAS_GIRON.items():
            if producto.lower() in k:
                return f"Trámite '{k}': ${v:,.2f} COP en Tránsito de Girón."
        return f"No se encontró información para el trámite '{producto}'."

    resumen = [f"- {k.title()}: ${v:,.2f} COP" for k, v in list(TARIFAS_GIRON.items())[:6]]
    return "Tarifas de trámites en Tránsito de Girón:\n" + "\n".join(resumen)


# Alias para compatibilidad
analizar_ventas = analizar_tramites

TOOLS_BASE = [
    calculadora,
    fecha_hora_actual,
    consultar_clima,
    buscar_documentos,
    liquidar_tramite,
    consultar_requisitos,
    analizar_tramites,
]
