"""Checks the vendored aaron scripts run offline and keep the osho-geo changes."""
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
AARON = HERE / "aaron"
CATALOG = HERE.parent / "references" / "aaron" / "framework-catalog.json"


def run(script, *args, stdin=None):
    return subprocess.run([sys.executable, "-B", str(AARON / script), *args],
                          input=stdin, capture_output=True, text=True, timeout=60)


def ai_bots():
    spec = importlib.util.spec_from_file_location("geo_robots", AARON / "robots.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return dict(module.AI_BOTS)


def test_catalog_valid():
    r = run("rubric-score.py", "--catalog", str(CATALOG), "check-catalog")
    assert r.returncode == 0, r.stderr


def test_onpage_reads_stdin():
    r = run("onpage.py", "--html", "-",
            stdin="<html><head><title>Bonjour</title></head><body><h1>Titre</h1></body></html>")
    assert r.returncode == 0, r.stderr
    assert "Bonjour" in json.dumps(json.loads(r.stdout), ensure_ascii=False)


def test_schema_lint_fixture():
    org = {"@context": "https://schema.org", "@type": "Organization",
           "name": "Exemple", "url": "https://example.com/",
           "logo": "https://example.com/logo.png"}
    html = ('<html><head><script type="application/ld+json">%s</script></head>'
            "<body></body></html>" % json.dumps(org))
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp, "page.html")
        page.write_text(html, encoding="utf-8")
        r = run("schema_lint.py", "--html", str(page))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Organization" in r.stdout


def test_search_bots_listed():
    assert {"OAI-SearchBot", "Claude-SearchBot", "ChatGPT-User"} <= set(ai_bots())
    assert {"GPTBot", "ClaudeBot", "PerplexityBot", "Google-Extended"} <= set(ai_bots())


def test_search_bots_not_training():
    bots = ai_bots()
    for token in ("OAI-SearchBot", "Claude-SearchBot", "ChatGPT-User"):
        note = bots[token].lower()
        assert "training" not in note, (token, note)
        assert "search" in note or "user" in note, (token, note)


def test_stdlib_only():
    assert len(list(AARON.glob("*.py"))) == 8, "vendored scripts missing"
    banned = re.compile(r"^\s*(?:import|from)\s+(requests|bs4|lxml|httpx|playwright)\b", re.M)
    for path in HERE.rglob("*.py"):
        if path.name == "test_vendor.py":
            continue
        text = path.read_text(encoding="utf-8")
        if path.name == "chatgpt.py":  # the one exception: Playwright, imported only when a browser run starts
            text = text.replace("    from playwright.sync_api import sync_playwright\n", "", 1)
        hit = banned.search(text)
        assert hit is None, (path.name, hit and hit.group(0))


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
