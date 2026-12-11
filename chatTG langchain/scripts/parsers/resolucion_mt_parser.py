"""Parser estructural y chunking jerárquico para ``20233040017145.pdf`` (Nacional).

Implementa la Fase 2 del pipeline de ingesta:
1. Limpieza de encabezados repetidos en las 45 páginas, exclusión de ``CONSIDERANDO``
   (páginas 1–4) y exclusión de firmas/cuadro V.B. final (página 45).
2. Segmentación por artículo interno modificado (``Artículo 5.x.x.x``), evitando
   partir por los artículos contenedores externos (ej. Artículo 18, Artículo 22).
3. Corrección controlada de erratas del documento original (Art. 21 -> 5.3.1.4.1;
   dos Art. 34 -> 5.6.1.4.2 y 5.6.3.11).
4. Partición por numerales completos cuando un artículo supera ~800 tokens, con
   solapamiento de 50–100 tokens y nota puente del artículo padre.
5. Inyección de cabecera contextual y generación de ``data/processed/res_20233040017145_limpio.md``.
"""

import argparse
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader

_REPEATED_HEADER_PATTERN = re.compile(
    r"MINISTERIO\s*DE\s*TRANSPORTE\s+"
    r"RES[O0]LUCI[ÓO0]N\s*N[ÚU]MER[O0]\s*20233040017145\s+"
    r"de\s*28-04-2023\s+"
    r"[^\n]*Por\s*la\s*cual\s*se\s*modifica[^\n]*\n"
    r"[^\n]*disposiciones[^\n]*\n"
    r"[^\n]*Tr[áa]mites[^\n]*",
    re.IGNORECASE | re.MULTILINE,
)

# Artículos internos modificados (5.x.x o 5.x.x.x), tolerando OCR sin espacio tras Articulo.
_INTERNAL_ARTICLE_PATTERN = re.compile(
    r'(?m)^[\s"“\'«]*Art[íi]cu[l1][o0]\s*(5\.\d+\.\d+(?:\.\d+)?)\s*\.?\s*(.*)$',
    re.IGNORECASE,
)
# Errata conocida: Art. 21 remite a 5.3.2.4.1 pero el texto citado es 5.3.1.4.1
# Errata conocida: Art. 34 parágrafo a 5.6.1.4.2
_ART34_PAR_PATTERN = re.compile(
    r'(?m)^[\s"“\'«]*Art[íi]cu[l1][o0]\s*34\.?\s*Adici[óo]nese\s*un\s*par[áa]grafo\s*al\s*'
    r"art[íi]culo\s*5\.6\.1\.4\.2[^\n]*",
    re.IGNORECASE,
)
_SIGNATURE_PATTERN = re.compile(
    r"PUBL[ÍI]QUESE\s*Y\s*C[ÚU]MPLASE.*", re.DOTALL | re.IGNORECASE
)
_NUMERAL_SPLIT_PATTERN = re.compile(r"(?m)(?=^\s*\d+\.\s+[A-ZÁÉÍÓÚÑ])")

_SECCION_LABELS: dict[str, str] = {
    "5.1": "Capítulo 1 — Disposiciones Generales RUNT",
    "5.2.2": "Sección 2 — Licencias de Conducción",
    "5.3.1": "Sección 1 — Matrícula de Vehículos",
    "5.3.2": "Sección 2 — Traspaso de Propiedad",
    "5.3.4": "Sección 4 — Traslado y Radicación de Matrícula",
    "5.3.5": "Sección 5 — Cancelación de Matrícula",
    "5.3.6": "Sección 6 — Rematrícula de Vehículo",
    "5.3.7": "Sección 7 — Cambio de Características",
    "5.3.9": "Sección 9 — Duplicado de Documentos y Placas",
    "5.3.10": "Sección 10 — Importación Temporal",
    "5.3.11": "Sección 11 — Cambio de Servicio (Taxi a Particular)",
    "5.3.12": "Sección 12 — Cambio de Servicio (Especial a Particular)",
    "5.3.13": "Sección 13 — Limitación o Gravamen a la Propiedad",
    "5.5.1": "Capítulo 5 — Cambio de Placas",
    "5.6.1": "Capítulo 6 — Reposición por Desintegración Física",
    "5.6.3": "Capítulo 6 — Plazo de Normalización",
}


@dataclass(frozen=True, slots=True)
class ResolucionChunk:
    """Fragmento normativo limpio y contextualizado de la Resolución 20233040017145.

    Attributes:
        articulo (str): Código del artículo interno (ej. ``5.3.2.1``).
        seccion (str): Nombre legible de la sección o capítulo.
        tramite (str): Llave en la taxonomía unificada de ``metadata->>'tramite'``.
        contenido (str): Contenido con cabecera contextual y nota puente si aplica.
        tokens_est (int): Estimación de tokens del fragmento.
    """

    articulo: str
    seccion: str
    tramite: str
    contenido: str
    tokens_est: int


def estimate_tokens(text: str) -> int:
    """Estima tokens para texto jurídico en español (~3.5 caracteres/token)."""
    cleaned = text.strip()
    if not cleaned:
        return 0
    return max(1, int(len(cleaned) / 3.5))


def map_article_to_tramite(article_code: str) -> str:
    """Mapea un código ``5.x.x.x`` a una de las 12 llaves de taxonomía unificada."""
    if article_code.startswith("5.1."):
        return "general_runt"
    if article_code.startswith("5.2.2."):
        return "licencia_conduccion"
    if article_code.startswith("5.3.1."):
        return "matricula"
    if article_code.startswith("5.3.2."):
        return "traspaso"
    if article_code.startswith("5.3.4."):
        return "traslado_radicado"
    if article_code.startswith("5.3.5."):
        return "cancelacion_matricula"
    if article_code.startswith("5.3.6."):
        return "rematricula"
    if article_code.startswith("5.3.7."):
        return "cambio_caracteristicas"
    if article_code.startswith("5.3.9."):
        return "duplicado"
    if article_code.startswith(("5.3.11.", "5.3.12.")):
        return "cambio_servicio"
    if article_code.startswith("5.3.13."):
        return "alertas_gravamen"
    if article_code.startswith("5.5.1."):
        return "cambio_placa"
    return "general_runt"


def map_article_to_section(article_code: str) -> str:
    """Obtiene la sección legible correspondiente a un código ``5.x.x.x``."""
    parts = article_code.split(".")
    if len(parts) >= 3:
        prefix3 = ".".join(parts[:3])
        if prefix3 in _SECCION_LABELS:
            return _SECCION_LABELS[prefix3]
    if len(parts) >= 2:
        prefix2 = ".".join(parts[:2])
        if prefix2 in _SECCION_LABELS:
            return _SECCION_LABELS[prefix2]
    return "Disposiciones Reglamentarias"


def build_mt_header(seccion: str, articulo: str, tramite: str) -> str:
    """Construye la cabecera contextual obligatoria para la Resolución 20233040017145."""
    return (
        f"[Norma: Resolución 20233040017145 de 2023 (modifica Res. 20223040045295) | "
        f"Alcance: Nacional | Sección: {seccion} | Artículo: {articulo} | "
        f"Trámite: {tramite}]"
    )


def clean_resolucion_text(raw_pages: Sequence[str]) -> str:
    """Elimina encabezados repetidos, CONSIDERANDO inicial y cuadro de firmas final."""
    cleaned_pages: list[str] = []
    for page_text in raw_pages:
        no_header = _REPEATED_HEADER_PATTERN.sub("", page_text)
        cleaned_pages.append(no_header.strip())

    joined = "\n\n".join(p for p in cleaned_pages if p)

    # Descartar CONSIDERANDO hasta el primer artículo interno modificado (5.1.1)
    first_internal = re.search(
        r'(?m)^[\s"“\'«]*Art[íi]cu[l1][o0]\s*5\.1\.1\b', joined, re.IGNORECASE
    )
    if first_internal:
        joined = joined[first_internal.start() :]

    # Descartar firmas y cuadro V.B. final
    joined = _SIGNATURE_PATTERN.sub("", joined)

    # Normalizar errata conocida del primer Artículo 34 -> marcador 5.6.1.4.2
    joined = _ART34_PAR_PATTERN.sub(
        "Artículo 5.6.1.4.2. Parágrafo sobre reposición e IPAT (Art. 34).",
        joined,
    )
    # Limpiar líneas cortas de contenedores externos ("Artículo 18. Sustitúyase...")
    joined = re.sub(
        r'(?m)^[\s"“\'«]*Art[íi]cu[l1][o0]\s*(?!5\.)\d+\.?\s*'
        r"(?:Modif[íi]quese|Sustit[úu]yase|Adici[óo]nese|Modif[íi]car)[^\n]*"
        r'(?:\n(?![“"\'\s]*Art[íi]cu[l1][o0]|\s*[“"\'\s]*SECCI[ÓO]N)[^\n]*){0,2}',
        "",
        joined,
        flags=re.IGNORECASE,
    )
    joined = re.sub(r"\n{3,}", "\n\n", joined)
    return joined.strip()


def _split_article_with_bridge(
    article_code: str,
    body: str,
    max_tokens: int = 800,
) -> list[str]:
    """Divide artículos extensos respetando numerales con solapamiento y nota puente."""
    if estimate_tokens(body) <= max_tokens:
        return [body.strip()]

    segments = [s.strip() for s in _NUMERAL_SPLIT_PATTERN.split(body) if s.strip()]
    if len(segments) <= 1:
        segments = [p.strip() for p in body.split("\n\n") if p.strip()]

    parts: list[str] = []
    current: list[str] = []

    for seg in segments:
        candidate = "\n\n".join(current + [seg])
        if estimate_tokens(candidate) > max_tokens and current:
            chunk_text = "\n\n".join(current)
            if parts:
                chunk_text = f"[Nota: Continuación de Artículo {article_code}]\n\n{chunk_text}"
            parts.append(chunk_text)
            # Solapamiento de 50-100 tokens conservando el último bloque si es breve
            overlap = current[-1]
            if 20 <= estimate_tokens(overlap) <= 100:
                current = [overlap, seg]
            else:
                current = [seg]
        else:
            current = current + [seg]

    if current:
        chunk_text = "\n\n".join(current)
        if parts:
            chunk_text = f"[Nota: Continuación de Artículo {article_code}]\n\n{chunk_text}"
        parts.append(chunk_text)

    return parts


def _extract_pages_with_ocr_fallback(pdf_path: Path) -> list[str]:
    """Extrae texto por página con ``pypdf`` y aplica OCR local si es escaneada.

    Usa ``pymupdf`` + ``rapidocr_onnxruntime`` únicamente en las páginas donde
    ``pypdf`` devuelve menos de 50 caracteres, y cachea el resultado OCR en
    ``data/processed/.ocr_cache_<nombre>.json`` para re-ejecuciones rápidas.
    """
    cache_path = Path("data/processed") / f".ocr_cache_{pdf_path.stem}.json"
    if cache_path.is_file():
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
        if isinstance(cached, list) and all(isinstance(p, str) for p in cached):
            print(f"Usando caché OCR local: {cache_path}")
            return cached

    reader = PdfReader(str(pdf_path))
    raw_pages = [page.extract_text() or "" for page in reader.pages]

    scanned_indices = [i for i, txt in enumerate(raw_pages) if len(txt.strip()) < 50]
    if not scanned_indices:
        return raw_pages

    try:
        import pymupdf
        from rapidocr_onnxruntime import RapidOCR
    except ImportError as exc:
        raise ValueError(
            f"Las páginas {[i + 1 for i in scanned_indices[:5]]}... son escaneadas "
            "sin texto seleccionable. Instala 'pymupdf' y 'rapidocr-onnxruntime' "
            "para procesarlas automáticamente."
        ) from exc

    print(
        f"Detectadas {len(scanned_indices)} páginas escaneadas; ejecutando OCR local..."
    )
    ocr_engine = RapidOCR()
    doc = pymupdf.open(str(pdf_path))
    try:
        for idx in scanned_indices:
            page = doc.load_page(idx)
            pix = page.get_pixmap(dpi=180)
            img_bytes = pix.tobytes("png")
            result, _ = ocr_engine(img_bytes)
            if result:
                raw_pages[idx] = "\n".join(item[1] for item in result)
            if (idx + 1) % 10 == 0 or idx == scanned_indices[-1]:
                print(f"  OCR completado hasta página {idx + 1}/{len(raw_pages)}")
    finally:
        doc.close()

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(raw_pages, ensure_ascii=False), encoding="utf-8")
    return raw_pages


def parse_resolucion_pdf(pdf_path: Path, max_tokens: int = 800) -> list[ResolucionChunk]:
    """Extrae y segmenta ``20233040017145.pdf`` por artículos internos ``5.x.x.x``.

    Args:
        pdf_path (Path): Ruta al PDF de la Resolución 20233040017145.
        max_tokens (int): Techo de tokens por fragmento antes de dividir con nota puente.

    Returns:
        list[ResolucionChunk]: Fragmentos listos para auditar e indexar.

    Raises:
        FileNotFoundError: Si ``pdf_path`` no existe.
        ValueError: Si no se logra extraer texto seleccionable del PDF.
    """
    if not pdf_path.is_file():
        raise FileNotFoundError(f"No se encontró el PDF normativo: {pdf_path}")

    raw_pages = _extract_pages_with_ocr_fallback(pdf_path)
    cleaned_text = clean_resolucion_text(raw_pages)

    if not cleaned_text.strip():
        raise ValueError(
            "El PDF no contiene texto seleccionable suficiente; requiere OCR previo."
        )

    matches = list(_INTERNAL_ARTICLE_PATTERN.finditer(cleaned_text))
    if not matches:
        raise ValueError("No se detectaron artículos internos 'Artículo 5.x.x.x' en el texto.")

    chunks: list[ResolucionChunk] = []
    for idx, match in enumerate(matches):
        article_code = match.group(1).strip()
        start = match.start()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(cleaned_text)
        article_body = cleaned_text[start:end].strip().strip('"“”')

        seccion = map_article_to_section(article_code)
        tramite = map_article_to_tramite(article_code)
        header = build_mt_header(
            seccion=seccion, articulo=f"Artículo {article_code}", tramite=tramite
        )

        for sub_body in _split_article_with_bridge(
            article_code, article_body, max_tokens=max_tokens
        ):
            full_text = f"{header}\n\n{sub_body}"
            chunks.append(
                ResolucionChunk(
                    articulo=article_code,
                    seccion=seccion,
                    tramite=tramite,
                    contenido=full_text,
                    tokens_est=estimate_tokens(full_text),
                )
            )

    return chunks


def render_resolucion_markdown(chunks: Sequence[ResolucionChunk]) -> str:
    """Renderiza los chunks limpios en un Markdown auditable por artículo."""
    blocks: list[str] = [
        "# Resolución 20233040017145 de 2023 — Ministerio de Transporte (Texto Limpio)",
        "",
        "> **Alcance:** Nacional (`tenant_id = nacional`) | "
        "**Modifica:** Resolución 20223040045295 de 2022",
        "",
    ]
    for ch in chunks:
        blocks.append(f"## Artículo {ch.articulo} ({ch.tramite})")
        blocks.append("")
        blocks.append(ch.contenido)
        blocks.append("")
    return "\n".join(blocks).strip() + "\n"


def main() -> None:
    """Ejecuta la limpieza, chunking jerárquico y guardado del Markdown intermedio."""
    parser = argparse.ArgumentParser(
        description="Extrae y segmenta 20233040017145.pdf por artículos internos 5.x.x.x."
    )
    parser.add_argument(
        "--pdf",
        type=Path,
        default=Path("data/documentos/20233040017145.pdf"),
        help="Ruta al PDF 20233040017145.pdf.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/processed/res_20233040017145_limpio.md"),
        help="Ruta de salida para el Markdown limpio auditable.",
    )
    args = parser.parse_args()

    chunks = parse_resolucion_pdf(args.pdf)
    markdown = render_resolucion_markdown(chunks)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(markdown, encoding="utf-8")

    print(f"Total chunks generados: {len(chunks)}")
    by_tramite: dict[str, int] = {}
    for ch in chunks:
        by_tramite[ch.tramite] = by_tramite.get(ch.tramite, 0) + 1
    for t_key, count in sorted(by_tramite.items()):
        print(f"  - {t_key}: {count} chunks")
    print(f"Archivo generado: {args.output}")


if __name__ == "__main__":
    main()
