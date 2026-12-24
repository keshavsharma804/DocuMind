import io
import warnings as pywarnings

from PIL import Image, UnidentifiedImageError

from app.ingestion import ocr
from app.ingestion.extractors.base import (
    ExtractionContext,
    ExtractionError,
    ExtractionResult,
    RawBlock,
)


def _image_metadata(data: bytes) -> dict[str, object]:
    try:
        with pywarnings.catch_warnings():
            pywarnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                width, height = image.size
                image_format = image.format or "unknown"
                mode = image.mode
                image.verify()
    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as exc:
        raise ExtractionError(
            "invalid_file", "The image is invalid or exceeds safe dimensions."
        ) from exc
    except Exception as exc:
        raise ExtractionError("malformed_content", "The image could not be parsed.") from exc
    return {
        "image_format": str(image_format).lower(),
        "width": width,
        "height": height,
        "mode": mode,
    }


def extract_image(context: ExtractionContext) -> ExtractionResult:
    data = context.data or b""
    metadata = _image_metadata(data)
    filename = context.filename or "image"
    provider = ocr.get_ocr_provider()
    if provider is None:
        return ExtractionResult(
            blocks=[
                RawBlock(
                    block_type="image",
                    content=f"Image: {filename}",
                    metadata=metadata,
                    provenance={"image_ref": filename, "page": 1},
                )
            ],
            metadata=metadata,
            warnings=[
                "OCR provider is unavailable; image metadata was extracted "
                "without text recognition."
            ],
            status="partial",
        ).finalize_status()
    try:
        text = provider.extract_text(data).strip()
    except Exception as exc:
        return ExtractionResult(
            blocks=[
                RawBlock(
                    block_type="image",
                    content=f"Image: {filename}",
                    metadata=metadata,
                    provenance={"image_ref": filename, "page": 1},
                )
            ],
            metadata={**metadata, "ocr_error_type": type(exc).__name__},
            warnings=["OCR failed for this image; metadata only was preserved."],
            status="partial",
        ).finalize_status()
    if not text:
        return ExtractionResult(
            blocks=[
                RawBlock(
                    block_type="image",
                    content=f"Image: {filename}",
                    metadata=metadata,
                    provenance={"image_ref": filename, "page": 1},
                )
            ],
            metadata=metadata,
            warnings=["OCR returned no text for this image."],
            status="partial",
        ).finalize_status()
    blocks: list[RawBlock] = []
    for paragraph in text.replace("\r\n", "\n").split("\n\n"):
        content = paragraph.strip()
        if not content:
            continue
        blocks.append(
            RawBlock(
                block_type="paragraph",
                content=content,
                metadata={
                    **metadata,
                    "ocr": True,
                    "ocr_provider": getattr(provider, "name", "unknown"),
                },
                provenance={
                    "image_ref": filename,
                    "page": 1,
                    "ocr": True,
                    "ocr_provider": getattr(provider, "name", "unknown"),
                },
            )
        )
    if not blocks:
        blocks.append(
            RawBlock(
                block_type="image",
                content=f"Image: {filename}",
                metadata=metadata,
                provenance={"image_ref": filename, "page": 1},
            )
        )
    return ExtractionResult(
        blocks=blocks,
        metadata={**metadata, "ocr": True, "ocr_provider": getattr(provider, "name", "unknown")},
    )
