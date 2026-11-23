import pytest

from scripts.ingest_documents import (
    pdf_to_markdown,
    split_markdown,
    validate_embeddings,
)


def test_pdf_to_markdown_keeps_articles_and_discards_cover_text() -> None:
    extracted = (
        "RESOLUCIÓN 12379 DE 2012\n"
        "CONSIDERANDO: texto previo\n\n"
        "Artículo 1°. Objeto. La presente resolución...\n\n"
        "Artículo 12. Traspaso. Requisitos del trámite."
    )

    markdown = pdf_to_markdown(extracted)

    assert markdown.startswith("## Artículo 1")
    assert "## Artículo 12" in markdown
    assert "CONSIDERANDO" not in markdown


def test_split_markdown_keeps_neutral_body_text_inside_article() -> None:
    chunks = split_markdown(
        "## Artículo 12: Traspaso\n\n"
        "Para realizar el trámite, presente el formulario y los documentos requeridos.",
        default_metadata={
            "doc_fuente": "Resolución 12379 de 2012",
            "tenant_id": "nacional",
            "vigencia": 2012,
            "tramite": None,
        },
    )

    assert len(chunks) == 1
    assert "presente el formulario" in chunks[0][1]
    assert "| Trámite: general]" in chunks[0][1]


def test_validate_embeddings_rejects_wrong_dimension() -> None:
    with pytest.raises(ValueError, match="1024"):
        validate_embeddings([[0.1] * 1023], expected_count=1)
