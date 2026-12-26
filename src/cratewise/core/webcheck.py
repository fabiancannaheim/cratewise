"""Is a quote really on the page an AI names (PLAN_ENRICH.md 10.3)? One plain GET, no
scripts, a size limit, and only public web addresses: the address comes from web text
somebody else wrote, so it must never reach the user's own network."""

from __future__ import annotations

import html
import http.client
import ipaddress
import re
import socket
import threading
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zlib
from typing import Any

from cratewise import __version__

TIMEOUT_S = 15  # for each step ...
TOTAL_S = 25.0  # ... and for the whole page
MAX_BYTES = 3_000_000
PORTS = {None, 80, 443}
_HIDDEN = ("script", "style", "noscript", "template")
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


def public(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.sixtofour or ip.teredo:  # old tunnels that wrap another address
            return False
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        elif ip in _NAT64:
            ip = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
    return ip.is_global and not ip.is_multicast


def web_url(url: Any) -> str | None:
    """The address if it's a plain web address, else None (it's also shown as a link)."""
    if not isinstance(url, str) or len(url) > 2000 or re.search(r"[\s\x00-\x1f]", url):
        return None
    try:
        parts = urllib.parse.urlsplit(url)
        ok = parts.scheme in ("http", "https") and parts.hostname and parts.port in PORTS
    except ValueError:
        return None
    return url if ok and not parts.username and not parts.password else None


def _connect(address: tuple[str, int], *args: Any, **kwargs: Any) -> socket.socket:
    """Connect to a public address of this host only, chosen before anything is sent."""
    host, port = address
    for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
        ip = str(info[4][0])
        if public(ip):
            return socket.create_connection((ip, port), *args, **kwargs)
    raise OSError("not a public address")


class _Http(http.client.HTTPConnection):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._create_connection = _connect


class _Https(http.client.HTTPSConnection):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._create_connection = _connect


class _HttpHandler(urllib.request.HTTPHandler):
    def http_open(self, req: urllib.request.Request) -> Any:
        return self.do_open(_Http, req)


class _HttpsHandler(urllib.request.HTTPSHandler):
    def https_open(self, req: urllib.request.Request) -> Any:
        return self.do_open(_Https, req)


class _Redirect(urllib.request.HTTPRedirectHandler):
    max_redirections = 4

    def redirect_request(
        self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> urllib.request.Request | None:
        if web_url(newurl) is None:
            raise urllib.error.URLError("redirect to an address that isn't allowed")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_text(url: str) -> str | None:
    """The page's readable text, or None (not reachable, not a page, not allowed, or so
    slow that it would hold up the job)."""
    if web_url(url) is None:
        return None
    got: list[str | None] = []
    worker = threading.Thread(target=lambda: got.append(_fetch(url)), daemon=True)
    worker.start()
    worker.join(TOTAL_S)
    return got[0] if got else None


def _fetch(url: str) -> str | None:
    # No proxy: behind one, only the proxy's address could be checked, not the page's.
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), _HttpHandler, _HttpsHandler, _Redirect
    )
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"Cratewise/{__version__}",
            "Accept": "text/html,text/plain",
            "Accept-Encoding": "identity",
        },
    )
    try:
        with opener.open(req, timeout=TIMEOUT_S) as resp:
            kind = resp.headers.get_content_type()
            if not (kind.startswith("text/") or kind == "application/xhtml+xml"):
                return None
            raw = resp.read(MAX_BYTES)
            if resp.headers.get("Content-Encoding") == "gzip":  # sent although not asked for
                raw = zlib.decompressobj(31).decompress(raw, MAX_BYTES)
            charset = resp.headers.get_content_charset() or "utf-8"
    except (OSError, ValueError, http.client.HTTPException, zlib.error):
        return None
    try:
        return page_text(raw.decode(charset, "replace"))
    except LookupError:
        return page_text(raw.decode("utf-8", "replace"))


def page_text(source: str) -> str:
    """The text without tags, scripts and comments. One pass: a hostile page can't make it
    slow, as it could with regular expressions."""
    low = source.lower()
    if len(low) != len(source):  # a few letters change length; then case matters
        low = source
    out: list[str] = []
    at, end = 0, len(source)
    while at < end:
        start = source.find("<", at)
        if start < 0:
            out.append(source[at:])
            break
        out.append(source[at:start])
        if low.startswith("<!--", start):
            stop = source.find("-->", start)
        elif not (
            source[start + 1 : start + 2].isalpha() or source[start + 1 : start + 2] in "/!?"
        ):
            out.append("<")  # "1 < 2"
            at = start + 1
            continue
        else:
            name = next((n for n in _HIDDEN if low.startswith(n, start + 1)), None)
            after = low[start + 1 + len(name) : start + 2 + len(name)] if name else ""
            if name and not after.isalnum():
                close = low.find(f"</{name}", start)
                stop = source.find(">", close) if close >= 0 else -1
            else:
                stop = source.find(">", start)
        if stop < 0:
            break
        out.append(" ")
        at = stop + 1
    return html.unescape("".join(out))


def plain(text: str) -> str:
    """Letters and digits only, so quotes, dashes and line breaks don't matter."""
    folded = unicodedata.normalize("NFKD", text).casefold()
    return " ".join(
        re.findall(r"[^\W_]+", "".join(c for c in folded if not unicodedata.combining(c)))
    )


def contains(text: str, part: str) -> bool:
    p = plain(part)
    return bool(p) and f" {p} " in f" {plain(text)} "
