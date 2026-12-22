"""A small shop on this computer, so that the recordings show real browser work and never depend on somebody else's website."""

from __future__ import annotations

import html
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlsplit

KITES = [("Kite Swift", 18, "easy to fly, for beginners"), ("Kite Falcon", 42, "strong, for windy days"), ("Kite Mini", 9, "small, for young children"), ("Kite Storm", 65, "fast, for stunts")]
QUESTIONS = [("How do I wash a kite?", "With cold water and a soft cloth."), ("Which wind is good?", "A light breeze that moves the leaves of the trees."), ("How long is the line?", "Every kite comes with 30 metres."),
             ("Do you repair kites?", "Yes, most tears are mended in one afternoon."), ("Where are you?", "In the old mill by the river."), ("Can I pick up my kite?", "Yes, from Monday to Friday."),
             ("Can I send something back?", "Yes, you can return everything within 45 days."), ("Do you have gift cards?", "Yes, from 10 euros.")]
STYLE = """body{font:17px/1.5 system-ui,sans-serif;margin:0;background:#f6f1e4;color:#4b3b2a}header{background:#5f8a4e;color:#fff;padding:14px 26px;display:flex;gap:22px;align-items:center}
header b{font-size:21px;margin-right:auto}header a{color:#fff}main{max-width:640px;margin:22px auto;padding:0 20px}form{display:flex;gap:8px;margin-bottom:20px}input{flex:1;font:inherit;padding:9px 13px;border:2px solid #cdbf9f;border-radius:12px}
button{font:inherit;padding:9px 18px;border:0;border-radius:12px;background:#d9803f;color:#fff}.card{background:#fffaf0;border-radius:16px;padding:14px 20px;margin-bottom:14px;box-shadow:0 2px 0 #e3d8bf}.card a{font-size:21px;font-weight:600;color:#3f6d31}.big{font-size:30px;font-weight:700}"""


def page(title: str, body: str) -> str:
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>{html.escape(title)}</title><style>{STYLE}</style><header><b>Little Kite Shop</b><a href="/">Home</a><a href="/help">Help</a></header>
<main><form action="/search"><input name="q" aria-label="Search the shop" placeholder="Search the shop"><button>Search</button></form>{body}</main></html>"""


def answer(path: str) -> str:
    at, asked = urlsplit(path), {k: v[0] for k, v in parse_qs(urlsplit(path).query).items()}
    if at.path == "/search":
        words = asked.get("q", "").lower().split()
        found = [k for k in KITES if any(w.rstrip("s") in k[0].lower() for w in words)]
        return page(f"{asked.get('q', '')} - Little Kite Shop", f"<p>{len(found)} results</p>" + "".join(f'<div class="card"><a href="/item?n={quote(n)}">{n}</a><p>{p} euros, {about}</p></div>' for n, p, about in found))
    if at.path == "/item" and (kite := next((k for k in KITES if k[0] == asked.get("n")), None)):
        return page(f"{kite[0]} - Little Kite Shop", f'<div class="card"><p class="big">{kite[0]}</p><p>Price: {kite[1]} euros</p><p>This kite is {kite[2]}.</p></div>')
    if at.path == "/help":
        return page("Help - Little Kite Shop", "".join(f'<div class="card"><h3>{q}</h3><p>{a}</p></div>' for q, a in QUESTIONS))
    return page("Little Kite Shop", '<div class="card"><p class="big">Everything that flies</p><p>Kites for small and big people.</p></div>')


class _Shop(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = answer(self.path).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_) -> None: ...


def start() -> str:
    """The address of the shop, for as long as this program runs."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Shop)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}"
