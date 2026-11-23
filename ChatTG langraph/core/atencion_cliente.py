"""core/atencion_cliente.py — Sub-grafo multiagente de atención al ciudadano
ChatTG · Secretaría de Tránsito y Transporte de Girón (Santander)

Flujo:
   START → supervisor → greeting_worker → institutional_worker
         → tramites_worker → fallback_worker → aggregator → END
"""

import os
from pathlib import Path
from typing import TypedDict
from pydantic import BaseModel, Field
from langchain_core.messages import SystemMessage, HumanMessage, AnyMessage
from langgraph.graph import StateGraph, START, END

from s6_llm_factory import crear_llm

PROJECT_DIR = Path(__file__).resolve().parents[1]
DOCUMENTOS_DIR = Path(os.getenv("DOCUMENTOS_DIR", "data/documentos"))
if not DOCUMENTOS_DIR.is_absolute():
    DOCUMENTOS_DIR = PROJECT_DIR / DOCUMENTOS_DIR

# Documento de trámites de Tránsito de Girón
DOC_TRAMITES = "01_tramites_tarifas_giron.txt"


def _cargar_documento_texto(nombre_archivo: str) -> str:
    """Lee TXT directamente."""
    ruta = DOCUMENTOS_DIR / nombre_archivo
    if not ruta.exists():
        return ""
    try:
        return ruta.read_text(encoding="utf-8")
    except Exception:
        return ""


KB_TRAMITES = _cargar_documento_texto(DOC_TRAMITES)
if not KB_TRAMITES:
    KB_TRAMITES = (
        "Secretaría de Tránsito y Transporte de Girón (Santander).\n"
        "Horario: Lunes a Viernes de 7:30 a.m. a 12:00 m. y 1:30 p.m. a 5:00 p.m.\n"
        "Trámites principales: Traspaso de vehículos ($285.000 carro, $198.000 moto), "
        "expedición de licencia ($165.000 carro, $140.000 moto), renovación ($110.000), "
        "duplicados, levantamiento de prenda y certificados de tradición ($38.000).\n"
        "Marco legal: Resolución 12379 de 2012 y Ley 769 de 2002."
    )

DOMINIOS_SOPORTADOS = """
- 👋 Saludos, horarios de atención y orientación al ciudadano.
- 🚗 Traspaso de vehículos automotores y motocicletas (requisitos y tarifas).
- 🪪 Licencias de conducción (expedición, renovación, recategorización, duplicados).
- 💰 Liquidación de tarifas oficiales de Tránsito de Girón.
- 📋 Normatividad oficial de tránsito: Resolución 12379 de 2012 y Código Nacional de Tránsito.
- ⚠️ Información sobre paz y salvo en SIMIT, RUNT, RTM y SOAT.
"""


class QuestionClassification(BaseModel):
    greeting: str = Field(default="", description="Saludo o conversación de cortesía.")
    company: str = Field(default="", description="Horarios, sede, ubicación y atención institucional en Girón.")
    products: str = Field(default="", description="Trámites vehiculares, requisitos, tarifas y licencias.")
    other: str = Field(default="", description="Temas fuera del dominio de tránsito y transporte.")


class AgentState(TypedDict):
    input: str
    classification: QuestionClassification
    greeting_answer: str
    institutional_answer: str
    tramites_answer: str
    fallback_answer: str
    final_response: str


def supervisor_node(state: AgentState) -> dict:
    llm = crear_llm(temperature=0.0).with_structured_output(QuestionClassification)
    prompt = [
        SystemMessage(content="""Clasifica la consulta del ciudadano para la Secretaría de Tránsito de Girón:
- greeting: Saludos, agradecimientos o despedidas.
- company: Horarios, ubicación física, canales de atención o información institucional de Tránsito de Girón.
- products: Trámites específicos (traspaso, licencias, tarifas, SOAT, RTM, multas, duplicados).
- other: Consultas no relacionadas con tránsito, transporte o trámites vehiculares.
Extrae la pregunta o frase relevante para cada categoría o deja vacío."""),
        HumanMessage(content=state["input"])
    ]
    try:
        clasificacion = llm.invoke(prompt)
    except Exception:
        clasificacion = QuestionClassification(products=state["input"])
    return {"classification": clasificacion}


def greeting_worker(state: AgentState) -> dict:
    if not state["classification"].greeting:
        return {"greeting_answer": ""}
    llm = crear_llm(temperature=0.5)
    prompt = [
        SystemMessage(content="""Eres ChatTG, asistente virtual de la Secretaría de Tránsito y Transporte de San Juan de Girón.
Responde de forma muy cordial, amable y breve dando la bienvenida a los servicios de tránsito municipal."""),
        HumanMessage(content=state["classification"].greeting)
    ]
    try:
        resp = llm.invoke(prompt).content
    except Exception:
        resp = "¡Hola! Bienvenido a la Secretaría de Tránsito y Transporte de Girón. ¿En qué trámite vehicular te puedo orientar hoy?"
    return {"greeting_answer": str(resp)}


def institutional_worker(state: AgentState) -> dict:
    if not state["classification"].company:
        return {"institutional_answer": ""}
    llm = crear_llm(temperature=0.2)
    prompt = [
        SystemMessage(content=f"""Eres ChatTG, informando sobre la Secretaría de Tránsito de Girón (Santander).
Información institucional:
{KB_TRAMITES[:1500]}
Responde de forma clara y precisa sobre horarios, sede y canales de atención."""),
        HumanMessage(content=state["classification"].company)
    ]
    try:
        resp = llm.invoke(prompt).content
    except Exception:
        resp = "La Secretaría de Tránsito y Transporte de Girón atiende de Lunes a Viernes de 7:30 a.m. a 12:00 m. y de 1:30 p.m. a 5:00 p.m."
    return {"institutional_answer": str(resp)}


def tramites_worker(state: AgentState) -> dict:
    if not state["classification"].products:
        return {"tramites_answer": ""}
    llm = crear_llm(temperature=0.1)
    prompt = [
        SystemMessage(content=f"""Eres ChatTG, especialista en trámites de Tránsito de Girón y normativa nacional (Resolución 12379 de 2012).
Base oficial de trámites y tarifas:
{KB_TRAMITES}

Instrucciones:
- Sé riguroso y exacto con tarifas en COP y requisitos legales.
- Menciona siempre estar a paz y salvo en SIMIT y activo en RUNT cuando aplique.
- Si preguntan por traspaso, cita los requisitos del Artículo 12 de la Resolución 12379 de 2012."""),
        HumanMessage(content=state["classification"].products)
    ]
    try:
        resp = llm.invoke(prompt).content
    except Exception:
        resp = "Para trámites en Tránsito de Girón se requiere estar inscrito en el RUNT y a paz y salvo en el SIMIT. El traspaso cuesta $285.000 para carro y $198.000 para moto."
    return {"tramites_answer": str(resp)}


def fallback_worker(state: AgentState) -> dict:
    if not state["classification"].other:
        return {"fallback_answer": ""}
    return {
        "fallback_answer": f"Como asistente de la Secretaría de Tránsito de Girón, solo puedo orientarte sobre:\n{DOMINIOS_SOPORTADOS}\n¿Deseas consultar algún trámite vehicular o de licencias?"
    }


def aggregator_node(state: AgentState) -> dict:
    partes = [
        p for p in [
            state.get("greeting_answer", ""),
            state.get("institutional_answer", ""),
            state.get("tramites_answer", ""),
            state.get("fallback_answer", ""),
        ] if p and p.strip()
    ]
    if not partes:
        final = "En la Secretaría de Tránsito de Girón estamos listos para atenderte. ¿En qué trámite vehicular te puedo ayudar?"
    else:
        final = "\n\n".join(partes)
    return {"final_response": final}


def construir_grafo_atencion():
    builder = StateGraph(AgentState)
    builder.add_node("supervisor", supervisor_node)
    builder.add_node("greeting", greeting_worker)
    builder.add_node("institutional", institutional_worker)
    builder.add_node("tramites", tramites_worker)
    builder.add_node("fallback", fallback_worker)
    builder.add_node("aggregator", aggregator_node)

    builder.add_edge(START, "supervisor")
    builder.add_edge("supervisor", "greeting")
    builder.add_edge("greeting", "institutional")
    builder.add_edge("institutional", "tramites")
    builder.add_edge("tramites", "fallback")
    builder.add_edge("fallback", "aggregator")
    builder.add_edge("aggregator", END)

    return builder.compile()


_grafo_atencion = None


def invoke_customer_agent(pregunta: str) -> str:
    global _grafo_atencion
    if _grafo_atencion is None:
        _grafo_atencion = construir_grafo_atencion()
    resultado = _grafo_atencion.invoke({"input": pregunta})
    return resultado["final_response"]
