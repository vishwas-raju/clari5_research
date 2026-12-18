"""PDF parsing with Docling, in a separate process queue (architecture spec §7, §11 P3).

Reuses the options of ``extractor/docling_praser.py``: tables on, OCR off, document timeout 300 s.
Each text item keeps its page number and character span in the document text. An item with no
page provenance gets page "unknown" (the earlier ``pdf_parser`` code recorded page 1; fixed here).
"""

from __future__ import annotations

import concurrent.futures as cf
import multiprocessing
from dataclasses import dataclass
from pathlib import Path

from clari5.doctext import DocumentText, TextSpan

_CONVERTER = None


def _converter(timeout: int):
    global _CONVERTER
    if _CONVERTER is None:
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption

        opts = PdfPipelineOptions(
            do_table_structure=True,
            do_ocr=False,
            do_code_enrichment=False,
            do_formula_enrichment=False,
            do_picture_classification=False,
            do_picture_description=False,
            generate_page_images=False,
            generate_picture_images=False,
            document_timeout=timeout,
        )
        _CONVERTER = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)})
    return _CONVERTER


def page_count(path: Path) -> int | None:
    try:
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(str(path))
        try:
            return len(pdf)
        finally:
            pdf.close()
    except Exception:
        return None


def item_pages(item) -> list[int]:
    """1-based page numbers from Docling provenance. Empty when unknown (never assume page 1)."""
    pages = set()
    for prov in getattr(item, "prov", None) or []:
        p = getattr(prov, "page_no", None)
        if p is not None:
            pages.add(int(p))
    return sorted(pages)


def doc_to_text(doc, title_hint: str = "") -> DocumentText:
    """Join Docling items into one text, recording a span with the page for each item."""
    from docling_core.types.doc import TableItem

    parts: list[str] = []
    spans: list[TextSpan] = []
    pos = 0
    title = title_hint
    for item, _level in doc.iterate_items():
        if isinstance(item, TableItem):
            try:
                text = item.export_to_markdown(doc)
            except Exception:
                text = ""
        else:
            text = getattr(item, "text", "") or ""
        text = text.strip()
        if not text:
            continue
        if not title and getattr(item, "label", None) is not None and str(item.label).endswith("title"):
            title = text
        if parts:
            pos += 2  # "\n\n" separator
        pages = item_pages(item)
        spans.append(TextSpan(pos, pos + len(text), pages[0] if len(pages) == 1 else (pages[0] if pages else None)))
        parts.append(text)
        pos += len(text)
    return DocumentText(text="\n\n".join(parts), title=title, kind="pdf", spans=spans)


def parse_pdf_file(path: str, page_cap: int, timeout: int) -> dict:
    """Runs in a worker process. Returns a dict so it pickles simply."""
    p = Path(path)
    total = page_count(p)
    conv = _converter(timeout)
    res = conv.convert(str(p), raises_on_error=False, page_range=(1, page_cap))
    doc = res.document
    if doc is None:
        return {"code": "parse_failed", "detail": str(getattr(res, "status", "no document"))}
    dt = doc_to_text(doc)
    dt.pages_total = total
    dt.truncated = bool(total and total > page_cap)
    if not dt.text.strip():
        return {"code": "parse_failed", "detail": "no text (scanned PDF? OCR is off)"}
    return {"code": "too_large" if dt.truncated else "found", "doc": dt.to_json()}


@dataclass
class PdfResult:
    code: str  # found | too_large | parse_failed
    doc: DocumentText | None = None
    detail: str = ""


class PdfQueue:
    """1-2 worker processes, a time limit and a page cap. A worker that runs over the limit is killed."""

    def __init__(self, processes: int = 1, page_cap: int = 60, timeout: int = 300, worker=parse_pdf_file,
                 grace: float = 30):
        self.processes = processes
        self.page_cap = page_cap
        self.timeout = timeout
        self.worker = worker
        self.grace = grace  # extra wait for worker start-up (Docling import) beyond the document timeout
        self._pool: cf.ProcessPoolExecutor | None = None

    def _get_pool(self) -> cf.ProcessPoolExecutor:
        if self._pool is None:
            self._pool = cf.ProcessPoolExecutor(max_workers=self.processes,
                                                mp_context=multiprocessing.get_context("spawn"))
        return self._pool

    def _kill_pool(self) -> None:
        pool, self._pool = self._pool, None
        if pool is None:
            return
        for proc in list(getattr(pool, "_processes", {}).values()):
            try:
                proc.terminate()
            except Exception:
                pass
        pool.shutdown(wait=False, cancel_futures=True)

    def parse(self, path: Path) -> PdfResult:
        fut = self._get_pool().submit(self.worker, str(path), self.page_cap, self.timeout)
        try:
            out = fut.result(timeout=self.timeout + self.grace)
        except cf.TimeoutError:
            self._kill_pool()
            return PdfResult("parse_failed", detail=f"timeout after {self.timeout} s")
        except Exception as e:  # worker crashed
            self._kill_pool()
            return PdfResult("parse_failed", detail=f"{type(e).__name__}: {e}")
        if out.get("doc"):
            return PdfResult(out["code"], DocumentText.from_json(out["doc"]))
        return PdfResult(out.get("code", "parse_failed"), detail=out.get("detail", ""))

    def close(self) -> None:
        if self._pool is not None:
            self._pool.shutdown(wait=True, cancel_futures=True)
            self._pool = None
