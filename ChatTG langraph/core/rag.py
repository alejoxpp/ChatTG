"""core/rag.py — Motor de RAG para ChatTG (Tránsito de Girón).

Lee los documentos oficiales en data/documentos/ (TXT y PDF de respaldo,
incluyendo la Resolución 12379 de 2012) y responde preguntas basándose en
su contenido mediante búsqueda híbrida por coincidencia de términos clave
y fragmentos de contexto.
"""

import os
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document

PROJECT_DIR = Path(__file__).resolve().parents[1]
DOCUMENTOS_DIR = Path(os.getenv("DOCUMENTOS_DIR", "data/documentos"))
if not DOCUMENTOS_DIR.is_absolute():
    DOCUMENTOS_DIR = PROJECT_DIR / DOCUMENTOS_DIR
TAMANO_FRAGMENTO = int(os.getenv("TAMANO_FRAGMENTO", "900"))
SUPERPOSICION_FRAGMENTO = int(os.getenv("SUPERPOSICION_FRAGMENTO", "120"))
K_FRAGMENTOS = int(os.getenv("K_FRAGMENTOS", "4"))

STOPWORDS_ES = {
    "de", "la", "el", "los", "las", "en", "y", "a", "que", "es", "un",
    "una", "unos", "unas", "para", "con", "por", "su", "sus", "se", "del",
    "al", "lo", "como", "mas", "pero", "le", "ya", "o", "fue", "fueron",
    "ha", "han", "si", "no", "sin", "sobre", "entre", "cuando", "muy",
    "este", "esta", "estos", "estas", "eso", "esa", "ese", "quien",
    "quienes", "cual", "cuales", "donde", "tu", "te", "me", "mi", "yo",
    "nos", "les", "que", "cómo", "dónde", "cuánto", "cuánta", "tiene",
}


def normalizar(texto: str) -> str:
    """Quita tildes, puntuación y pasa a minúsculas."""
    texto = texto.lower()
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = "".join(c if c.isalnum() or c.isspace() else " " for c in texto)
    return texto


STOPWORDS_NORMALIZADAS = {normalizar(palabra) for palabra in STOPWORDS_ES}
ALIASES_BUSQUEDA = {
    "traspasos": "traspaso",
    "compraventa": "traspaso",
    "pase": "licencia",
    "pases": "licencia",
    "licencias": "licencia",
    "multa": "comparendo",
    "multas": "comparendo",
    "soat": "soat",
    "tecnomecanica": "rtm",
    "motos": "motocicleta",
    "moto": "motocicleta",
    "carro": "automovil",
    "carros": "automovil",
    "costo": "tarifa",
    "costos": "tarifa",
    "precio": "tarifa",
    "precios": "tarifa",
    "requisito": "requisitos",
    "papeles": "requisitos",
    "documentos": "requisitos",
}


def palabras_clave(texto: str) -> set[str]:
    """Extrae palabras clave normalizadas y con aliases de búsqueda."""
    palabras = {
        ALIASES_BUSQUEDA.get(palabra, palabra)
        for palabra in normalizar(texto).split()
        if palabra not in STOPWORDS_NORMALIZADAS and len(palabra) > 1
    }
    return palabras


def _cargar_txt() -> list[Document]:
    """Carga archivos .txt de la carpeta de documentos."""
    documentos = []
    for ruta in sorted(DOCUMENTOS_DIR.glob("*.txt")):
        try:
            texto = ruta.read_text(encoding="utf-8")
            documentos.append(Document(
                page_content=texto,
                metadata={"source": str(ruta), "page": 0},
            ))
        except Exception as e:
            print(f"Error cargando {ruta}: {e}")
    return documentos


def _cargar_pdfs() -> list[Document]:
    """Carga archivos .pdf de la carpeta de documentos."""
    documentos = []
    for ruta in sorted(DOCUMENTOS_DIR.glob("*.pdf")):
        try:
            documentos.extend(PyPDFLoader(str(ruta)).load())
        except Exception as e:
            print(f"Error cargando PDF {ruta}: {e}")
    return documentos


class MotorRAG:
    """Motor de búsqueda y recuperación sobre documentos de tránsito."""

    def __init__(self):
        docs_txt = _cargar_txt()
        docs_pdf = _cargar_pdfs()
        todos_docs = docs_txt + docs_pdf

        splitter = RecursiveCharacterTextSplitter(
            chunk_size=TAMANO_FRAGMENTO,
            chunk_overlap=SUPERPOSICION_FRAGMENTO,
        )
        self.fragmentos = splitter.split_documents(todos_docs) if todos_docs else []
        self.documentos_completos = todos_docs
        print(f"✅ MotorRAG listo — {len(self.fragmentos)} fragmentos indexados de tránsito")

    def buscar(self, pregunta: str, k: int = K_FRAGMENTOS) -> tuple[str, list[str]]:
        """Busca fragmentos relevantes para una consulta de tránsito."""
        if not self.fragmentos:
            return "", []

        keywords = palabras_clave(pregunta)
        if not keywords:
            return "", []

        puntuados = []
        for doc in self.fragmentos:
            contenido_norm = normalizar(doc.page_content)
            score = sum(1 for kw in keywords if kw in contenido_norm)
            if score > 0:
                puntuados.append((score, doc))

        puntuados.sort(key=lambda x: x[0], reverse=True)
        top_docs = [doc for _, doc in puntuados[:k]]

        if not top_docs:
            return "", []

        texto = "\n\n---\n\n".join(doc.page_content for doc in top_docs)
        fuentes = list({
            f"{Path(doc.metadata.get('source', '')).name} (pág. {doc.metadata.get('page', 0)})"
            for doc in top_docs
        })

        return texto, fuentes


_motor_singleton = None


def obtener_motor() -> MotorRAG:
    """Retorna la instancia única del motor RAG."""
    global _motor_singleton
    if _motor_singleton is None:
        _motor_singleton = MotorRAG()
    return _motor_singleton
