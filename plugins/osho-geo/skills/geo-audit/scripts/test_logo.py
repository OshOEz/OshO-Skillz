"""Checks which picture of a home page is taken for the site's logo."""
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import logo  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20
HOME = "https://www.exemple.fr/"
PARTNER = '<img src="/img/logo-label.png" alt="logo du label">'


def got(html, files=None):
    return logo.find(html, HOME, (files or {"https://www.exemple.fr/logo.png": PNG}).get)


def test_inline_svg_of_the_home_link():
    html = PARTNER + '<a href="/boutique"><svg><path d="M0 0"/></svg></a><a href="https://exemple.fr" rel="home"><svg class="fill-black" fill="none" viewBox="0 0 5 1"><path d="M1 1"/></svg></a>'
    ext, body = got(html)
    assert ext == "svg" and b'd="M1 1"' in body and b'xmlns="http://www.w3.org/2000/svg"' in body, body
    assert b'fill="#000000"' in body and b'fill="none"' not in body, "its colour came from the page's stylesheet"


def test_coloured_svg_is_kept_as_is():
    body = got('<a href="/fr/"><svg fill="none"><path fill="#f60" d="M1 1"/></svg></a>')[1]
    assert b'fill="none"' in body and b"#000000" not in body, body


def test_image_of_the_home_link():
    assert got('<a href="/"><img alt="" src="data:image/gif;base64,R0" data-src="/logo.png"></a>') == ("png", PNG)
    assert got('<a href="/"><svg><use href="#logo"/></svg></a>' + PARTNER + '<link rel="apple-touch-icon" href="/logo.png">') == ("png", PNG)


def test_fallbacks_then_nothing():
    assert got('<script type="application/ld+json">{"logo": {"@type": "ImageObject", "url": "https:\\/\\/www.exemple.fr\\/logo.png"}}</script>') == ("png", PNG)
    assert got('<link rel="shortcut icon" href="/logo.png">') == ("png", PNG)
    for html in ("", PARTNER, '<a href="/"><img src="/absent.png"></a>', '<a href="http://[broken">x</a><a href="/">Accueil</a>'):
        assert got(html) is None, html


def test_only_real_pictures():
    page = {"https://www.exemple.fr/logo.png": b"<!DOCTYPE html><html><svg></svg>"}
    assert got('<a href="/"><img src="/logo.png"></a>', page) is None, "an error page is not a logo"
    page = {"https://www.exemple.fr/logo.png": PNG + b"0" * logo.MAX_BYTES}
    assert got('<a href="/"><img src="/logo.png"></a>', page) is None, "too big"


def test_hostile_pages_do_not_hang():
    start = time.monotonic()
    for piece in ("<a ", "<a>", '<a href="/">', "<img ", "<svg", "</a>", '"logo":{', '<a href="/"><svg>', "<!--"):
        logo.find(piece * (logo.MAX_BYTES // len(piece)), HOME, {}.get)
    for piece in (b"<!---->", b"<!--", b"<?", b"<!DOCTYPE"):
        logo.kind(piece * 100000)
    assert time.monotonic() - start < 10, time.monotonic() - start
    assert logo.kind(b'<?xml version="1.0"?>\n<!-- made by hand -->\n<!DOCTYPE svg><svg/>') == "svg"


def test_saved_once_and_never_fatal():
    import tempfile
    import collect
    pages = {"https://exemple.fr/": b'<a href="/"><img src="/logo.png"></a>', "https://exemple.fr/logo.png": PNG}

    def get(url):
        return {"status": 200 if url in pages else 404, "body": pages.get(url), "url": url, "headers": {}, "error": None}

    def down(url):
        raise OSError("unreachable")
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "logo.svg").write_text("<svg/>")  # an earlier run
        collect.save_logo("https://exemple.fr", down, tmp)
        assert [f.name for f in Path(tmp).iterdir()] == ["logo.svg"], "a failed reading loses nothing"
        collect.save_logo("https://exemple.fr", get, tmp)
        assert [f.name for f in Path(tmp).iterdir()] == ["logo.png"]


if __name__ == "__main__":
    tests = [v for k, v in list(globals().items()) if k.startswith("test_") and callable(v)]
    failed = 0
    for test in tests:
        try:
            test()
        except Exception as exc:  # report every failing test, then exit non-zero
            failed += 1
            print("FAIL %s: %r" % (test.__name__, exc))
    if failed:
        sys.exit(1)
    print("OK")
