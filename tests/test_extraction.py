"""Unit tests for ingestion.extraction and ingestion.extract_cli.

Runs in the locked CUDA venv with no network, no Docling model load and no
real OCR call: the pypdf reader and the OCR stack are stubbed.
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from ingestion import extract_cli, extraction
from ingestion.extraction import extract_text


class _FakePage:
    def __init__(self, text: str) -> None:
        self._text = text

    def extract_text(self) -> str:
        return self._text


class _FakeReader:
    def __init__(self, pages: list[_FakePage]) -> None:
        self.pages = pages


class _FakeTesseract:
    def __init__(self, text: str = "") -> None:
        self.text = text
        self.calls: list[dict] = []

    def image_to_string(self, image, lang: str = "eng") -> str:
        self.calls.append({"image": image, "lang": lang})
        return self.text


class _FakePdf2Image:
    def __init__(self, images: tuple[str, ...] = ("rendered-page",)) -> None:
        self.images = list(images)
        self.calls: list[dict] = []

    def __call__(self, path, **kwargs):
        self.calls.append({"path": path, **kwargs})
        return list(self.images)


def _write(directory: Path, name: str, content: str | bytes) -> Path:
    path = directory / name
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")
    return path


class ExtractionTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    # -- native text / markdown / code -------------------------------------

    def test_markdown_extracts_native_text(self) -> None:
        doc = _write(self.tmp, "guide.md", "# Stock\n\nWarehouse balances.\n")
        blocks = extract_text(doc)
        self.assertEqual(len(blocks), 1)
        block = blocks[0]
        self.assertEqual(block["text"], doc.read_text(encoding="utf-8"))
        self.assertEqual(block["section"], "")
        self.assertIsNone(block["page"])
        self.assertEqual(block["source_type"], "company_doc")
        self.assertEqual(set(block), {"text", "section", "page", "source_type"})

    def test_txt_extracts_with_passed_source_type(self) -> None:
        doc = _write(self.tmp, "notes.txt", "Plain notes about stock entry.\n")
        blocks = extract_text(doc, source_type="erpnext_docs")
        self.assertEqual(blocks[0]["section"], "")
        self.assertEqual(blocks[0]["source_type"], "erpnext_docs")
        self.assertIsNone(blocks[0]["page"])

    def test_code_extracts_with_module_section(self) -> None:
        code = _write(self.tmp, "app.py", "def total():\n    return 1\n")
        blocks = extract_text(code, source_type="code")
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]["section"], "(module)")
        self.assertEqual(blocks[0]["source_type"], "code")
        self.assertIn("def total", blocks[0]["text"])
        self.assertIsNone(blocks[0]["page"])

    def test_unsupported_suffix_raises_value_error(self) -> None:
        path = _write(self.tmp, "data.xyz", "whatever")
        with self.assertRaisesRegex(ValueError, r"\.xyz"):
            extract_text(path)

    def test_missing_file_raises_file_not_found(self) -> None:
        with self.assertRaises(FileNotFoundError):
            extract_text(self.tmp / "absent.md")

    def test_empty_document_raises(self) -> None:
        doc = _write(self.tmp, "empty.md", "   \n\n")
        with self.assertRaises(RuntimeError):
            extract_text(doc)

    def test_output_cap_enforced(self) -> None:
        content = "x" * 500
        doc = _write(self.tmp, "long.txt", content)
        with mock.patch.object(extraction, "MAX_DOCUMENT_CHARS", 120):
            blocks = extract_text(doc)
        self.assertEqual(sum(len(block["text"]) for block in blocks), 120)
        self.assertEqual(blocks[0]["text"], content[:120])

    # -- PDF ---------------------------------------------------------------

    def test_pdf_ocr_only_for_empty_page(self) -> None:
        pdf = _write(self.tmp, "doc.pdf", b"%PDF-1.4 stub")
        fake_tesseract = _FakeTesseract("OCR recovered page two")
        fake_pdf2image = _FakePdf2Image(["page-2-image"])
        with mock.patch("pypdf.PdfReader") as reader_cls, mock.patch.object(
            extraction, "docling_available", return_value=False
        ), mock.patch.object(
            extraction, "pytesseract", fake_tesseract
        ), mock.patch.object(
            extraction, "convert_from_path", fake_pdf2image
        ):
            reader_cls.return_value = _FakeReader(
                [_FakePage("Page one text"), _FakePage("   \n")]
            )
            blocks = extract_text(pdf)

        self.assertEqual([block["page"] for block in blocks], [1, 2])
        self.assertEqual(blocks[0]["text"], "Page one text")
        self.assertEqual(blocks[1]["text"], "OCR recovered page two")
        self.assertEqual(len(fake_tesseract.calls), 1)
        self.assertEqual(fake_tesseract.calls[0]["lang"], "eng")
        self.assertEqual(fake_pdf2image.calls[0]["first_page"], 2)
        self.assertEqual(fake_pdf2image.calls[0]["last_page"], 2)
        self.assertEqual(fake_pdf2image.calls[0]["dpi"], extraction.OCR_DPI)

    def test_pdf_empty_page_without_ocr_deps_raises(self) -> None:
        pdf = _write(self.tmp, "scan.pdf", b"%PDF-1.4 stub")
        with mock.patch("pypdf.PdfReader") as reader_cls, mock.patch.object(
            extraction, "docling_available", return_value=False
        ), mock.patch.object(extraction, "pytesseract", None), mock.patch.object(
            extraction, "convert_from_path", None
        ):
            reader_cls.return_value = _FakeReader([_FakePage("")])
            with self.assertRaises(RuntimeError) as ctx:
                extract_text(pdf)

        message = str(ctx.exception)
        self.assertIn("pytesseract", message)
        self.assertIn("pdf2image", message)
        self.assertIn("page 1", message)

    def test_empty_pdf_page_after_ocr_is_skipped_and_reported(self) -> None:
        pdf = _write(self.tmp, "doc.pdf", b"%PDF-1.4 stub")
        fake_tesseract = _FakeTesseract("")
        fake_pdf2image = _FakePdf2Image()
        with mock.patch("pypdf.PdfReader") as reader_cls, mock.patch.object(
            extraction, "docling_available", return_value=False
        ), mock.patch.object(
            extraction, "pytesseract", fake_tesseract
        ), mock.patch.object(
            extraction, "convert_from_path", fake_pdf2image
        ), self.assertLogs(
            "ingestion.extraction", level="WARNING"
        ) as logs:
            reader_cls.return_value = _FakeReader(
                [_FakePage("kept page"), _FakePage("")]
            )
            blocks = extract_text(pdf)

        self.assertEqual([block["page"] for block in blocks], [1])
        self.assertIn("Skipped 1 empty page", "\n".join(logs.output))

    def test_pdf_prefers_docling_and_unescapes_markdown(self) -> None:
        pdf = _write(self.tmp, "doc.pdf", b"%PDF-1.4 stub")
        fake_document = mock.Mock()
        fake_document.export_to_markdown.return_value = (
            "&gt; note with \\_underscore\\_ and \\*\\*bold\\*\\*"
        )
        with mock.patch.object(
            extraction, "docling_available", return_value=True
        ), mock.patch.object(
            extraction, "_convert_with_docling", return_value=fake_document
        ):
            blocks = extract_text(pdf)

        self.assertEqual(len(blocks), 1)
        self.assertEqual(
            blocks[0]["text"], "> note with _underscore_ and **bold**"
        )
        self.assertIsNone(blocks[0]["page"])
        self.assertEqual(blocks[0]["source_type"], "company_doc")

    # -- DOCX --------------------------------------------------------------

    def test_docx_without_docling_raises_documented_error(self) -> None:
        docx = _write(self.tmp, "policy.docx", b"PK\x03\x04stub")
        with mock.patch.object(extraction, "docling_available", return_value=False):
            with self.assertRaises(RuntimeError) as ctx:
                extract_text(docx)

        message = str(ctx.exception)
        self.assertIn("Docling", message)
        self.assertIn("extraction-comparison.md", message)
        self.assertIn("extract_cli", message)

    def test_docx_uses_docling_when_available(self) -> None:
        docx = _write(self.tmp, "policy.docx", b"PK\x03\x04stub")
        fake_document = mock.Mock()
        fake_document.export_to_markdown.return_value = "Policy text"
        with mock.patch.object(
            extraction, "docling_available", return_value=True
        ), mock.patch.object(
            extraction, "_convert_with_docling", return_value=fake_document
        ):
            blocks = extract_text(docx)

        self.assertEqual(blocks[0]["text"], "Policy text")
        self.assertEqual(blocks[0]["section"], "")
        self.assertIsNone(blocks[0]["page"])

    # -- availability helpers ---------------------------------------------

    def test_availability_helpers(self) -> None:
        with mock.patch.object(extraction, "_module_available", return_value=False):
            self.assertFalse(extraction.docling_available())
        with mock.patch.object(extraction, "_module_available", return_value=True):
            self.assertTrue(extraction.docling_available())
        with mock.patch.object(extraction, "pytesseract", None):
            self.assertFalse(extraction.ocr_available())
        with mock.patch.object(extraction, "pytesseract", mock.Mock()), mock.patch.object(
            extraction, "convert_from_path", mock.Mock()
        ):
            self.assertTrue(extraction.ocr_available())


class ExtractCliTestCase(unittest.TestCase):
    def test_cli_module_is_importable(self) -> None:
        self.assertTrue(callable(extract_cli.main))

    def test_main_reports_missing_docling(self) -> None:
        stderr = io.StringIO()
        with mock.patch.object(
            extract_cli, "_docling_available", return_value=False
        ), contextlib.redirect_stderr(stderr):
            code = extract_cli.main(["missing.md"])

        self.assertNotEqual(code, 0)
        self.assertIn("Docling", stderr.getvalue())

    def test_main_prints_json_with_fake_docling(self) -> None:
        document = mock.Mock()
        document.export_to_text.return_value = "hello world"
        result = mock.Mock()
        result.document = document
        converter = mock.Mock()
        converter.convert.return_value = result
        fake_module = types.ModuleType("docling.document_converter")
        fake_module.DocumentConverter = mock.Mock(return_value=converter)
        fake_package = types.ModuleType("docling")
        fake_package.__path__ = []

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "doc.md"
            path.write_text("# hi\n", encoding="utf-8")
            stdout = io.StringIO()
            with mock.patch.object(
                extract_cli, "_docling_available", return_value=True
            ), mock.patch.dict(
                sys.modules,
                {
                    "docling": fake_package,
                    "docling.document_converter": fake_module,
                },
            ), contextlib.redirect_stdout(stdout):
                code = extract_cli.main([str(path)])

        self.assertEqual(code, 0)
        self.assertEqual(
            json.loads(stdout.getvalue()),
            [{"text": "hello world", "section": "", "page": None}],
        )
        converter.convert.assert_called_once_with(str(path))


if __name__ == "__main__":
    unittest.main()
