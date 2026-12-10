"""Build and inspect real PDF/PNG bytes for API tests."""
import io

import fitz
from PIL import Image


def pdf_bytes(pages: list[str] | None = None) -> bytes:
    """Return a valid PDF. Each string becomes one page of extractable text."""
    if not pages:
        pages = ["Hello PDFinity"]
    doc = fitz.open()
    try:
        for text in pages:
            page = doc.new_page(width=320, height=420)
            page.insert_text((72, 80), text, fontsize=14)
        return doc.tobytes()
    finally:
        doc.close()


def page_count(data: bytes) -> int:
    doc = fitz.open(stream=data, filetype="pdf")
    try:
        return doc.page_count
    finally:
        doc.close()


def page_text(data: bytes, index: int = 0) -> str:
    doc = fitz.open(stream=data, filetype="pdf")
    try:
        return doc[index].get_text()
    finally:
        doc.close()


def page_rotation(data: bytes, index: int = 0) -> int:
    doc = fitz.open(stream=data, filetype="pdf")
    try:
        return doc[index].rotation
    finally:
        doc.close()


def png_bytes(color: tuple[int, int, int] = (220, 30, 30)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (48, 32), color).save(buf, format="PNG")
    return buf.getvalue()
