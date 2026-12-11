"""Ingesta Markdown, texto y PDF normativos en document_chunks.

Clasifica y segmenta resoluciones y tarifas locales del ámbito de tránsito
colombiano en fragmentos tipados (texto_legal, tabla_tarifa, preambulo),
aplicando división jerárquica por encabezados, protección de tablas de tarifas,
filtrado de ruido normativo (preámbulos/considerandos) e inyección obligatoria
de cabeceras contextuales. Genera embeddings NVIDIA y los persiste en pgvector.

Uso:
    python scripts/ingest_documents.py <archivo.pdf|md|txt> --vigencia 2012 --dry-run
"""

import argparse
import asyncio
import json
import math
import re
from pathlib import Path
from typing import Literal

from pypdf import PdfReader
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import get_settings
from app.domain.ports.retriever_port import EMBEDDING_DIMENSION
from app.infrastructure.ai.langchain_factory import create_embedding_provider
from app.infrastructure.database.connection import create_database_engine

ChunkType = Literal["texto_legal", "tabla_tarifa", "preambulo"]

# Tokens clave para clasificación de bloques Markdown normalizados a minúsculas.
_MARKDOWN_TARIFA_TOKENS = ("tarifa", "valor", "tramite", "costo", "derechos")
_MARKDOWN_LEY_TOKENS = ("resolucion", "articulo", "ley ", "capitulo", "numeral", "paragrafo")
_MARKDOWN_PREAMBULO_TOKENS = (
    "considerando",
    "preambulo",
    "vistos",
    "que el articulo",
    "en ejercicio de sus facultades",
)

_HEADING_PATTERN = re.compile(r"^(#{1,3})\s+(.+)$", re.MULTILINE)
_PDF_ARTICLE_HEADING_PATTERN = re.compile(
    r"^\s*Art[ií]culo\s+(\d+[A-Za-z]?)\s*[°º.]*\s*(.*)$", re.IGNORECASE
)
_DOCUMENT_CHUNK_INSERT = text(
    """
    INSERT INTO document_chunks (
        tenant_id, vigencia, vigencia_activa, doc_fuente, tipo_chunk,
        contenido_markdown, embedding, metadata
    )
    VALUES (
        :tenant_id, :vigencia, :vigencia_activa, :doc_fuente, :tipo_chunk,
        :contenido_markdown, CAST(:embedding AS vector), CAST(:metadata AS jsonb)
    )
    """
)


def estimate_tokens(text: str) -> int:
    """Calcula una estimación conservadora de tokens para texto en español.

    Aproximación estándar: ~3.5 caracteres por token para texto técnico/jurídico.

    Args:
        text (str): Texto a evaluar.

    Returns:
        int: Cantidad estimada de tokens (mínimo 1 si el texto no está vacío).

    Example:
        >>> estimate_tokens("Resolución 12379 de 2012")
        7
    """
    cleaned = text.strip()
    if not cleaned:
        return 0
    return max(1, int(len(cleaned) / 3.5))


def _normalize(text: str) -> str:
    """Convierte a minúsculas eliminando tildes básicas para comparación insensible.

    Args:
        text (str): Texto a normalizar.

    Returns:
        str: Texto en minúsculas sin tildes básicas del español.

    Example:
        >>> _normalize("Resolución")
        'resolucion'
    """
    return (
        text.lower()
        .replace("á", "a")
        .replace("é", "e")
        .replace("í", "i")
        .replace("ó", "o")
        .replace("ú", "u")
        .replace("ü", "u")
    )


def classify_markdown_block(block: str) -> ChunkType:
    """Clasifica un bloque Markdown como norma, tarifa o preámbulo.

    Aplica comparación normalizada para detectar tablas de tarifas, textos legales
    o secciones de preámbulo/considerando.

    Args:
        block (str): Bloque de texto Markdown a clasificar.

    Returns:
        ChunkType: Tipo semántico: ``tabla_tarifa``, ``texto_legal`` o
            ``preambulo``.

    Example:
        >>> classify_markdown_block("| Trámite | Tarifa |\\n|---|---|")
        'tabla_tarifa'
        >>> classify_markdown_block("Artículo 12 - Requisitos de traspaso")
        'texto_legal'
        >>> classify_markdown_block("CONSIDERANDO:\\nQue el Ministerio...")
        'preambulo'
    """
    normalized = _normalize(block.strip())
    # 1. Si contiene estructura de tabla y términos tarifarios -> tabla_tarifa
    if "|" in normalized and any(token in normalized for token in _MARKDOWN_TARIFA_TOKENS):
        return "tabla_tarifa"
    # 2. Si es preámbulo o considerando -> preambulo
    if any(token in normalized for token in _MARKDOWN_PREAMBULO_TOKENS) and not (
        "articulo" in normalized or "|" in normalized
    ):
        return "preambulo"
    # 3. Si contiene términos legales o encabezados de norma -> texto_legal
    if any(token in normalized for token in _MARKDOWN_LEY_TOKENS):
        return "texto_legal"
    # 4. Tablas sin términos específicos también se clasifican como tabla_tarifa
    if "|" in normalized and "-|-" in normalized.replace(" ", ""):
        return "tabla_tarifa"
    return "texto_legal"


def is_table_block(block: str) -> bool:
    """Determina si un bloque de texto corresponde íntegramente a una tabla Markdown.

    Args:
        block (str): Fragmento de texto Markdown.

    Returns:
        bool: True si el bloque contiene filas con separadores (|) y cabecera.
    """
    lines = [line.strip() for line in block.strip().splitlines() if line.strip()]
    if len(lines) < 2:
        return False
    table_lines = [line for line in lines if line.startswith("|") and line.endswith("|")]
    return len(table_lines) >= 2 and any("---" in line for line in table_lines)


def split_table_by_rows(table_markdown: str, max_tokens: int = 800) -> list[str]:
    """Divide una tabla Markdown extensa repitiendo obligatoriamente los encabezados.

    Si la tabla completa cabe en ``max_tokens``, se conserva íntegra. De lo contrario,
    se particiona por filas conservando en cada chunk la cabecera y el separador.

    Args:
        table_markdown (str): Texto completo de la tabla en Markdown.
        max_tokens (int): Límite de tokens por chunk de tabla (por defecto 800).

    Returns:
        list[str]: Lista de fragmentos de tabla, cada uno con encabezado repetido.
    """
    if estimate_tokens(table_markdown) <= max_tokens:
        return [table_markdown.strip()]

    lines = [line.strip() for line in table_markdown.strip().splitlines() if line.strip()]
    if len(lines) < 3:
        return [table_markdown.strip()]

    header_lines = lines[:2]  # Fila de títulos y separador |---|
    header_block = "\n".join(header_lines)

    data_rows = lines[2:]
    chunks: list[str] = []
    current_rows: list[str] = []

    for row in data_rows:
        candidate_rows = current_rows + [row]
        candidate_table = header_block + "\n" + "\n".join(candidate_rows)
        if estimate_tokens(candidate_table) > max_tokens and current_rows:
            chunks.append(header_block + "\n" + "\n".join(current_rows))
            current_rows = [row]
        else:
            current_rows = candidate_rows

    if current_rows:
        chunks.append(header_block + "\n" + "\n".join(current_rows))

    return chunks


def build_contextual_header(
    metadata: dict[str, str | int | None],
) -> str:
    """Construye la cabecera contextual obligatoria para inyectar en el chunk.

    Formato:
        [Norma: {doc_fuente} | Alcance: {tenant_id} | Vigencia: {vigencia} |
         Sección: {capitulo} - {articulo} | Trámite: {tramite}]

    Args:
        metadata (dict[str, str | int | None]): Diccionario con claves de contexto.

    Returns:
        str: Cabecera formateada entre corchetes.
    """
    doc_fuente = metadata.get("doc_fuente") or "Normativa de Tránsito"
    tenant_id = metadata.get("tenant_id") or "nacional"
    vigencia = metadata.get("vigencia") or "No especificada"
    capitulo = metadata.get("capitulo") or "General"
    articulo = metadata.get("articulo") or "General"
    tramite = metadata.get("tramite") or "general"

    return (
        f"[Norma: {doc_fuente} | Alcance: {tenant_id} | Vigencia: {vigencia} | "
        f"Sección: {capitulo} - {articulo} | Trámite: {tramite}]"
    )


def _split_long_legal_article(
    article_title: str,
    text: str,
    max_tokens: int = 800,
) -> list[str]:
    """Divide artículos legales que superan el límite objetivo conservando coherencia.

    Divide respetando numerales/incisos con nota puente indicando el artículo padre.

    Args:
        article_title (str): Título o identificación del artículo padre.
        text (str): Contenido completo del artículo.
        max_tokens (int): Techo máximo de tokens por fragmento (800).
    Returns:
        list[str]: Lista de fragmentos articulados con nota puente.
    """
    if estimate_tokens(text) <= max_tokens:
        return [text.strip()]

    # Intentar partición por numerales o párrafos
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    if len(paragraphs) <= 1:
        # Párrafo único muy largo: dividir por saltos de línea simples
        paragraphs = [p.strip() for p in text.splitlines() if p.strip()]

    chunks: list[str] = []
    current_parts: list[str] = []

    for idx, part in enumerate(paragraphs):
        candidate_parts = current_parts + [part]
        candidate_text = "\n\n".join(candidate_parts)
        if estimate_tokens(candidate_text) > max_tokens and current_parts:
            chunk_body = "\n\n".join(current_parts)
            if idx > 0 and not chunk_body.startswith(article_title):
                chunk_body = f"[Nota: Continuación de {article_title}]\n\n{chunk_body}"
            chunks.append(chunk_body)
            # Solapamiento: conservar el último párrafo si es breve
            last_part = current_parts[-1]
            if estimate_tokens(last_part) <= 100:
                current_parts = [last_part, part]
            else:
                current_parts = [part]
        else:
            current_parts = candidate_parts

    if current_parts:
        chunk_body = "\n\n".join(current_parts)
        if chunks and not chunk_body.startswith(article_title):
            chunk_body = f"[Nota: Continuación de {article_title}]\n\n{chunk_body}"
        chunks.append(chunk_body)

    return chunks


def split_markdown(
    content: str,
    default_metadata: dict[str, str | int | None] | None = None,
) -> list[tuple[ChunkType, str]]:
    """Divide un documento Markdown jerárquicamente conservando artículos y tablas.

    Aplica las reglas oficiales del Proyecto GN:
    1. División estructural por encabezados Markdown (#, ##, ###).
    2. Detección y conservación de tablas de tarifas completas (<= 800 tokens) o
       divididas por filas repitiendo cabeceras.
    3. Partición de artículos legales extensos (> 800 tokens) con nota puente.
    4. Descarte automático de bloques tipo ``preambulo`` (ej. CONSIDERANDO).
    5. Inyección obligatoria de la cabecera contextual antes del texto operativo.

    Args:
        content (str): Contenido completo del archivo Markdown.
        default_metadata (dict[str, str | int | None] | None): Metadatos base
            del documento (doc_fuente, tenant_id, vigencia, tramite).

    Returns:
        list[tuple[ChunkType, str]]: Lista de pares (tipo_chunk, contenido_con_cabecera)
            listos para vectorización y persistencia en ``document_chunks``.

    Example:
        >>> blocks = split_markdown("## Art. 12\\nRequisitos...\\n| Trámite | Tarifa |\\n|---|---|")
        >>> blocks[0][0] in ("texto_legal", "tabla_tarifa")
        True
    """
    base_meta = dict(default_metadata or {})
    if "doc_fuente" not in base_meta:
        base_meta["doc_fuente"] = "Resolución 12379 de 2012"
    if "tenant_id" not in base_meta:
        base_meta["tenant_id"] = "nacional"
    if "vigencia" not in base_meta:
        base_meta["vigencia"] = None
    if "tramite" not in base_meta:
        base_meta["tramite"] = None

    # Dividir el documento en secciones jerárquicas basadas en encabezados Markdown
    sections = re.split(r"(?m)^(?=#{1,3}\s+)", content)
    valid_chunks: list[tuple[ChunkType, str]] = []

    current_capitulo = base_meta.get("capitulo") or "General"
    current_articulo = base_meta.get("articulo") or "General"

    for section in sections:
        section_str = section.strip()
        if not section_str:
            continue

        # Extraer título del encabezado si existe
        header_match = _HEADING_PATTERN.match(section_str)
        if header_match:
            heading_title = header_match.group(2).strip()
            norm_heading = _normalize(heading_title)
            if "capitulo" in norm_heading:
                current_capitulo = heading_title
                current_articulo = heading_title
            else:
                current_articulo = heading_title

        # Determinar si la sección completa es un preámbulo o considerando
        classification = classify_markdown_block(section_str)
        if classification == "preambulo":
            # REGLA 4: Filtrado de ruido normativo: descartar automáticamente preámbulos
            continue

        # Separar tablas y texto dentro de la sección
        blocks = [b.strip() for b in section_str.split("\n\n") if b.strip()]
        if len(blocks) > 1 and _HEADING_PATTERN.match(blocks[0]):
            blocks = [f"{blocks[0]}\n\n{blocks[1]}", *blocks[2:]]
        for block in blocks:
            b_type = classify_markdown_block(block)
            if b_type == "preambulo":
                continue

            chunk_meta = dict(base_meta)
            chunk_meta["capitulo"] = current_capitulo
            chunk_meta["articulo"] = current_articulo

            if b_type == "tabla_tarifa" or is_table_block(block):
                # REGLA 2: Protección de tablas
                sub_tables = split_table_by_rows(block, max_tokens=800)
                for tbl in sub_tables:
                    header = build_contextual_header(chunk_meta)
                    full_content = f"{header}\n\n{tbl}"
                    valid_chunks.append(("tabla_tarifa", full_content))
            else:
                # REGLA 3: Texto legal con límite 400-800 tokens
                sub_articles = _split_long_legal_article(
                    str(current_articulo), block, max_tokens=800
                )
                for art_part in sub_articles:
                    header = build_contextual_header(chunk_meta)
                    full_content = f"{header}\n\n{art_part}"
                    valid_chunks.append(("texto_legal", full_content))

    return valid_chunks


def chunk_to_dict(
    chunk_type: ChunkType,
    content: str,
    metadata: dict[str, str | int | None],
) -> dict[str, object]:
    """Convierte un bloque clasificado en un diccionario para inserción en BD.

    Args:
        chunk_type (ChunkType): Tipo semántico del fragmento clasificado.
        content (str): Contenido del bloque Markdown con su cabecera contextual.
        metadata (dict[str, str | int | None]): Metadatos asociados al fragmento.

    Returns:
        dict[str, object]: Estructura compatible con la tabla ``document_chunks``.

    Example:
        >>> chunk_to_dict("texto_legal", "[Norma...]\\nArt. 12", {"tramite": "traspaso"})
        {'tipo_chunk': 'texto_legal', 'contenido_markdown': '[Norma...]\\nArt. 12', ...}
    """
    return {
        "tipo_chunk": chunk_type,
        "contenido_markdown": content,
        "metadata": metadata,
        "vigencia_activa": True,
    }


def pdf_to_markdown(text_content: str) -> str:
    """Convierte una resolución PDF extraída a secciones Markdown por artículo."""
    lines: list[str] = []
    found_article = False

    for line in text_content.splitlines():
        match = _PDF_ARTICLE_HEADING_PATTERN.match(line)
        if match:
            found_article = True
            lines.append(f"## Artículo {match.group(1)}")
            if match.group(2).strip():
                lines.append(match.group(2).strip())
        elif found_article:
            lines.append(line.rstrip())

    markdown = "\n".join(lines).strip()
    if not found_article or not markdown:
        raise ValueError(
            "No se detectaron artículos en el PDF; conviértalo a Markdown y revise el texto."
        )
    return markdown


def read_document(source: Path) -> str:
    """Lee un PDF con texto seleccionable o un archivo Markdown/TXT en UTF-8."""
    if not source.is_file():
        raise FileNotFoundError(f"No se encontró el archivo de origen: {source}")

    suffix = source.suffix.lower()
    if suffix == ".pdf":
        reader = PdfReader(str(source))
        content = "\n\n".join(page.extract_text() or "" for page in reader.pages)
        content = pdf_to_markdown(content)
    elif suffix in {".md", ".markdown", ".txt"}:
        content = source.read_text(encoding="utf-8")
    else:
        raise ValueError("Formato no compatible. Use un archivo PDF, Markdown o TXT UTF-8.")

    if not content.strip():
        raise ValueError(f"El archivo de origen está vacío o no contiene texto: {source}")
    return content


def validate_embeddings(vectors: list[list[float]], expected_count: int) -> None:
    """Rechaza respuestas incompletas o incompatibles con vector(1024)."""
    if len(vectors) != expected_count:
        raise ValueError(
            f"NVIDIA devolvió {len(vectors)} embeddings para {expected_count} fragmentos."
        )

    for index, vector in enumerate(vectors, start=1):
        if len(vector) != EMBEDDING_DIMENSION:
            raise ValueError(
                f"El embedding {index} tiene {len(vector)} dimensiones; "
                f"se requieren {EMBEDDING_DIMENSION}."
            )
        if not all(math.isfinite(value) for value in vector):
            raise ValueError(f"El embedding {index} contiene valores no finitos.")


async def validate_ingestion_target(
    engine: AsyncEngine,
    tenant_id: str,
    doc_fuente: str,
    replace_existing: bool,
) -> None:
    """Verifica el tenant y evita llamar embeddings para una fuente duplicada."""
    async with engine.connect() as connection:
        tenant_result = await connection.execute(
            text("SELECT activo FROM tenants WHERE tenant_id = :tenant_id"),
            {"tenant_id": tenant_id},
        )
        if tenant_result.scalar_one_or_none() is not True:
            raise ValueError(f"El tenant '{tenant_id}' no existe o está inactivo.")

        count_result = await connection.execute(
            text(
                """
                SELECT COUNT(*)
                FROM document_chunks
                WHERE tenant_id = :tenant_id AND doc_fuente = :doc_fuente
                """
            ),
            {"tenant_id": tenant_id, "doc_fuente": doc_fuente},
        )
        existing_count = int(count_result.scalar_one())

    if existing_count and not replace_existing:
        raise ValueError(
            f"'{doc_fuente}' ya tiene {existing_count} fragmentos para '{tenant_id}'. "
            "Use --replace-existing para reindexarlo."
        )


async def persist_chunks(
    engine: AsyncEngine,
    rows: list[dict[str, object]],
    tenant_id: str,
    doc_fuente: str,
    replace_existing: bool,
) -> int:
    """Reemplaza opcionalmente e inserta todos los fragmentos en una transacción."""
    async with engine.begin() as connection:
        tenant_result = await connection.execute(
            text("SELECT activo FROM tenants WHERE tenant_id = :tenant_id"),
            {"tenant_id": tenant_id},
        )
        if tenant_result.scalar_one_or_none() is not True:
            raise ValueError(f"El tenant '{tenant_id}' no existe o está inactivo.")

        count_result = await connection.execute(
            text(
                """
                SELECT COUNT(*)
                FROM document_chunks
                WHERE tenant_id = :tenant_id AND doc_fuente = :doc_fuente
                """
            ),
            {"tenant_id": tenant_id, "doc_fuente": doc_fuente},
        )
        existing_count = int(count_result.scalar_one())
        if existing_count and not replace_existing:
            raise ValueError(
                f"'{doc_fuente}' ya tiene fragmentos para '{tenant_id}'. "
                "Use --replace-existing para reindexarlo."
            )
        if existing_count:
            await connection.execute(
                text(
                    """
                    DELETE FROM document_chunks
                    WHERE tenant_id = :tenant_id AND doc_fuente = :doc_fuente
                    """
                ),
                {"tenant_id": tenant_id, "doc_fuente": doc_fuente},
            )

        for start in range(0, len(rows), 100):
            await connection.execute(_DOCUMENT_CHUNK_INSERT, rows[start : start + 100])
    return len(rows)


async def ingest(
    chunks: list[tuple[ChunkType, str]],
    metadata: dict[str, str | int | None],
    active: bool,
    replace_existing: bool,
) -> int:
    """Genera embeddings de pasajes y los guarda en PostgreSQL."""
    settings = get_settings()
    tenant_id = str(metadata["tenant_id"])
    doc_fuente = str(metadata["doc_fuente"])
    engine = create_database_engine(settings)
    try:
        await validate_ingestion_target(engine, tenant_id, doc_fuente, replace_existing)
        embedding_provider = create_embedding_provider(settings.embedding_factory)
        vectors = await embedding_provider.embed_documents([content for _, content in chunks])
        validate_embeddings(vectors, len(chunks))

        metadata_json = json.dumps(metadata, ensure_ascii=False)
        rows: list[dict[str, object]] = [
            {
                "tenant_id": tenant_id,
                "vigencia": metadata["vigencia"],
                "vigencia_activa": active,
                "doc_fuente": doc_fuente,
                "tipo_chunk": chunk_type,
                "contenido_markdown": content,
                "embedding": json.dumps(vector, separators=(",", ":")),
                "metadata": metadata_json,
            }
            for (chunk_type, content), vector in zip(chunks, vectors, strict=True)
        ]
        return await persist_chunks(engine, rows, tenant_id, doc_fuente, replace_existing)
    finally:
        await engine.dispose()


async def deactivate_legacy_documents(engine: AsyncEngine) -> int:
    """Desactiva documentos antiguos reemplazados por la normativa 2023 y tarifario vigente."""
    async with engine.begin() as connection:
        result = await connection.execute(
            text(
                """
                UPDATE document_chunks
                SET vigencia_activa = false
                WHERE vigencia_activa = true
                  AND (
                      doc_fuente ILIKE '%12379%'
                      OR doc_fuente ILIKE '%01_tramites%'
                      OR doc_fuente = 'Tramites y Tarifas Giron'
                  )
                """
            )
        )
        return int(result.rowcount or 0)


def parse_processed_tarifas_md(
    md_path: Path, vigencia: int, embedding_model: str
) -> list[tuple[ChunkType, str, dict[str, str | int | None]]]:
    """Lee ``tarifas_giron_limpio.md`` generando chunks ``tabla_tarifa`` por ``tramite_key``.

    Agrupa todas las clases vehiculares (AUTO, MOTO, MAQ, SEMI) de cada trámite en un
    chunk compacto con su ``metadata->>'tramite'`` exacto para que el ``ORDER BY`` híbrido
    lo priorice junto con el artículo legal correspondiente y el LLM reciba las 4 clases
    sin dilución.
    """
    content = md_path.read_text(encoding="utf-8")
    by_tramite: dict[str, list[str]] = {}

    for line in content.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|") or stripped.startswith(("| Trámite", "| :---")):
            continue
        cols = [c.strip() for c in stripped.strip("|").split("|")]
        if len(cols) != 4:
            continue
        tramite_name, tramite_key, clase_label, valor_total = cols
        by_tramite.setdefault(tramite_key, []).append(
            f"| {tramite_name} | {clase_label} | {valor_total} |"
        )

    items: list[tuple[ChunkType, str, dict[str, str | int | None]]] = []
    for tramite_key, rows in by_tramite.items():
        header = (
            f"[Norma: Tarifario Oficial Tránsito de Girón | Alcance: giron | "
            f"Vigencia: {vigencia} | Trámite: {tramite_key} | "
            f"Tipo: tabla_tarifa | Embeddings: {embedding_model}]\n"
            "Nota: Este tarifario cubre vehículos (AUTO, MOTO, MAQ, SEMI) y no incluye "
            "tarifas de licencias de conducción."
        )
        table = "\n".join(
            [
                "| Trámite | Clase Vehicular | Valor Total |",
                "| :--- | :--- | :--- |",
                *rows,
            ]
        )
        meta: dict[str, str | int | None] = {
            "doc_fuente": "Tarifario Oficial de Tránsito de Girón",
            "tenant_id": "giron",
            "vigencia": vigencia,
            "tramite": tramite_key,
            "embedding_model": embedding_model,
        }
        items.append(("tabla_tarifa", f"{header}\n\n{table}", meta))
    return items


_ART_5371_SECTIONS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "carroceria",
        "Cambio de carrocería y documentos iniciales",
        re.compile(
            r"(?=1\.Presentacion|2\.|verificaralaexistenciadelafacturaelectronicadecompra)",
            re.IGNORECASE,
        ),
    ),
    (
        "combustible",
        "Cambio de combustible (gas natural vehicular / GNV)",
        re.compile(r"3\.Cuandocorresponda", re.IGNORECASE),
    ),
    (
        "motor",
        "Cambio de motor",
        re.compile(r"(?=verificaralafacturaelectronicadeventa|4\.)", re.IGNORECASE),
    ),
    (
        "color",
        "Cambio de color",
        re.compile(r"5\.Cuandocorresponda", re.IGNORECASE),
    ),
    (
        "blindaje",
        "Blindaje o desmonte de blindaje",
        re.compile(r"6\.Cuandocorresponda", re.IGNORECASE),
    ),
    (
        "regrabacion",
        "Regrabación de motor, serial, chasis o VIN",
        re.compile(r"7\.Cuando\s+corresponda", re.IGNORECASE),
    ),
)


def _clean_ocr_5226(text: str) -> str:
    """Corrige errores OCR numéricos de vigencias por edad en Artículo 5.2.2.6."""
    fixed = re.sub(r"\(6o\)", "(60)", text)
    fixed = re.sub(r"[（(]1o\)", "(10)", fixed)
    fixed = re.sub(r"\(8o\)", "(80)", fixed)
    fixed = re.sub(r"\banios\b", "años", fixed)
    fixed = re.sub(r"(?<=\))anos\b", " años", fixed)
    fixed = re.sub(r"(?<=\))ano\b", " año", fixed)
    return fixed


def split_article_5_3_7_1(
    body: str, base_meta: dict[str, str | int | None]
) -> list[tuple[ChunkType, str, dict[str, str | int | None]]]:
    """Sub-divide el Artículo 5.3.7.1 por subtrámite para evitar contaminación en RAG."""
    # Limpiar cabecera existente para reconstruirla por subtrámite
    clean_body = re.sub(r"^\[Norma:[^\]]+\]\s*", "", body).strip()
    common_match = re.search(r"8\.ElOrganismo|10\.\s*Validacion", clean_body)
    common_tail = clean_body[common_match.start() :].strip() if common_match else ""
    main_part = clean_body[: common_match.start()].strip() if common_match else clean_body

    # Localizar offsets de cada bloque temático dentro de main_part
    anchors: list[tuple[int, str, str]] = []
    markers: tuple[tuple[str, str, str], ...] = (
        ("carroceria", "Cambio de carrocería y solicitud general", "1.Presentacion"),
        (
            "combustible",
            "Cambio de combustible (gas natural vehicular / GNV)",
            "3.Cuandocorresponda",
        ),
        ("motor", "Cambio de motor", "verificaralafacturaelectronicadeventa"),
        ("color", "Cambio de color", "5.Cuandocorresponda"),
        ("blindaje", "Blindaje o desmonte de blindaje", "6.Cuandocorresponda"),
        ("regrabacion", "Regrabación de motor, serial, chasis o VIN", "7.Cuando corresponda"),
    )
    for sub_key, label, marker in markers:
        idx = main_part.find(marker)
        if idx != -1:
            anchors.append((idx, sub_key, label))

    if len(anchors) < 2:
        return [("texto_legal", body, base_meta)]

    anchors.sort(key=lambda item: item[0])
    results: list[tuple[ChunkType, str, dict[str, str | int | None]]] = []
    for i, (start_idx, sub_key, label) in enumerate(anchors):
        end_idx = anchors[i + 1][0] if i + 1 < len(anchors) else len(main_part)
        segment = main_part[start_idx:end_idx].strip()
        if not segment:
            continue
        header = (
            "[Norma: Resolución 20233040017145 de 2023 (modifica Res. 20223040045295) | "
            "Alcance: Nacional | Sección: Sección 7 — Cambio de Características | "
            f"Artículo: Artículo 5.3.7.1 | Trámite: cambio_caracteristicas | "
            f"Subtrámite: {label}]"
        )
        # Anexar validaciones comunes (SOAT, SIMIT, pago) a los subtrámites principales
        if common_tail and sub_key in ("combustible", "color", "motor", "carroceria"):
            chunk_text = f"{header}\n\n{segment}\n\n{common_tail}"
        else:
            chunk_text = f"{header}\n\n{segment}"
        sub_meta = dict(base_meta)
        sub_meta["sub_tramite"] = sub_key
        results.append(("texto_legal", chunk_text, sub_meta))
    return results


def parse_processed_resolucion_md(
    md_path: Path, vigencia: int, embedding_model: str
) -> list[tuple[ChunkType, str, dict[str, str | int | None]]]:
    """Lee ``data/processed/res_20233040017145_limpio.md`` conservando su llave ``tramite``."""
    content = md_path.read_text(encoding="utf-8")
    sections = re.split(r"(?m)^(?=## Artículo )", content)
    items: list[tuple[ChunkType, str, dict[str, str | int | None]]] = []
    for sec in sections:
        sec_str = sec.strip()
        header_match = re.match(
            r"^## Artículo\s+([^\s(]+)\s+\(([^)]+)\)\s*\n+(.*)$",
            sec_str,
            re.DOTALL,
        )
        if not header_match:
            continue
        articulo = header_match.group(1).strip()
        tramite_key = header_match.group(2).strip()
        body = header_match.group(3).strip()
        if articulo == "5.2.2.6":
            body = _clean_ocr_5226(body)
        meta: dict[str, str | int | None] = {
            "doc_fuente": "Resolución 20233040017145 de 2023",
            "tenant_id": "nacional",
            "vigencia": vigencia,
            "articulo": articulo,
            "tramite": tramite_key,
            "embedding_model": embedding_model,
        }
        if articulo == "5.3.7.1":
            items.extend(split_article_5_3_7_1(body, meta))
        else:
            items.append(("texto_legal", body, meta))
    return items


async def ingest_structured_items(
    items: list[tuple[ChunkType, str, dict[str, str | int | None]]],
    tenant_id: str,
    doc_fuente: str,
    vigencia: int,
    active: bool,
    deactivate_legacy: bool,
) -> int:
    """Ingesta de forma idempotente chunks ya estructurados con metadata individual."""
    settings = get_settings()
    engine = create_database_engine(settings)
    try:
        if deactivate_legacy:
            deactivated = await deactivate_legacy_documents(engine)
            print(f"Documentos anteriores desactivados: {deactivated} chunks")

        await validate_ingestion_target(engine, tenant_id, doc_fuente, replace_existing=True)
        embedding_provider = create_embedding_provider(settings.embedding_factory)
        vectors = await embedding_provider.embed_documents([body for _, body, _ in items])
        validate_embeddings(vectors, len(items))

        rows: list[dict[str, object]] = [
            {
                "tenant_id": tenant_id,
                "vigencia": vigencia,
                "vigencia_activa": active,
                "doc_fuente": doc_fuente,
                "tipo_chunk": chunk_type,
                "contenido_markdown": body,
                "embedding": json.dumps(vector, separators=(",", ":")),
                "metadata": json.dumps(meta, ensure_ascii=False),
            }
            for (chunk_type, body, meta), vector in zip(items, vectors, strict=True)
        ]
        return await persist_chunks(
            engine, rows, tenant_id, doc_fuente, replace_existing=True
        )
    finally:
        await engine.dispose()


def main() -> None:
    """Valida o ingesta un documento en PostgreSQL/pgvector."""
    parser = argparse.ArgumentParser(description="Ingesta documentos de tránsito en pgvector.")
    parser.add_argument("source", type=Path, help="Archivo PDF, Markdown o TXT UTF-8.")
    parser.add_argument(
        "--tenant-id", type=str, default="nacional", help="Tenant ID ('nacional' o sede)."
    )
    parser.add_argument("--doc-fuente", type=str, default="", help="Nombre de la norma.")
    parser.add_argument("--vigencia", type=int, required=True, help="Año de la norma o tarifa.")
    parser.add_argument("--tramite", type=str, default=None, help="Trámite único asociado.")
    parser.add_argument(
        "--active",
        action="store_true",
        help="Marcar el documento vigente; úselo solo tras verificar su vigencia oficial.",
    )
    parser.add_argument(
        "--replace-existing",
        action="store_true",
        help="Reemplazar los fragmentos existentes del mismo tenant y doc_fuente.",
    )
    parser.add_argument(
        "--deactivate-legacy",
        action="store_true",
        help="Desactiva chunks previos de Res. 12379/2012 y manual antiguo.",
    )
    parser.add_argument(
        "--processed-mode",
        choices=["auto", "tarifas_giron", "resolucion_mt"],
        default="auto",
        help="Modo especializado para archivos ya procesados en data/processed/.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Mostrar fragmentos sin llamar al proveedor de embeddings ni escribir en BD.",
    )
    arguments = parser.parse_args()

    source_path = arguments.source
    emb_model = get_settings().embedding_model

    if arguments.processed_mode == "tarifas_giron":
        items = parse_processed_tarifas_md(source_path, arguments.vigencia, emb_model)
        print(f"Tarifario Girón: {len(items)} tablas vehiculares listas.")
        if arguments.dry_run:
            return
        inserted = asyncio.run(
            ingest_structured_items(
                items,
                tenant_id="giron",
                doc_fuente="Tarifario Oficial de Tránsito de Girón",
                vigencia=arguments.vigencia,
                active=arguments.active,
                deactivate_legacy=arguments.deactivate_legacy,
            )
        )
        print(f"Ingesta completada: {inserted} fragmentos en 'giron'.")
        return

    if arguments.processed_mode == "resolucion_mt":
        items = parse_processed_resolucion_md(source_path, arguments.vigencia, emb_model)
        print(f"Resolución 20233040017145: {len(items)} chunks listos.")
        if arguments.dry_run:
            return
        inserted = asyncio.run(
            ingest_structured_items(
                items,
                tenant_id="nacional",
                doc_fuente="Resolución 20233040017145 de 2023",
                vigencia=arguments.vigencia,
                active=arguments.active,
                deactivate_legacy=arguments.deactivate_legacy,
            )
        )
        print(f"Ingesta completada: {inserted} fragmentos en 'nacional'.")
        return
    content = read_document(source_path)

    doc_fuente = arguments.doc_fuente or source_path.stem.replace("_", " ").title()
    meta = {
        "doc_fuente": doc_fuente,
        "tenant_id": arguments.tenant_id,
        "vigencia": arguments.vigencia,
        "tramite": arguments.tramite,
        "embedding_model": get_settings().embedding_model,
    }

    chunks = split_markdown(content, default_metadata=meta)
    if not chunks:
        raise ValueError("No se obtuvieron fragmentos útiles del documento.")

    print(f"Fragmentos detectados: {len(chunks)}")
    for idx, (chunk_type, block) in enumerate(chunks[:5], 1):
        lines = block.splitlines()
        header = lines[0] if lines else ""
        first_line = lines[2] if len(lines) > 2 else (lines[1] if len(lines) > 1 else "")
        tokens = estimate_tokens(block)
        print(f"[{idx:02d}] [{chunk_type}] (~{tokens} tokens)")
        print(f"     Cabecera: {header}")
        print(f"     Inicio:   {first_line[:90]}")

    if arguments.dry_run:
        print("Dry run: no se generaron embeddings ni se modificó PostgreSQL.")
        return

    inserted = asyncio.run(ingest(chunks, meta, arguments.active, arguments.replace_existing))
    status = "vigente" if arguments.active else "inactivo"
    print(f"Ingesta completada: {inserted} fragmentos ({status}) en '{arguments.tenant_id}'.")


if __name__ == "__main__":
    main()
