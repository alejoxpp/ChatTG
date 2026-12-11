"""Extractor, limpiador y validador aritmético para ``reporte_tarifas.pdf`` (Girón).

Separa responsabilidades siguiendo SRP:
1. Extracción de texto desde PDF con ``pypdf``.
2. Corrección controlada de artefactos OCR de bordes (``10``, ``To``, ``lo`` -> ``0``)
   y separación de filas fusionadas.
3. Validación aritmética obligatoria (checksum: suma de 9 conceptos == TOTAL).
4. Generación de Markdown limpio con 4 secciones ``tabla_tarifa`` independientes
   (AUTO, MOTO, MAQ, SEMI) y cabeceras contextuales.
"""

import argparse
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from pypdf import PdfReader

from app.core.config import get_settings

CLASE_LABELS: dict[str, str] = {
    "AUTO": "Automóvil, camioneta o campero",
    "MOTO": "Motocicleta",
    "MAQ": "Maquinaria agrícola, industrial o de construcción autopropulsada",
    "SEMI": "Remolque o semirremolque",
}

TRAMITE_TAXONOMY: dict[str, str] = {
    "traspaso": "traspaso",
    "traspaso persona indeterminada": "traspaso",
    "sucesion o adjudicacion": "traspaso",
    "matricula inicial": "matricula",
    "traslado de cuenta": "traslado_radicado",
    "radicado de cuenta": "traslado_radicado",
    "cancelacion de matricula": "cancelacion_matricula",
    "rematricula": "rematricula",
    "blindado": "cambio_caracteristicas",
    "cambio de cabina": "cambio_caracteristicas",
    "cambio de capacidad": "cambio_caracteristicas",
    "cambio de carroceria": "cambio_caracteristicas",
    "cambio de color": "cambio_caracteristicas",
    "cambio de combustible": "cambio_caracteristicas",
    "cambio de motor": "cambio_caracteristicas",
    "regrabar chasis": "cambio_caracteristicas",
    "regrabar motor": "cambio_caracteristicas",
    "regrabar serie": "cambio_caracteristicas",
    "repotenciacion": "cambio_caracteristicas",
    "duplicado de placa": "duplicado",
    "duplicado licencia transito": "duplicado",
    "cambio de servicio": "cambio_servicio",
    "inscripcion de alerta": "alertas_gravamen",
    "levantamiento de alerta": "alertas_gravamen",
    "medida cautelar": "alertas_gravamen",
    "cambio de placas": "cambio_placa",
    "cambio de empresa": "general_runt",
    "certificado de paz y salvo": "general_runt",
    "certificado de propiedad": "general_runt",
    "certificado de tradicion": "general_runt",
    "costas procesales": "general_runt",
    "desvinculacion empresa": "general_runt",
    "sellado taximetro": "general_runt",
    "tarjeta de operacion desvinculacion": "general_runt",
    "tarjeta de operacion duplicado": "general_runt",
    "tarjeta de operacion refrendacion": "general_runt",
}

_ROW_PATTERN = re.compile(
    r"^(?P<tramite>[A-Za-zÁÉÍÓÚÑáéíóúñ\s]+?)\s+"
    r"(?P<clase>AUTO|MOTO|MAQ\.?|SEMI)\s+"
    r"(?P<nums>(?:[0-9,\.]+|To|lo|I0|l0|O)\s+){9}"
    r"\$?(?P<total>[0-9,\.]+)$",
    re.IGNORECASE,
)
_ARTIFACT_TOKENS = {"10", "to", "lo", "i0", "l0", "o"}


@dataclass(frozen=True, slots=True)
class TarifaRow:
    """Representa una fila tarifaria extraída y validada aritméticamente.

    Attributes:
        tramite (str): Nombre oficial del trámite en el tarifario.
        tramite_key (str): Llave unificada en la taxonomía del sistema.
        clase (str): Sigla de clase vehicular (``AUTO``, ``MOTO``, ``MAQ``, ``SEMI``).
        conceptos (tuple[int, ...]): Los 9 conceptos numéricos de la fila.
        total (int): Valor total declarado en la columna ``TOTAL``.
        checksum_ok (bool): ``True`` si ``sum(conceptos) == total``.
        was_ocr_cleaned (bool): ``True`` si se corrigió algún artefacto de borde.
        raw_line (str): Línea original extraída del PDF para trazabilidad.
    """

    tramite: str
    tramite_key: str
    clase: str
    conceptos: tuple[int, ...]
    total: int
    checksum_ok: bool
    was_ocr_cleaned: bool
    raw_line: str


def _parse_int(token: str) -> int:
    """Convierte un token numérico con comas o signo pesos a entero."""
    cleaned = token.replace("$", "").replace(",", "").replace(".", "").strip()
    return int(cleaned)


def _normalize_tramite_key(tramite: str) -> str:
    """Mapea el nombre de trámite del tarifario a la taxonomía unificada."""
    norm = re.sub(r"\s+", " ", tramite.lower().strip())
    return TRAMITE_TAXONOMY.get(norm, "general_runt")


def _split_merged_lines(raw_text: str) -> list[str]:
    """Separa líneas cuando el extractor PDF fusiona dos filas consecutivas."""
    # Si aparece un total "$123,456" seguido de texto en la misma línea, partir ahí.
    unmerged = re.sub(r"(\$[0-9,\.]+)\s+(?=[A-Za-z])", r"\1\n", raw_text)
    lines: list[str] = []
    for line in unmerged.splitlines():
        stripped = re.sub(r"\s+", " ", line).strip()
        if not stripped:
            continue
        if stripped.startswith(("SECRETARIA", "GIRON", "REPORTE", "TRAMITE CLASE")):
            continue
        lines.append(stripped)
    return lines


def _resolve_concepts_with_checksum(
    tokens: list[str], total: int
) -> tuple[tuple[int, ...], bool, bool]:
    """Intenta validar ``sum(tokens) == total`` limpiando artefactos OCR si aplica.

    Returns:
        tuple[tuple[int, ...], bool, bool]: ``(conceptos, checksum_ok, was_cleaned)``.
    """
    numeric_values: list[int] = []
    artifact_indices: list[int] = []

    for idx, tok in enumerate(tokens):
        low = tok.lower()
        if low in {"to", "lo", "i0", "l0", "o"}:
            numeric_values.append(0)
            artifact_indices.append(idx)
        else:
            val = _parse_int(tok)
            numeric_values.append(val)
            if tok == "10":
                artifact_indices.append(idx)

    if sum(numeric_values) == total:
        was_cleaned = any(
            tokens[i].lower() in {"to", "lo", "i0", "l0", "o"} for i in artifact_indices
        )
        return tuple(numeric_values), True, was_cleaned

    # Probar convirtiendo los "10" (cero pegado al borde) a 0 si la suma cuadra.
    candidate = list(numeric_values)
    changed = False
    for idx in artifact_indices:
        if tokens[idx] == "10":
            candidate[idx] = 0
            changed = True
            if sum(candidate) == total:
                return tuple(candidate), True, True

    return tuple(numeric_values), False, changed


def parse_tarifas_pdf(pdf_path: Path) -> tuple[list[TarifaRow], list[str]]:
    """Extrae y parsea todas las filas de ``reporte_tarifas.pdf``.

    Args:
        pdf_path (Path): Ruta al archivo PDF oficial de tarifas.

    Returns:
        tuple[list[TarifaRow], list[str]]: Filas parseadas y líneas no reconocidas.

    Raises:
        FileNotFoundError: Si ``pdf_path`` no existe.
    """
    if not pdf_path.is_file():
        raise FileNotFoundError(f"No se encontró el PDF de tarifas: {pdf_path}")

    reader = PdfReader(str(pdf_path))
    full_text = "\n".join(page.extract_text() or "" for page in reader.pages)
    lines = _split_merged_lines(full_text)

    rows: list[TarifaRow] = []
    unparsed: list[str] = []

    for line in lines:
        match = _ROW_PATTERN.match(line)
        if not match:
            # Filtrar líneas de encabezado o pie si aparecieran
            if "$" in line or any(c in line for c in ("AUTO", "MOTO", "MAQ", "SEMI")):
                unparsed.append(line)
            continue

        tramite = match.group("tramite").strip()
        clase = match.group("clase").upper().replace(".", "")
        # Extraer los 9 tokens numéricos previos al TOTAL
        body_after_clase = (
            line[match.end("clase") : match.start("total")]
            .strip()
            .rstrip("$")
            .strip()
        )
        concept_tokens = body_after_clase.split()
        total = _parse_int(match.group("total"))

        if len(concept_tokens) != 9:
            unparsed.append(line)
            continue

        conceptos, checksum_ok, was_cleaned = _resolve_concepts_with_checksum(
            concept_tokens, total
        )
        rows.append(
            TarifaRow(
                tramite=tramite,
                tramite_key=_normalize_tramite_key(tramite),
                clase=clase,
                conceptos=conceptos,
                total=total,
                checksum_ok=checksum_ok,
                was_ocr_cleaned=was_cleaned,
                raw_line=line,
            )
        )

    return rows, unparsed


def validate_checksums(
    rows: Sequence[TarifaRow],
) -> tuple[list[TarifaRow], list[TarifaRow]]:
    """Separa las filas con checksum válido de las que requieren revisión manual."""
    valid = [r for r in rows if r.checksum_ok]
    alerts = [r for r in rows if not r.checksum_ok]
    return valid, alerts


def format_cop(value: int) -> str:
    """Formatea un entero en pesos colombianos con separador de miles por punto."""
    return f"${value:,}".replace(",", ".") + " COP"


def render_tarifas_markdown(
    rows: Sequence[TarifaRow],
    vigencia: int,
    embedding_model: str,
) -> str:
    """Genera el Markdown limpio con 4 secciones ``tabla_tarifa`` por clase vehicular.

    Args:
        rows (Sequence[TarifaRow]): Filas válidas (``checksum_ok=True``).
        vigencia (int): Año de vigencia asignado al tarifario.
        embedding_model (str): Identificador del modelo de embeddings en `.env`.

    Returns:
        str: Contenido Markdown auditable listo para ``data/processed/tarifas_giron_limpio.md``.
    """
    sections: list[str] = [
        "# Tarifario Oficial de Trámites Vehiculares — Secretaría de Tránsito de Girón",
        "",
        (
            f"> **Vigencia:** {vigencia} | **Alcance:** Tránsito de Girón (`tenant_id = giron`) | "
            f"**Modelo embeddings:** `{embedding_model}`"
        ),
        (
            "> **Nota importante:** Este tarifario oficial cubre exclusivamente trámites de "
            "vehículos automotores, motocicletas, maquinaria y remolques/semirremolques. "
            "**No incluye tarifas de licencias de conducción**."
        ),
        "",
    ]

    for clase in ("AUTO", "MOTO", "MAQ", "SEMI"):
        clase_rows = [r for r in rows if r.clase == clase]
        if not clase_rows:
            continue
        label = CLASE_LABELS[clase]
        header = (
            f"[Norma: Tarifario Oficial Tránsito de Girón | Alcance: giron | "
            f"Vigencia: {vigencia} | Clase: {clase} ({label}) | "
            f"Tipo: tabla_tarifa | Embeddings: {embedding_model}]"
        )
        sections.append(f"## Tarifas para {label} ({clase})")
        sections.append("")
        sections.append(header)
        sections.append("")
        sections.append("| Trámite | Llave Taxonomía | Clase Vehicular | Valor Total |")
        sections.append("| :--- | :--- | :--- | :--- |")
        for row in clase_rows:
            sections.append(
                f"| {row.tramite} | {row.tramite_key} | {label} ({clase}) | "
                f"{format_cop(row.total)} |"
            )
        sections.append("")

    return "\n".join(sections).strip() + "\n"


def main() -> None:
    """Ejecuta la extracción, validación aritmética y generación de Markdown."""
    settings = get_settings()
    default_year = datetime.now().year
    parser = argparse.ArgumentParser(
        description="Extrae y valida aritméticamente reporte_tarifas.pdf de Girón."
    )
    parser.add_argument(
        "--pdf",
        type=Path,
        default=Path("data/documentos/reporte_tarifas.pdf"),
        help="Ruta al PDF reporte_tarifas.pdf.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/processed/tarifas_giron_limpio.md"),
        help="Ruta de salida para el Markdown limpio auditable.",
    )
    parser.add_argument(
        "--vigencia-tarifas",
        type=int,
        default=default_year,
        help="Año de vigencia del tarifario.",
    )
    args = parser.parse_args()

    rows, unparsed = parse_tarifas_pdf(args.pdf)
    valid, alerts = validate_checksums(rows)

    print(f"Total filas parseadas: {len(rows)}")
    print(f"Filas con checksum válido: {len(valid)}")
    print(f"Filas con alertas (revisión manual): {len(alerts)}")
    print(f"Líneas no reconocidas: {len(unparsed)}")

    # Verificar casos ancla de Traspaso
    print("\n--- Verificación Casos Ancla (Traspaso) ---")
    for clase in ("AUTO", "MOTO", "MAQ", "SEMI"):
        match = next(
            (r for r in valid if r.clase == clase and r.tramite.lower() == "traspaso"),
            None,
        )
        val_str = format_cop(match.total) if match else "NO ENCONTRADO"
        print(f"  Traspaso | {clase}: {val_str}")

    if alerts:
        print("\n--- ALERTAS DE CHECKSUM (NO INDEXADAS) ---")
        for a in alerts:
            print(
                f"  [ALERTA] {a.tramite} ({a.clase}): "
                f"suma={sum(a.conceptos)} != total={a.total} | raw={a.raw_line}"
            )

    if unparsed:
        print("\n--- LÍNEAS NO RECONOCIDAS ---")
        for line in unparsed:
            print(f"  [UNPARSED] {line}")

    markdown = render_tarifas_markdown(
        valid, vigencia=args.vigencia_tarifas, embedding_model=settings.embedding_model
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(markdown, encoding="utf-8")
    print(f"\nArchivo generado: {args.output}")


if __name__ == "__main__":
    main()
