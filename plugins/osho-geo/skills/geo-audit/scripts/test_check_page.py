"""Checks the answer-first page check, as a module and as the original CLI."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_page import analyze  # noqa: E402

ANSWER = "Le GEO rend une page facile à citer par les moteurs de réponse IA."  # 14 words


def faq(*questions):
    data = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": list(questions)}
    return '<script type="application/ld+json">%s</script>' % json.dumps(data)


def question(text, answer):
    return {"@type": "Question", "name": text, "acceptedAnswer": {"@type": "Answer", "text": answer}}


def test_answer_block_counted():
    words = "un deux trois quatre cinq six sept huit neuf dix onze douze"
    r = analyze("<h1>Titre</h1><p>%s</p><h2>Suite</h2><p>ignoré ici</p>" % words)
    assert r["words_before_h2"] == 12, r
    assert r["first_60_words"] == words, r


def test_nav_ignored():
    r = analyze("<h1>Titre</h1><nav>Accueil Blog Contact</nav><p>%s</p><h2>Suite</h2>" % ANSWER)
    assert r["words_before_h2"] == 14, r


def test_faq_valid():
    good = analyze(faq(question("Q1 ?", "R1"), question("Q2 ?", "R2")) + "<h1>T</h1>")
    assert good["faq_questions"] == 2 and good["faq_valid"] is True, good
    assert good["jsonld_types"] == ["FAQPage"], good
    bad = analyze(faq(question("Q1 ?", "R1"), {"@type": "Question", "name": "Q2 ?"}))
    assert bad["faq_questions"] == 2 and bad["faq_valid"] is False, bad
    none = analyze("<h1>T</h1><table></table><table></table>")
    assert none["faq_questions"] == 0 and none["faq_valid"] is False and none["tables"] == 2, none


def test_no_h1():
    r = analyze("<p>%s</p><h2>Suite</h2><script type=\"application/ld+json\">[1, \"x\"]</script>" % ANSWER)
    assert r["words_before_h2"] == 0 and r["first_60_words"] == "", r


def test_cli_still_works():
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp, "page.html")
        page.write_text("<h1>Titre</h1><p>%s</p><h2>Suite</h2>" % ANSWER, encoding="utf-8")
        r = subprocess.run([sys.executable, "-B", str(HERE / "check_page.py"), str(page)],
                           capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert "Words between the h1 and the first h2: 14" in r.stdout, r.stdout
    assert "FAQPage: missing" in r.stdout, r.stdout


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
