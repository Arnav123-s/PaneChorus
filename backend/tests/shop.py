"""A small website for the tests with a real browser."""

from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit

HOME = """<title>Little shop</title><h1>Little shop</h1>
<form action="/search"><input name="q" aria-label="Search"><input type="hidden" name="sort" value="price"><button>Go</button></form>
<textarea aria-label="Note" rows="4"></textarea><p>We sell <b>kites</b>: <span>from</span> <span>12 €</span></p>"""


class Shop(BaseHTTPRequestHandler):
    def do_GET(self):
        address = urlsplit(self.path)
        asked = parse_qs(address.query, keep_blank_values=True)
        if address.path == "/search":
            words = asked["q"][0]
            rows = "".join(f'<div style="height:90px"><h3><a href="/item?name={words}&amp;n={n}">{words} number {n}</a></h3><p>Costs {n} €</p></div>' for n in range(1, 61))
            page = f"<title>{words} by {asked.get('sort', ['?'])[0]}</title>{rows}"
        elif address.path == "/item":
            page = f"<title>{asked['name'][0]} {asked['n'][0]}</title><p>All about {asked['name'][0]} {asked['n'][0]}</p>"
        else:
            page = HOME
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(page.encode())

    def log_message(self, *_):
        pass
