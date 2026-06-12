"""Document extraction: PyMuPDF text + Tesseract OCR fallback (cap 2)."""

from __future__ import annotations

import io
import shutil
from dataclasses import dataclass
from pathlib import Path

import fitz
import pytesseract
from PIL import Image

MIN_TEXT_CHARS = 100
PDF_OCR_DPI = 200
IMAGE_SUFFIXES = frozenset({".jpg", ".jpeg", ".png"})


@dataclass(frozen=True)
class PageText:
    """Text extracted from a single page (1-based page number)."""

    page: int
    text: str


@dataclass(frozen=True)
class ExtractResult:
    """Raw text extraction outcome for one source file."""

    full_text: str
    pages: tuple[PageText, ...]
    extraction_method: str
    char_count: int
    extraction_warnings: tuple[str, ...] = ()


def extract_document(path: Path) -> ExtractResult:
    """Extract text from a PDF or image file."""
    path = path.resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Source file not found: {path}")

    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return _extract_pdf(path)
    if suffix in IMAGE_SUFFIXES:
        return _extract_image(path)
    raise ValueError(f"Unsupported file type for extraction: {path}")


def _join_pages(pages: list[PageText]) -> str:
    return "\n\n".join(page.text for page in pages if page.text)


def _extract_pdf(path: Path) -> ExtractResult:
    warnings: list[str] = []
    pages = _extract_pdf_pymupdf(path, warnings)
    full_text = _join_pages(pages)
    char_count = len(full_text)

    if char_count < MIN_TEXT_CHARS:
        ocr_pages, ocr_warnings = _extract_pdf_ocr(path)
        warnings.extend(ocr_warnings)
        if ocr_pages:
            pages = ocr_pages
            full_text = _join_pages(pages)
            char_count = len(full_text)
            method = "ocr_fallback"
        else:
            method = "pymupdf"
            if char_count == 0:
                warnings.append("ocr_fallback_produced_no_text")
    else:
        method = "pymupdf"

    return ExtractResult(
        full_text=full_text,
        pages=tuple(pages),
        extraction_method=method,
        char_count=char_count,
        extraction_warnings=tuple(warnings),
    )


def _extract_pdf_pymupdf(path: Path, warnings: list[str]) -> list[PageText]:
    pages: list[PageText] = []
    try:
        with fitz.open(path) as document:
            for index, page in enumerate(document, start=1):
                text = page.get_text("text").strip()
                pages.append(PageText(page=index, text=text))
    except Exception as exc:
        warnings.append(f"pymupdf_error:{exc}")
    return pages


def _extract_pdf_ocr(path: Path) -> tuple[list[PageText], list[str]]:
    warnings: list[str] = []
    if not _tesseract_available():
        warnings.append("tesseract_not_found:ocr_fallback_skipped")
        return [], warnings

    pages: list[PageText] = []
    scale = PDF_OCR_DPI / 72
    matrix = fitz.Matrix(scale, scale)
    try:
        with fitz.open(path) as document:
            for index, page in enumerate(document, start=1):
                try:
                    pixmap = page.get_pixmap(matrix=matrix)
                    text = _ocr_image_bytes(pixmap.tobytes("png")).strip()
                    pages.append(PageText(page=index, text=text))
                except Exception as exc:
                    warnings.append(f"ocr_page_error:page={index};{exc}")
                    pages.append(PageText(page=index, text=""))
    except Exception as exc:
        warnings.append(f"ocr_pdf_error:{exc}")
    return pages, warnings


def _extract_image(path: Path) -> ExtractResult:
    warnings: list[str] = []
    if not _tesseract_available():
        warnings.append("tesseract_not_found:ocr_skipped")
        return ExtractResult(
            full_text="",
            pages=(),
            extraction_method="ocr",
            char_count=0,
            extraction_warnings=tuple(warnings),
        )

    try:
        with path.open("rb") as handle:
            with Image.open(handle) as image:
                text = pytesseract.image_to_string(image).strip()
    except Exception as exc:
        warnings.append(f"ocr_image_error:{exc}")
        text = ""

    pages = (PageText(page=1, text=text),)
    if not text:
        warnings.append("ocr_produced_no_text")

    return ExtractResult(
        full_text=text,
        pages=pages,
        extraction_method="ocr",
        char_count=len(text),
        extraction_warnings=tuple(warnings),
    )


def _ocr_image_bytes(png_bytes: bytes) -> str:
    with Image.open(io.BytesIO(png_bytes)) as image:
        return pytesseract.image_to_string(image)


def _tesseract_available() -> bool:
    return shutil.which("tesseract") is not None
