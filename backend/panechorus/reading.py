"""Reading public web pages in the background, without a browser and without the user's sign-ins.

Agents can also open a page in the user's own browser, see ``open_url``. This
is for looking something up: it uses few tokens and no window. It never reaches
this computer or the home network, also not through a redirect.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import re
import socket
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit

import aiohttp
from aiohttp.abc import AbstractResolver

AGENT = "PaneChorus/1.0 (desktop assistant; reads single pages for its user)"
MOST_BYTES, MOST_TEXT, MOST_LINKS = 2_000_000, 5000, 25
SECONDS = 20
SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "form", "template", "iframe", "button", "select", "aside"}
BREAKS = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "table", "ul", "ol", "dt", "dd"}


class ReadError(ValueError):
    """A page that cannot be read, worded for the model and the user."""


def public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_global and not ip.is_multicast


class _PublicOnly(AbstractResolver):
    """Checks the very address that is connected to, so a name cannot point somewhere else a moment later."""

    async def resolve(self, host: str, port: int = 0, family: socket.AddressFamily = socket.AF_INET) -> list:
        found = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM, family=family)
        good = [(kind, at) for kind, _, _, _, at in found if public(at[0])]
        if not good:
            raise OSError("That address is not on the public internet.")
        return [{"hostname": host, "host": at[0], "port": port, "family": kind, "proto": 0, "flags": socket.AI_NUMERICHOST} for kind, at in good]

    async def close(self) -> None: ...


def check(url: str) -> str:
    url = url.strip()
    if url.lower().startswith("http://"):
        url = "https://" + url[7:]
    elif "://" not in url:
        url = "https://" + url
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or parts.port not in (None, 443) or re.search(r"\s", url):
        raise ReadError("Only plain https addresses can be read.")
    if "." not in parts.hostname or re.fullmatch(r"[\d.]+|0x.*|.*\.(?:local|internal|lan|home|localhost)", parts.hostname, re.I) or ":" in parts.hostname:
        raise ReadError("Only pages on the public internet can be read.")
    return url


class _Text(HTMLParser):
    def __init__(self, base: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base, self.title, self.parts, self.links = base, "", [], {}
        self._skip, self._in_title, self._link, self._words = 0, False, "", []

    def handle_starttag(self, tag, attrs):
        if tag in SKIP:
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag in BREAKS:
            self.parts.append("\n")
        if tag == "a" and not self._skip:
            self._link, self._words = dict(attrs).get("href") or "", []

    def handle_endtag(self, tag):
        if tag in SKIP:
            self._skip = max(self._skip - 1, 0)
        elif tag == "title":
            self._in_title = False
        elif tag in BREAKS:
            self.parts.append("\n")
        if tag == "a" and self._link:
            words, url = " ".join("".join(self._words).split()), urljoin(self.base, self._link).split("#")[0]
            if len(words) > 3 and url.startswith("https://") and url != self.base:
                self.links.setdefault(url, words[:80])
            self._link = ""

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skip:
            self.parts.append(data)
            if self._link:
                self._words.append(data)


def as_text(html: str, base: str) -> tuple[str, dict[str, str]]:
    """The words of a page, and where its links go."""
    page = _Text(base)
    page.feed(html)
    lines = [" ".join(line.split()) for line in "".join(page.parts).splitlines()]
    text = "\n".join(line for line in lines if line)
    cut = "\n(the rest is not shown)" if len(text) > MOST_TEXT else ""
    return f"{' '.join(page.title.split())[:200]}\n\n{text[:MOST_TEXT]}{cut}".strip(), dict(list(page.links.items())[:MOST_LINKS])


def _session() -> aiohttp.ClientSession:
    # No cookies and no proxy from the environment, so a page only learns that somebody read it.
    return aiohttp.ClientSession(connector=aiohttp.TCPConnector(resolver=_PublicOnly()), cookie_jar=aiohttp.DummyCookieJar(),
                                 timeout=aiohttp.ClientTimeout(total=SECONDS), headers={"User-Agent": AGENT, "Accept-Language": "en"})


async def _get(url: str) -> tuple[str, str, str]:
    """The address after all redirects, the kind of content, and the content."""
    try:
        async with _session() as session:
            for _ in range(6):
                async with session.get(check(url), allow_redirects=False) as answer:
                    if answer.status in (301, 302, 303, 307, 308) and answer.headers.get("Location"):
                        url = urljoin(url, answer.headers["Location"])
                        continue
                    if answer.status >= 400:
                        raise ReadError(f"The page answered with error {answer.status}.")
                    data = b""
                    async for piece in answer.content.iter_chunked(65536):
                        data += piece
                        if len(data) > MOST_BYTES:
                            break
                    return str(answer.url), answer.content_type, data.decode(answer.get_encoding() if answer.charset else "utf-8", "replace")
    except (aiohttp.ClientError, OSError, asyncio.TimeoutError, LookupError) as exc:
        why = getattr(exc, "os_error", None) or exc  # what went wrong, without the words of the library around it
        raise ReadError(f"The page could not be read ({str(why) or type(why).__name__}).") from exc
    raise ReadError("The page sends the reader on and on.")


async def read_page(url: str) -> tuple[str, dict[str, str]]:
    at, kind, content = await _get(url)
    if kind in ("text/html", "application/xhtml+xml"):
        return as_text(content, at)
    if kind.startswith("text/") or kind == "application/json":
        return content[:MOST_TEXT], {}
    raise ReadError(f"That is not a page with text ({kind}).")


async def look_up(words: str, language: str = "en") -> tuple[str, dict[str, str]]:
    """What Wikipedia says. Its interface is meant for programs, unlike the pages of search engines."""
    api = f"https://{language}.wikipedia.org/w/api.php?action=query&format=json&generator=search&gsrlimit=3&prop=extracts|info&inprop=url&exintro=1&explaintext=1&exlimit=3&gsrsearch="
    _, _, content = await _get(api + quote(words[:200]))
    try:
        pages = sorted(json.loads(content).get("query", {}).get("pages", {}).values(), key=lambda p: p.get("index", 9))
    except (ValueError, AttributeError) as exc:
        raise ReadError("Wikipedia did not answer in a way that can be read.") from exc
    if not pages:
        raise ReadError(f"Wikipedia has nothing about {words[:80]!r}. Try other words.")
    first = pages[0]
    text = f"{first['title']} (Wikipedia, {first.get('fullurl', '')})\n{(first.get('extract') or '').strip()[:2500]}"
    others = {p["fullurl"]: p["title"] for p in pages if p.get("fullurl")}
    return text, others
