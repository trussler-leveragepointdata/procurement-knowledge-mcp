"""Tests for procurement.extract."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from procurement.extract import (
    MIN_TEXT_CHARS,
    PageText,
    _join_pages,
    extract_document,
)


def test_extract_pdf_with_embedded_text(data_dir: Path) -> None:
    path = data_dir / "invoices" / "invoice_10687.pdf"
    result = extract_document(path)
    assert result.extraction_method == "pymupdf"
    assert result.char_count >= MIN_TEXT_CHARS
    assert result.pages
    assert result.full_text
    assert all(page.text for page in result.pages)


def test_extract_jpg_invoice(data_dir: Path) -> None:
    if shutil.which("tesseract") is None:
        pytest.skip("tesseract not installed")
    path = data_dir / "invoices" / "batch1-1486.jpg"
    result = extract_document(path)
    assert result.extraction_method == "ocr"
    assert result.char_count > 0
    assert len(result.pages) == 1
    assert result.pages[0].page == 1


def test_extract_missing_file(tmp_path: Path) -> None:
    missing = tmp_path / "missing.pdf"
    with pytest.raises(FileNotFoundError, match="Source file not found"):
        extract_document(missing)


def test_extract_unsupported_suffix(tmp_path: Path) -> None:
    path = tmp_path / "notes.txt"
    path.write_text("hello", encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported file type"):
        extract_document(path)


def test_join_pages_skips_empty_segments() -> None:
    pages = [PageText(page=1, text="a"), PageText(page=2, text=""), PageText(page=3, text="b")]
    assert _join_pages(pages) == "a\n\nb"


def test_pdf_ocr_fallback_when_text_sparse(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pdf = tmp_path / "sparse.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")

    monkeypatch.setattr(
        "procurement.extract._extract_pdf_pymupdf",
        lambda path, warnings: [PageText(page=1, text="")],
    )
    monkeypatch.setattr(
        "procurement.extract._extract_pdf_ocr",
        lambda path: (
            [PageText(page=1, text="ocr text from scan")],
            [],
        ),
    )

    result = extract_document(pdf)
    assert result.extraction_method == "ocr_fallback"
    assert "ocr text from scan" in result.full_text
    assert result.char_count == len("ocr text from scan")


def test_pdf_ocr_fallback_empty_result_keeps_pymupdf_method(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pdf = tmp_path / "empty.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    monkeypatch.setattr(
        "procurement.extract._extract_pdf_pymupdf",
        lambda path, warnings: [PageText(page=1, text="")],
    )
    monkeypatch.setattr("procurement.extract._extract_pdf_ocr", lambda path: ([], []))

    result = extract_document(pdf)
    assert result.extraction_method == "pymupdf"
    assert result.char_count == 0
    assert any("ocr_fallback_produced_no_text" in warning for warning in result.extraction_warnings)


def test_extract_image_success(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    image = tmp_path / "scan.png"
    image.write_bytes(b"png")
    monkeypatch.setattr("procurement.extract._tesseract_available", lambda: True)
    monkeypatch.setattr("procurement.extract.Image.open", lambda path: path)
    monkeypatch.setattr(
        "procurement.extract.pytesseract.image_to_string",
        lambda img: "invoice 123",
    )

    result = extract_document(image)
    assert result.extraction_method == "ocr"
    assert result.full_text == "invoice 123"
    assert result.char_count == len("invoice 123")


def test_extract_image_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    image = tmp_path / "scan.jpg"
    image.write_bytes(b"jpg")

    def fail_open(path):
        raise OSError("bad image")

    monkeypatch.setattr("procurement.extract._tesseract_available", lambda: True)
    monkeypatch.setattr("procurement.extract.Image.open", fail_open)

    result = extract_document(image)
    assert result.char_count == 0
    assert any("ocr_image_error" in warning for warning in result.extraction_warnings)
    assert any("ocr_produced_no_text" in warning for warning in result.extraction_warnings)


def test_extract_pdf_ocr_without_tesseract(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from procurement.extract import _extract_pdf_ocr

    monkeypatch.setattr("procurement.extract._tesseract_available", lambda: False)
    pages, warnings = _extract_pdf_ocr(tmp_path / "unused.pdf")
    assert pages == []
    assert any("tesseract_not_found" in warning for warning in warnings)


def test_extract_pdf_ocr_page_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import fitz

    from procurement.extract import _extract_pdf_ocr

    pdf = tmp_path / "doc.pdf"
    doc = fitz.open()
    doc.new_page()
    doc.save(pdf)
    doc.close()

    class BadPage:
        def get_pixmap(self, matrix):
            raise RuntimeError("render fail")

    class BadDocument:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def __iter__(self):
            return iter([BadPage()])

    monkeypatch.setattr("procurement.extract._tesseract_available", lambda: True)
    monkeypatch.setattr("procurement.extract.fitz.open", lambda path: BadDocument())

    pages, warnings = _extract_pdf_ocr(pdf)
    assert len(pages) == 1
    assert pages[0].text == ""
    assert any("ocr_page_error" in warning for warning in warnings)


def test_extract_pdf_ocr_document_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from procurement.extract import _extract_pdf_ocr

    class BrokenDocument:
        def __enter__(self):
            raise RuntimeError("open fail")

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("procurement.extract._tesseract_available", lambda: True)
    monkeypatch.setattr("procurement.extract.fitz.open", lambda path: BrokenDocument())

    pages, warnings = _extract_pdf_ocr(tmp_path / "doc.pdf")
    assert pages == []
    assert any("ocr_pdf_error" in warning for warning in warnings)


def test_ocr_image_bytes(monkeypatch: pytest.MonkeyPatch) -> None:
    import fitz

    from procurement.extract import _ocr_image_bytes

    doc = fitz.open()
    page = doc.new_page()
    png_bytes = page.get_pixmap().tobytes("png")
    doc.close()

    monkeypatch.setattr(
        "procurement.extract.pytesseract.image_to_string",
        lambda image: "bytes ocr",
    )
    assert _ocr_image_bytes(png_bytes) == "bytes ocr"


def test_extract_pdf_ocr_helper(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("fitz")
    pdf = tmp_path / "doc.pdf"
    # Minimal valid single-page PDF for fitz
    import fitz

    doc = fitz.open()
    doc.new_page()
    doc.save(pdf)
    doc.close()

    monkeypatch.setattr("procurement.extract._tesseract_available", lambda: True)
    monkeypatch.setattr(
        "procurement.extract._ocr_image_bytes",
        lambda png_bytes: "page ocr",
    )

    from procurement.extract import _extract_pdf_ocr

    pages, warnings = _extract_pdf_ocr(pdf)
    assert len(pages) == 1
    assert pages[0].text == "page ocr"
    assert warnings == []


def test_extract_pdf_pymupdf_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pdf = tmp_path / "broken.pdf"
    pdf.write_bytes(b"not pdf")

    class BrokenDocument:
        def __enter__(self):
            raise RuntimeError("bad pdf")

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("procurement.extract.fitz.open", lambda path: BrokenDocument())
    monkeypatch.setattr("procurement.extract._extract_pdf_ocr", lambda path: ([], []))

    result = extract_document(pdf)
    assert result.extraction_method == "pymupdf"
    assert any("pymupdf_error" in warning for warning in result.extraction_warnings)


def test_image_without_tesseract(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    image = tmp_path / "scan.jpg"
    image.write_bytes(b"not-a-real-jpeg")
    monkeypatch.setattr("procurement.extract._tesseract_available", lambda: False)

    result = extract_document(image)
    assert result.extraction_method == "ocr"
    assert result.char_count == 0
    assert any("tesseract_not_found" in warning for warning in result.extraction_warnings)
