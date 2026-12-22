"""End-to-end UI check of the report's review mode in a real headless Edge. No server is started or contacted.

Run:  uv run python tests/ui_review_check.py [path-to-edition.json]
Copies an edition's data file to a temp folder, renders it from the current template twice (with and without a
send url) and clicks through the review controls. window.fetch is replaced before any page script runs, so
neither Send nor the Search tab's own start-up requests leave the page. Exit code 1 on any failure.
"""

import json
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from ui_search_check import EDGE, ROOT, Page, check, results

FAKE_SEND = {"url": "http://127.0.0.1:9/review", "token": "test-only"}
FETCH_STUB = """window.__calls = [];
window.fetch = (u, o) => { window.__calls.push([String(u), (o && o.body) || null]); return Promise.reject(new Error('stubbed failure')); };"""
# finds one Card's node, its buttons by their text, and says whether an element can be seen
HELPERS = """
window.T = {
  seen: n => !!n && n.getClientRects().length > 0 && getComputedStyle(n).visibility !== 'hidden',
  card: id => document.getElementById('card-' + id),
  btn: (root, text) => [...root.querySelectorAll('button')].find(b => b.textContent.trim() === text && T.seen(b)),
  btns: root => [...root.querySelectorAll('button')].filter(T.seen).map(b => b.textContent.trim()),
  click: n => { if (!T.seen(n)) throw new Error('not visible, cannot click'); n.click(); return true; },
}; 1"""


def q(v):
    return json.dumps(v)


def stored(p, key):
    """The saved change list, without the display labels."""
    return [{k: v for k, v in c.items() if k != "_label"} for c in json.loads(p.js(f"localStorage.getItem({q(key)})") or "[]")]


def seen(p, sel):
    return p.js(f"T.seen(document.querySelector({q(sel)}))")


def click(p, sel):
    p.js(f"T.click(document.querySelector({q(sel)}))")


def click_in(p, cid, text, sub=""):
    """Press the visible button with this text inside a Card (or inside ``sub`` of that Card)."""
    root = f"T.card({q(cid)})" + (f".querySelector({q(sub)})" if sub else "")
    p.js(f"T.click(T.btn({root}, {q(text)}))")


def pick(p, expr, value):
    p.js(f"(() => {{ const s = {expr}; s.value = {q(value)}; s.dispatchEvent(new Event('change', {{bubbles: true}})); }})()")


def fill(p, sel, value):
    p.js(f"(() => {{ const i = document.querySelector({q(sel)}); i.value = {q(value)}; i.dispatchEvent(new Event('input', {{bubbles: true}})); }})()")


def open_page(p, path):
    p.call("Page.navigate", url=path.as_uri())
    assert p.wait(f"location.href === {q(path.as_uri())} && document.readyState === 'complete' && !!document.querySelector('#btn-review')"), "page did not load"
    assert p.js("Array.isArray(window.__calls)"), "window.fetch is not stubbed"
    p.js(HELPERS)


def start_review(p):
    click(p, "#btn-dash")  # the Review button sits on the Cards view
    click(p, "#btn-review")


def removed_controls(p):
    check("no #cp, #clr or #changes", p.js("!document.querySelector('#cp, #clr, #changes')"))
    check("no number inputs and no Position control",
          p.js("!document.querySelector('input[type=number]') && ![...document.querySelectorAll('.rv-card-bar')].some(b => /position/i.test(b.textContent))"))
    check("action rows have no inputs", p.js("document.querySelectorAll('.rv-act').length > 0 && !document.querySelector('.rv-act input, .rv-act select')"))


def check_cards(p, data, key):
    # a Card with an action and a sentence, and an ordinary second one
    card = next(c for c in data["cards"] if c["actions"] and c["what_happened"])
    other = next(c for c in data["cards"] if c["id"] != card["id"])
    cid, oid, aid = card["id"], other["id"], card["actions"][0]["id"]
    row = f'.icard-act-row[data-aid="{aid}"]'
    node = f"T.card({q(cid)})"

    print("\n[card bar]")
    check("bar shows Edit text and Remove only", p.js(f"T.btns({node}.querySelector('.rv-card-bar'))") == ["Edit text", "Remove"],
          str(p.js(f"T.btns({node}.querySelector('.rv-card-bar'))")))
    check("Category select is set to the Card's category", p.js(f"{node}.querySelector('.rv-card-bar select').value") == card["category"])
    removed_controls(p)

    print("\n[edit text]")
    click_in(p, cid, "Edit text")
    check("editing shows Save edits and Cancel", p.js(f"T.btns({node}.querySelector('.rv-tools'))")[:2] == ["Save edits", "Cancel"])
    p.js(f"{node}.querySelector('[data-edit=title]').textContent = 'Thrown away'")
    click_in(p, cid, "Cancel", ".rv-tools")
    check("Cancel restores the title and adds nothing", p.js(f"{node}.querySelector('[data-edit=title]').textContent") == card["title"] and stored(p, key) == [])
    sent = card["what_happened"][0]
    click_in(p, cid, "Edit text")
    p.js(f"{node}.querySelector('[data-edit=title]').textContent = 'A new title'")
    p.js(f"{node}.querySelector('[data-edit=s{sent['index']}]').textContent = 'A new sentence.'")
    click_in(p, cid, "Save edits")
    check("Save edits stores the title and the sentence",
          stored(p, key) == [{"type": "edit_title", "card_id": cid, "text": "A new title"},
                             {"type": "edit_sentence", "card_id": cid, "index": sent["index"], "text": "A new sentence."}], str(stored(p, key)))
    check("edited text is shown on the Card", p.js(f"{node}.querySelector('[data-edit=title]').textContent") == "A new title")
    check("two marks, each with Undo", p.js(f"[...{node}.querySelectorAll('.rv-mark')].filter(m => T.btn(m, 'Undo')).length") == 2)
    for _ in range(2):
        click_in(p, cid, "Undo", ".rv-marks")
    check("Undo clears both edits and restores the text", stored(p, key) == [] and p.js(f"{node}.querySelector('[data-edit=title]').textContent") == card["title"])

    print("\n[category]")
    new_cat = next(c["id"] for c in data["categories"] if c["id"] != card["category"])
    pick(p, f"{node}.querySelector('.rv-card-bar select')", new_cat)
    check("changing Category stores a move", stored(p, key) == [{"type": "recategorise", "card_id": cid, "category": new_cat, "reason": "wrong category"}], str(stored(p, key)))
    pick(p, f"{node}.querySelector('.rv-card-bar select')", card["category"])
    check("choosing the first category again drops the move", stored(p, key) == [])

    print("\n[remove]")
    click_in(p, oid, "Remove")
    chips = p.js(f"[...T.card({q(oid)}).querySelectorAll('.rv-why .chip')].filter(T.seen).map(c => c.textContent)")
    check("Remove opens the reason chips and stores nothing yet", len(chips) > 0 and stored(p, key) == [], str(chips))
    click_in(p, oid, chips[0], ".rv-why")
    check("choosing a reason stores the removal", stored(p, key) == [{"type": "remove", "card_id": oid, "reason": chips[0]}], str(stored(p, key)))
    check("the button now reads Keep Card", p.js(f"!!T.btn(T.card({q(oid)}), 'Keep Card') && !T.btn(T.card({q(oid)}), 'Remove')"))
    click_in(p, oid, "Keep Card")
    check("Keep Card undoes the removal", stored(p, key) == [] and p.js(f"!!T.btn(T.card({q(oid)}), 'Remove')"))

    print("\n[actions]")
    check("an action row has Accept and Not useful only", p.js(f"T.btns({node}.querySelector({q(row)} + ' .rv-act'))") == ["Accept", "Not useful"])
    click_in(p, cid, "Not useful", row)
    check("Not useful is stored", [(c["type"], c["status"]) for c in stored(p, key)] == [("action", "not useful")], str(stored(p, key)))
    click_in(p, cid, "Accept", row)
    accepted = {"type": "action", "action_id": aid, "card_id": cid, "status": "accepted"}
    check("Accept replaces it, with no owner or due", stored(p, key) == [accepted], str(stored(p, key)))
    check("the row says Accepted", "Accepted" in p.js(f"{node}.querySelector({q(row)} + ' .done').textContent"))
    return accepted


def check_drawer(p, data, key):
    print("\n[drawer and missed page]")
    check("drawer starts closed", not seen(p, "#rv-drawer"))
    click(p, "#rv-toggle")
    check("the change count opens the drawer", seen(p, "#rv-drawer") and seen(p, "#rv-list") and p.js("document.querySelector('#rv-toggle').getAttribute('aria-expanded')") == "true")
    p.js("document.querySelector('.rv-missed').open = true")
    n = len(stored(p, key))
    fill(p, "#missed-url", "http://example.com/a")
    click(p, "#missed-add")
    check("a link without https is refused", len(stored(p, key)) == n and "https://" in p.js("document.querySelector('#rv-status').textContent"))
    fill(p, "#missed-url", "https://example.com/a")
    fill(p, "#missed-point", "2.5 crore")
    cat = data["categories"][-1]["id"]
    pick(p, "document.querySelector('#missed-cat')", cat)
    click(p, "#missed-add")
    check("Add page stores the missed page", stored(p, key)[-1] == {"type": "missed_item", "url": "https://example.com/a", "data_point": "2.5 crore",
                                                                   "category": cat, "reason": "missed item"}, str(stored(p, key)[-1:]))
    check("the form is cleared", p.js("document.querySelector('#missed-url').value + document.querySelector('#missed-point').value") == "")
    check("list and count agree with what is stored",
          p.js("[document.querySelectorAll('#rv-list li button').length, Number(document.querySelector('#rv-n').textContent)]") == [n + 1, n + 1])


def check_promote(p, data, key):
    print("\n[promote]")
    item = data["store_index"][0]
    fill(p, "#dash-q", item["title"])
    check("a Store search offers Make a Card", p.wait("!!T.btn(document.querySelector('#store-results'), 'Make a Card')", 5))
    p.js("T.click(T.btn(document.querySelector('#store-results .rv-inline'), 'Make a Card'))")
    check("Make a Card stores a promote", stored(p, key)[-1] == {"type": "promote", "finding_id": item["finding_id"], "category": item["category"]}, str(stored(p, key)[-1:]))
    check("the button confirms the request", p.js("document.querySelector('#store-results .rv-inline button').textContent").endswith("Card requested"))
    fill(p, "#dash-q", "")
    p.wait("document.querySelectorAll('.icard').length > 1", 5)


def check_failed_send(p, key):
    print("\n[failed send]")
    before = stored(p, key)
    check("Send is shown and Download is hidden", seen(p, "#send") and not seen(p, "#dl"))
    p.js("window.__calls = []; 1")
    click(p, "#send")
    check("a failed send reveals Download", p.wait("T.seen(document.querySelector('#dl'))", 10))
    calls = p.js("window.__calls")
    body = json.loads(calls[0][1]) if calls else {}
    check("the request goes to the configured url", [c[0] for c in calls] == [FAKE_SEND["url"]], str([c[0] for c in calls]))
    check("one request, carrying the change list without labels", len(calls) == 1 and body.get("changes") == before, str(calls)[:200])
    check("the reviewer is told why", "Could not send" in p.js("document.querySelector('#rv-status').textContent"))
    check("the changes are still stored and listed", stored(p, key) == before and p.js("document.querySelectorAll('#rv-list li button').length") == len(before))
    check("Send can be pressed again", p.wait("!document.querySelector('#send').disabled", 5))


def connect_page(profile):
    """The blank tab in the Edge we started (its port is read from our own profile, so no other browser is touched)."""
    for _ in range(60):
        try:
            port = (profile / "DevToolsActivePort").read_text().split()[0]
            tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=2))
            return Page(next(t["webSocketDebuggerUrl"] for t in tabs if t.get("type") == "page" and t.get("url") == "about:blank"))
        except Exception:
            time.sleep(0.5)
    raise SystemExit("no browser tab")


def main() -> int:
    from clari5.render import render_html

    active = ROOT.parent / "data" / "editions" / "active"
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else sorted(active.glob("*/clari5-weekly-*.json"))[-1]
    tmp = Path(tempfile.mkdtemp(prefix="ui-review-"))
    p = edge = None
    try:
        data = json.loads(Path(shutil.copy(src, tmp / "edition.json")).read_text(encoding="utf-8"))
        ed = data["edition"]
        ed["state"] = "Draft"  # review mode exists only before approval
        with_send, no_send = tmp / "with-send.html", tmp / "no-send.html"
        with_send.write_text(render_html(data, FAKE_SEND), encoding="utf-8")
        no_send.write_text(render_html(data), encoding="utf-8")
        key = f"clari5-changes-{ed['run_key']}-v{ed['version']}"
        print(f"edition {ed['run_key']} v{ed['version']} from {src}")

        edge = subprocess.Popen([EDGE, "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={tmp / 'profile'}", "--no-first-run",
                                 "--disable-gpu", "--window-size=1400,1000", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        p = connect_page(tmp / "profile")
        p.call("Page.enable")
        p.call("Page.addScriptToEvaluateOnNewDocument", source=FETCH_STUB)
        open_page(p, with_send)

        print("\n[entering review]")
        check("controls are hidden before review", not seen(p, "#review-panel") and not seen(p, ".rv-card-bar"))
        start_review(p)
        check("Review shows the bottom bar and the Card bars", seen(p, "#review-panel") and seen(p, ".rv-card-bar"))
        check("bottom bar controls", all(seen(p, s) for s in ("#rv-toggle", "#reviewer", "#send", "#rv-exit")) and p.js("!!document.querySelector('#rv-status')"))
        check("Download starts hidden when Send is configured", p.js("document.querySelector('#dl').classList.contains('hidden')"))
        fill(p, "#reviewer", "Test Reviewer")

        accepted = check_cards(p, data, key)
        check_drawer(p, data, key)
        if data["store_index"]:
            check_promote(p, data, key)
        else:
            print("\n[promote] skipped: this edition has no Store index")

        print("\n[reload]")
        before = stored(p, key)
        open_page(p, with_send)
        start_review(p)
        check("changes survive a reload", accepted in before and stored(p, key) == before and p.js("Number(document.querySelector('#rv-n').textContent)") == len(before))
        click(p, "#rv-toggle")
        check_failed_send(p, key)

        print("\n[undo from the drawer, and exit]")
        while p.js("document.querySelectorAll('#rv-list li button').length"):
            left = len(stored(p, key))
            click(p, "#rv-list li button")
            if len(stored(p, key)) != left - 1:
                break
        check("Undo in the drawer empties the list", stored(p, key) == [])
        click(p, "#rv-exit")
        check("Exit review hides the controls", not seen(p, "#review-panel") and not seen(p, ".rv-card-bar"))

        print("\n[no send url]")
        open_page(p, no_send)
        start_review(p)
        check("no Send button or send output", p.js("!document.querySelector('#send, #send-out')"))
        check("Download is visible from the start", seen(p, "#dl"))
        removed_controls(p)

        print("\n[page health]")
        check("no script errors or CSP violations in the console", not p.errors, "; ".join(p.errors)[:300])
    finally:
        if p:
            try:
                p.call("Browser.close")
            except Exception:
                pass  # the socket closes with the browser
        if edge:
            try:
                edge.wait(10)
            except subprocess.TimeoutExpired:
                edge.kill()
                edge.wait(10)
        for _ in range(20):  # Edge's child processes let go of the profile a moment later
            shutil.rmtree(tmp, ignore_errors=True)
            if not tmp.exists():
                break
            time.sleep(0.5)

    fails = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(fails)}/{len(results)} UI checks passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
