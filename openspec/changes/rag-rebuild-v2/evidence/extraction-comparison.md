# Extraction comparison: Docling vs unstructured + pypdf

- Date: 2026-12-07
- Host: NexMate (WSL), RTX 4050 Laptop 6 GB, 22 cores, 15 GB RAM
- Repo: `/home/nexmate/ERPNext-AI`, branch `feat/rag-rebuild-v2` (no commit/push
  from this task)
- Authority: `RAG_REBUILD_SPEC.md` §7 and
  `openspec/changes/rag-rebuild-v2/specs/rag-knowledge-ingestion/spec.md`
  (Requirement: Multi-format extraction with compared tooling)
- The locked venv `/home/nexmate/.venvs/erpnext-ai-cuda` was **not** used,
  modified or installed into. All experiments ran in throwaway venvs under
  `/tmp/opencode/extract-eval/`; all fixtures stayed under `/tmp`.

## Corpus context

`data/raw_docs` currently holds 1012 `.md` files and 1 `.txt` file (no PDF or
Word files yet). Markdown is the dominant corpus; PDF/Word extraction matters
for customer uploads, company documents and future sources. Both stacks were
therefore judged on PDF/DOCX fidelity first, with Markdown as a regression
check.

## Install footprint (measured)

| Stack | Venv size | Packages | Marginal size (torch + nvidia libs excluded: 4.25 GB, already in the CUDA venv) | Extra model download |
|---|---|---|---|---|
| docling 2.156.0 | 6.3 GB | 133 (129 at first install + 4 small OCR/inspection helpers) | ~2.2 GB | ~506 MB HF weights (docling-models 342 MB layout + TableFormer, heron layout 164 MB), first PDF only |
| unstructured 0.27.39 + pypdf 6.21.4 | 6.9 GB | 151 | ~2.8 GB | none for the fast PDF path; `hi_res` would add layout weights |

Both venvs here pulled CPU `torch==2.15.0` plus the nvidia CUDA wheels; the
locked CUDA venv already pins `torch==2.11.0+cu128`, so the marginal column is
the relevant one. Docling additionally downloads its layout/table models on
first PDF conversion.

## Fixtures (generated under `/tmp/opencode/extract-eval/fixtures`)

| Fixture | Content |
|---|---|
| `stock_reconciliation.pdf` (3 pages, reportlab) | H1/H2 headings, 4x4 table (Item Code/Warehouse/Qty/Valuation Rate), code-ish paragraph, prose on every page |
| `stock_reconciliation.docx` (python-docx) | Heading 0/1/2, `Table Grid` 4x4 table, Consolas multi-line code paragraph |
| `stock_reconciliation.md` | Headings, markdown table, fenced Python code block, prose |
| `scanned_invoice.pdf` (reportlab, 300-dpi image only) | Image-only invoice page; pypdf proves a **0-char text layer**, so only OCR can read it |

Scores are computed against ground truth: expected phrases, heading titles and
their order, all 16 table cells, table rows intact on one line, and exact code
lines (whitespace-normalized).

## Exact commands

```bash
# isolated venvs (never the CUDA venv)
mkdir -p /tmp/opencode/extract-eval/{fixtures,out,logs}
python3 -m venv /tmp/opencode/extract-eval/venv-docling
python3 -m venv /tmp/opencode/extract-eval/venv-unstructured
/tmp/opencode/extract-eval/venv-docling/bin/pip install docling reportlab python-docx pillow
/tmp/opencode/extract-eval/venv-unstructured/bin/pip install \
    "unstructured[pdf,md,docx]" pypdf reportlab python-docx pillow pytesseract pdf2image

# fixtures (under /tmp only)
cd /tmp/opencode/extract-eval && ./venv-docling/bin/python make_fixtures.py

# both stacks on every fixture
COMPARE_RESULT=out/results-docling-warm.json ./venv-docling/bin/python compare.py --stack docling
COMPARE_RESULT=out/results-unstructured.json ./venv-unstructured/bin/python compare.py --stack unstructured
./venv-unstructured/bin/python compare.py --stack pypdf

# OCR (Tesseract was installed system-wide for this evaluation; see OCR section)
sudo -n apt-get install -y tesseract-ocr poppler-utils libgl1
./venv-unstructured/bin/python ocr_test.py
TESSDATA_PREFIX=/usr/share/tesseract-ocr/5/tessdata ./venv-docling/bin/python ocr_compare.py
```

## Measured results (warm runs, seconds)

### Docling (markdown export)

| Fixture | Time | Phrases | Headings (in order) | Table cells | Table rows intact | Code lines | Tables detected |
|---|---|---|---|---|---|---|---|
| PDF | 1.32 | 5/6 | 5/5 yes | 16/16 | 4/4 | 2/3 | 1 |
| DOCX | 0.02 | 2/2 | 5/5 yes | 16/16 | 4/4 | 5/5 | 1 |
| Markdown | 0.005 | 3/5 | 6/6 yes | 16/16 | 4/4 | 5/5 | 1 |

The markdown-export misses are serialization escapes, not lost content:
`&gt;` for `>`, `\_` in `get_doc`, `**` around bold text. The same document
exported as plain text scores:

### Docling (plain-text export, `export_to_text`)

| Fixture | Time | Phrases | Headings (in order) | Table cells | Table rows intact | Code lines |
|---|---|---|---|---|---|---|
| PDF | 1.25 | 6/6 | 5/5 yes | 16/16 | 4/4 | 3/3 |
| DOCX | 0.03 | 2/2 | 5/5 yes | 16/16 | 4/4 | 5/5 |
| Markdown | 0.008 | 5/5 | 6/6 yes | 16/16 | 4/4 | 5/5 |

### unstructured 0.27.39

| Fixture | Time | Phrases | Headings (in order) | Table cells | Table rows intact | Code lines | Elements |
|---|---|---|---|---|---|---|---|
| PDF | 1.55 | 6/6 | 5/5 yes | 16/16 | **0/4** | 3/3 | 27 (no Table element) |
| DOCX | 0.27 | 2/2 | 5/5 yes | 16/16 | 4/4 | 5/5 | 10 (1 Table) |
| Markdown | 0.20 | 5/5 | 6/6 yes | 16/16 | 4/4 | 5/5 | 15 (1 Table, 1 CodeSnippet) |

### pypdf 6.21.4 (PDF text only)

| Fixture | Time | Phrases | Headings (in order) | Table cells | Table rows intact | Code lines |
|---|---|---|---|---|---|---|
| PDF | 0.005 | 6/6 | 5/5 yes | 16/16 | **0/4** | 3/3 |
| scanned PDF | 0.001 | 0 chars - no text layer | — | — | — | — |

## Interpretation

- **Tables decide it.** Docling is the only stack that reconstructs table
  structure from the PDF: all 4 rows stay on one line and a TableItem is
  detected. unstructured and pypdf find every cell but scatter them across
  lines (0/4 rows intact), which breaks "tables are atomic" chunking later.
- **Content accuracy:** Docling's plain-text export preserves every phrase,
  heading (in order) and code line on all three fixtures. unstructured also
  preserves content on DOCX/Markdown; on PDF it keeps text order but loses
  tables. pypdf is a text-only baseline with no DOCX/Markdown support.
- **Speed:** Docling is faster than unstructured on DOCX (0.02 s vs 0.27 s) and
  Markdown (0.005 s vs 0.20 s) and comparable on PDF (1.32 s vs 1.55 s). The
  first PDF run is slow (227 s cold, including the HF model download); warm
  runs are ~1.3 s for 3 pages.
- **Install weight:** both need torch; Docling's marginal footprint is smaller
  (~2.2 GB vs ~2.8 GB) but it adds ~506 MB of layout/table model weights.
- **Known Docling caveats:** the markdown export escapes HTML entities and
  markdown characters, so ingestion must `html.unescape` (and normalize
  emphasis escapes) before chunking; its OCR configuration is not reliable
  (see below).

## OCR for scanned PDFs

- `which tesseract` was empty initially; `sudo -n true` succeeds on this host,
  so Tesseract **could** be installed: `tesseract-ocr 5.3.4` (apt, Ubuntu
  noble) plus `poppler-utils`. It is installed system-wide now for this
  evaluation. **No OCR blocker on this host.** (On a host without passwordless
  sudo, the blocker would be "tesseract-ocr cannot be installed without a
  password prompt" and OCR must be reported as unavailable - never faked.)
- Text layer proof: pypdf extracts **0 chars** from `scanned_invoice.pdf`.
- Measured OCR quality against 6 ground-truth lines:

| OCR path | Time | Truth lines | Notes |
|---|---|---|---|
| Tesseract directly (300-dpi render + pytesseract) | 0.8 s | **6/6** | recommended fallback |
| unstructured default OCR on scanned PDF (Tesseract via unstructured-pytesseract) | 36.2 s | **6/6** | slow first call; one typo in a non-truth word (`ltem` for `Item`) |
| Docling default OCR before `tesserocr` was available | 227 s cold (incl. model download) | heavily garbled | not acceptable |
| Docling default OCR after `tesserocr` was built | 5.9 s | 6/6 | but needs TESSDATA_PREFIX |
| Docling explicit `TesseractOcrOptions(lang=["eng"])` | 9.2 s | partial (0/6 truth lines) | Docling OCR configuration quirk; do not rely on it |

Decision for OCR: use Tesseract through `pytesseract` on page renders, only for
PDF pages whose pypdf text layer is empty. Do not route OCR through Docling.

## Decision

**Chosen stack: Docling for PDF and DOCX extraction, plain text read for
Markdown and code, pypdf only as the scanned-page text-layer probe, Tesseract
(pytesseract) as the OCR fallback for pages without a text layer.**

Reason: Docling is the only evaluated stack that preserves table structure and
heading order on PDF while keeping every content line, it covers DOCX in the
same converter, it is faster than unstructured on DOCX/Markdown, and its
marginal install footprint is smaller. unstructured + pypdf lose table rows on
PDF and add a second, heavier dependency tree; they are not adopted.

## Proposed `ingestion/extraction.py` interface (Phase 2)

```python
"""Multi-format extraction for the NexMate RAG rebuild."""

from dataclasses import dataclass
from pathlib import Path


class ExtractionError(Exception):
    """Raised when a document cannot be extracted or yields no text."""


@dataclass(frozen=True)
class ExtractedBlock:
    text: str          # extracted text; markdown for PDF/DOCX (structure kept)
    section: str       # heading breadcrumb "H1 > H2 > H3", code symbol path, or ""
    page: int | None   # 1-based PDF page; None for docx/md/code
    source_type: str   # format origin: "pdf" | "docx" | "markdown" | "code"
    # the registry maps format origin + source to the corpus source_type
    # (erpnext_docs / framework_docs / company_doc / code / ...) and fills
    # audience, site, erpnext_version, visibility.


def extract_text(path: str | Path, *, ocr: bool = True) -> list[ExtractedBlock]:
    """Extract path into ordered blocks.

    .pdf   Docling DocumentConverter (layout + TableFormer); one block per
           page, section = heading breadcrumb, page = 1-based page number.
           If a page's pypdf text layer is empty and ocr=True, render the page
           at 300 dpi and Tesseract it; if Tesseract is unavailable raise
           ExtractionError (never silently drop the page).
    .docx  Docling DOCX backend; section from headings; page=None.
    .md    Raw text pass-through (the markdown chunker owns breadcrumbs);
           section="", page=None.
    code   Raw text pass-through (chunk_code owns symbol boundaries),
           source_type="code"; section="", page=None.

    Raises ExtractionError for an unsupported suffix, an unreadable file, or
    an empty block list (fail loud, per the ingestion spec).
    """
```

Handoff: `text` goes to `chunk_markdown`/`chunk_code`; `section` is preserved as
the chunk breadcrumb; `page` is stored as an extra chunk metadata field so an
OCR-recovered chunk records its page source (the metadata validator only
enforces required fields, extra fields are allowed).

## What remains to install in the CUDA venv (separate approved step)

Not done in this task. Proposal for the owner's approval:

1. System: `tesseract-ocr` (already installed on this host during this
   evaluation) and its English traineddata.
2. CUDA venv: `docling==2.156.0`, `pytesseract`, `pypdf` from a new
   `requirements-extraction.txt` - **never editing the locked
   `requirements.txt`**.
3. Safety check before installing: run
   `pip install --dry-run docling==2.156.0 pytesseract pypdf` in the CUDA venv
   and confirm it would not upgrade/downgrade/remove any pinned package. If it
   would, keep extraction in an isolated sidecar venv and call it out of
   process instead.

Artifacts: raw outputs and result JSON under
`/tmp/opencode/extract-eval/out/` (throwaway, not committed).
