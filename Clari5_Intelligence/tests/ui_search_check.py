"""End-to-end UI check of the report's Search tab in a real headless Edge, against a real `vault-serve`.

Run:  uv run python tests/ui_search_check.py [path-to-edition.html]
Starts its own server on 127.0.0.1:8765 (stops it at the end), renders a fresh copy of the report from the
current template, then clicks through every control and checks what appears. Exit code 1 on any failure.
"""

import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT_CDP, PORT_SRV = 9333, 8765
results: list[tuple[str, bool, str]] = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"   [{detail}]" if detail and not ok else ""))


class Page:
    def __init__(self, ws_url):
        self.ws = connect(ws_url, max_size=2**26)
        self.n = 0
        self.errors: list[str] = []
        self.call("Runtime.enable")
        self.call("Log.enable")

    def call(self, method, **params):
        self.n += 1
        self.ws.send(json.dumps({"id": self.n, "method": method, "params": params}))
        while True:
            m = json.loads(self.ws.recv(timeout=60))
            if m.get("method") == "Runtime.exceptionThrown":
                self.errors.append(m["params"]["exceptionDetails"].get("text", "") + str(m["params"]["exceptionDetails"].get("exception", {}).get("description", "")))
            elif m.get("method") == "Log.entryAdded" and m["params"]["entry"]["level"] == "error":
                self.errors.append(m["params"]["entry"]["text"])
            elif m.get("method") == "Runtime.consoleAPICalled" and m["params"]["type"] == "error":
                self.errors.append("console.error")
            if m.get("id") == self.n:
                return m.get("result", {})

    def js(self, expr):
        r = self.call("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in r:
            raise RuntimeError(r["exceptionDetails"].get("exception", {}).get("description", "js error"))
        return r["result"].get("value")

    def wait(self, expr, timeout=40):
        end = time.time() + timeout
        while time.time() < end:
            try:
                if self.js(expr):
                    return True
            except RuntimeError:
                pass
            time.sleep(0.15)
        return False


def search(p, text, wait_status=True):
    """Type into the box and submit the form; wait until the status line changes from 'Searching...'."""
    p.js(f"document.querySelector('#vs-q').value = {json.dumps(text)}; document.querySelector('#vs-status').textContent = '...';"
         "document.querySelector('#vs-form').dispatchEvent(new Event('submit', {cancelable:true})); 1")
    return p.wait("(() => { const t = document.querySelector('#vs-status').textContent; return t !== '...' && t !== 'Searching...'; })()")


def rows(p):
    return p.js("""[...document.querySelectorAll('#vs-res li')].map(li => ({
        title: li.querySelector('.vs-t').textContent, meta: li.querySelectorAll('.vs-m')[0].textContent,
        snippet: li.querySelector('.vs-s').textContent,
        links: [...li.querySelectorAll('a')].map(a => ({t: a.textContent, href: a.getAttribute('href'), target: a.getAttribute('target'), rel: a.getAttribute('rel')}))}))""")


def status(p):
    return p.js("document.querySelector('#vs-status').textContent")


def set_check(p, sel, on):
    p.js(f"(() => {{ const c = document.querySelector({json.dumps(sel)}); if (c.checked !== {str(on).lower()}) c.click(); }})()")


def set_select(p, sel, val):
    p.js(f"(() => {{ const s = document.querySelector({json.dumps(sel)}); s.value = {json.dumps(val)}; s.dispatchEvent(new Event('change')); }})()")


def settle(p, ms=0):
    """Wait until the status line is no longer 'Searching...' (the page sets it synchronously when a control changes)."""
    time.sleep(0.2)
    p.wait("document.querySelector('#vs-status').textContent !== 'Searching...' && document.querySelector('#vs-status').textContent !== '...'", 90)
    time.sleep(0.2)


def start_server():
    proc = subprocess.Popen(["uv", "run", "python", "-m", "clari5", "vault-serve", "--port", str(PORT_SRV)], cwd=ROOT,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    for _ in range(600):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT_SRV}/health", timeout=2)
            return proc
        except Exception:
            time.sleep(1)
    proc.kill()
    raise SystemExit("server did not start")


def main() -> int:
    from clari5.render import render_html

    tmp = Path(tempfile.mkdtemp(prefix="ui-search-"))
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "data" / "editions-html" / "clari5-weekly-2026-12-16-v1.html"
    data = json.loads(re.search(r'<script type="application/json" id="edition-data">(.*?)</script>', src.read_text(encoding="utf-8"), re.S).group(1))
    page_file = tmp / "report.html"
    page_file.write_text(render_html(data), encoding="utf-8")
    this_ed = data["edition"]["run_key"]
    print(f"report: {page_file} (edition {this_ed})")

    srv = start_server()
    edge = subprocess.Popen([EDGE, "--headless=new", f"--remote-debugging-port={PORT_CDP}", f"--user-data-dir={tmp/'profile'}",
                             "--no-first-run", "--disable-gpu", page_file.as_uri()], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        ws = None
        for _ in range(60):
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT_CDP}/json", timeout=2))
                ws = next(t["webSocketDebuggerUrl"] for t in tabs if t.get("type") == "page" and "report.html" in t.get("url", ""))
                break
            except Exception:
                time.sleep(0.5)
        assert ws, "no browser tab"
        p = Page(ws)
        p.wait("document.readyState === 'complete'")
        p.js("document.querySelector('#btn-search').click(); 1")

        print("\n[layout and defaults]")
        check("Search tab opens", p.js("!document.querySelector('#view-search').classList.contains('hidden')"))
        check("Whole vault is ticked by default", p.js("document.querySelector('#vs-all').checked"))
        check("Headings and Cards ticked by default", p.js("document.querySelector('#s-head').checked && document.querySelector('#s-card').checked"))
        check("Edition selector visible when whole vault is ticked", p.js("!document.querySelector('#vs-ed-wrap').classList.contains('hidden')"))
        cats = p.js("[...document.querySelectorAll('#vs-cat option')].map(o => o.textContent)")
        check("Category list = Any + the 10 menu categories", len(cats) == 11 and cats[0] == "Any" and "Top Banks" in cats, str(cats))
        check("Edition list filled from the server", p.wait("document.querySelectorAll('#vs-ed option').length > 1", 20))

        print("\n[basic search]")
        check("search runs", search(p, "which banks can freeze suspected mule accounts"))
        r = rows(p)
        check("returns results", len(r) >= 3, status(p))
        check("status names the scope (whole vault)", "whole vault" in status(p), status(p))
        check("top results are about mule accounts", any("mule" in (x["title"] + x["snippet"]).lower() for x in r[:3]))
        eds = {re.search(r"Edition (\S+)", x["meta"]).group(1) for x in r if "Edition" in x["meta"]}
        check("whole vault spans more than one edition", len(eds) > 1, str(eds))
        check("every result has Open in Obsidian + Source links",
              all(any(l["t"] == "Open in Obsidian" for l in x["links"]) for x in r))
        ob = next(l for l in r[0]["links"] if l["t"] == "Open in Obsidian")
        check("Obsidian link format", ob["href"].startswith("obsidian://open?vault=") and "&file=" in ob["href"] and not ob["href"].endswith(".md"), ob["href"])
        src_links = [l for x in r for l in x["links"] if l["t"] == "Source"]
        check("Source links open in a new tab safely", src_links and all(l["target"] == "_blank" and "noopener" in (l["rel"] or "") for l in src_links))
        check("snippets have no wiki-link or markdown clutter", not any("[[" in x["snippet"] or "](" in x["snippet"] for x in r))
        check("snippets are not empty", all(len(x["snippet"]) > 20 for x in r))

        print("\n[scope checkbox]")
        set_check(p, "#vs-all", False)
        p.wait("document.querySelector('#vs-status').textContent.includes('this edition')", 40)
        r = rows(p)
        check("unticking whole vault re-runs the search", "this edition" in status(p), status(p))
        check("ONLY the open edition is returned", r and all(f"Edition {this_ed}" in x["meta"] for x in r), str({x["meta"][:40] for x in r}))
        check("edition selector hidden when scoped to this edition", p.js("document.querySelector('#vs-ed-wrap').classList.contains('hidden')"))
        set_check(p, "#vs-all", True)
        p.wait("document.querySelector('#vs-status').textContent.includes('whole vault')", 40)
        eds = {re.search(r"Edition (\S+)", x["meta"]).group(1) for x in rows(p) if "Edition" in x["meta"]}
        check("re-ticking returns to the whole vault", len(eds) > 1, status(p))

        print("\n[category filter]")
        search(p, "Kotak Mahindra Bank outage")
        set_select(p, "#vs-cat", "Top Banks")
        settle(p)
        r = rows(p)
        check("Top Banks (menu name) matches notes filed under Banks", len(r) >= 3 and all(x["meta"].startswith("Banks") for x in r), status(p) + " " + str([x["meta"][:20] for x in r][:3]))
        set_select(p, "#vs-cat", "Fraud Trends")
        settle(p)
        r = rows(p)
        check("Fraud Trends returns only Fraud Trends", all(x["meta"].startswith("Fraud Trends") for x in r) and len(r) > 0, str([x["meta"][:20] for x in r][:3]))
        set_select(p, "#vs-cat", "Top Journals")
        settle(p)
        check("category with no matching notes says so", len(rows(p)) == 0 and "No matching notes" in status(p) or all(x["meta"].startswith("Journals") for x in rows(p)), status(p))
        set_select(p, "#vs-cat", "")
        settle(p)
        check("Any removes the category filter", len(rows(p)) > 3)

        print("\n[edition filter]")
        opts = p.js("[...document.querySelectorAll('#vs-ed option')].map(o => o.value).filter(Boolean)")
        for ed in opts[:3]:
            set_select(p, "#vs-ed", ed)
            settle(p)
            r = rows(p)
            check(f"edition {ed} returns only that edition", r and all(f"Edition {ed}" in x["meta"] for x in r), str({x["meta"][:30] for x in r}))
        set_select(p, "#vs-ed", "")
        set_select(p, "#vs-cat", "")

        print("\n[Headings / Cards checkboxes]")
        search(p, "Kotak Mahindra Bank")
        base = rows(p)
        set_check(p, "#s-card", False)
        search(p, "Kotak Mahindra Bank")
        r = rows(p)
        check("Cards unticked hides finding notes", len(r) < len(base) and not any(x["meta"].split(" · ")[0] in ("Banks", "Regulatory", "Fraud Trends") for x in r), str([x["meta"][:25] for x in r][:4]))
        set_check(p, "#s-card", True)
        set_check(p, "#s-head", False)
        search(p, "Kotak Mahindra Bank")
        r2 = rows(p)
        check("Headings unticked removes edition overview pages", all("Weekly Intelligence" not in x["title"] for x in r2))
        set_check(p, "#s-head", True)

        print("\n[odd input]")
        before = len(rows(p))
        p.js("document.querySelector('#vs-q').value = '   '; document.querySelector('#vs-form').dispatchEvent(new Event('submit', {cancelable:true})); 1")
        time.sleep(0.8)
        check("blank query does nothing", len(rows(p)) == before)
        search(p, "zzzqxv plugh xyzzy")
        check("gibberish gives 'No matching notes'", len(rows(p)) == 0 and "No matching notes" in status(p), f"{len(rows(p))} rows; {status(p)}")
        search(p, "RBI KYC (debit hold) [SOP] \"quoted\" 50% & <b>bold</b>")
        check("punctuation/HTML in query is safe", p.js("document.querySelectorAll('#vs-res b').length === 0") and "not running" not in status(p), status(p))
        search(p, "<img src=x onerror=window.__xss=1> Kotak")
        time.sleep(0.5)
        check("HTML in query cannot inject elements/scripts", p.js("!window.__xss && document.querySelectorAll('#vs-res img, #vs-status img').length === 0"))
        search(p, "x" * 3000)
        check("very long query does not crash", "not running" not in status(p), status(p)[:80])
        search(p, "ünïcödé 銀行 банк Kotak")
        check("unicode query does not crash", "not running" not in status(p), status(p)[:80])
        p.js("(() => { const q = document.querySelector('#vs-q'); q.value = 'mule accounts'; q.focus(); })()")
        p.call("Input.dispatchKeyEvent", type="keyDown", key="Enter", code="Enter", windowsVirtualKeyCode=13, text="\r")
        p.call("Input.dispatchKeyEvent", type="keyUp", key="Enter", code="Enter", windowsVirtualKeyCode=13)
        check("pressing Enter in the box searches", p.wait("document.querySelectorAll('#vs-res li').length > 0 && document.querySelector('#vs-status').textContent.includes('matching')", 40))

        print("\n[race: two quick searches, the last one must win]")
        p.js("""(async () => {
            const f = document.querySelector('#vs-form'), q = document.querySelector('#vs-q');
            q.value = 'Kotak Mahindra Bank cloud outage'; f.dispatchEvent(new Event('submit', {cancelable:true}));
            q.value = 'SEON fraud agents accuracy'; f.dispatchEvent(new Event('submit', {cancelable:true}));
        })(); 1""")
        time.sleep(1); settle(p); time.sleep(8)
        top = " ".join(x["title"] + x["snippet"] for x in rows(p)[:3])
        check("final results belong to the last query", "SEON" in top and "Kotak" not in top, top[:120])

        print("\n[server down]")
        srv.terminate()
        srv.wait(10)
        subprocess.run(["powershell", "-NoProfile", "-c",
                        "Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }"])
        time.sleep(1.5)
        search(p, "mule accounts")
        check("clear message when the service is not running", "clari5 vault-serve" in status(p) and len(rows(p)) == 0, status(p))

        print("\n[page health]")
        bad = [e for e in p.errors if "Failed to load resource" not in e and "ERR_CONNECTION_REFUSED" not in e]
        check("no script errors or CSP violations in the console", not bad, "; ".join(bad)[:300])
    finally:
        edge.terminate()
        srv.terminate()
        shutil.rmtree(tmp, ignore_errors=True)

    fails = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(fails)}/{len(results)} UI checks passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
