import pytest
from app.ingestion import ocr
from app.ingestion.extractors.base import ExtractionError, IngestionLimits
from app.ingestion.extractors.image import extract_image
from app.ingestion.extractors.pdf import extract_pdf
from app.ingestion.registry import default_registry


class FakeOcrProvider:
    name = "fake-ocr"

    def __init__(self, text: str = "Recognized text\n\nSecond OCR paragraph") -> None:
        self.text = text
        self.calls = 0

    def extract_text(self, image_bytes: bytes) -> str:
        self.calls += 1
        assert image_bytes
        return self.text


def _extract(make_context, source_type, data, filename):
    context = make_context(source_type, data, filename=filename)
    return default_registry.extract(context)


def test_pdf_extracts_pages_headings_and_provenance(make_context, make_pdf):
    result = _extract(make_context, "pdf", make_pdf(), "architecture.pdf")
    assert result.status == "completed"
    assert [block.block_type for block in result.blocks] == [
        "heading",
        "paragraph",
        "heading",
        "paragraph",
    ]
    first, second, third, fourth = result.blocks
    assert first.content == "System Architecture"
    assert first.heading_path == ["System Architecture"]
    assert first.provenance["page"] == 1
    assert first.provenance["paragraph_index"] == 1
    assert first.provenance["bbox"]
    assert second.block_type == "paragraph"
    assert second.provenance["page"] == 1
    assert second.provenance["paragraph_index"] == 2
    assert third.content == "Data Model"
    assert third.heading_path == ["System Architecture", "Data Model"]
    assert third.provenance["page"] == 2
    assert third.provenance["paragraph_index"] == 1
    assert fourth.provenance["page"] == 2
    assert fourth.provenance["paragraph_index"] == 2
    assert result.metadata["page_count"] == 2
    assert result.metadata["title"] == "DocuMind Test PDF"
    assert result.metadata["author"] == "DocuMind Tests"


def test_pdf_scanned_page_uses_configured_ocr_provider(make_context, make_pdf):
    provider = FakeOcrProvider("Scanned heading\n\nScanned paragraph")
    ocr.set_ocr_provider_for_tests(provider)
    result = _extract(make_context, "pdf", make_pdf([[]]), "scan.pdf")
    assert result.status == "completed"
    assert provider.calls == 1
    assert [block.content for block in result.blocks] == [
        "Scanned heading",
        "Scanned paragraph",
    ]
    assert all(block.provenance["ocr"] is True for block in result.blocks)
    assert [block.provenance["paragraph_index"] for block in result.blocks] == [1, 2]
    assert result.blocks[0].metadata["ocr_provider"] == "fake-ocr"


def test_pdf_scanned_page_without_ocr_fails_with_classified_error(
    make_context, make_pdf
):
    ocr.set_ocr_provider_for_tests(None)
    result = _extract(make_context, "pdf", make_pdf([[]]), "scan.pdf")
    assert result.status == "failed"
    assert result.blocks == []
    assert result.errors[0]["code"] == "ocr_unavailable"
    assert result.metadata["page_count"] == 1


def test_pdf_ocr_without_text_is_reported_as_malformed(make_context, make_pdf):
    ocr.set_ocr_provider_for_tests(FakeOcrProvider("   "))
    result = _extract(make_context, "pdf", make_pdf([[]]), "scan.pdf")
    assert result.status == "failed"
    assert result.errors[0]["code"] == "malformed_content"
    assert any("OCR returned no text" in warning for warning in result.warnings)


def test_encrypted_pdf_is_rejected(make_context, make_encrypted_pdf):
    with pytest.raises(ExtractionError) as exc_info:
        extract_pdf(make_context("pdf", make_encrypted_pdf(), filename="locked.pdf"))
    assert exc_info.value.code == "invalid_file"


def test_docx_preserves_heading_lists_tables_and_provenance(make_context, make_docx):
    result = _extract(make_context, "docx", make_docx(), "design.docx")
    assert result.status == "completed"
    types = [block.block_type for block in result.blocks]
    assert types == [
        "heading",
        "paragraph",
        "heading",
        "paragraph",
        "list",
        "list",
        "table",
        "paragraph",
    ]
    headings = [block for block in result.blocks if block.block_type == "heading"]
    assert [heading.content for heading in headings] == ["Architecture", "Components"]
    assert headings[1].heading_path == ["Architecture", "Components"]
    lists = [block for block in result.blocks if block.block_type == "list"]
    assert lists[0].metadata["ordered"] is False
    assert lists[0].content == "- Bullet one\n- Bullet two"
    assert lists[0].provenance["paragraph_start"] == 5
    assert lists[0].provenance["paragraph_end"] == 6
    assert lists[1].metadata["ordered"] is True
    assert lists[1].content == "1. Step one\n1. Step two"
    table = next(block for block in result.blocks if block.block_type == "table")
    assert table.heading_path == ["Architecture", "Components"]
    assert table.metadata["headers"] == ["Component", "Responsibility"]
    assert table.metadata["rows"] == [["Ingestion", "Extract structured blocks"]]
    assert table.provenance["table_index"] == 1
    closing = result.blocks[-1]
    assert closing.content == "Closing paragraph."
    assert closing.provenance["paragraph_index"] == 9
    assert result.metadata["title"] == "DocuMind Design Document"
    assert result.metadata["author"] == "QA Team"


def test_pptx_extracts_slides_tables_notes_and_subtitles(make_context, make_pptx):
    result = _extract(make_context, "pptx", make_pptx(), "roadmap.pptx")
    assert result.status == "completed"
    assert result.metadata["slide_count"] == 2
    assert result.metadata["title"] == "DocuMind Roadmap"
    slide_one = [block for block in result.blocks if block.provenance["slide"] == 1]
    assert [block.block_type for block in slide_one] == ["heading", "paragraph"]
    assert slide_one[0].content == "Roadmap"
    assert slide_one[1].content == "Phase 2 update"
    assert slide_one[1].heading_path == ["Roadmap"]
    slide_two = [block for block in result.blocks if block.provenance["slide"] == 2]
    assert [block.block_type for block in slide_two] == [
        "heading",
        "paragraph",
        "list",
        "table",
        "note",
    ]
    assert slide_two[0].content == "Milestones"
    assert slide_two[1].content == "First milestone"
    assert slide_two[2].content == "- Second milestone"
    assert slide_two[2].metadata["level"] == 1
    assert slide_two[3].metadata["headers"] == ["Phase", "Date"]
    assert slide_two[3].metadata["rows"] == [["Phase 2", "December"]]
    assert slide_two[4].content == "Mention ingestion coverage."
    assert slide_two[4].provenance["notes"] is True


def test_txt_keeps_paragraph_line_provenance(make_context, sample_files):
    result = _extract(make_context, "txt", sample_files.text, "notes.txt")
    assert result.status == "completed"
    assert len(result.blocks) == 2
    assert (
        result.blocks[0].content
        == "First paragraph line one.\nFirst paragraph line two."
    )
    assert result.blocks[0].provenance == {"line_start": 1, "line_end": 2}
    assert result.blocks[1].content == "Second paragraph after a blank line."
    assert result.blocks[1].provenance == {"line_start": 4, "line_end": 4}


def test_markdown_preserves_structure_and_provenance(make_context, sample_files):
    result = _extract(make_context, "markdown", sample_files.markdown, "guide.md")
    assert result.status == "completed"
    assert [block.block_type for block in result.blocks] == [
        "heading",
        "paragraph",
        "heading",
        "list",
        "list",
        "code",
        "table",
        "quote",
    ]
    assert result.blocks[0].heading_path == ["Architecture Guide"]
    assert result.blocks[2].heading_path == ["Architecture Guide", "Components"]
    assert result.blocks[3].content == "- Ingestor\n- Normalizer"
    assert result.blocks[3].metadata == {"ordered": False, "item_count": 2}
    assert result.blocks[4].content == "1. Register source\n1. Extract content"
    assert result.blocks[5].metadata == {"language": "python", "fenced": True}
    assert result.blocks[5].provenance["line_start"] == 13
    assert result.blocks[5].provenance["line_end"] == 16
    assert result.blocks[6].metadata["headers"] == ["Field", "Type"]
    assert result.blocks[6].metadata["rows"] == [
        ["content", "string"],
        ["order_index", "integer"],
    ]
    assert result.blocks[7].content == "Important design note."
    assert result.blocks[7].heading_path == ["Architecture Guide", "Components"]


def test_csv_parses_quoted_fields_and_can_truncate(make_context, sample_files):
    result = _extract(make_context, "csv", sample_files.csv, "people.csv")
    assert result.status == "completed"
    assert result.metadata["row_count"] == 3
    assert result.metadata["column_count"] == 3
    block = result.blocks[0]
    assert block.block_type == "table"
    assert block.metadata["headers"] == ["name", "role", "notes"]
    assert block.metadata["rows"][0] == ["Alice", "Engineer", 'Builds "pipelines"']
    assert block.provenance["row_start"] == 2
    assert block.provenance["row_end"] == 3

    limited = default_registry.extract(
        make_context(
            "csv",
            sample_files.csv,
            filename="people.csv",
            limits=IngestionLimits(max_spreadsheet_rows=2),
        )
    )
    assert limited.status == "partial"
    assert limited.warnings
    assert "truncated" in limited.warnings[0]
    assert len(limited.blocks[0].metadata["rows"]) == 1


def test_xlsx_emits_sheet_headings_and_tables(make_context, make_xlsx):
    result = _extract(make_context, "xlsx", make_xlsx(), "inventory.xlsx")
    assert result.status == "completed"
    assert [block.block_type for block in result.blocks] == [
        "heading",
        "table",
        "heading",
        "table",
    ]
    assert result.blocks[0].content == "Inventory"
    assert result.blocks[0].heading_path == ["Inventory"]
    assert result.blocks[1].metadata["headers"] == ["Item", "Quantity", "Updated"]
    assert result.blocks[1].metadata["rows"][0] == ["Widget", "3", "2026-12-23"]
    assert result.blocks[1].provenance["sheet"] == "Inventory"
    assert result.blocks[2].content == "Notes"
    assert result.blocks[3].heading_path == ["Notes"]
    assert [sheet["sheet"] for sheet in result.metadata["sheets"]] == [
        "Inventory",
        "Notes",
    ]


def test_image_uses_fake_ocr_and_records_metadata(make_context, make_image):
    provider = FakeOcrProvider()
    ocr.set_ocr_provider_for_tests(provider)
    result = _extract(make_context, "image", make_image("PNG"), "diagram.png")
    assert result.status == "completed"
    assert result.metadata["width"] == 120
    assert result.metadata["height"] == 48
    assert result.metadata["ocr"] is True
    assert result.metadata["ocr_provider"] == "fake-ocr"
    assert [block.content for block in result.blocks] == [
        "Recognized text",
        "Second OCR paragraph",
    ]
    assert result.blocks[0].provenance == {
        "image_ref": "diagram.png",
        "page": 1,
        "ocr": True,
        "ocr_provider": "fake-ocr",
    }


def test_image_without_ocr_is_partial_and_keeps_reference(make_context, make_image):
    ocr.set_ocr_provider_for_tests(None)
    result = _extract(make_context, "image", make_image("JPEG"), "scan.jpg")
    assert result.status == "partial"
    assert result.blocks[0].block_type == "image"
    assert result.blocks[0].content == "Image: scan.jpg"
    assert result.warnings


def test_malformed_image_raises_classified_error(make_context):
    with pytest.raises(ExtractionError) as exc_info:
        extract_image(make_context("image", b"not-an-image", filename="bad.png"))
    assert exc_info.value.code == "invalid_file"
