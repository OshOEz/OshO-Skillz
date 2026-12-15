"""Checks report.json assembly: facts and scores copied as they are, missing or broken files, render runs."""
import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import assemble  # noqa: E402
import render  # noqa: E402
import test_render  # noqa: E402

CSS = (HERE.parent / "assets" / "rapport.css").read_text(encoding="utf-8")
EDITORIAL = {"brand": "Atelier Exemple", "domain": "exemple.fr", "date": "2026-12-08", "summary": "Synthèse.",
             "authority": {"connector": None, "score": None, "findings": []},
             "citation_test": {"engine": "", "questions": []}, "actions": [], "limits": ["Un seul moteur."],
             "pages": "must be ignored", "global": "must be ignored"}


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False), encoding="utf-8")


def audit(tmp):
    """Three pages: scored service, unscored contact, home with a broken findings.json."""
    report = test_render.report()
    service, home, contact = report["pages"]
    pages = Path(tmp, "pages")
    write(pages / "a" / "page.json", dict(service["facts"], url=service["url"], page_type="service"))
    write(pages / "a" / "score.json", test_render.SCORED)
    write(pages / "a" / "findings.json", service["findings"])
    write(pages / "b" / "page.json", dict(contact["facts"], url=contact["url"], page_type="contact"))
    write(pages / "c" / "page.json", dict(home["facts"], url=home["url"], page_type="accueil"))
    write(pages / "c" / "score.json", test_render.BLOCKED)
    write(pages / "c" / "findings.json", "[{\"id\": \"C01\",")
    write(Path(tmp, "domain.json"), report["domain_facts"])
    return report


def by_url(report):
    return {p["url"]: p for p in report["pages"]}


def test_facts_and_scores_copied():
    with tempfile.TemporaryDirectory() as tmp:
        src = audit(tmp)
        out = assemble.build(tmp, EDITORIAL)
        page_a = json.loads(Path(tmp, "pages", "a", "page.json").read_text(encoding="utf-8"))
    pages = by_url(out)
    service = pages[test_render.URL]
    assert service["facts"] == page_a and service["score"] == test_render.SCORED, service
    assert service["findings"] == src["pages"][0]["findings"] and service["page_type"] == "service"
    assert out["domain_facts"] == src["domain_facts"]
    assert out["global"] == {"score": None, "pages_scored": 0, "pages_blocked": 1}, out["global"]
    assert [p["page_type"] for p in out["pages"]] == ["accueil", "service", "contact"], "sample type order"
    for key in ("brand", "domain", "date", "summary", "authority", "citation_test", "actions", "limits"):
        assert out[key] == EDITORIAL[key], key


def test_citation_level_computed():
    sources = {"q1": ["https://autre.fr/exemple.fr", "https://exemple.fr#tarifs"],
               "q2": ["https://www.exemple.fr/blog", "https://app.exemple.fr/x"],
               "q3": ["https://app.exemple.fr/x", "https://pasexemple.fr/"],
               "q4": ["https://autre.fr/", "not a url"],
               "q5": [test_render.URL + "/#prix"]}
    editorial = dict(EDITORIAL, domain="www.exemple.fr", citation_test={"engine": "Claude (recherche web)", "questions": [
        {"question": q, "sources": s} for q, s in sources.items()]})
    with tempfile.TemporaryDirectory() as tmp:
        audit(tmp)
        out = assemble.build(tmp, editorial)
    cited = {q["question"]: q["cited"] for q in out["citation_test"]["questions"]}
    assert cited == {"q1": "page auditée", "q2": "domaine", "q3": "sous-domaine", "q4": "non",
                     "q5": "page auditée"}, cited
    assert out["citation_test"]["questions"][0]["sources"] == sources["q1"]


def test_citation_from_claude_json():
    """claude.json (geo-moteurs) wins over editorial.json; a broken one is recorded and editorial.json is kept."""
    old = dict(EDITORIAL, citation_test={"engine": "Claude", "questions": [{"question": "old", "sources": []}]})
    with tempfile.TemporaryDirectory() as tmp:
        audit(tmp)
        write(Path(tmp, "claude.json"), [{"question": "q", "sources": ["https://exemple.fr/blog"]}, "broken"])
        test = assemble.build(tmp, old)["citation_test"]
        write(Path(tmp, "claude.json"), "[{")
        broken = assemble.build(tmp, old)
    assert test == {"engine": "Claude (recherche web)", "questions": [
        {"question": "q", "sources": ["https://exemple.fr/blog"], "cited": "domaine"}]}, test
    assert [q["question"] for q in broken["citation_test"]["questions"]] == ["old"], broken["citation_test"]
    assert any("claude.json" in e["message"] for e in broken["domain_facts"]["errors"]), broken["domain_facts"]


def test_citation_sources_not_a_list():
    """Sources that are not a list were not read: never "non", never a crash; an empty list is a real "non"."""
    with tempfile.TemporaryDirectory() as tmp:
        audit(tmp)
        write(Path(tmp, "claude.json"), [{"question": "text", "sources": "https://exemple.fr/blog"},
                                         {"question": "number", "sources": 3}, {"question": "missing"},
                                         {"question": "none found", "sources": []}])
        out = assemble.build(tmp, EDITORIAL)
    assert [(q["sources"], q["cited"]) for q in out["citation_test"]["questions"]] == [
        ([], None), ([], None), ([], None), ([], "non")], out["citation_test"]
    assert [e["step"] for e in out["domain_facts"]["errors"]].count("claude") == 3, out["domain_facts"]["errors"]
    assert "Réponse non relevée : 3." in render.render(out, CSS)


def test_citation_source_shapes():
    """A source given as {"url", "title"} counts; None or a number is skipped, never a crash."""
    sources = [None, 3, {"title": "sans url"}, {"url": "https://exemple.fr/x", "title": "Exemple"}]
    assert assemble.cited(sources, [], "exemple.fr") == "domaine"
    assert assemble.cited([None, {"url": None}], [], "exemple.fr") == "non"


def test_citation_after_redirect():
    """A citation of the page reached after a redirect counts as the audited page."""
    with tempfile.TemporaryDirectory() as tmp:
        audit(tmp)
        path = Path(tmp, "pages", "a", "page.json")
        write(path, dict(json.loads(path.read_text(encoding="utf-8")), final_url="https://exemple.fr/arrivee/"))
        editorial = dict(EDITORIAL, citation_test={"engine": "Claude", "questions": [
            {"question": "q", "sources": ["https://exemple.fr/arrivee"]}]})
        out = assemble.build(tmp, editorial)
    assert out["citation_test"]["questions"][0]["cited"] == "page auditée", out["citation_test"]


def test_page_without_score_is_null():
    with tempfile.TemporaryDirectory() as tmp:
        audit(tmp)
        contact = by_url(assemble.build(tmp, EDITORIAL))["https://exemple.fr/contact"]
    assert contact["score"] is None and contact["findings"] == [], contact


def test_malformed_findings_recorded():
    with tempfile.TemporaryDirectory() as tmp:
        audit(tmp)
        home = by_url(assemble.build(tmp, EDITORIAL))["https://exemple.fr/"]
    assert home["findings"] == [] and [e["step"] for e in home["facts"]["errors"]] == ["findings"], home["facts"]


def test_chatgpt_levels():
    """chatgpt.json is merged; the site's place is computed among the pages cited, then among the pages read."""
    with tempfile.TemporaryDirectory() as tmp:
        write(Path(tmp, "chatgpt.json"), {"engine": "ChatGPT", "mode": "sans compte", "error": None, "questions": [
            {"question": "q1", "queries": [], "read": [{"url": "https://exemple.fr/x", "title": ""}],
             "cited": [{"url": "https://blog.exemple.fr/y", "title": ""}]},
            {"question": "q2", "queries": ["x"], "read": [{"url": "https://autre.example/"}], "cited": []},
            {"question": "q3", "queries": [], "read": [], "cited": []}, "broken"]})
        chat = assemble.build(tmp, dict(EDITORIAL, chatgpt_notes=["Les guides gagnent."]))["chatgpt"]
    assert [(q["cited_level"], q["read_level"]) for q in chat["questions"]] == [("sous-domaine", "domaine"),
                                                                             ("non", "non"), (None, None)], chat
    assert [p["own"] for q in chat["questions"] for p in q["read"] + q["cited"]] == [True, True, False], chat
    assert chat["notes"] == ["Les guides gagnent."], chat
    with tempfile.TemporaryDirectory() as tmp:
        assert "chatgpt" not in assemble.build(tmp, EDITORIAL), "no file, no section"
        write(Path(tmp, "chatgpt.json"), "{")
        assert "illisible" in assemble.build(tmp, EDITORIAL)["domain_facts"]["errors"][0]["message"]


def test_engines_merged_in_order():
    with tempfile.TemporaryDirectory() as tmp:
        write(Path(tmp, "pages", "a", "page.json"), {"url": "https://exemple.fr/combles", "page_type": "service", "errors": [],
                                                    "onpage": {"title": "Isoler ses combles | Exemple", "headings": {"h1": ["Isoler ses combles"]}}})
        # The home page is audited too: a source known by its site alone is not that page.
        write(Path(tmp, "pages", "b", "page.json"), {"url": "https://exemple.fr/", "page_type": "accueil", "errors": [],
                                                    "onpage": {"title": "Exemple", "headings": {"h1": ["Nos services"]}}})
        write(Path(tmp, "pages", "c", "page.json"), {"url": "https://exemple.fr/services", "page_type": "service", "errors": [],
                                                    "onpage": {"title": "—", "headings": {"h1": ["Nos services"]}}})
        write(Path(tmp, "pages", "d", "page.json"), {"url": "https://exemple.fr/pro/tarifs", "page_type": "service", "errors": [],
                                                    "onpage": {"title": "Tarifs - Exemple Pro", "headings": {"h1": []}}})
        google = lambda title, url="https://exemple.fr/": {"url": url, "title": title, "exact": False}  # noqa: E731
        write(Path(tmp, "moteurs", "perplexity.json"), {"engine": "Perplexity", "questions": []})
        write(Path(tmp, "moteurs", "google-apercu.json"), {"engine": "Google, Aperçu IA", "questions": [
            {"question": "q1", "cited": [google("Isoler ses combles - Exemple")]},
            {"question": "q2", "cited": [google("Isoler ses combles ...")]},
            {"question": "q3", "cited": [google("Autre page - Exemple")]},
            {"question": "q4", "cited": [google("Isoler ses combles | Exemple", "https://autre.example/")]},
            {"question": "q7", "cited": [google("Nos services")]}, {"question": "q8", "cited": [google("***")]},
            {"question": "q13", "cited": [google("Tarifs - Exemple Particuliers")]},
            {"question": "q14", "cited": [google("Tarifs")]},
            {"question": "q9", "cited": [google("Isoler ses combles - Atelier Exemple")]},
            {"question": "q10", "cited": [google("Isoler ses combles - Foire aux questions")]},
            {"question": "q11", "cited": [{"url": "https://www.exemple.fr/combles/?gad_source=1&utm_medium=x#prix"}]},
            {"question": "q12", "cited": [{"url": "https://exemple.fr/combles?page=2"}]},
            {"question": "q5", "cited": [], "absent": True}, {"question": "q6", "cited": []}]})
        write(Path(tmp, "moteurs", "casse.json"), "{")
        report = assemble.build(tmp, EDITORIAL)
    assert [x["engine"] for x in report["engines"]] == ["Google, Aperçu IA", "Perplexity"], report["engines"]
    assert [q["cited_level"] for q in report["engines"][0]["questions"]] == [
        "page auditée", "page auditée", "domaine", "non", "domaine", "domaine",
        "domaine", "page auditée", "page auditée", "domaine", "page auditée", "domaine", "absent", None], report["engines"][0]
    assert report["engines"][0]["questions"][0]["cited"][0]["url"] == "https://exemple.fr/combles"
    assert any("casse.json" in x["message"] for x in report["domain_facts"]["errors"])


def test_renders_and_cli():
    with tempfile.TemporaryDirectory() as tmp:
        audit(tmp)
        write(Path(tmp, "editorial.json"), EDITORIAL)
        with contextlib.redirect_stdout(io.StringIO()):
            code = assemble.main([tmp, "--editorial", str(Path(tmp, "editorial.json"))])
        report = json.loads(Path(tmp, "report.json").read_text(encoding="utf-8"))
    assert code == 0
    out = render.render(report, CSS)
    assert out.startswith("<!DOCTYPE html>") and test_render.PAGE in out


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
