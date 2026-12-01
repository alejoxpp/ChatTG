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
import time
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

from app.domain.entities.chat import Chunk
from app.domain.ports.llm_ports import AnswerGeneratorPort, QueryClassifierPort
from app.domain.ports.memory_port import SessionMemoryPort
from app.domain.ports.pii_sanitizer import PIISanitizerPort
from app.domain.ports.retriever_port import HybridRetrieverPort, RerankerPort
from app.domain.schemas.chat import (
    AnswerContext,
    ChatRequest,
    ChatResponse,
    normalize_vehicle_class_value,
)
from app.domain.services.intent_heuristics import (
    detect_tramite_deterministic,
    detect_user_sentiment_tone,
    is_short_vehicle_followup,
)
from app.domain.services.jurisdiction_guard import (
    detect_external_jurisdictions,
    detect_vehicle_class_deterministic,
    filter_external_jurisdictions,
    has_price_intent_keywords,
    mentions_active_tenant,
)
from app.domain.services.voice_profile import (
    detect_conversational_signals,
    get_voice_profile,
)
from app.domain.services.prompt_injection_guard import PromptInjectionGuard
from app.infrastructure.ai.output_formatter import clean_chat_output, extract_fallback_signal
from app.infrastructure.security.regex_pii_sanitizer import strip_pii_tags_for_llm

LOGGER = logging.getLogger(__name__)

CLASS_DEPENDENT_TARIFF_TRAMITES: frozenset[str] = frozenset(
    {
        "traspaso",
        "matricula",
        "cancelacion_matricula",
        "rematricula",
        "duplicado",
        "cambio_caracteristicas",
        "traslado_radicado",
    }
)

# Ruta a los documentos limpios oficiales para búsqueda de texto como fallback.
_DOCUMENTOS_PATH = str(
    Path(__file__).resolve().parents[3] / "data" / "processed"
)

# Mapeo de nombres técnicos de archivo a títulos oficiales legibles para trazabilidad.
_SOURCE_DISPLAY_NAMES: dict[str, str] = {
    "01_tramites_tarifas_giron.txt": "Trámites y Tarifas de Girón",
    "Resolucion_12379_2012.pdf": "Resolución 12379 de 2012",
    "tarifas_giron_limpio.md": "Tarifario Oficial de Tránsito de Girón",
    "reporte_tarifas.pdf": "Tarifario Oficial de Tránsito de Girón",
    "res_20233040017145_limpio.md": "Resolución 20233040017145 de 2023",
    "20233040017145.pdf": "Resolución 20233040017145 de 2023",
}


def _normalize_source_name(source: str) -> str:
    """Convierte un nombre técnico de archivo en un título oficial legible sin extensiones."""
    cleaned = source.strip()
    if cleaned in _SOURCE_DISPLAY_NAMES:
        return _SOURCE_DISPLAY_NAMES[cleaned]
    base = Path(cleaned).name
    if base in _SOURCE_DISPLAY_NAMES:
        return _SOURCE_DISPLAY_NAMES[base]
    stem = Path(base).stem if base.lower().endswith((".txt", ".pdf", ".md")) else base
    return stem.replace("_", " ").strip() or "Normativa oficial de tránsito"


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
        prompt_guard: PromptInjectionGuard | None = None,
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
        self._prompt_guard = prompt_guard or PromptInjectionGuard()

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
        t0_total = time.perf_counter()
        voice = get_voice_profile(request.tenant_id)
        # ── Paso 1: Sanitización PII (Ley 1581) ──────────────────────────
        safe_message = self._sanitizer.sanitize(request.message)
        pii_masked = safe_message != request.message
        session_id = str(request.session_id)

        # ── Paso 1.5: Barrera 1 determinista anti-inyección (< 5 ms) ─────
        guard_result = self._prompt_guard.inspect(safe_message)
        if guard_result.is_injection:
            LOGGER.warning(
                "Prompt injection bloqueado en Barrera 1",
                extra={"rule_id": guard_result.rule_id, "tenant_id": request.tenant_id},
            )
            await self._memory.load(session_id, request.tenant_id)
            return await self._finish(
                request,
                safe_message,
                voice.blocked_injection_msg,
                "blocked",
                [],
                pii_masked=pii_masked,
            )

        llm_safe_message = strip_pii_tags_for_llm(safe_message)

        # ── Paso 2: Carga de memoria híbrida (3 capas) ───────────────────
        memory = await self._memory.load(session_id, request.tenant_id)

        # ── Paso 3: Clasificación estructurada (FAST_MODEL) ──────────────
        t0_classify = time.perf_counter()
        classification = await self._classifier.classify(llm_safe_message, memory)
        t_classify_ms = round((time.perf_counter() - t0_classify) * 1000, 1)

        # ── Paso 4: Guardrails deterministas ─────────────────────────────
        if classification.prompt_injection:
            LOGGER.info(
                "Etapa chat tenant=%s t_classify_ms=%.1f status=blocked reason=prompt_injection",
                request.tenant_id,
                t_classify_ms,
            )
            return await self._finish(
                request, safe_message, voice.blocked_classifier_msg, "blocked"
            )
        if not classification.in_domain:
            LOGGER.info(
                "Etapa chat tenant=%s t_classify_ms=%.1f status=blocked reason=out_of_domain",
                request.tenant_id,
                t_classify_ms,
            )
            return await self._finish(
                request, safe_message, voice.out_of_domain_msg, "blocked"
            )
        merged_jurisdictions = detect_external_jurisdictions(
            safe_message, request.tenant_id
        )
        if classification.external_jurisdictions:
            safe_lower = safe_message.lower()
            for j in filter_external_jurisdictions(
                classification.external_jurisdictions, request.tenant_id
            ):
                if j.lower() in safe_lower and j not in merged_jurisdictions:
                    merged_jurisdictions.append(j)
            merged_jurisdictions.sort()
        effective_asks_for_price = (
            classification.asks_for_price or has_price_intent_keywords(llm_safe_message)
        )
        has_active_tenant_mention = mentions_active_tenant(safe_message, request.tenant_id)
        if (
            merged_jurisdictions
            and effective_asks_for_price
            and not classification.asks_for_requirements
            and not has_active_tenant_mention
        ):
            total_s = round(time.perf_counter() - t0_total, 2)
            LOGGER.info(
                "Etapa chat tenant=%s total_s=%.2f external_jurisdictions=%s "
                "short_circuit_reason=external_jurisdiction_tariff status=fallback",
                request.tenant_id,
                total_s,
                merged_jurisdictions,
            )
            joined_places = (
                merged_jurisdictions[0]
                if len(merged_jurisdictions) == 1
                else " ni en ".join(
                    [", ".join(merged_jurisdictions[:-1]), merged_jurisdictions[-1]]
                )
            )
            tenant_display = (
                "Tránsito de Girón" if request.tenant_id == "giron" else request.tenant_id
            )
            fallback_msg = (
                f"En este momento solo cuento con las tarifas oficiales de {tenant_display}, "
                f"por lo que no puedo confirmarle el costo en {joined_places}. "
                "Le recomiendo consultar directamente con el organismo de tránsito de esa "
                "ciudad o departamento. Si desea revisar los requisitos nacionales del trámite "
                "o conocer la tarifa vigente en Girón, con gusto le ayudo."
            )
            return await self._finish(
                request, safe_message, fallback_msg, "fallback", []
            )

        det_tramite, det_sub_intent = detect_tramite_deterministic(llm_safe_message)
        short_followup = bool(
            memory.extracted_slots.get("tramite")
        ) and is_short_vehicle_followup(llm_safe_message)
        deterministic_vehicle = detect_vehicle_class_deterministic(llm_safe_message)

        if short_followup:
            effective_topic_changed = False
            effective_tramite: str | None = str(memory.extracted_slots["tramite"])
            effective_asks_for_price = bool(
                memory.extracted_slots.get("asks_for_price", True)
            )
            effective_asks_for_requirements = False
            effective_tipo_vehiculo = deterministic_vehicle
            effective_response_style = "follow_up"
        else:
            effective_topic_changed = bool(classification.topic_changed)
            if det_tramite and (
                classification.tramite in (None, "general_runt")
                or (det_tramite == "traspaso" and det_sub_intent == "sucesion")
            ):
                effective_tramite = det_tramite
            else:
                effective_tramite = classification.tramite or (
                    None
                    if effective_topic_changed
                    else memory.extracted_slots.get("tramite")
                )
            effective_asks_for_requirements = classification.asks_for_requirements
            effective_tipo_vehiculo = (
                classification.tipo_vehiculo
                or normalize_vehicle_class_value(classification.slots.get("tipo_vehiculo"))
                or deterministic_vehicle
                or (
                    None
                    if effective_topic_changed
                    else normalize_vehicle_class_value(
                        memory.extracted_slots.get("tipo_vehiculo")
                    )
                )
            )
            effective_response_style = (
                "requirements_and_tariff"
                if (effective_asks_for_price and effective_asks_for_requirements)
                else classification.response_style
            )

        t04_needs_vehicle_clarification = (
            effective_asks_for_price
            and effective_asks_for_requirements
            and effective_tramite in CLASS_DEPENDENT_TARIFF_TRAMITES
            and effective_tipo_vehiculo is None
        )

        # Cortocircuito M-01 Turno 1: pregunta solo costo sin clase vehicular.
        if (
            effective_asks_for_price
            and not effective_asks_for_requirements
            and effective_tramite in CLASS_DEPENDENT_TARIFF_TRAMITES
            and effective_tipo_vehiculo is None
        ):
            LOGGER.info(
                "Etapa chat tenant=%s t_classify_ms=%.1f tramite=%s "
                "status=needs_clarification reason=missing_vehicle_class",
                request.tenant_id,
                t_classify_ms,
                effective_tramite,
            )
            await self._memory.update_slots(
                session_id,
                request.tenant_id,
                {
                    "tramite": effective_tramite,
                    "asks_for_price": effective_asks_for_price,
                },
            )
            return await self._finish(
                request,
                safe_message,
                voice.m01_vehicle_clarification_msg,
                "needs_clarification",
                [],
            )

        if (
            not short_followup
            and classification.needs_clarification
            and not t04_needs_vehicle_clarification
        ):
            LOGGER.info(
                "Etapa chat tenant=%s t_classify_ms=%.1f tramite=%s status=needs_clarification",
                request.tenant_id,
                t_classify_ms,
                effective_tramite,
            )
            answer = classification.clarification_question or voice.clarification_default_msg
            slot_payload = dict(classification.slots)
            if effective_tramite:
                slot_payload["tramite"] = effective_tramite
            await self._memory.update_slots(session_id, request.tenant_id, slot_payload)
            return await self._finish(
                request, safe_message, answer, "needs_clarification", []
            )

        if short_followup:
            tramite_label = (effective_tramite or "").replace("_", " ")
            query = (
                f"valor tarifa {tramite_label} para {llm_safe_message} "
                f"{effective_tipo_vehiculo or ''} en {request.tenant_id}"
            ).strip()
        else:
            query = strip_pii_tags_for_llm(
                self._sanitizer.sanitize(classification.rewritten_query or llm_safe_message)
            )
            if det_sub_intent == "sucesion" and "5.3.2.8" not in query:
                query = f"{query} traspaso por sucesión artículo 5.3.2.8".strip()
            elif det_sub_intent == "combustible" and "5.3.7.1" not in query:
                query = f"{query} cambio de combustible gas natural artículo 5.3.7.1".strip()
            elif det_sub_intent == "levantamiento" and "5.3.13" not in query:
                query = f"{query} levantamiento de prenda gravamen artículo 5.3.13.1".strip()
            elif (
                effective_tramite
                and effective_tramite not in query.lower()
                and effective_tipo_vehiculo is not None
            ):
                query = f"{effective_tramite} {effective_tipo_vehiculo} {query}".strip()

        if merged_jurisdictions and not has_active_tenant_mention:
            include_tariffs = False
        else:
            include_tariffs = effective_asks_for_price or bool(
                effective_tipo_vehiculo
                and effective_tramite in CLASS_DEPENDENT_TARIFF_TRAMITES
                and not effective_topic_changed
                and memory.turns
            )

        # ── Paso 5: Recuperación híbrida (pgvector + tsvector + RRF) ─────
        t0_retrieve = time.perf_counter()
        chunks: list[Chunk] = []
        retrieval_source = "pgvector"
        try:
            retrieve_kwargs: dict[str, Any] = {
                "include_tariffs": include_tariffs,
                "prioritize_tariffs": include_tariffs,
                "vehicle_class": effective_tipo_vehiculo,
            }
            if det_sub_intent is not None:
                retrieve_kwargs["sub_intent"] = det_sub_intent
            chunks = await self._retriever.retrieve(
                request.tenant_id,
                query,
                effective_tramite,
                self._retrieval_limit,
                **retrieve_kwargs,
            )
        except Exception:
            LOGGER.exception(
                "Error en recuperación de documentos para tenant=%s",
                request.tenant_id,
            )

        # Si el retriever no devolvió resultados, intentar búsqueda de texto
        # directa contra los archivos de normativa en data/documentos/.
        if not chunks:
            doc_results = self._buscar_en_documentos(
                query, self._retrieval_limit, tramite=classification.tramite
            )
            if doc_results:
                chunks = self._convertir_docs_a_chunks(doc_results)
                retrieval_source = "local_docs"
        t_retrieve_ms = round((time.perf_counter() - t0_retrieve) * 1000, 1)

        # Si sigue sin resultados, fallback general.
        if not chunks:
            LOGGER.info(
                "Etapa chat tenant=%s t_classify_ms=%.1f t_retrieve_ms=%.1f "
                "tramite=%s chunks=0 status=fallback reason=no_chunks_found",
                request.tenant_id,
                t_classify_ms,
                t_retrieve_ms,
                classification.tramite,
            )
            answer = (
                "No encontré información oficial suficiente para responder en este momento. "
                "Le recomiendo acudir directamente al organismo de tránsito competente."
            )
            return await self._finish(request, safe_message, answer, "fallback")

        # ── Paso 6: Reranker (NoOp en Fase 1, intercambiable en Fase 2) ──
        grounded = await self._reranker.rerank(query, chunks, self._retrieval_limit)

        # Si el tema cambió, descartar slots/historial/resumen previos (session bleed).
        active_slots: dict[str, Any] = dict(classification.slots)
        if not effective_topic_changed:
            merged_slots = dict(memory.extracted_slots)
            merged_slots.update(classification.slots)
            if effective_tramite:
                merged_slots["tramite"] = effective_tramite
            if effective_tipo_vehiculo:
                merged_slots["tipo_vehiculo"] = effective_tipo_vehiculo
            merged_slots["asks_for_price"] = effective_asks_for_price
            active_slots = merged_slots

        await self._memory.update_slots(session_id, request.tenant_id, active_slots)

        # ── Paso 7: Evaluar grounding y generar respuesta ────────────────
        if not grounded:
            LOGGER.info(
                "Etapa chat tenant=%s t_classify_ms=%.1f t_retrieve_ms=%.1f "
                "tramite=%s chunks=%d status=fallback reason=reranker_empty",
                request.tenant_id,
                t_classify_ms,
                t_retrieve_ms,
                effective_tramite,
                len(chunks),
            )
            return await self._finish(
                request, safe_message, voice.no_evidence_msg, "fallback"
            )

        active_turns = [] if effective_topic_changed else memory.turns
        active_summary = "" if effective_topic_changed else memory.summary
        signals = detect_conversational_signals(
            message=llm_safe_message,
            asks_for_price=effective_asks_for_price,
            asks_for_requirements=effective_asks_for_requirements,
            has_prior_turns=bool(active_turns),
            topic_changed=effective_topic_changed,
        )
        context_slots: dict[str, str | None] = {
            k: (None if v is None else str(v)) for k, v in active_slots.items()
        }
        context = AnswerContext(
            query=query,
            tenant_id=request.tenant_id,
            channel=request.channel,
            slots=context_slots,
            chunks=grounded,
            turns=active_turns,
            summary=active_summary,
            style_hint=signals.style_hint,
            asks_for_price=effective_asks_for_price,
            response_style=effective_response_style,
            sentiment_tone=detect_user_sentiment_tone(llm_safe_message),
        )
        t0_generate = time.perf_counter()
        try:
            generated = await self._generator.generate(context)
        except Exception as exc:
            t_generate_ms = round((time.perf_counter() - t0_generate) * 1000, 1)
            LOGGER.warning(
                "Etapa chat tenant=%s t_classify_ms=%.1f t_retrieve_ms=%.1f "
                "t_generate_ms=%.1f tramite=%s chunks=%d source=%s "
                "status=fallback reason=generator_error:%s",
                request.tenant_id,
                t_classify_ms,
                t_retrieve_ms,
                t_generate_ms,
                classification.tramite,
                len(grounded),
                retrieval_source,
                type(exc).__name__,
            )
            return await self._finish(
                request, safe_message, voice.generator_error_msg, "fallback"
            )

        t_generate_ms = round((time.perf_counter() - t0_generate) * 1000, 1)
        total_s = round(time.perf_counter() - t0_total, 2)
        retrieved_chunks_summary = [
            (
                f"{c.chunk_type}:{_normalize_source_name(c.source)}:"
                f"{c.metadata.get('articulo', c.metadata.get('tramite', '-'))}"
            )
            for c in grounded
        ]
        cleaned_generated, is_fallback = extract_fallback_signal(generated)
        status_label: Literal["ok", "fallback"] = "fallback" if is_fallback else "ok"
        tariff_chunk_included = any(
            c.chunk_type == "tabla_tarifa" for c in grounded
        )
        LOGGER.info(
            "Etapa chat tenant=%s classify_s=%.2f retrieve_s=%.2f generate_s=%.2f "
            "total_s=%.2f topic_changed=%s effective_asks_for_price=%s "
            "effective_tipo_vehiculo=%s include_tariffs=%s tariff_chunk_included=%s "
            "tramite=%s chunks_count=%d retrieved_chunks_summary=%s source=%s status=%s",
            request.tenant_id,
            round(t_classify_ms / 1000, 2),
            round(t_retrieve_ms / 1000, 2),
            round(t_generate_ms / 1000, 2),
            total_s,
            classification.topic_changed,
            effective_asks_for_price,
            effective_tipo_vehiculo,
            include_tariffs,
            tariff_chunk_included,
            effective_tramite,
            len(grounded),
            retrieved_chunks_summary,
            retrieval_source,
            status_label,
        )

        answer = self._sanitizer.sanitize(cleaned_generated)
        if is_fallback:
            return await self._finish(
                request,
                safe_message,
                answer,
                "fallback",
                [],
            )

        normalized_sources = list(
            dict.fromkeys(_normalize_source_name(chunk.source) for chunk in grounded)
        )
        if (
            effective_asks_for_price
            and not classification.asks_for_requirements
            and not any(
                kw in answer.lower()
                for kw in ("resolución", "resolucion", "artículo", "articulo")
            )
        ):
            tariff_sources = [s for s in normalized_sources if "tarifario" in s.lower()]
            if tariff_sources:
                normalized_sources = tariff_sources
        final_status: Literal["ok", "needs_clarification"] = (
            "needs_clarification" if t04_needs_vehicle_clarification else "ok"
        )
        return await self._finish(
            request,
            safe_message,
            answer,
            final_status,
            normalized_sources,
        )

    async def _finish(
        self,
        request: ChatRequest,
        safe_message: str,
        answer: str,
        status: Literal["ok", "needs_clarification", "blocked", "fallback"],
        sources: list[str] | None = None,
        pii_masked: bool | None = None,
    ) -> ChatResponse:
        """Persiste el turno sanitizado y construye la respuesta del contrato."""
        safe_answer = clean_chat_output(
            strip_pii_tags_for_llm(self._sanitizer.sanitize(answer)),
            channel=request.channel,
        )
        computed_pii_masked = (
            pii_masked if pii_masked is not None else (safe_message != request.message)
        )
        await self._memory.save_turns(
            str(request.session_id), request.tenant_id, safe_message, safe_answer
        )
        return ChatResponse(
            status=status,
            answer=safe_answer,
            session_id=UUID(str(request.session_id)),
            sources=sources or [],
            pii_masked=computed_pii_masked,
        )

    @staticmethod
    def _buscar_en_documentos(
        query: str, top_n: int = 3, tramite: str | None = None
    ) -> list[dict[str, Any]]:
        """Búsqueda de texto sobre los archivos de ``data/documentos/``.

        Extrae secciones completas (en ``.txt`` / ``.md``) o páginas relevantes
        (en ``.pdf``) que coincidan con las palabras clave de la consulta y el
        trámite detectado, priorizando las que más términos distintos contienen.

        Args:
            query (str): Consulta del ciudadano.
            top_n (int): Número máximo de resultados a devolver.
            tramite (str | None): Trámite detectado para reforzar la búsqueda.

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
        if tramite and tramite.lower() not in keywords:
            keywords.insert(0, tramite.lower())
        if not keywords:
            keywords = [w for w in raw_words if len(w) > 3] or [query.lower().strip()]

        resultados: list[dict[str, Any]] = []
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
                    with open(ruta, encoding="utf-8", errors="replace") as f:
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
    def _convertir_docs_a_chunks(doc_results: list[dict[str, Any]]) -> list[Chunk]:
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
            raw_source = str(doc.get("fuente", "Normativa oficial"))
            chunks.append(
                Chunk(
                    chunk_id=-(idx + 1),  # IDs negativos para distinguirlos
                    tenant_id="nacional",
                    content=doc.get("fragmento", ""),
                    source=_normalize_source_name(raw_source),
                    chunk_type="texto_legal",
                    similarity=0.0,
                    rrf_score=0.0,
                    lexical_score=0.0,
                    metadata={"origen": "busqueda_local"},
                )
            )
        return chunks
