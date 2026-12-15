"""Checks the site sample: page-type rules, per-type cap, same-domain filter, time estimate, empty CLI."""
import contextlib
import io
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sample  # noqa: E402

SITE = "https://exemple.fr"


def test_classify():
    cases = {
        "/": "accueil", "": "accueil",
        "/blog/x": "article", "/actualites/x": "article", "/fr/blog/x": "article",
        "/a-propos": "a-propos", "/about": "a-propos", "/qui-sommes-nous/": "a-propos",
        "/contact": "contact",
        "/services/x": "service", "/prestations/x": "service", "/produits/x": "service", "/solutions/x": "service",
        "/mentions-legales": "autre",
    }
    for path, want in cases.items():
        got = sample.classify(SITE + path)
        assert got == want, (path, got, want)


def test_sample_per_type():
    urls = [SITE + "/blog/article-%d" % i for i in range(10)]
    out = sample.build(urls, per_type=3)
    assert out["total"] == 10 and out["by_type"] == {"article": 10}, out
    assert len(out["sample"]) == 3, out["sample"]


def test_shortest_first():
    urls = [SITE + "/services/audit/geo-local", SITE + "/services/audit", SITE + "/services"]
    picked = [p["url"] for p in sample.build(urls, per_type=2)["sample"]]
    assert picked == [SITE + "/services", SITE + "/services/audit"], picked


def test_home_always_in_sample():
    urls = [SITE + "/blog/%d" % i for i in range(20)] + [SITE + "/"]
    out = sample.build(urls, per_type=1)
    assert {"url": SITE + "/", "type": "accueil"} in out["sample"], out["sample"]


def test_main_language_first():
    """Translated pages (/en/…) come after the pages of the site's main language."""
    out = sample.build([SITE + p for p in ("/", "/en/", "/en/a", "/en/b", "/reparation", "/points-de-collecte")], 2)
    picked = [p["url"] for p in out["sample"] if p["type"] == "autre"]
    assert picked == [SITE + "/reparation", SITE + "/points-de-collecte"], picked
    out = sample.build([SITE + p for p in ("/", "/legal", "/fr/aa", "/fr/bb", "/fr/cc", "/en/a")], 2)
    picked = [p["url"] for p in out["sample"] if p["type"] == "autre"]
    assert picked == [SITE + "/fr/aa", SITE + "/fr/bb"], picked


def test_same_domain_only():
    urls = [SITE + "/", SITE + "/contact", "https://www.exemple.fr/services", "https://autre.com/blog/x"]
    out = sample.build(urls)
    assert out["total"] == 3, out
    assert all("autre.com" not in p["url"] for p in out["sample"]), out["sample"]


def test_minutes():
    out = sample.build([SITE + "/services/a", SITE + "/services/b", SITE + "/contact"])
    assert out["minutes"] == {"sample": 9, "all": 9}, out["minutes"]
    out = sample.build([SITE + "/blog/%d" % i for i in range(5)], per_type=2)
    assert out["minutes"] == {"sample": 8, "all": 20}, out["minutes"]


def test_empty():
    assert sample.build([]) == {"total": 0, "by_type": {}, "sample": [], "minutes": {"sample": 0, "all": 0}}
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = sample.main([SITE], fetch=lambda site: [])
    assert code == 2, code
    assert json.loads(buf.getvalue()) == {"error": "no-sitemap"}, buf.getvalue()


def test_cli_uses_fetched_urls():
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = sample.main([SITE, "--per-type", "1"], fetch=lambda site: [SITE + "/", SITE + "/blog/a", SITE + "/blog/b"])
    out = json.loads(buf.getvalue())
    assert code == 0 and out["total"] == 3 and len(out["sample"]) == 2, (code, out)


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
