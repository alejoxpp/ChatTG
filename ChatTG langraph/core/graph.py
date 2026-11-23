"""core/graph.py — Grafo coordinador (LangGraph) para ChatTG (Tránsito de Girón).

       START → coordinador → [atencion_cliente | documentos | analisis | reporte] → END

   • atencion_cliente → sub-grafo multiagente de atención al ciudadano y bienvenida
   • documentos       → RAG y consultas legales (Resolución 12379 de 2012, RUNT, SIMIT, SOAT, RTM)
   • analisis         → cálculo y comparación de tarifas oficiales, costos de traspaso y liquidaciones
   • reporte          → Salida estructurada Pydantic con liquidación formal de trámites
"""

import os
import re
import sys
from typing import TypedDict, Literal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from langchain_core.prompts import ChatPromptTemplate
from langgraph.graph import StateGraph, START, END

from s6_llm_factory import crear_llm
from core.tools import TOOLS_BASE, buscar_documentos, analizar_tramites, liquidar_tramite
from core.rag import obtener_motor
from core.structured import ReporteLiquidacionTramite
from core.atencion_cliente import invoke_customer_agent as invoke_atencion_cliente
from core.transito_specs import (
    detectar_tramite,
    detectar_tipo_vehiculo,
    responder_consulta_tramite,
    responder_consulta_tarifa,
    responder_consulta_requisitos,
)
from core.responses import limpiar_respuesta

NOMBRE_AGENTE = os.getenv("AGENT_NAME", "ChatTG")
ROL_AGENTE = os.getenv("AGENT_ROLE", "Asistente virtual de Tránsito y Transporte de Girón")


# ════════════════════════════════════════════════════════════
#  STATE
# ════════════════════════════════════════════════════════════
class EstadoAgente(TypedDict):
    entrada_usuario: str
    historial: list
    categoria: str
    respuesta_final: str
    fuentes: list


# ════════════════════════════════════════════════════════════
#  COORDINADOR
# ════════════════════════════════════════════════════════════
def nodo_coordinador(estado: EstadoAgente) -> dict:
    categoria_directa = clasificar_categoria_directa(estado["entrada_usuario"])
    if categoria_directa:
        return {"categoria": categoria_directa}

    llm = crear_llm(temperature=0.0)
    categorias = ["atencion_cliente", "documentos", "analisis", "reporte"]
    prompt = ChatPromptTemplate.from_messages([
        ("system", f"""Eres {NOMBRE_AGENTE}, {ROL_AGENTE}.
Personalidad: institucional, claro, respetuoso y riguroso con los requisitos y tarifas legales.

Clasifica la consulta del ciudadano en una de estas categorías (responde solo la palabra clave en minúsculas):
- atencion_cliente: saludos, horarios de atención, sedes, canales de contacto o consultas de cortesía. Ejemplo: "Hola, ¿cuál es el horario de atención?"
- documentos: requisitos legales de trámites, normatividad (Resolución 12379 de 2012, Ley 769), paz y salvos (SIMIT, RUNT, RTM, SOAT). Ejemplo: "¿Qué documentos piden para el traspaso?"
- analisis: tarifas, costos, valores a pagar, comparación de precios de trámites según tipo de vehículo o liquidaciones. Ejemplo: "¿Cuánto cuesta el traspaso de una moto vs un carro?"
- reporte: solicitud expresa de reporte o liquidación estructurada. Ejemplo: "Genera una liquidación formal del traspaso" """),
        ("human", "Pregunta: {entrada_usuario}\nResponde solo con la categoría.")
    ])

    try:
        respuesta = (prompt | llm).invoke({"entrada_usuario": estado["entrada_usuario"]}).content
        tokens = [
            token.strip(".,:;!?\"'`()[]")
            for token in limpiar_respuesta(str(respuesta)).lower().split()
        ]
        categoria = next((opcion for opcion in categorias if opcion in tokens), "atencion_cliente")
    except Exception:
        categoria = "atencion_cliente"

    return {"categoria": categoria}


def clasificar_categoria_directa(pregunta: str) -> str | None:
    """Clasificación determinista rápida para ahorrar llamadas LLM."""
    texto = pregunta.casefold()

    # 1. Reportes y liquidaciones formales
    if any(p in texto for p in ("reporte", "informe", "liquidacion formal", "liquidacion estructurada")):
        return "reporte"

    # 2. Análisis y costos / tarifas
    palabras_costo = ("tarifa", "costo", "precio", "cuesta", "cuanto vale", "cuanto cobran", "liquidar", "liquidame", "valor a pagar")
    if any(p in texto for p in palabras_costo):
        return "analisis"

    # 3. Documentos y normativa
    palabras_doc = (
        "resolucion", "resolución", "articulo", "artículo", "ley 769",
        "norma", "requisito", "requisitos", "documento", "documentos", "papeles",
        "soat", "tecnomecanica", "rtm", "runt", "simit", "comparendo", "multa",
        "improntas", "certificado de tradicion", "fun",
    )
    if any(p in texto for p in palabras_doc):
        return "documentos"

    # 4. Trámites detectados
    tramite = detectar_tramite(pregunta)
    if tramite:
        if any(p in texto for p in ("como hago", "pasos", "procedimiento", "que necesito")):
            return "documentos"
        return "analisis"

    return None


# ════════════════════════════════════════════════════════════
#  NODO: ATENCIÓN AL CLIENTE
# ════════════════════════════════════════════════════════════
def nodo_atencion_cliente(estado: EstadoAgente) -> dict:
    resultado = invoke_atencion_cliente(estado["entrada_usuario"])
    return {"respuesta_final": resultado, "fuentes": ["Atención al Ciudadano — Tránsito de Girón"]}


# ════════════════════════════════════════════════════════════
#  NODO: DOCUMENTOS (RAG NORMATIVO)
# ════════════════════════════════════════════════════════════
def nodo_documentos(estado: EstadoAgente) -> dict:
    pregunta = estado["entrada_usuario"]

    # 1. Verificación directa de requisitos predefinidos (Resolución 12379 de 2012)
    resp_directa = responder_consulta_requisitos(pregunta)
    if resp_directa:
        respuesta, fuentes = resp_directa
        return {"respuesta_final": respuesta, "fuentes": fuentes}

    # 2. Búsqueda en el motor RAG
    motor = obtener_motor()
    contexto, fuentes = motor.buscar(pregunta, k=4)
    if not contexto:
        # Fallback a consulta general de trámite
        tramite = detectar_tramite(pregunta)
        if tramite:
            contexto, fuentes = motor.buscar(tramite, k=4)

    if not contexto:
        return {
            "respuesta_final": (
                "No encontré información específica en los documentos oficiales de tránsito. "
                "Para la mayoría de trámites se requiere estar inscrito en el RUNT, a paz y salvo en el SIMIT "
                "y presentar el Formulario Único Nacional (FUN) con documento de identidad original."
            ),
            "fuentes": []
        }

    prompt = ChatPromptTemplate.from_messages([
        ("system", """Eres ChatTG, asistente oficial de la Secretaría de Tránsito y Transporte de San Juan de Girón.
Responde en español de forma precisa, citando los requisitos oficiales de la Resolución 12379 de 2012 y el Código Nacional de Tránsito.
Indica claramente los documentos necesarios, la obligación de estar inscrito en el RUNT y el paz y salvo por comparendos en el SIMIT.
No inventes trámites ni requisitos que no estén respaldados por el contexto oficial."""),
        ("human", "Contexto oficial de tránsito:\n{contexto}\n\nPregunta del ciudadano: {pregunta}"),
    ])
    try:
        respuesta = (prompt | crear_llm(temperature=0.2)).invoke({"contexto": contexto, "pregunta": pregunta}).content
        return {
            "respuesta_final": limpiar_respuesta(str(respuesta)),
            "fuentes": fuentes,
        }
    except Exception:
        resp_fallback = responder_consulta_tramite(pregunta)
        if resp_fallback:
            return {"respuesta_final": resp_fallback[0], "fuentes": resp_fallback[1]}
        return {"respuesta_final": contexto[:800], "fuentes": fuentes}


# ════════════════════════════════════════════════════════════
#  NODO: ANÁLISIS Y TARIFAS
# ════════════════════════════════════════════════════════════
def nodo_analisis(estado: EstadoAgente) -> dict:
    pregunta = estado["entrada_usuario"]

    # 1. Consulta directa de tarifas oficiales de Girón
    tarifa_resp = responder_consulta_tarifa(pregunta)
    if tarifa_resp:
        respuesta, fuentes = tarifa_resp
        return {"respuesta_final": respuesta, "fuentes": fuentes}

    # 2. Consulta RAG de tarifas
    motor = obtener_motor()
    contexto, fuentes = motor.buscar(pregunta, k=4)

    prompt = ChatPromptTemplate.from_messages([
        ("system", """Eres un liquidador y analista de tarifas de la Secretaría de Tránsito y Transporte de Girón.
Responde de forma clara y exacta los costos de los trámites en pesos colombianos (COP).
Menciona si aplican costos adicionales como derechos RUNT o retención en la fuente (1% sobre avalúo para traspasos).
Si falta un dato específico, indícalo claramente y recomienda validar en la ventanilla de liquidación."""),
        ("human", "Pregunta: {pregunta}\n\nInformación de tarifas de Tránsito de Girón:\n{contexto}\n\nLiquida y concluye con el valor en COP."),
    ])
    try:
        respuesta = (prompt | crear_llm(temperature=0.1)).invoke({"pregunta": pregunta, "contexto": contexto or "Tarifas de Girón vigentes"}).content
        return {"respuesta_final": limpiar_respuesta(str(respuesta)), "fuentes": fuentes}
    except Exception:
        datos = analizar_tramites.invoke({"producto": pregunta})
        return {"respuesta_final": datos, "fuentes": ["Tabla oficial de tarifas Tránsito de Girón"]}


# ════════════════════════════════════════════════════════════
#  NODO: REPORTE ESTRUCTURADO (Pydantic)
# ════════════════════════════════════════════════════════════
def nodo_reporte(estado: EstadoAgente) -> dict:
    proveedor = os.getenv("LLM_PROVIDER", "nvidia").strip().lower()
    if proveedor == "nvidia":
        modelo_estructurado = os.getenv("NVIDIA_MODEL_ESTRUCTURADO")
    elif proveedor == "groq":
        modelo_estructurado = os.getenv("GROQ_MODEL_ESTRUCTURADO")
    else:
        modelo_estructurado = None
    tramite_detectado = detectar_tramite(estado["entrada_usuario"]) or "traspaso"
    vehiculo_detectado = detectar_tipo_vehiculo(estado["entrada_usuario"])

    try:
        llm_estructurado = crear_llm(temperature=0.2, modelo=modelo_estructurado).with_structured_output(ReporteLiquidacionTramite)
        prompt = ChatPromptTemplate.from_messages([
            ("system", """Genera una liquidación oficial estructurada para el trámite vehicular en Tránsito de Girón.
Sé exacto con la tarifa oficial en COP:
- Traspaso automóvil: $285.000 COP
- Traspaso moto: $198.000 COP
- Traspaso público: $310.000 COP
- Expedición licencia carro: $165.000 COP
- Expedición licencia moto: $140.000 COP
- Renovación licencia: $110.000 COP
- Duplicados: $95.000 COP licencia, $120.000 COP tarjeta de propiedad
- Cancelación matrícula: $85.000 COP
- Certificado tradición: $38.000 COP
Incluye las alertas indispensables (RUNT, SIMIT paz y salvo, SOAT, RTM)."""),
            ("human", "Solicitud del ciudadano: {solicitud}")
        ])
        chain = prompt | llm_estructurado
        reporte: ReporteLiquidacionTramite = chain.invoke({"solicitud": estado["entrada_usuario"]})

        salida = "LIQUIDACIÓN OFICIAL — SECRETARÍA DE TRÁNSITO DE GIRÓN\n"
        salida += f"Trámite: {reporte.tramite}\n"
        salida += f"Tipo de vehículo: {reporte.tipo_vehiculo}\n"
        salida += f"Derechos de Tránsito: ${reporte.tarifa_derechos_transito:,.2f} COP\n"
        salida += f"Retención en la fuente: {reporte.retencion_fuente_estimada}\n"
        if reporte.requisitos_exigidos:
            salida += "\nREQUISITOS EXIGIDOS:\n" + "\n".join(f"- {r}" for r in reporte.requisitos_exigidos) + "\n"
        if reporte.alertas:
            salida += "\nALERTAS Y REQUISITOS PREVIOS:\n"
            for a in reporte.alertas:
                salida += f"- [{a.area}] {a.descripcion}\n  Acción: {a.accion_recomendada}\n"
        if reporte.recomendaciones:
            salida += "\nRECOMENDACIONES PARA RADICAR:\n" + "\n".join(f"- {rec}" for rec in reporte.recomendaciones)

        return {"respuesta_final": salida, "fuentes": ["Liquidación oficial — Tránsito de Girón"]}
    except Exception:
        tarifa = responder_consulta_tarifa(f"tarifa {tramite_detectado} {vehiculo_detectado}")
        valor = tarifa[0] if tarifa else "$285.000 COP para automóvil o $198.000 COP para motocicleta."
        salida = (
            f"LIQUIDACIÓN OFICIAL ESTIMADA — TRÁNSITO DE GIRÓN\n\n"
            f"Trámite: {tramite_detectado.title()} ({vehiculo_detectado.title()})\n"
            f"Tarifa de derechos: {valor}\n"
            f"Retención en la fuente: 1% sobre avalúo comercial del Ministerio de Transporte (para traspasos)\n\n"
            f"Requisitos indispensables:\n"
            f"- Formulario Único Nacional (FUN) firmado con improntas.\n"
            f"- SOAT y Revisión Técnico-Mecánica (RTM) vigentes en el RUNT.\n"
            f"- Paz y salvo por multas en el SIMIT de comprador y vendedor.\n"
            f"- Paz y salvo del impuesto de rodamiento vehicular."
        )
        return {"respuesta_final": salida, "fuentes": ["Tránsito de Girón — Resolución 12379 de 2012"]}


# ════════════════════════════════════════════════════════════
#  CONSTRUCCIÓN DEL GRAFO PRINCIPAL
# ════════════════════════════════════════════════════════════
def construir_grafo():
    builder = StateGraph(EstadoAgente)

    builder.add_node("coordinador", nodo_coordinador)
    builder.add_node("atencion_cliente", nodo_atencion_cliente)
    builder.add_node("documentos", nodo_documentos)
    builder.add_node("analisis", nodo_analisis)
    builder.add_node("reporte", nodo_reporte)

    builder.add_edge(START, "coordinador")

    builder.add_conditional_edges(
        "coordinador",
        lambda estado: estado["categoria"],
        {
            "atencion_cliente": "atencion_cliente",
            "documentos": "documentos",
            "analisis": "analisis",
            "reporte": "reporte",
        }
    )

    builder.add_edge("atencion_cliente", END)
    builder.add_edge("documentos", END)
    builder.add_edge("analisis", END)
    builder.add_edge("reporte", END)

    return builder.compile()
