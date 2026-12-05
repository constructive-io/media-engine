"""A page to settle what the readers disagreed on, served on this machine.

`media read FILE OUT.md --settle` serves it once the document is read: each
disagreement still to look at, with its crop of the page, what the main and
the second reader read, and a box to type what the page says when neither is
right. A choice is kept (`store`), with who made it and when, and put into
OUT.md at once; reading the document again puts it in again, for as long as
the readers read the page the same way.

It listens on 127.0.0.1 only: the document is the person's own.
"""

from __future__ import annotations

import html
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from . import check

PORT = 8792


def items(report: dict[str, Any], kept: Any) -> list[dict[str, Any]]:
    """Every disagreement still to look at in a report, with its crop and what a person chose, if anyone has."""
    out = []
    for page in report.get("pages_done", []):
        checks = page.get("checks") or {}
        chosen = kept.choices(page["key"])
        to_look = [d for d in checks.get("differences", []) if not d.get("settled") and d.get("chosen") is None]
        crops = page.get("crops") or []
        for k, d in enumerate(to_look):
            told = {key: d[key] for key in ("main", "second", "before", "after")}
            found = next((c for c in chosen if all(c[key] == told[key] for key in told)), None)
            out.append({"page": page["page"], "key": page["key"], "told": told, "why": d.get("why", ""),
                        "crop": crops[k] if k < len(crops) else None,
                        "chosen": found["chosen"] if found else None, "by": found["by"] if found else ""})
    return out


def put(out: Path, number: int, difference: dict[str, str], chosen: str) -> bool:
    """Put what a person chose into the text of page `number` of `out`; whether it could be placed."""
    text = out.read_text(encoding="utf-8")
    found = re.search(rf"(<!-- page {number} -->\n)(.*?)(?=\n<!-- page |\Z)", text, flags=re.S)
    if not found:
        return False
    settled = check.settle(found.group(2), check.Difference(**difference), chosen)
    if settled is None:
        return False
    out.write_text(text[:found.start(2)] + settled + text[found.end(2):], encoding="utf-8")
    return True


def page(listed: list[dict[str, Any]], title: str) -> str:
    """The page itself: one card for each disagreement."""
    cards = []
    for n, item in enumerate(listed):
        told = item["told"]
        crop = f'<img src="{html.escape(item["crop"])}" alt="page {item["page"]}">' if item["crop"] else \
            "<p class=none>No crop: no reader said where its lines are.</p>"
        state = (f'<p class=done>Settled as <b>{html.escape(item["chosen"] or "(nothing)")}</b> by '
                 f'{html.escape(item["by"])}</p>') if item["chosen"] is not None else ""
        cards.append(f"""<section data-n="{n}">
<h2>Page {item["page"]}</h2>{crop}
<p>… {html.escape(told["before"])} <mark>[{html.escape(told["main"] or "—")}]</mark> {html.escape(told["after"])} …</p>
<p class=why>{html.escape(item["why"])}</p>
<div class=choose><button data-pick="main">Main: {html.escape(told["main"] or "(nothing)")}</button>
<button data-pick="second">Second: {html.escape(told["second"] or "(nothing)")}</button>
<input placeholder="or type what the page says"><button data-pick="typed">Keep typed</button></div>{state}
</section>""")
    return f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>{html.escape(title)}</title><style>
:root {{ color-scheme: light dark; --ink: #1d1d1f; --paper: #fbfbfd; --line: #d2d2d7; --mark: #ffe58a; }}
@media (prefers-color-scheme: dark) {{ :root {{ --ink: #f5f5f7; --paper: #1c1c1e; --line: #3a3a3c; --mark: #7a6200; }} }}
body {{ font: 16px/1.5 system-ui, sans-serif; color: var(--ink); background: var(--paper); margin: 0 auto;
       max-width: 1100px; padding: 16px; }}
section {{ border: 1px solid var(--line); border-radius: 10px; padding: 12px 16px; margin: 16px 0; }}
img {{ max-width: 100%; border: 1px solid var(--line); }} mark {{ background: var(--mark); color: inherit; }}
.why, .none {{ opacity: .7; }} .done {{ font-weight: 600; }} button, input {{ font: inherit; margin: 4px 4px 0 0; }}
input {{ min-width: 16em; }}
</style></head><body><h1>{html.escape(title)}</h1>
<p>{len(listed)} disagreements to settle. Look at the page, not at what reads better: a model's "fix" reads well.
Your name is kept with each choice. <input id=by placeholder="your name"></p>
{"".join(cards) or "<p>Nothing to settle.</p>"}
<script>
const listed = {json.dumps(listed)};
const by = document.getElementById('by');
try {{ by.value = localStorage.getItem('settle-by') || ''; }} catch (e) {{}}
document.querySelectorAll('section').forEach(card => card.addEventListener('click', async event => {{
  const pick = event.target.dataset && event.target.dataset.pick; if (!pick) return;
  const item = listed[+card.dataset.n];
  if (!by.value.trim()) {{ by.focus(); alert('Your name first: it is kept with the choice.'); return; }}
  try {{ localStorage.setItem('settle-by', by.value.trim()); }} catch (e) {{}}
  const chosen = pick === 'typed' ? card.querySelector('.choose input').value : item.told[pick];
  const answer = await fetch('choose', {{method: 'POST', headers: {{'Content-Type': 'application/json'}},
    body: JSON.stringify({{n: +card.dataset.n, chosen, by: by.value.trim()}})}}).then(r => r.json());
  let note = card.querySelector('.done'); if (!note) {{ note = document.createElement('p'); note.className = 'done'; card.append(note); }}
  note.textContent = answer.error ? answer.error : 'Settled as "' + (chosen || '(nothing)') + '" by ' + by.value.trim()
    + (answer.placed ? '' : ' (kept, but not found in the text: put it in by hand)');
}}));
</script></body></html>"""


def serve(out: Path, kept: Any, *, port: int = PORT, ready: Any = None) -> None:
    """Serve the page for `out` (and its `.checks` folder) until stopped."""
    folder = out.with_name(out.stem + ".checks")
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    listed = items(report, kept)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path in ("/", "/index.html"):
                body = page(listed, f"Settle {out.name}").encode()
                return self._send(200, body, "text/html; charset=utf-8")
            name = self.path.lstrip("/")
            target = (folder / name).resolve()
            if name.startswith("crops/") and target.parent == (folder / "crops").resolve() and target.is_file():
                return self._send(200, target.read_bytes(), "image/png")
            self._send(404, b"not found", "text/plain")

        def do_POST(self) -> None:
            if self.path != "/choose":
                return self._send(404, b"not found", "text/plain")
            try:
                asked = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                item, chosen, by = listed[int(asked["n"])], str(asked["chosen"]), str(asked["by"]).strip()
            except (ValueError, KeyError, IndexError, TypeError):
                return self._json({"error": "not a choice"})
            if not by:
                return self._json({"error": "say who you are: your name is kept with the choice"})
            kept.choose(item["key"], item["told"], chosen, by)
            item["chosen"], item["by"] = chosen, by
            self._json({"ok": True, "placed": put(out, item["page"], item["told"], chosen)})

        def _json(self, told: dict[str, Any]) -> None:
            self._send(200, json.dumps(told).encode(), "application/json")

        def _send(self, status: int, body: bytes, kind: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *arguments: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    if ready is not None:
        ready(server)
    try:
        server.serve_forever(poll_interval=0.2)
    finally:
        server.server_close()
