"""Finds the logo of an audited site in the HTML of its home page, for the live dashboard and the cover of the report. Standard library only."""
import re
from html import unescape
from urllib.parse import urljoin, urlsplit

MAX_BYTES = 1_000_000
TYPES = {"svg": "image/svg+xml", "png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}
# The page may be hostile: every pattern here stays linear, none runs from each "<a" to the end of the page.
LINK_START = re.compile(r"<a\b([^<>]*)>", re.I)
TAG = re.compile(r"<(img|link)\b([^<>]*)>", re.I)
JSON_LOGO = re.compile(r'"logo"\s*:\s*(?:\{[^{}]*?"url"\s*:\s*)?"([^"]+)"')
HOME = re.compile(r"/?([a-z]{2}([-_][a-z]{2})?/?)?", re.I)  # the root, or the root of a language
COLOUR = re.compile(r"(?:fill|stroke|stop-color)\s*[=:]\s*[\"']?\s*(?!none|currentcolor|inherit|transparent)[#a-z]", re.I)


def _attr(attrs, name):
    m = re.search(r"(?<![\w-])%s\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s\"'>]+))" % name, attrs, re.I)
    return unescape("".join(m.groups(""))).strip() if m else ""


def _bare(url):
    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _join(base, url):
    try:
        return urljoin(base, url) if url and not url.startswith("data:") else ""
    except ValueError:  # a broken address is no logo
        return ""


def _links(html):
    """(attributes, content) of each link."""
    for part in re.split(r"</a\s*>", html, flags=re.I):
        start = None
        for start in LINK_START.finditer(part):  # the last one opened is the one closed here
            pass
        if start:
            yield start.group(1), part[start.end():]


def _svg(html):
    low = html.lower()
    start = low.find("<svg")
    end = low.find("</svg>", start)
    return html[start:end + 6] if 0 <= start < end else ""


def _drawn(svg):
    """An inline SVG as a file of its own. The page's stylesheet no longer colours it: without a colour, it is black."""
    cut = svg.index(">") + 1
    head, rest = svg[:cut], svg[cut:]
    if "xmlns=" not in head.lower():
        head = head[:4] + ' xmlns="http://www.w3.org/2000/svg"' + head[4:]
    if not COLOUR.search(svg):
        head = re.sub(r"\sfill\s*=\s*(\"[^\"]*\"|'[^']*')", "", head, flags=re.I)
        head = head[:4] + ' fill="#000000"' + head[4:]
    return (head + rest).encode("utf-8")


def candidates(html, url):
    """Best first: ("svg", bytes) or ("url", address). The image of a link to the home page is the logo; a file
    merely named "logo" is often a partner's or a label's."""
    found, html = [], html[:600_000]
    for attrs, inside in _links(html):
        target = _join(url, _attr(attrs, "href"))
        try:
            home = _bare(target) == _bare(url) and HOME.fullmatch(urlsplit(target).path)
        except ValueError:
            continue
        if not home:
            continue
        svg = _svg(inside)
        if svg and not re.search(r"<(use|script|foreignObject)\b", svg, re.I):  # <use>: drawn elsewhere in the page
            found.append(("svg", _drawn(svg)))
        found += [("url", _join(url, _attr(a, "src") if not _attr(a, "src").startswith("data:") else _attr(a, "data-src")))
                  for tag, a in TAG.findall(inside) if tag.lower() == "img"]
        if found:
            break  # the header comes first: later links to the home page hold other pictures
    found += [("url", _join(url, unescape(x).replace("\\/", "/"))) for x in JSON_LOGO.findall(html)[:1]]
    icons = [(_attr(a, "rel").lower(), _join(url, _attr(a, "href"))) for tag, a in TAG.findall(html) if tag.lower() == "link"]
    found += [("url", href) for wanted in ("apple-touch-icon", "icon") for rel, href in icons if wanted in rel.split()]
    return [c for c in found if c[1]]


def kind(body):
    """The extension the content really has, else None."""
    for start, name in ((b"\x89PNG\r\n", "png"), (b"\xff\xd8\xff", "jpg"), (b"GIF8", "gif")):
        if body.startswith(start):
            return name
    if body[:4] == b"RIFF" and body[8:12] == b"WEBP":
        return "webp"
    start = re.sub(rb"<\?.*?\?>|<!--.*?-->|<!DOCTYPE[^>]*>", b"", body[:5000], flags=re.I | re.S).lstrip(b"\xef\xbb\xbf \t\r\n")
    return "svg" if start[:4].lower() == b"<svg" else None


def find(html, url, fetch):
    """(extension, bytes) of the logo, or None. `fetch(address)` gives bytes, or None."""
    for what, value in candidates(html, url)[:5]:
        body = value if what == "svg" else fetch(value)
        if body and len(body) <= MAX_BYTES and kind(body):
            return kind(body), body
    return None


def saved(folder):
    """The logo collect.py wrote in an audit folder, or None."""
    return next((f for f in (folder / ("logo." + x) for x in TYPES) if f.is_file()), None)
