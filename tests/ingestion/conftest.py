import io
import zipfile
from dataclasses import dataclass
from uuid import uuid4

import pymupdf
import pytest
from app.ingestion.extractors.base import ExtractionContext, IngestionLimits
from app.ingestion.ocr import reset_ocr_provider
from docx import Document
from openpyxl import Workbook
from PIL import Image
from pptx import Presentation
from pptx.util import Inches


@pytest.fixture(autouse=True)
def reset_ocr_state():
    reset_ocr_provider()
    yield
    reset_ocr_provider()


@dataclass
class FixtureFiles:
    text: bytes
    markdown: bytes
    csv: bytes
    srt: bytes
    vtt: bytes
    json: bytes
    yaml: bytes
    sql: bytes
    openapi_json: bytes
    openapi_yaml: bytes
    dockerfile: bytes
    compose: bytes
    plain_transcript: bytes


def build_pdf(
    pages: list[list[tuple]] | None = None, *, title: str = "DocuMind Test PDF"
) -> bytes:
    if pages is None:
        pages = [
            [
                ("heading", "System Architecture", 20),
                (
                    "paragraph",
                    "DocuMind ingests curated sources before generating documents.",
                    11,
                ),
            ],
            [
                ("heading", "Data Model", 15),
                (
                    "paragraph",
                    "Canonical blocks retain provenance for every extracted unit.",
                    11,
                ),
            ],
        ]
    document = pymupdf.open()
    for items in pages:
        page = document.new_page(width=595, height=842)
        y = 72.0
        for item in items:
            kind = item[0]
            text = item[1]
            size = (
                float(item[2])
                if len(item) > 2
                else (20.0 if kind == "heading" else 11.0)
            )
            if kind == "heading":
                page.insert_text((72, y), text, fontsize=size, fontname="helvetica")
                y += size + 16
            else:
                page.insert_textbox(
                    pymupdf.Rect(72, y, 523, y + 72),
                    text,
                    fontsize=size,
                    fontname="helvetica",
                )
                y += 84
    document.set_metadata({"title": title, "author": "DocuMind Tests"})
    data = document.tobytes()
    document.close()
    return data


def build_encrypted_pdf() -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "Secret text", fontsize=11, fontname="helvetica")
    data = document.tobytes(
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        owner_pw="owner-password",
        user_pw="user-password",
        permissions=pymupdf.PDF_PERM_PRINT,
    )
    document.close()
    return data


def build_docx() -> bytes:
    document = Document()
    document.core_properties.title = "DocuMind Design Document"
    document.core_properties.author = "QA Team"
    document.add_heading("Architecture", level=1)
    document.add_paragraph("The backend uses modular ingestion extractors.")
    document.add_heading("Components", level=2)
    document.add_paragraph("The pipeline normalizes every source into blocks.")
    document.add_paragraph("Bullet one", style="List Bullet")
    document.add_paragraph("Bullet two", style="List Bullet")
    document.add_paragraph("Step one", style="List Number")
    document.add_paragraph("Step two", style="List Number")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Component"
    table.cell(0, 1).text = "Responsibility"
    table.cell(1, 0).text = "Ingestion"
    table.cell(1, 1).text = "Extract structured blocks"
    document.add_paragraph("Closing paragraph.")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def build_pptx() -> bytes:
    presentation = Presentation()
    presentation.core_properties.title = "DocuMind Roadmap"
    slide_one = presentation.slides.add_slide(presentation.slide_layouts[0])
    slide_one.shapes.title.text = "Roadmap"
    slide_one.placeholders[1].text = "Phase 2 update"
    slide_two = presentation.slides.add_slide(presentation.slide_layouts[5])
    slide_two.shapes.title.text = "Milestones"
    textbox = slide_two.shapes.add_textbox(Inches(1), Inches(2), Inches(4), Inches(1))
    frame = textbox.text_frame
    frame.text = "First milestone"
    second = frame.add_paragraph()
    second.text = "Second milestone"
    second.level = 1
    table_shape = slide_two.shapes.add_table(
        2, 2, Inches(1), Inches(3), Inches(4), Inches(1)
    )
    table = table_shape.table
    table.cell(0, 0).text = "Phase"
    table.cell(0, 1).text = "Date"
    table.cell(1, 0).text = "Phase 2"
    table.cell(1, 1).text = "December"
    slide_two.notes_slide.notes_text_frame.text = "Mention ingestion coverage."
    buffer = io.BytesIO()
    presentation.save(buffer)
    return buffer.getvalue()


def build_xlsx() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Inventory"
    sheet.append(["Item", "Quantity", "Updated"])
    sheet.append(["Widget", 3, "2026-12-23"])
    sheet.append(["Gadget", 5, "2026-12-24"])
    notes = workbook.create_sheet("Notes")
    notes.append(["Key", "Value"])
    notes.append(["Owner", "Platform"])
    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()
    return buffer.getvalue()


def build_image(fmt: str = "PNG") -> bytes:
    image = Image.new("RGB", (120, 48), color=(255, 255, 255))
    buffer = io.BytesIO()
    image.save(buffer, format=fmt)
    image.close()
    return buffer.getvalue()


def build_zip(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path, data in entries.items():
            archive.writestr(path, data)
    return buffer.getvalue()


@pytest.fixture(scope="session")
def make_pdf():
    return build_pdf


@pytest.fixture(scope="session")
def make_encrypted_pdf():
    return build_encrypted_pdf


@pytest.fixture(scope="session")
def make_docx():
    return build_docx


@pytest.fixture(scope="session")
def make_pptx():
    return build_pptx


@pytest.fixture(scope="session")
def make_xlsx():
    return build_xlsx


@pytest.fixture(scope="session")
def make_image():
    return build_image


@pytest.fixture(scope="session")
def make_zip():
    return build_zip


@pytest.fixture(scope="session")
def sample_files() -> FixtureFiles:
    return FixtureFiles(
        text=(
            b"First paragraph line one.\n"
            b"First paragraph line two.\n"
            b"\n"
            b"Second paragraph after a blank line.\n"
        ),
        markdown=(
            b"# Architecture Guide\n\n"
            b"Introduction paragraph for the guide.\n\n"
            b"## Components\n\n"
            b"- Ingestor\n"
            b"- Normalizer\n\n"
            b"1. Register source\n"
            b"2. Extract content\n\n"
            b"```python\n"
            b"def ingest():\n"
            b"    return True\n"
            b"```\n\n"
            b"| Field | Type |\n"
            b"| --- | --- |\n"
            b"| content | string |\n"
            b"| order_index | integer |\n\n"
            b"> Important design note.\n"
        ),
        csv=(
            b"name,role,notes\n"
            b'Alice,Engineer,"Builds ""pipelines"""\n'
            b"Bob,Reviewer,Checks provenance\n"
        ),
        srt=(
            b"1\n"
            b"00:00:01,000 --> 00:00:03,500\n"
            b"Hello <i>world</i>.\n"
            b"\n"
            b"2\n"
            b"00:00:04,000 --> 00:00:06,000\n"
            b"Second line one\n"
            b"Second line two\n"
        ),
        vtt=(
            b"WEBVTT\n"
            b"\n"
            b"NOTE This comment is ignored\n"
            b"\n"
            b"cue-1\n"
            b"00:00:01.500 --> 00:00:03.000 align:start\n"
            b"First <b>cue</b>\n"
            b"\n"
            b"00:01:02.000 --> 00:01:03.250\n"
            b"Second cue\n"
        ),
        json=(
            b'{"name": "DocuMind", "features": ["ingestion", "citations"], '
            b'"active": true}\n'
        ),
        yaml=(
            b"service: documind\nreplicas: 2\nfeatures:\n  - ingestion\n  - citations\n"
        ),
        sql=(
            b"CREATE TABLE users (id INT PRIMARY KEY, email TEXT);\n"
            b"SELECT id, email FROM users WHERE id = 1;\n"
        ),
        openapi_json=(
            b'{"openapi": "3.1.0", "info": {"title": "Pet API", "version": "1.0.0", '
            b'"description": "Manage pets."}, "servers": [{"url": '
            b'"https://api.example.com", "description": "Production"}], "paths": '
            b'{"/pets": {"get": {"summary": "List pets", "operationId": "listPets", '
            b'"tags": ["pets"]}}, "/pets/{id}": {"delete": {"summary": "Delete pet", '
            b'"operationId": "deletePet", "description": "Remove one pet."}}}}\n'
        ),
        openapi_yaml=(
            b"openapi: 3.0.3\n"
            b"info:\n"
            b"  title: Orders API\n"
            b"  version: 2.0.0\n"
            b"  description: Order operations\n"
            b"paths:\n"
            b"  /orders:\n"
            b"    post:\n"
            b"      summary: Create order\n"
            b"      operationId: createOrder\n"
        ),
        dockerfile=(
            b"# syntax=docker/dockerfile:1\n"
            b"FROM python:3.12-slim AS base\n"
            b"WORKDIR /app\n"
            b"COPY requirements.txt .\n"
            b"RUN pip install --no-cache-dir -r requirements.txt \\\n"
            b"    && useradd app\n"
            b"FROM base AS runtime\n"
            b"USER app\n"
            b'CMD ["python", "app.py"]\n'
        ),
        compose=(
            b"services:\n"
            b"  api:\n"
            b"    image: documind/backend:latest\n"
            b"    ports:\n"
            b'      - "8000:8000"\n'
            b"  db:\n"
            b"    image: postgres:16\n"
            b"    ports:\n"
            b'      - "5432:5432"\n'
        ),
        plain_transcript=(
            b"[00:00:05] Hello and welcome.\n"
            b"[00:00:12] Today we discuss ingestion.\n"
            b"\n"
            b"This is a written transcript paragraph.\n"
        ),
    )


@pytest.fixture
def make_context():
    def _make(
        source_type: str,
        data: bytes | None = None,
        *,
        filename: str | None = None,
        url: str | None = None,
        metadata: dict | None = None,
        limits: IngestionLimits | None = None,
    ) -> ExtractionContext:
        return ExtractionContext(
            source_id=uuid4(),
            source_type=source_type,
            filename=filename,
            data=data,
            url=url,
            metadata=metadata or {},
            limits=limits or IngestionLimits(),
        )

    return _make
