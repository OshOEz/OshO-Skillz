"""Checks the HTML report: section order, escaping, scores, missing sections, and the PDF path without Chrome."""
import contextlib
import copy
import io
import json
import re
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import collect  # noqa: E402
import render  # noqa: E402
from score import score_page  # noqa: E402

CSS = (HERE.parent / "assets" / "rapport.css").read_text(encoding="utf-8")
CATALOG = str(HERE.parent / "references" / "aaron" / "framework-catalog.json")
URL = "https://exemple.fr/services/isolation-combles"
DIMENSIONS = ["C", "O", "R", "E", "Exp", "Ept", "A", "T"]
EVIDENCE = {"type": "measured", "source": URL, "observed_at": "2026-12-08", "confidence": "high"}


def run(**states):
    """80 items `pass`; `states` overrides some, e.g. T04="fail" or A01="unknown"."""
    items = []
    for dim in DIMENSIONS:
        for n in range(1, 11):
            item_id = "%s%02d" % (dim, n)
            state = states.get(item_id, "pass")
            item = {"id": item_id, "state": state}
            item.update({"reason": "not observable"} if state == "unknown" else {"evidence": dict(EVIDENCE)})
            items.append(item)
    return {"framework": "CORE-EEAT", "profile": "landing-page", "target": URL, "observed_at": "2026-12-08",
            "context": {"content_type": "landing-page", "market": "fr", "publication_state": "published"},
            "items": items}


FACTS = collect.page_facts((HERE / "fixtures" / "page-fr.html").read_text(encoding="utf-8"), URL)
SCORED = score_page(run(**{"%s%02d" % (d, n): "unknown" for d in ("A", "Exp") for n in range(1, 10)}), CATALOG)
BLOCKED = score_page(run(T04="fail", C01="fail"), CATALOG)


def report():
    return {
        "brand": "Atelier Exemple", "domain": "exemple.fr", "date": "2026-12-08",
        "summary": "Le site répond aux questions de ses clients.",
        "global": {"score": 66, "pages_scored": 1, "pages_blocked": 1},
        "pages": [
            {"url": URL, "page_type": "service", "score": copy.deepcopy(SCORED), "facts": copy.deepcopy(FACTS),
             "findings": [
                 {"id": "C02", "severity": "faible", "title": "Réponse courte", "evidence": "« coûte entre 20 et 30 »",
                  "evidence_type": "jugé", "fix": "Ajouter un exemple.", "fix_code": ""},
                 {"id": "O05", "severity": "élevé", "title": "Pas de données structurées Service",
                  "evidence": "types JSON-LD : FAQPage", "evidence_type": "mesuré", "fix": "Ajouter ce bloc.",
                  "fix_code": '<script type="application/ld+json">{"@type": "Service"}</script>'}]},
            {"url": "https://exemple.fr/", "page_type": "accueil", "score": copy.deepcopy(BLOCKED),
             "facts": copy.deepcopy(FACTS), "findings": []},
            {"url": "https://exemple.fr/contact", "page_type": "contact", "score": None,
             "facts": copy.deepcopy(FACTS), "findings": []}],
        "domain_facts": {"domain": "exemple.fr", "robots": {"status": 200, "bots": [
            {"token": "GPTBot", "note": "OpenAI — model training crawler", "allowed": False},
            {"token": "OAI-SearchBot", "note": "OpenAI — ChatGPT search results crawler", "allowed": True}]},
            "llms_txt": {"status": 404, "present": False}, "kg": {}, "errors": []},
        "authority": {"connector": None, "score": None, "findings": []},
        "citation_test": {"engine": "Claude (recherche web)", "questions": [
            {"question": "Combien coûte l'isolation des combles ?", "cited": True, "sources": ["https://exemple.fr/"]},
            {"question": "Quelles aides pour isoler ?", "cited": False, "sources": []}]},
        "actions": [{"priority": 1, "title": "Ajouter le JSON-LD Service", "pages": [URL], "effort": "1 heure"}],
        "limits": ["Un seul moteur testé."],
    }


def h2s(out):
    return [re.sub(r"<[^>]+>", "", h) for h in re.findall(r"<h2[^>]*>(.*?)</h2>", out)]


def section(out, start):
    """HTML from the h2 that starts with `start` to the next h2."""
    i = out.index("<h2>" + start)
    j = out.find("<h2", i + 1)
    return out[i:j if j != -1 else len(out)]


def test_sections_in_order():
    out = render.render(report(), CSS)
    assert out.startswith("<!DOCTYPE html>") and '<meta name="claude:search"' in out and "<title>" in out
    assert out.index('id="cover-section"') < out.index('id="content"'), "cover first"
    want = ["Synthèse", "Pages auditées", "Accès des robots IA", "Page : " + URL, "Page : https://exemple.fr/",
            "Page : https://exemple.fr/contact", "Autorité du domaine", "Test de citation", "Plan d'action",
            "Méthode et limites"]
    assert h2s(out) == want, h2s(out)


def test_page_content_is_escaped():
    r = report()
    r["pages"][0]["findings"][0]["title"] = "<script>alert(1)</script>"
    r["pages"][0]["facts"]["onpage"]["title"] = "<img src=x onerror=alert(2)>"
    out = render.render(r, CSS)
    assert "<script>alert(1)</script>" not in out and "&lt;script&gt;alert(1)&lt;/script&gt;" in out
    assert "<img src=x" not in out and "&lt;img src=x onerror=alert(2)&gt;" in out


def test_fix_code_in_pre():
    out = render.render(report(), CSS)
    code = '&lt;script type=&quot;application/ld+json&quot;&gt;{&quot;@type&quot;: &quot;Service&quot;}&lt;/script&gt;'
    assert "<pre><code>" + code + "</code></pre>" in out, out
    assert '<script type="application/ld+json">' not in out


def test_blocked_page_shows_bloquant():
    out = render.render(report(), CSS)
    row = [tr for tr in re.findall(r"<tr>.*?</tr>", section(out, "Pages auditées"), re.S)
           if ">https://exemple.fr/<" in tr][0]
    assert "Bloquant" in row and "/100" not in row, row
    page = section(out, "Page : https://exemple.fr/<")
    assert "Bloquant" in page and "/100" not in page and "C01" in page and "T04" in page, page


def test_coverage_shown():
    out = render.render(report(), CSS)
    assert "62 critères sur 80" in section(out, "Pages auditées")
    assert "62 critères sur 80" in section(out, "Page : " + URL)


def test_evidence_type_label():
    page = section(render.render(report(), CSS), "Page : " + URL)
    findings = re.findall(r"<h3>.*?(?=<h3>|$)", page, re.S)
    assert len(findings) == 2, findings
    assert findings[0].startswith("<h3>Élevé") and findings[1].startswith("<h3>Faible"), "sorted by severity"
    assert "(mesuré)" in findings[0] and "(jugé)" in findings[1], findings


def test_no_global_score():
    r = report()
    r["global"] = {"score": None, "pages_scored": 0, "pages_blocked": 1}
    out = render.render(r, CSS)
    cover = out[out.index('id="cover-section"'):out.index('id="content"')]
    assert '<span class="score-number">—</span>' in cover and "/100" not in cover, cover


def test_no_money_no_studies():
    out = render.render(report(), CSS)
    assert "$" not in out and "Princeton" not in out


def test_authority_without_connector():
    r = report()
    r["authority"] = {"connector": None, "score": 42, "findings": []}
    auth = section(render.render(r, CSS), "Autorité du domaine")
    assert "non mesuré" in auth.lower() and "42" not in auth, auth


def test_llms_txt_is_information():
    robots = section(render.render(report(), CSS), "Accès des robots IA")
    para = [p for p in re.findall(r"<p>.*?</p>", robots, re.S) if "llms.txt" in p]
    assert para and "Information" in para[0], robots
    assert "critique" not in para[0].lower() and "élevé" not in para[0].lower(), para


def test_failed_page_listed():
    r = report()
    r["pages"][2]["facts"]["errors"] = [{"step": "fetch", "message": "HTTP 404"}]
    table = section(render.render(r, CSS), "Pages auditées")
    row = [tr for tr in re.findall(r"<tr>.*?</tr>", table, re.S) if "/contact<" in tr][0]
    assert "HTTP 404" in row, row


def test_thin_score_says_why():
    out = render.render(report(), CSS)
    page = section(out, "Page : " + URL)
    assert "Note non calculée" in page and "Expérience (Exp) : 1 sur 10" in page and "Autorité (A) : 1 sur 10" in page, page
    row = [tr for tr in re.findall(r"<tr>.*?</tr>", section(out, "Pages auditées"), re.S) if ">%s<" % URL in tr][0]
    assert "note non calculée" in row and "Autorité (A)" in row, row
    r = report()
    r["pages"][0]["score"].update(thin_dimensions=[], not_measured=["X%02d" % n for n in range(41)])
    page = section(render.render(r, CSS), "Page : " + URL)
    assert "Note non calculée" in page and "41 critères non mesurés" in page, page
    contact = section(out, "Page : https://exemple.fr/contact")
    assert "Page non notée : type de page hors grille" in contact and "non calculée" not in contact, contact


def test_missing_sections_render_non_mesure():
    r = report()
    for key in ("citation_test", "actions", "authority", "domain_facts", "limits", "summary"):
        del r[key]
    out = render.render(r, CSS)
    for title in ("Accès des robots IA", "Autorité du domaine", "Test de citation", "Plan d'action"):
        assert "non mesuré" in section(out, title).lower(), title


def test_cli_without_chrome():
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp, "report.json")
        src.write_text(json.dumps(report(), ensure_ascii=False), encoding="utf-8")
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = render.main([str(src), "--out", str(Path(tmp, "out")), "--pdf"], lookup=lambda name: None)
        assert code == 0, code
        assert Path(tmp, "out", "rapport.html").read_text(encoding="utf-8").startswith("<!DOCTYPE html>")
        assert not Path(tmp, "out", "rapport.pdf").exists()
        assert len(err.getvalue().strip().splitlines()) == 1 and "Chrome" in err.getvalue(), err.getvalue()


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
