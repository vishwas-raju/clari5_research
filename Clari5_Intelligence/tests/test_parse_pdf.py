import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from clari5.parse.pdf import PdfQueue, item_pages

SAMPLE = Path(__file__).resolve().parents[2] / "extractor" / "test_report.pdf"


def test_item_pages_unknown_not_page_one():
    assert item_pages(SimpleNamespace(prov=[])) == []
    assert item_pages(SimpleNamespace(prov=[SimpleNamespace(page_no=None)])) == []
    assert item_pages(SimpleNamespace(prov=[SimpleNamespace(page_no=3), SimpleNamespace(page_no=2)])) == [2, 3]


def _slow_worker(path, cap, timeout):
    time.sleep(10)
    return {"code": "found"}


def _crash_worker(path, cap, timeout):
    raise RuntimeError("boom")


def test_queue_timeout_gives_parse_failed():
    q = PdfQueue(processes=1, timeout=0, worker=_slow_worker, grace=1)
    r = q.parse(Path("x.pdf"))
    assert r.code == "parse_failed" and "timeout" in r.detail
    q.close()


def test_queue_crash_gives_parse_failed():
    q = PdfQueue(processes=1, worker=_crash_worker)
    r = q.parse(Path("x.pdf"))
    assert r.code == "parse_failed" and "boom" in r.detail
    q.close()


@pytest.mark.slow
def test_parse_sample_pdf_with_pages():
    assert SAMPLE.exists()
    q = PdfQueue(processes=1, page_cap=60, timeout=300)
    r = q.parse(SAMPLE)
    q.close()
    assert r.code == "found", r.detail
    d = r.doc
    assert d.kind == "pdf" and d.pages_total == 5 and not d.truncated
    pages = {s.page for s in d.spans}
    assert {1, 2} <= pages
    assert all(d.text[s.start:s.end] for s in d.spans)


@pytest.mark.slow
def test_page_cap_gives_too_large():
    q = PdfQueue(processes=1, page_cap=2, timeout=300)
    r = q.parse(SAMPLE)
    q.close()
    assert r.code == "too_large" and r.doc.truncated
    assert max(s.page for s in r.doc.spans if s.page) <= 2
