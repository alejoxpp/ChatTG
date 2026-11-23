"""Orquestación determinista Nivel 2 para el flujo conversacional del Proyecto GN.

Coordina las etapas del caso de uso (sanitizar, cargar memoria, clasificar,
recuperar evidencia, validar grounding y generar respuesta) dependiendo solo
de puertos del dominio para cumplir el principio de inversión de dependencias.
"""

import logging
from typing import Literal
from uuid import UUID

from app.domain.ports.llm_ports import AnswerGeneratorPort, QueryClassifierPort
from app.domain.ports.memory_port import SessionMemoryPort
from app.domain.ports.pii_sanitizer import PIISanitizerPort
from app.domain.ports.retriever_port import HybridRetrieverPort, RerankerPort
from app.domain.schemas.chat import AnswerContext, ChatRequest, ChatResponse

LOGGER = logging.getLogger(__name__)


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
            >>> service = ChatOrchestratorService(..., min_similarity=0.35, retrieval_limit=6)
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
        safe_message = self._sanitizer.sanitize(request.message)
        session_id = str(request.session_id)
        memory = await self._memory.load(session_id, request.tenant_id)
        classification = await self._classifier.classify(safe_message, memory)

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
        chunks = await self._retriever.retrieve(
            request.tenant_id, query, classification.tramite, self._retrieval_limit
        )
        grounded = await self._reranker.rerank(query, chunks, self._retrieval_limit)
        await self._memory.update_slots(session_id, request.tenant_id, classification.slots)

        if not grounded:
            answer = (
                "No encontré información oficial suficiente para responder. "
                "Le recomiendo confirmar el trámite con Tránsito de Girón."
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
            [chunk.source for chunk in grounded],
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
