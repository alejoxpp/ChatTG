"""Búsqueda híbrida en PostgreSQL/pgvector con fusión RRF y filtros multi-tenant.

Implementa el puerto ``HybridRetrieverPort`` combinando recuperación vectorial
(densa) y léxica (tsvector español) con aislamiento obligatorio por tenant y
vigencia, priorizando el trámite detectado cuando está disponible.

Utiliza SQLAlchemy para conexión al motor de base de datos, que es más
estable en el entorno actual que asyncpg directo.
"""

import logging
import re
import unicodedata

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.exceptions import DatabaseConnectionError
from app.domain.entities.chat import Chunk
from app.domain.ports.retriever_port import EMBEDDING_DIMENSION, QueryEmbeddingPort

LOGGER = logging.getLogger(__name__)

_SPANISH_STOPWORDS: frozenset[str] = frozenset(
    {
        "de",
        "la",
        "el",
        "en",
        "y",
        "o",
        "a",
        "un",
        "una",
        "uno",
        "unos",
        "unas",
        "los",
        "las",
        "del",
        "al",
        "que",
        "qué",
        "como",
        "cómo",
        "cual",
        "cuál",
        "cuales",
        "cuáles",
        "para",
        "con",
        "por",
        "sobre",
        "sin",
        "es",
        "se",
        "su",
        "sus",
        "le",
        "lo",
        "si",
        "no",
        "exige",
        "aplica",
        "aplican",
        "tiene",
        "tienen",
        "hay",
        "ser",
        "son",
    }
)


PROTECTED_SHORT_TOKENS: frozenset[str] = frozenset(
    {
        "qr",
        "pse",
        "fun",
        "vin",
        "rtm",
        "sae",
        "crc",
        "cea",
        "b1",
        "b2",
        "b3",
        "c1",
        "c2",
        "c3",
        "a1",
        "a2",
        "c02",
    }
)


_SUBSTRING_GENERIC_TOKENS: frozenset[str] = frozenset(
    {
        "tramite",
        "tramites",
        "transito",
        "licencia",
        "vehiculo",
        "vehiculos",
        "giron",
        "nacional",
        "documento",
        "documentos",
        "hacer",
        "cuando",
        "donde",
        "puedo",
        "necesito",
        "quiero",
        "sobre",
        "tengo",
        "quedo",
        "hicieron",
    }
)


def build_substring_patterns(query: str, max_terms: int = 8) -> list[str]:
    """Genera patrones ``ILIKE`` sin tildes para rescatar palabras pegadas por OCR.

    Args:
        query (str): Consulta ciudadana o reescrita.
        max_terms (int): Máximo de términos distintivos a incluir.

    Returns:
        list[str]: Lista de patrones ``%raiz%`` ordenados sin duplicados.
    """
    decomposed = unicodedata.normalize("NFKD", query.lower())
    ascii_query = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    tokens = re.findall(r"[a-z0-9]+", ascii_query)
    patterns: list[str] = []
    for tok in tokens:
        if (
            (len(tok) < 5 and tok != "edad")
            or tok in _SPANISH_STOPWORDS
            or tok in _SUBSTRING_GENERIC_TOKENS
        ):
            continue
        root = tok[:-3] if len(tok) >= 8 else (tok[:-2] if len(tok) >= 7 else tok)
        if len(root) < 5 and tok != "edad":
            root = tok
        pat = f"%{root}%"
        if pat not in patterns:
            patterns.append(pat)
        if len(patterns) >= max_terms:
            break
    return patterns


def build_spanish_or_tsquery(query: str, max_terms: int = 14) -> str:
    """Construye una consulta ``to_tsquery`` segura unida con ``|`` (OR) en español.

    Limpia puntuación y operadores especiales de ``to_tsquery``, descarta
    stopwords básicas del español y conserva siglas cortas protegidas y números.

    Args:
        query (str): Consulta ciudadana o reescrita por ``FAST_MODEL``.
        max_terms (int): Máximo de términos únicos a incluir en la consulta OR.

    Returns:
        str: Expresión válida para ``to_tsquery('spanish', ...)`` (ej.
            ``'cepd | protocolo | montreal | ley | 488 | 1998 | remolque'``),
            o cadena vacía si no quedan tokens útiles.
    """
    tokens = re.findall(r"[a-záéíóúüñ0-9]+", query.lower())
    meaningful = [
        tok
        for tok in tokens
        if tok in PROTECTED_SHORT_TOKENS
        or (tok not in _SPANISH_STOPWORDS and (len(tok) > 1 or tok.isdigit()))
    ]
    unique_tokens = list(dict.fromkeys(meaningful))[:max_terms]
    return " | ".join(unique_tokens)


_build_lexical_or_query = build_spanish_or_tsquery

SPECIAL_TRASPASO_KEYWORDS: tuple[str, ...] = (
    "leasing",
    "locatario",
    "arrendamiento financiero",
    "sucesion",
    "fallecio",
    "herencia",
    "hurto",
    "robo",
    "aseguradora",
    "seguro",
    "perdida parcial",
    "blindado",
    "judicial",
    "sentencia",
    "remate",
    "sae",
    "decomiso",
    "comiso",
    "fiscalia",
    "dian",
    "abandono",
    "carga",
    "10500",
    "10.500",
    "importacion temporal",
    "persona indeterminada",
    "servicio publico",
    "taxi",
)

SPECIAL_TRASPASO_ARTICLES: tuple[str, ...] = (
    "5.3.2.2",
    "5.3.2.3",
    "5.3.2.4",
    "5.3.2.5",
    "5.3.2.6",
    "5.3.2.7",
    "5.3.2.8",
    "5.3.2.9",
    "5.3.2.10",
    "5.3.2.11",
    "5.3.2.12",
    "5.3.2.13",
)


def detect_special_traspaso_intent(query: str) -> bool:
    """Detecta si la consulta menciona un caso especial de traspaso.

    Args:
        query (str): Consulta ciudadana o reescrita (puede incluir tildes).

    Returns:
        bool: ``True`` si menciona leasing, sucesión, hurto, judicial u otro
            traspaso especial; ``False`` para traspaso ordinario.
    """
    decomposed = unicodedata.normalize("NFKD", query.lower())
    normalized = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return any(keyword in normalized for keyword in SPECIAL_TRASPASO_KEYWORDS)


HYBRID_SEARCH_SQL = text(
    """
    WITH scoped AS (
        SELECT chunk_id, tenant_id, doc_fuente, tipo_chunk, contenido_markdown,
               metadata, embedding,
               1 - (embedding <=> CAST(:embedding AS vector)) AS similarity
        FROM document_chunks
        WHERE tenant_id IN ('nacional', :tenant_id)
          AND vigencia_activa = true
          AND (CAST(:include_tariffs AS boolean) = true OR tipo_chunk <> 'tabla_tarifa')
    ),
    dense_ranked AS (
        SELECT chunk_id, ROW_NUMBER() OVER (ORDER BY similarity DESC) AS position
        FROM scoped
        WHERE similarity >= :min_similarity
        ORDER BY similarity DESC
        LIMIT 30
    ),
    lexical_ranked AS (
        SELECT d.chunk_id AS chunk_id,
               (
                   CASE
                       WHEN CAST(:lexical_query AS text) <> ''
                            AND d.tsv_contenido @@ to_tsquery('spanish', :lexical_query)
                       THEN ts_rank_cd(d.tsv_contenido, to_tsquery('spanish', :lexical_query))
                       ELSE 0.0
                   END
                   + (
                       SELECT COALESCE(COUNT(*), 0) * 0.50
                       FROM unnest(CAST(:substring_patterns AS text[])) AS pat
                       WHERE d.contenido_markdown ILIKE pat
                   )
               ) AS lexical_score,
               ROW_NUMBER() OVER (
                   ORDER BY (
                       CASE
                           WHEN CAST(:lexical_query AS text) <> ''
                                AND d.tsv_contenido @@ to_tsquery('spanish', :lexical_query)
                           THEN ts_rank_cd(d.tsv_contenido, to_tsquery('spanish', :lexical_query))
                           ELSE 0.0
                       END
                       + (
                           SELECT COALESCE(COUNT(*), 0) * 0.50
                           FROM unnest(CAST(:substring_patterns AS text[])) AS pat
                           WHERE d.contenido_markdown ILIKE pat
                       )
                   ) DESC
               ) AS position
        FROM document_chunks AS d
        WHERE d.tenant_id IN ('nacional', :tenant_id)
          AND d.vigencia_activa = true
          AND (CAST(:include_tariffs AS boolean) = true OR d.tipo_chunk <> 'tabla_tarifa')
          AND (
              (
                  CAST(:lexical_query AS text) <> ''
                  AND d.tsv_contenido @@ to_tsquery('spanish', :lexical_query)
              )
              OR (
                  COALESCE(array_length(CAST(:substring_patterns AS text[]), 1), 0) > 0
                  AND d.contenido_markdown ILIKE ANY(CAST(:substring_patterns AS text[]))
              )
          )
        ORDER BY lexical_score DESC
        LIMIT 30
    ),
    fused AS (
        SELECT COALESCE(v.chunk_id, l.chunk_id) AS chunk_id,
               COALESCE(l.lexical_score, 0.0) AS lexical_score,
               COALESCE(1.0 / (60 + v.position), 0)
                   + COALESCE(1.0 / (60 + l.position), 0) AS rrf_score
        FROM dense_ranked AS v
        FULL OUTER JOIN lexical_ranked AS l ON l.chunk_id = v.chunk_id
    ),
    general_top AS (
        SELECT s.chunk_id, s.tenant_id, s.doc_fuente, s.tipo_chunk,
               s.contenido_markdown, s.metadata, s.similarity, f.rrf_score, f.lexical_score,
               (
                   f.rrf_score
                   + CASE
                       WHEN CAST(:tramite AS text) IS NOT NULL
                            AND s.metadata ->> 'tramite' = :tramite
                       THEN :tramite_boost
                       ELSE 0.0
                     END
                   + CASE
                       WHEN CAST(:include_tariffs AS boolean) = true
                            AND CAST(:tramite AS text) IS NOT NULL
                            AND s.metadata ->> 'tramite' = :tramite
                            AND s.tipo_chunk = 'tabla_tarifa'
                       THEN 0.05
                       ELSE 0.0
                     END
                   + CASE
                       WHEN CAST(:tramite AS text) = 'traspaso'
                            AND CAST(:is_special_traspaso AS boolean) = false
                            AND s.metadata ->> 'articulo' IN ('5.3.2.1', '5.3.2.14')
                       THEN 0.012
                       WHEN CAST(:tramite AS text) = 'traspaso'
                            AND CAST(:is_special_traspaso AS boolean) = false
                            AND s.metadata ->> 'articulo' = ANY(
                                CAST(:special_traspaso_articles AS text[])
                            )
                       THEN -0.015
                       ELSE 0.0
                     END
                   + CASE
                       WHEN f.lexical_score >= 0.50 THEN 0.012
                       ELSE 0.0
                     END
                   + CASE
                       WHEN CAST(:sub_intent AS text) = 'sucesion'
                            AND s.metadata ->> 'articulo' IN ('5.3.2.7', '5.3.2.8')
                       THEN 0.020
                       WHEN CAST(:sub_intent AS text) = 'sucesion'
                            AND s.metadata ->> 'articulo' IN ('5.3.2.2', '5.3.2.5', '5.3.2.12')
                       THEN -0.025
                       WHEN CAST(:sub_intent AS text) = 'combustible'
                            AND s.metadata ->> 'articulo' = '5.3.7.1'
                            AND (
                                s.metadata ->> 'sub_tramite' = 'combustible'
                                OR s.contenido_markdown ILIKE '%gas natural%'
                                OR s.contenido_markdown ILIKE '%gasnatural%'
                            )
                       THEN 0.030
                       WHEN CAST(:sub_intent AS text) = 'color'
                            AND s.metadata ->> 'articulo' = '5.3.7.1'
                            AND s.metadata ->> 'sub_tramite' = 'color'
                       THEN 0.030
                       WHEN CAST(:sub_intent AS text) IN (
                                'combustible', 'color', 'motor', 'carroceria', 'blindaje',
                                'regrabacion'
                            )
                            AND s.metadata ->> 'articulo' = '5.3.7.1'
                            AND s.metadata ->> 'sub_tramite' IS NOT NULL
                            AND s.metadata ->> 'sub_tramite' <> CAST(:sub_intent AS text)
                       THEN -0.025
                       WHEN CAST(:sub_intent AS text) = 'levantamiento'
                            AND s.metadata ->> 'articulo' = '5.3.13.1'
                       THEN 0.020
                       ELSE 0.0
                     END
               ) AS final_score
        FROM fused AS f
        JOIN scoped AS s ON s.chunk_id = f.chunk_id
        WHERE s.similarity >= :min_similarity OR f.lexical_score >= :min_lexical_score
        ORDER BY final_score DESC, s.similarity DESC
        LIMIT :limit
    ),
    tariff_guaranteed AS (
        SELECT s.chunk_id, s.tenant_id, s.doc_fuente, s.tipo_chunk,
               s.contenido_markdown, s.metadata, s.similarity,
               0.0::float AS rrf_score,
               0.0::float AS lexical_score,
               1.0::float AS final_score
        FROM scoped AS s
        WHERE CAST(:prioritize_tariffs AS boolean) = true
          AND CAST(:include_tariffs AS boolean) = true
          AND s.tipo_chunk = 'tabla_tarifa'
          AND s.tenant_id = :tenant_id
        ORDER BY
            CASE
                WHEN CAST(:tramite AS text) IS NOT NULL
                     AND s.metadata ->> 'tramite' = :tramite THEN 0
                ELSE 1
            END,
            CASE
                WHEN CAST(:tramite AS text) = 'traspaso'
                     AND s.contenido_markdown ILIKE '%Traspaso%' THEN 0
                WHEN CAST(:tramite AS text) = 'traslado_radicado'
                     AND s.contenido_markdown ILIKE '%Traslado%' THEN 0
                WHEN CAST(:tramite AS text) = 'cambio_caracteristicas'
                     AND (s.contenido_markdown ILIKE '%Combustible%'
                          OR s.contenido_markdown ILIKE '%Cambio%') THEN 0
                WHEN CAST(:tramite AS text) = 'duplicado'
                     AND s.contenido_markdown ILIKE '%Duplicado%' THEN 0
                ELSE 1
            END,
            CASE
                WHEN CAST(:vehicle_class AS text) IS NOT NULL
                     AND (
                         s.metadata ->> 'clase_vehiculo' = CAST(:vehicle_class AS text)
                         OR s.contenido_markdown ILIKE '%' || CAST(:vehicle_class AS text) || '%'
                     ) THEN 0
                ELSE 1
            END,
            s.similarity DESC
        LIMIT CASE WHEN CAST(:vehicle_class AS text) IS NOT NULL THEN 1 ELSE 2 END
    ),
    combined AS (
        SELECT 0 AS priority_group, * FROM tariff_guaranteed
        UNION ALL
        SELECT 1 AS priority_group, * FROM general_top
    ),
    deduped AS (
        SELECT *,
               ROW_NUMBER() OVER (
                   PARTITION BY chunk_id
                   ORDER BY priority_group ASC, final_score DESC, similarity DESC
               ) AS rn
        FROM combined
    )
    SELECT chunk_id, tenant_id, doc_fuente, tipo_chunk,
           contenido_markdown, metadata, similarity, rrf_score, lexical_score, final_score
    FROM deduped
    WHERE rn = 1
    ORDER BY priority_group ASC, final_score DESC, similarity DESC
    LIMIT :limit
    """
)


class PgVectorHybridRetriever:
    """Recuperador híbrido que consulta PostgreSQL con pgvector y RRF.

    Aplica de forma obligatoria el filtro multi-tenant ``('nacional', tenant)``,
    considera solo documentos con vigencia activa, prioriza coincidencias por
    ``metadata->>'tramite'`` y descarta resultados bajo el umbral coseno.

    Utiliza SQLAlchemy Engine para conexiones, que es más estable en este
    entorno que asyncpg directo.

    Attributes:
        _engine (AsyncEngine): Motor asíncrono de SQLAlchemy para consultas.
        _embedding (QueryEmbeddingPort): Proveedor de embeddings de consulta.
        _min_similarity (float): Umbral mínimo de similitud coseno.
        _min_lexical_score (float): Umbral mínimo de relevancia léxica.
    """

    def __init__(
        self,
        engine: AsyncEngine,
        embedding: QueryEmbeddingPort,
        min_similarity: float,
        min_lexical_score: float = 0.01,
        tramite_boost: float = 0.015,
    ) -> None:
        """Inicializa el recuperador con sus dependencias de infraestructura.

        Args:
            engine (AsyncEngine): Motor asíncrono conectado a PostgreSQL.
            embedding (QueryEmbeddingPort): Puerto para generar embeddings.
            min_similarity (float): Umbral coseno mínimo para evidencia útil.
            min_lexical_score (float): Umbral léxico mínimo para coincidencias de texto.

        Returns:
            None: Construye la instancia del recuperador.

        Raises:
            ValueError: Si ``min_similarity`` o ``min_lexical_score`` están fuera de rango.

        Example:
            >>> PgVectorHybridRetriever(engine, embedding, 0.35, 0.01)
        """
        if not 0.0 <= min_similarity <= 1.0:
            raise ValueError("min_similarity debe estar entre 0.0 y 1.0.")
        if min_lexical_score < 0.0:
            raise ValueError("min_lexical_score debe ser mayor o igual a 0.0.")
        self._engine = engine
        self._embedding = embedding
        self._min_similarity = min_similarity
        self._min_lexical_score = min_lexical_score
        self._tramite_boost = tramite_boost

    async def retrieve(
        self,
        tenant_id: str,
        query: str,
        tramite: str | None,
        limit: int,
        include_tariffs: bool = True,
        prioritize_tariffs: bool = False,
        vehicle_class: str | None = None,
        sub_intent: str | None = None,
    ) -> list[Chunk]:
        """Ejecuta búsqueda híbrida aislada por organismo de tránsito.

        Genera el embedding de la consulta, fusiona candidatos densos y léxicos
        mediante RRF y retorna como máximo ``limit`` fragmentos elegibles.

        Args:
            tenant_id (str): Identificador de la sede (ej. ``giron``).
            query (str): Consulta ciudadana previamente sanitizada/reescrita.
            tramite (str | None): Trámite detectado para priorizar resultados.
            limit (int): Cantidad máxima de fragmentos (1 a 6 en Fase 1).

        Returns:
            list[Chunk]: Fragmentos oficiales ordenados por relevancia RRF.

        Raises:
            ValueError: Si ``tenant_id`` está vacío, ``limit`` es inválido o el
                embedding no tiene 1024 dimensiones.
            DatabaseConnectionError: Si falla la consulta o el proveedor de
                embeddings.

        Example:
            >>> chunks = await retriever.retrieve("giron", "requisitos traspaso", "traspaso", 6)
        """
        if not tenant_id.strip():
            raise ValueError("tenant_id no puede estar vacío.")
        if not 1 <= limit <= 6:
            raise ValueError("El límite de recuperación debe estar entre 1 y 6.")
        try:
            vector = await self._embedding.embed_query(query)
            if len(vector) != EMBEDDING_DIMENSION:
                raise ValueError(
                    f"El modelo de embeddings debe producir vectores de "
                    f"{EMBEDDING_DIMENSION} dimensiones."
                )
            async with self._engine.connect() as connection:
                result = await connection.execute(
                    HYBRID_SEARCH_SQL,
                    {
                        "embedding": "[" + ",".join(str(value) for value in vector) + "]",
                        "tenant_id": tenant_id,
                        "tramite": tramite,
                        "lexical_query": build_spanish_or_tsquery(query),
                        "substring_patterns": build_substring_patterns(query),
                        "min_similarity": self._min_similarity,
                        "min_lexical_score": self._min_lexical_score,
                        "limit": limit,
                        "include_tariffs": include_tariffs,
                        "prioritize_tariffs": prioritize_tariffs,
                        "vehicle_class": vehicle_class,
                        "tramite_boost": self._tramite_boost,
                        "is_special_traspaso": detect_special_traspaso_intent(query),
                        "special_traspaso_articles": list(SPECIAL_TRASPASO_ARTICLES),
                        "sub_intent": sub_intent,
                    },
                )
                rows = result.mappings().all()
            chunks: list[Chunk] = []
            for row in rows:
                meta = dict(row["metadata"] or {})
                rrf = float(row["rrf_score"])
                lex = float(row["lexical_score"])
                meta["rrf_score"] = rrf
                meta["lexical_score"] = lex
                chunks.append(
                    Chunk(
                        chunk_id=int(row["chunk_id"]),
                        tenant_id=str(row["tenant_id"]),
                        content=str(row["contenido_markdown"]),
                        source=str(row["doc_fuente"]),
                        chunk_type=row["tipo_chunk"],
                        similarity=float(row["similarity"]),
                        rrf_score=rrf,
                        lexical_score=lex,
                        metadata=meta,
                    )
                )
            return chunks
        except ValueError:
            raise
        except SQLAlchemyError as error:
            LOGGER.exception("Falló la recuperación híbrida para tenant=%s", tenant_id)
            raise DatabaseConnectionError("No fue posible consultar la base documental.") from error
        except Exception as error:
            LOGGER.exception("Falló la generación/consulta de embeddings para tenant=%s", tenant_id)
            raise DatabaseConnectionError("No fue posible consultar la base documental.") from error