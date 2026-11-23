"""core/transito_specs.py — Consultas directas de trámites, tarifas y requisitos de Tránsito de Girón.

Permite responder de forma precisa e inmediata sobre requisitos oficiales
(Resolución 12379 de 2012) y tarifas vigentes de la Secretaría de Tránsito
y Transporte de Girón (Santander).
"""

import re
import unicodedata
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
CATALOG_PATH = PROJECT_DIR / "data" / "documentos" / "01_tramites_tarifas_giron.txt"

# ════════════════════════════════════════════════════════════
#  TARIFAS OFICIALES TRÁNSITO DE GIRÓN (COP)
# ════════════════════════════════════════════════════════════
TARIFAS_GIRON = {
    "traspaso automovil": 285000,
    "traspaso carro": 285000,
    "traspaso camioneta": 285000,
    "traspaso campero": 285000,
    "traspaso moto": 198000,
    "traspaso motocicleta": 198000,
    "traspaso publico": 310000,
    "traspaso taxi": 310000,
    "traspaso bus": 310000,
    "traspaso maquinaria": 320000,
    "licencia expedicion carro": 165000,
    "licencia expedicion automovil": 165000,
    "licencia expedicion moto": 140000,
    "licencia renovacion": 110000,
    "licencia recategorizacion": 135000,
    "duplicado licencia": 95000,
    "duplicado tarjeta propiedad": 120000,
    "duplicado licencia transito": 120000,
    "levantamiento prenda": 135000,
    "inscripcion prenda": 135000,
    "cancelacion matricula": 85000,
    "certificado tradicion": 38000,
}

REQUISITOS_TRAMITES = {
    "traspaso": (
        "Requisitos oficiales para traspaso de vehículo en Tránsito de Girón "
        "(Resolución 12379 de 2012, Artículo 12):\n"
        "1. Formulario Único Nacional (FUN) debidamente diligenciado con firmas de comprador y vendedor.\n"
        "2. Contrato de compraventa o documento privado con improntas adheridas (motor y chasis) autenticado ante notario.\n"
        "3. Comprador y vendedor inscritos en el RUNT.\n"
        "4. SOAT vigente registrado en el RUNT.\n"
        "5. Revisión Técnico-Mecánica (RTM) vigente registrada en el RUNT.\n"
        "6. Paz y salvo por multas y comparendos de tránsito a nivel nacional en el SIMIT.\n"
        "7. Paz y salvo de impuesto vehicular departamental de rodamiento.\n"
        "8. Pago de retención en la fuente (1% sobre avalúo comercial del Ministerio de Transporte).\n"
        "9. Pago de los derechos de trámite ante Tránsito de Girón."
    ),
    "licencia": (
        "Requisitos oficiales para expedición o renovación de licencia de conducción "
        "(Resolución 12379 de 2012, Artículos 19 a 21):\n"
        "1. Documento de identidad original.\n"
        "2. Estar inscrito activamente en el RUNT.\n"
        "3. Certificado de aptitud física, mental y de coordinación motriz emitido por un CRC.\n"
        "4. Certificado de aptitud en conducción emitido por un CEA habilitado (para expedición por primera vez o recategorización).\n"
        "5. Estar a paz y salvo por multas de tránsito en el SIMIT.\n"
        "6. Pago de los derechos de trámite en Tránsito de Girón."
    ),
    "duplicado": (
        "Requisitos oficiales para duplicado de licencia de conducción o tarjeta de propiedad "
        "(Resolución 12379 de 2012, Artículo 24):\n"
        "1. Documento de identidad original.\n"
        "2. Formulario Único Nacional (FUN) solicitando el duplicado.\n"
        "3. Denuncia por pérdida o entrega del documento deteriorado.\n"
        "4. Inscripción activa en el RUNT y paz y salvo en el SIMIT.\n"
        "5. Pago de derechos de trámite."
    ),
    "prenda": (
        "Requisitos para levantamiento o inscripción de prenda "
        "(Resolución 12379 de 2012, Artículo 33):\n"
        "1. Formulario Único Nacional (FUN) firmado por propietario y acreedor prendario.\n"
        "2. Documento oficial de levantamiento o contrato de prenda otorgado por la entidad financiera.\n"
        "3. Paz y salvo en el SIMIT e impuestos al día.\n"
        "4. Pago de los derechos de trámite en Tránsito de Girón."
    ),
    "cancelacion": (
        "Requisitos para cancelación de matrícula vehicular "
        "(Resolución 12379 de 2012, Artículo 40):\n"
        "1. FUN diligenciado indicando la causal (chatarrización, pérdida total o hurto).\n"
        "2. Certificado de desintegración física o fallo judicial / denuncia de hurto.\n"
        "3. Entrega de placas y tarjeta de propiedad original (o denuncia por pérdida).\n"
        "4. Paz y salvo fiscal y contravencional (SIMIT).\n"
        "5. Pago de derechos de trámite."
    ),
}


def _normalizar(texto: str) -> str:
    """Quita tildes, caracteres diacríticos y pasa a minúsculas."""
    texto = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(caracter for caracter in texto if not unicodedata.combining(caracter))


def detectar_tramite(pregunta: str) -> str | None:
    """Detecta el tipo de trámite de tránsito consultado en la pregunta."""
    texto = _normalizar(pregunta)
    if "traspaso" in texto:
        return "traspaso"
    if any(p in texto for p in ("duplicado", "tarjeta de propiedad", "licencia de transito")):
        return "duplicado"
    if any(p in texto for p in ("licencia", "pase", "conduccion", "renovacion", "recategorizacion")):
        return "licencia"
    if any(p in texto for p in ("prenda", "pignoracion", "levantamiento de prenda", "embargo")):
        return "prenda"
    if any(p in texto for p in ("cancelacion", "chatarrizacion", "dar de baja", "baja de matricula")):
        return "cancelacion"
    if any(p in texto for p in ("certificado de tradicion", "tradicion y libertad")):
        return "certificado"
    if any(p in texto for p in ("soat", "tecnomecanica", "rtm", "revision tecnico")):
        return "soat_rtm"
    return None


def detectar_tipo_vehiculo(pregunta: str) -> str:
    """Detecta el tipo de vehículo mencionado (automovil, moto, publico, maquinaria)."""
    texto = _normalizar(pregunta)
    if any(p in texto for p in ("moto", "motocicleta", "ciclomotor", "motocarro")):
        return "moto"
    if any(p in texto for p in ("publico", "taxi", "bus", "buseta", "colectivo", "microbus")):
        return "publico"
    if any(p in texto for p in ("maquinaria", "agricola", "tractor")):
        return "maquinaria"
    return "automovil"


def responder_consulta_tarifa(pregunta: str) -> tuple[str, list[str]] | None:
    """Devuelve la tarifa oficial exacta de Tránsito de Girón si se consulta por costos."""
    texto = _normalizar(pregunta)
    palabras_costo = ("tarifa", "costo", "precio", "cuesta", "vale", "cobran", "derechos", "cuanto")
    if not any(p in texto for p in palabras_costo):
        return None

    tramite = detectar_tramite(pregunta)
    vehiculo = detectar_tipo_vehiculo(pregunta)
    fuente = ["01_tramites_tarifas_giron.txt (Tránsito de Girón)"]

    if tramite == "traspaso":
        if vehiculo == "moto":
            return (
                "La tarifa oficial de traspaso para motocicleta en Tránsito de Girón es de $198.000 COP.",
                fuente,
            )
        elif vehiculo == "publico":
            return (
                "La tarifa oficial de traspaso para servicio público en Tránsito de Girón es de $310.000 COP.",
                fuente,
            )
        elif vehiculo == "maquinaria":
            return (
                "La tarifa de traspaso para maquinaria agrícola o de construcción en Girón es de $320.000 COP.",
                fuente,
            )
        else:
            return (
                "La tarifa oficial de traspaso para automóvil o particular en Tránsito de Girón es de $285.000 COP.",
                fuente,
            )

    if tramite == "licencia":
        if "renov" in texto:
            return (
                "La renovación de la licencia de conducción en Tránsito de Girón cuesta $110.000 COP.",
                fuente,
            )
        if "recategoriz" in texto:
            return (
                "La recategorización de la licencia de conducción en Tránsito de Girón cuesta $135.000 COP.",
                fuente,
            )
        if vehiculo == "moto":
            return (
                "La expedición de licencia de conducción para motocicleta (A1/A2) en Girón cuesta $140.000 COP.",
                fuente,
            )
        return (
            "La expedición de licencia de conducción para automóvil (B1/C1) en Girón cuesta $165.000 COP.",
            fuente,
        )

    if tramite == "duplicado":
        if "licencia" in texto:
            return (
                "El duplicado de la licencia de conducción en Tránsito de Girón cuesta $95.000 COP.",
                fuente,
            )
        return (
            "El duplicado de la licencia de tránsito (tarjeta de propiedad) en Tránsito de Girón cuesta $120.000 COP.",
            fuente,
        )

    if tramite == "prenda":
        return (
            "El trámite de levantamiento o inscripción de prenda en Tránsito de Girón cuesta $135.000 COP.",
            fuente,
        )

    if tramite == "cancelacion":
        return (
            "La cancelación de matrícula vehicular en Tránsito de Girón cuesta $85.000 COP.",
            fuente,
        )

    if tramite == "certificado":
        return (
            "El certificado de tradición y libertad vehicular en Tránsito de Girón cuesta $38.000 COP.",
            fuente,
        )

    return None


def responder_consulta_requisitos(pregunta: str) -> tuple[str, list[str]] | None:
    """Devuelve los requisitos oficiales según la Resolución 12379 de 2012."""
    texto = _normalizar(pregunta)
    palabras_req = ("requisito", "necesit", "documento", "papel", "exig", "que piden", "como tramit", "pasos")
    if not any(p in texto for p in palabras_req):
        return None

    tramite = detectar_tramite(pregunta)
    if not tramite or tramite not in REQUISITOS_TRAMITES:
        return None

    fuente = [
        "Resolución 12379 de 2012 (Ministerio de Transporte)",
        "01_tramites_tarifas_giron.txt",
    ]
    return REQUISITOS_TRAMITES[tramite], fuente


def responder_consulta_tramite(pregunta: str) -> tuple[str, list[str]] | None:
    """Responde consultas directas combinando tarifas o requisitos si hay coincidencia exacta."""
    tarifa_resp = responder_consulta_tarifa(pregunta)
    if tarifa_resp:
        return tarifa_resp
    req_resp = responder_consulta_requisitos(pregunta)
    if req_resp:
        return req_resp
    return None
