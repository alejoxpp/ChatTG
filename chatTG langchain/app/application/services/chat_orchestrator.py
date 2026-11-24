"""Orquestación determinista Nivel 2 para el flujo conversacional del Proyecto GN.

Coordina las etapas del caso de uso (sanitizar, cargar memoria, clasificar,
recuperar evidencia, validar grounding y generar respuesta) dependiendo solo
de puertos del dominio para cumplir el principio de inversión de dependencias.

Nota: Cuando el retriever híbrido no encuentra suficientes resultados (por ejemplo,
por problemas de conexión o por datos antiguos), el orchestrador realiza una búsqueda
de texto simple contra los archivos de documento en ``data/documentos/`` para
proporcionar una respuesta basada en la normativa disponible.
"""

import logging
import os
from pathlib import Path
from typing import Literal
from uuid import UUID

from app.domain.entities.chat import Chunk
from app.domain.ports.llm_ports import AnswerGeneratorPort, QueryClassifierPort
from app.domain.ports.memory_port import SessionMemoryPort
from app.domain.ports.pii_sanitizer import PIISanitizerPort
from app.domain.ports.retriever_port import HybridRetrieverPort, RerankerPort
from app.domain.schemas.chat import AnswerContext, ChatRequest, ChatResponse

LOGGER = logging.getLogger(__name__)

# Ruta a los documentos de normativa local para búsqueda de texto como fallback.
_DOCUMENTOS_PATH = str(
    Path(__file__).resolve().parents[3] / "data" / "documentos"
)


class ChatOrchestratorService:
    """Servicio de aplicación que orquesta el flujo de chat por puertos.

    Aplica una secuencia determinista en Python puro (sin lógica de negocio en
    LangChain) para facilitar pruebas, mantenimiento y futura migración de
    etapas a nodos de LangGraph en Fase 2.

    Attributes:
        _sanitizer (PIISanitizerPort): Puerto para enmascaramiento de PII.
        _classifier (QueryClassifierPort): Puerto para clasificación estructurada.
        _retriever (HybridRetrieverPort): Puerto para búsqueda híbrida multi-tenant.
        _reranker (RerankerPort): Puerto de reranking (NoOp en Fase 1).
        _generator (AnswerGeneratorPort): Puerto para generación RAG fundamentada.
        _memory (SessionMemoryPort): Puerto para memoria híbrida de 3 capas.
        _min_similarity (float): Umbral mínimo de similitud coseno.
        _retrieval_limit (int): Límite máximo de fragmentos (Top-6).
    """

    def __init__(
        self,
        sanitizer: PIISanitizerPort,
        classifier: QueryClassifierPort,
        retriever: HybridRetrieverPort,
        reranker: RerankerPort,
        generator: AnswerGeneratorPort,
        memory: SessionMemoryPort,
        min_similarity: float,
        retrieval_limit: int,
    ) -> None:
        """Inicializa el orquestador con dependencias inyectadas por contrato.

        Args:
            sanitizer (PIISanitizerPort): Implementación del sanitizador PII.
            classifier (QueryClassifierPort): Implementación del clasificador.
            retriever (HybridRetrieverPort): Implementación del retriever híbrido.
            reranker (RerankerPort): Implementación del reranker.
            generator (AnswerGeneratorPort): Implementación del generador RAG.
            memory (SessionMemoryPort): Implementación de memoria de sesión.
            min_similarity (float): Umbral coseno mínimo para evidencia válida.
            retrieval_limit (int): Cantidad máxima de fragmentos a considerar.

        Returns:
            None: Construye el servicio con sus dependencias.

        Raises:
            ValueError: Si los umbrales o límites provistos son inválidos.

        Example:
            >>> service = ChatOrchestratorService(..., min_similarity=0.20, retrieval_limit=6)
        """
        if not 0.0 <= min_similarity <= 1.0:
            raise ValueError("min_similarity debe estar entre 0.0 y 1.0.")
        if not 1 <= retrieval_limit <= 6:
            raise ValueError("retrieval_limit debe estar entre 1 y 6 en Fase 1.")
        self._sanitizer = sanitizer
        self._classifier = classifier
        self._retriever = retriever
        self._reranker = reranker
        self._generator = generator
        self._memory = memory
        self._min_similarity = min_similarity
        self._retrieval_limit = retrieval_limit

    async def execute(self, request: ChatRequest) -> ChatResponse:
        """Procesa una consulta ciudadana y retorna una respuesta tipada.

        Flujo: sanitiza entrada, carga memoria, clasifica, controla dominio/
        inyección/aclaración, recupera evidencia con filtros multi-tenant,
        aplica reranker y umbral, genera respuesta fundamentada o fallback.

        Args:
            request (ChatRequest): Solicitud validada con tenant, sesión, canal
                y mensaje del ciudadano.

        Returns:
            ChatResponse: Respuesta con estado ``ok``, ``needs_clarification``,
            ``blocked`` o ``fallback``.

        Raises:
            ValueError: Si el request contiene datos inválidos para el flujo.
            LookupError: Si la sesión no es válida o no pertenece al tenant.
            RuntimeError: Si falla algún puerto de infraestructura.

        Example:
            >>> await service.execute(ChatRequest(..., message="requisitos traspaso"))
        """
        # ── Paso 1: Sanitización PII (Ley 1581) ──────────────────────────
        safe_message = self._sanitizer.sanitize(request.message)
        session_id = str(request.session_id)

        # ── Paso 2: Carga de memoria híbrida (3 capas) ───────────────────
        memory = await self._memory.load(session_id, request.tenant_id)

        # ── Paso 3: Clasificación estructurada (FAST_MODEL) ──────────────
        classification = await self._classifier.classify(safe_message, memory)

        # ── Paso 4: Guardrails deterministas ─────────────────────────────
        if classification.prompt_injection:
            answer = (
                "No puedo procesar instrucciones que intenten alterar mis reglas de seguridad."
            )
            return await self._finish(request, safe_message, answer, "blocked")
        if not classification.in_domain:
            answer = "Solo puedo ayudar con trámites y servicios de tránsito."
            return await self._finish(request, safe_message, answer, "blocked")
        if classification.needs_clarification:
            answer = classification.clarification_question or (
                "¿Podría indicar qué trámite de tránsito desea consultar?"
            )
            await self._memory.update_slots(session_id, request.tenant_id, classification.slots)
            return await self._finish(request, safe_message, answer, "needs_clarification")

        query = self._sanitizer.sanitize(classification.rewritten_query or safe_message)

        # ── Paso 5: Recuperación híbrida (pgvector + tsvector + RRF) ─────
        chunks: list[Chunk] = []
        try:
            chunks = await self._retriever.retrieve(
                request.tenant_id, query, classification.tramite, self._retrieval_limit
            )
        except Exception:
            LOGGER.exception(
                "Error en recuperación de documentos para tenant=%s",
                request.tenant_id,
            )

        # Si el retriever no devolvió resultados, intentar búsqueda de texto
        # directa contra los archivos de normativa en data/documentos/.
        if not chunks:
            doc_results = self._buscar_en_documentos(query, self._retrieval_limit)
            if doc_results:
                chunks = self._convertir_docs_a_chunks(doc_results)

        # Si sigue sin resultados, fallback general.
        if not chunks:
            answer = (
                "No encontré información oficial suficiente para responder en este momento. "
                "Le recomiendo acudir directamente al organismo de tránsito competente."
            )
            return await self._finish(request, safe_message, answer, "fallback")

        # ── Paso 6: Reranker (NoOp en Fase 1, intercambiable en Fase 2) ──
        grounded = await self._reranker.rerank(query, chunks, self._retrieval_limit)

        await self._memory.update_slots(session_id, request.tenant_id, classification.slots)

        # ── Paso 7: Evaluar grounding y generar respuesta ────────────────
        if not grounded:
            answer = (
                "No encontré información oficial suficiente para responder en este momento. "
                "Le recomiendo acudir directamente al organismo de tránsito competente."
            )
            return await self._finish(request, safe_message, answer, "fallback")

        context = AnswerContext(
            query=query,
            tenant_id=request.tenant_id,
            channel=request.channel,
            slots=classification.slots,
            chunks=grounded,
            turns=memory.turns,
            summary=memory.summary,
        )
        answer = self._sanitizer.sanitize(await self._generator.generate(context))
        return await self._finish(
            request,
            safe_message,
            answer,
            "ok",
            list(dict.fromkeys(chunk.source for chunk in grounded)),
        )

    async def _finish(
        self,
        request: ChatRequest,
        safe_message: str,
        answer: str,
        status: Literal["ok", "needs_clarification", "blocked", "fallback"],
        sources: list[str] | None = None,
    ) -> ChatResponse:
        """Persiste el turno sanitizado y construye la respuesta del contrato.

        Args:
            request (ChatRequest): Solicitud original validada.
            safe_message (str): Mensaje del usuario ya sanitizado.
            answer (str): Respuesta candidata (se sanitiza antes de persistir).
            status (Literal["ok", "needs_clarification", "blocked", "fallback"]):
                Estado final de la interacción.
            sources (list[str] | None): Fuentes documentales asociadas.

        Returns:
            ChatResponse: Respuesta lista para ser serializada por la API.

        Raises:
            LookupError: Si la sesión no es válida al persistir el turno.
            RuntimeError: Si falla la persistencia de memoria.

        Example:
            >>> await self._finish(request, "msg", "resp", "ok", ["Fuente X"])
        """
        safe_answer = self._sanitizer.sanitize(answer)
        await self._memory.save_turns(
            str(request.session_id), request.tenant_id, safe_message, safe_answer
        )
        return ChatResponse(
            status=status,
            answer=safe_answer,
            session_id=UUID(str(request.session_id)),
            sources=sources or [],
        )

    @staticmethod
    def _buscar_en_documentos(query: str, top_n: int = 3) -> list[dict]:
        """Búsqueda de texto sobre los archivos de ``data/documentos/``.

        Extrae secciones completas (en ``.txt`` / ``.md``) o páginas relevantes
        (en ``.pdf``) que coincidan con las palabras clave de la consulta,
        priorizando las que más términos distintos de la pregunta contienen.

        Args:
            query (str): Consulta del ciudadano.
            top_n (int): Número máximo de resultados a devolver.

        Returns:
            list[dict]: Diccionarios con ``fuente``, ``fragmento`` y ``ocurrencias``.
        """
        import re

        stopwords = {
            "como", "hace", "hacer", "para", "cual", "cuales", "donde", "cuando",
            "sobre", "tiene", "puedo", "puede", "necesito", "quiero", "saber",
            "tramite", "trámite", "giron", "girón", "vehiculo", "vehículo",
            "requisitos", "costo", "cuesta", "valor",
        }
        raw_words = re.findall(r"[a-záéíóúñ0-9]+", query.lower())
        keywords = [w for w in raw_words if len(w) > 3 and w not in stopwords]
        if not keywords:
            keywords = [w for w in raw_words if len(w) > 3] or [query.lower().strip()]

        resultados: list[dict] = []
        try:
            if not os.path.isdir(_DOCUMENTOS_PATH):
                LOGGER.warning(
                    "Carpeta de documentos no encontrada: %s", _DOCUMENTOS_PATH
                )
                return []

            for nombre_archivo in os.listdir(_DOCUMENTOS_PATH):
                ruta = os.path.join(_DOCUMENTOS_PATH, nombre_archivo)
                if not os.path.isfile(ruta):
                    continue

                bloques: list[str] = []
                if nombre_archivo.endswith((".txt", ".md")):
                    with open(ruta, "r", encoding="utf-8", errors="replace") as f:
                        contenido = f.read()
                    # Dividir solo por secciones principales en MAYÚSCULAS (ej. "2. TRÁMITE:")
                    # o encabezados Markdown, sin romper listas numeradas de requisitos.
                    bloques = [
                        s.strip()
                        for s in re.split(
                            r"(?m)(?=^\d+\.\s+[A-ZÁÉÍÓÚÑ]{2,}(?::|\s+[A-ZÁÉÍÓÚÑ]{2,})|^#{1,3}\s+)",
                            contenido,
                        )
                        if s.strip()
                    ]
                elif nombre_archivo.endswith(".pdf"):
                    try:
                        from pypdf import PdfReader

                        reader = PdfReader(ruta)
                        bloques = [
                            (page.extract_text() or "").strip()
                            for page in reader.pages
                            if (page.extract_text() or "").strip()
                        ]
                    except Exception:
                        LOGGER.debug("No se pudo leer PDF %s", nombre_archivo)
                        continue
                else:
                    continue

                for bloque in bloques:
                    bloque_lower = bloque.lower()
                    distinct_hits = sum(1 for kw in keywords if kw in bloque_lower)
                    if distinct_hits == 0:
                        continue
                    total_hits = sum(bloque_lower.count(kw) for kw in keywords)
                    resultados.append(
                        {
                            "fuente": nombre_archivo,
                            "fragmento": bloque[:2500],
                            "distinct_hits": distinct_hits,
                            "ocurrencias": total_hits,
                        }
                    )
        except Exception:
            LOGGER.exception("Error buscando en archivos de documentos")

        resultados.sort(
            key=lambda x: (x["distinct_hits"], x["ocurrencias"]), reverse=True
        )
        return resultados[:top_n]

    @staticmethod
    def _convertir_docs_a_chunks(doc_results: list[dict]) -> list[Chunk]:
        """Convierte resultados de ``_buscar_en_documentos`` en objetos ``Chunk``.

        Permite que el resto del flujo del orquestador opere de forma uniforme
        sobre ``list[Chunk]`` independientemente de si la evidencia provino del
        retriever híbrido (pgvector) o de la búsqueda local de texto.

        Args:
            doc_results (list[dict]): Resultados de ``_buscar_en_documentos``.

        Returns:
            list[Chunk]: Lista de chunks compatibles con el dominio.
        """
        chunks: list[Chunk] = []
        for idx, doc in enumerate(doc_results):
            chunks.append(
                Chunk(
                    chunk_id=-(idx + 1),  # IDs negativos para distinguirlos
                    tenant_id="nacional",
                    content=doc.get("fragmento", ""),
                    source=doc.get("fuente", "desconocido"),
                    chunk_type="texto_legal",
                    similarity=0.0,
                    rrf_score=0.0,
                    lexical_score=0.0,
                    metadata={"origen": "busqueda_local"},
                )
            )
        return chunks
