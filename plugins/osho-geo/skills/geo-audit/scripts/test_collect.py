"""Checks the fact collector: page facts from saved HTML, slugs, and the CLI with a fake network."""
import json
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import collect  # noqa: E402

FIXTURES = HERE / "fixtures"
URL = "https://exemple.fr/services/isolation-combles"
KEYS = {"url", "page_type", "lang", "onpage", "schema", "answer_first", "citability", "ssr", "iframes", "errors"}


def fixture(name, encoding="utf-8"):
    return (FIXTURES / name).read_text(encoding=encoding, errors="replace")


def test_page_facts_keys():
    facts = collect.page_facts(fixture("page-fr.html"), URL)
    assert set(facts) == KEYS, set(facts) ^ KEYS
    assert facts["errors"] == [], facts["errors"]
    assert facts["url"] == URL and facts["page_type"] == "service", facts
    assert facts["onpage"]["headings"]["h1_count"] == 1, facts["onpage"]
    assert facts["answer_first"]["faq_valid"] is True, facts["answer_first"]
    assert facts["citability"]["blocks"], facts["citability"]
    assert "FAQPage" in json.dumps(facts["schema"]), facts["schema"]
    json.dumps(facts)  # page.json must serialize


def test_lang_from_html_attr():
    assert collect.page_facts(fixture("page-fr.html"), URL)["lang"] == "fr"
    assert collect.page_facts("<html><body>x</body></html>", URL)["lang"] == ""


def test_empty_page_does_not_raise():
    facts = collect.page_facts(fixture("page-vide.html"), "https://exemple.fr/")
    assert facts["ssr"]["hint"] == "client", facts["ssr"]
    assert facts["errors"] == [], facts["errors"]
    assert facts["page_type"] == "accueil", facts


def test_latin1_does_not_raise():
    for encoding in ("latin-1", "utf-8"):
        facts = collect.page_facts(fixture("page-latin1.html", encoding), "https://exemple.fr/contact")
        assert isinstance(facts, dict) and facts["errors"] == [], facts["errors"]


def test_step_failure_is_recorded():
    def boom(html):
        raise RuntimeError("panne simulée")
    real = collect.citability.analyze_html
    collect.citability.analyze_html = boom
    try:
        facts = collect.page_facts(fixture("page-fr.html"), URL)
    finally:
        collect.citability.analyze_html = real
    assert set(facts) == KEYS, facts
    assert facts["errors"] == [{"step": "citability", "message": "RuntimeError: panne simulée"}], facts["errors"]
    assert facts["citability"] == {} and facts["onpage"], facts


def test_slug_stable_and_safe():
    urls = [URL, "https://exemple.fr/", "https://exemple.fr/a/../b?x=1 2", "https://exemple.fr/é" + "x" * 300,
            "https://exemple.fr/a/b", "https://exemple.fr/a-b"]
    slugs = [collect.slug(u) for u in urls]
    assert slugs == [collect.slug(u) for u in urls]
    assert len(set(slugs)) == len(slugs), slugs
    for s in slugs:
        assert s and len(s) <= 80 and s.isascii(), s
        assert "/" not in s and ".." not in s and " " not in s, s


def test_huge_page():
    para = "<p>" + "Le prix moyen est de 25 euros par mètre carré en 2024. " * 20 + "</p>"
    html = "<html lang='fr'><body><h1>Titre</h1>" + "<h2>Partie</h2>" + para * (5_000_000 // len(para)) + "</body></html>"
    start = time.monotonic()
    facts = collect.page_facts(html, URL)
    took = time.monotonic() - start
    assert took < 20, took
    assert facts["errors"] == [], facts["errors"]


def fake_get(status=200, final=URL, body=None, ctype="text/html; charset=utf-8", error=None):
    def get(url, **kw):
        data = fixture("page-fr.html").encode("utf-8") if body is None else body
        return {"status": status, "url": final, "headers": {"Content-Type": ctype}, "body": data, "error": error}
    return get


def run_page(get):
    with tempfile.TemporaryDirectory() as tmp:
        code = collect.main(["page", URL, "--out", tmp], get=get)
        folder = Path(tmp, collect.slug(URL))
        page = json.loads((folder / "page.json").read_text(encoding="utf-8"))
        html = (folder / "page.html").read_text(encoding="utf-8")
    assert code == 0, code
    return page, html


def test_cli_page_ok():
    page, html = run_page(fake_get())
    assert KEYS | {"final_url", "status", "fetched_at"} == set(page), set(page)
    assert page["status"] == 200 and page["errors"] == [] and page["onpage"], page
    assert "Isolation des combles" in html


def test_cli_page_latin1_charset():
    body = (FIXTURES / "page-latin1.html").read_bytes()
    page, html = run_page(fake_get(body=body, ctype="text/html; charset=ISO-8859-1"))
    assert "Café du marché" in html and page["onpage"]["title"].startswith("Café"), page["onpage"]


def test_cli_page_failures_recorded():
    cases = [fake_get(status=404, body=b"", error="HTTP 404"),
             fake_get(status=0, body=b"", error="timed out"),
             fake_get(final="https://autre-domaine.fr/"),
             fake_get(ctype="application/pdf")]
    for get in cases:
        page, _ = run_page(get)
        assert KEYS | {"final_url", "status", "fetched_at"} == set(page), set(page)
        assert [e["step"] for e in page["errors"]] == ["fetch"], page["errors"]
        assert page["onpage"] == {} and page["citability"] == {}, page


def test_cli_domain():
    robots = {"status": 200, "error": None, "ai_bots": [
        {"bot": "GPTBot", "owner_note": "OpenAI — model training crawler", "allowed": False},
        {"bot": "OAI-SearchBot", "owner_note": "OpenAI — ChatGPT search results crawler", "allowed": True}]}
    kg = {"query": "Atelier Exemple", "status": 200, "error": None, "candidates": [], "count": 0}

    def run(script, *args):
        return {"robots.py": robots, "kg.py": kg}[script]
    with tempfile.TemporaryDirectory() as tmp:
        code = collect.main(["domain", "https://www.exemple.fr/x", "--brand", "Atelier Exemple", "--out", tmp],
                            get=fake_get(status=200, body=b"# Exemple\n", ctype="text/plain"), run=run)
        domain = json.loads(Path(tmp, "domain.json").read_text(encoding="utf-8"))
    assert code == 0
    assert domain["domain"] == "www.exemple.fr", domain
    assert domain["robots"] == {"status": 200, "bots": [
        {"token": "GPTBot", "note": "OpenAI — model training crawler", "allowed": False},
        {"token": "OAI-SearchBot", "note": "OpenAI — ChatGPT search results crawler", "allowed": True}]}, domain
    assert domain["llms_txt"] == {"status": 200, "present": True}, domain
    assert domain["agent_search"] == {"status": 200, "present": True, "cloudflare": False}, domain
    assert domain["kg"] == kg and domain["errors"] == [], domain


def test_agent_search_on_cloudflare():
    """An HTML catch-all is no search endpoint; cf-ray or server: cloudflare tells the site is behind Cloudflare."""
    def get(url, **kw):
        return {"status": 200, "url": url, "body": b"<html></html>", "error": None,
                "headers": {"Content-Type": "text/html", "Server": "cloudflare"}}
    facts = collect.host_facts("https://exemple.fr", get, lambda *a: {"status": 200, "ai_bots": []}, [])
    assert facts["agent_search"] == {"status": 200, "present": False, "cloudflare": True}, facts
    plain = collect.host_facts("https://exemple.fr", fake_get(status=404, body=b""),
                               lambda *a: {"status": 200, "ai_bots": []}, [])
    assert plain["agent_search"] == {"status": 404, "present": False, "cloudflare": False}, plain


def test_cli_domain_network_down():
    def run(script, *args):
        return {"status": 0, "error": "timed out"}
    with tempfile.TemporaryDirectory() as tmp:
        code = collect.main(["domain", "https://exemple.fr", "--brand", "X", "--out", tmp],
                            get=fake_get(status=0, body=b"", error="timed out"), run=run)
        domain = json.loads(Path(tmp, "domain.json").read_text(encoding="utf-8"))
    assert code == 0
    assert domain["llms_txt"] == {"status": 0, "present": False}, domain
    assert {e["step"] for e in domain["errors"]} == {"robots", "llms_txt", "agent_search", "kg"}, domain["errors"]


def recording_get(calls):
    def wrapped(url, **kw):
        calls.append(url)
        return fake_get(final=url)(url, **kw)
    return wrapped


def test_pages_from_file():
    other = "https://exemple.fr/blog/aides"
    calls = []
    with tempfile.TemporaryDirectory() as tmp:
        urls = Path(tmp, "urls.txt")
        urls.write_text("%s\n\n  %s  \n" % (URL, other), encoding="utf-8")
        code = collect.main(["pages", str(urls), "--out", str(Path(tmp, "pages"))], get=recording_get(calls))
        pages = [json.loads(Path(tmp, "pages", collect.slug(u), "page.json").read_text(encoding="utf-8"))
                 for u in (URL, other)]
    assert code == 0 and calls == [URL, other], calls
    assert [p["url"] for p in pages] == [URL, other] and pages[1]["page_type"] == "article", pages
    assert all(p["errors"] == [] and p["onpage"] for p in pages), pages


def test_hostile_url_rejected():
    hostile = ["https://exemple.fr/$(touch x)", "https://exemple.fr/`touch x`", "https://exemple.fr/a b",
               "https://exemple.fr/a;b", "https://exemple.fr/a|b", "https://exemple.fr/<a>",
               'https://exemple.fr/a"b', "javascript:alert(1)", "file:///etc/passwd"]
    calls = []
    with tempfile.TemporaryDirectory() as tmp:
        urls = Path(tmp, "urls.txt")
        urls.write_text("\n".join(hostile), encoding="utf-8")
        code = collect.main(["pages", str(urls), "--out", str(Path(tmp, "pages"))], get=recording_get(calls))
        assert collect.main(["page", hostile[0], "--out", str(Path(tmp, "pages"))], get=recording_get(calls)) == 0
        pages = [json.loads(Path(tmp, "pages", collect.slug(u), "page.json").read_text(encoding="utf-8"))
                 for u in hostile]
        created = sorted(p.name for p in Path(tmp).iterdir())
    assert code == 0 and calls == [], calls
    assert all([e["step"] for e in p["errors"]] == ["url"] and p["onpage"] == {} for p in pages), pages
    assert created == ["pages", "urls.txt"] and not Path("x").exists(), created


def test_query_string_and_apostrophe_accepted():
    for url in ("https://exemple.fr/p?a=1&b=2", "https://exemple.fr/l'atelier"):
        assert collect.unsafe(url) is None, url
    for url in ("https://exemple.fr/a;b", "https://exemple.fr/`id`", "https://exemple.fr/$(id)"):
        assert collect.unsafe(url), url


def test_iframes_listed():
    html = ('<html><body><iframe src="https://app.exemple.fr/contenu"></iframe>'
            '<iframe title="carte" src="/carte?x=1&amp;y=2"></iframe><iframe src=""></iframe><iframe data-src="/x"></iframe></body></html>')
    facts = collect.page_facts(html, URL)
    assert facts["iframes"] == ["https://app.exemple.fr/contenu", "https://exemple.fr/carte?x=1&y=2"], facts["iframes"]
    assert collect.page_facts(fixture("page-fr.html"), URL)["iframes"] == []
    broken = collect.page_facts('<iframe src="http://[bad/x"></iframe>', URL)
    assert broken["iframes"] == [] and [e["step"] for e in broken["errors"]] == ["iframes"], broken


def test_cli_domain_brand_file():
    seen = []

    def run(script, *args):
        seen.append((script, args))
        return {"status": 200, "error": None, "ai_bots": [], "candidates": []}
    with tempfile.TemporaryDirectory() as tmp:
        brand = Path(tmp, "brand.txt")
        brand.write_text("Atelier $(touch x) Exemple\n", encoding="utf-8")
        code = collect.main(["domain", "https://exemple.fr", "--brand-file", str(brand), "--out", tmp],
                            get=fake_get(status=404, body=b""), run=run)
    assert code == 0
    assert ("kg.py", ("search", "Atelier $(touch x) Exemple", "--lang", "fr")) in seen, seen


def test_domain_other_hosts():
    """Each other host of the audited URLs gets its own robots.txt and llms.txt; hostile lines are ignored."""
    asked = []

    def run(script, *args):
        asked.append((script,) + args)
        return {"status": 200, "ai_bots": [{"bot": "GPTBot", "owner_note": "n", "allowed": "pro" not in args[0]}]}

    with tempfile.TemporaryDirectory() as tmp:
        urls = Path(tmp, "urls.txt")
        urls.write_text("https://exemple.fr/a\nhttps://www.exemple.fr/b\nhttps://pro.exemple.fr/x\n"
                        "https://pro.exemple.fr/y\nhttps://mal.exemple.fr/;rm\nfile:///etc/passwd\n", encoding="utf-8")
        collect.main(["domain", "https://exemple.fr/", "--brand", "Exemple", "--urls-file", str(urls), "--out", tmp],
                     get=fake_get(status=404, body=b""), run=run)
        domain = json.loads(Path(tmp, "domain.json").read_text(encoding="utf-8"))
    assert [h["domain"] for h in domain["other_hosts"]] == ["pro.exemple.fr"], domain
    assert domain["other_hosts"][0]["robots"]["bots"][0]["allowed"] is False, domain
    assert domain["robots"]["bots"][0]["allowed"] is True and domain["errors"] == [], domain
    assert [a[1] for a in asked if a[0] == "robots.py"] == ["https://exemple.fr", "https://pro.exemple.fr"], asked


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
