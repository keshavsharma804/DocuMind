import io
import shutil
from typing import Protocol

_override_provider: "OcrProvider | None" = None
_override_set = False


class OcrProvider(Protocol):
    name: str

    def extract_text(self, image_bytes: bytes) -> str: ...


class PyTesseractProvider:
    name = "pytesseract"

    @staticmethod
    def is_available() -> bool:
        if shutil.which("tesseract") is None:
            return False
        try:
            import pytesseract  # noqa: F401
            from PIL import Image  # noqa: F401
        except Exception:
            return False
        return True

    def extract_text(self, image_bytes: bytes) -> str:
        import pytesseract
        from PIL import Image

        with Image.open(io.BytesIO(image_bytes)) as image:
            return str(pytesseract.image_to_string(image))


def get_ocr_provider() -> OcrProvider | None:
    if _override_set:
        return _override_provider
    provider = PyTesseractProvider()
    return provider if provider.is_available() else None


def set_ocr_provider_for_tests(provider: OcrProvider | None) -> None:
    global _override_provider, _override_set
    _override_provider = provider
    _override_set = True


def reset_ocr_provider() -> None:
    global _override_provider, _override_set
    _override_provider = None
    _override_set = False
