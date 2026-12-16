"""Checks the HTML report: section order, escaping, scores, missing sections, and the PDF path without Chrome."""
import contextlib
import copy
import io
import json
import re
import shutil
import subprocess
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
PAGE = "Page : exemple.fr/services/isolation-combles"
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
            {"question": "Combien coûte l'isolation des combles ?", "cited": "page auditée",
             "sources": ["https://exemple.fr/"]},
            {"question": "Combien de temps dure le chantier ?", "cited": "sous-domaine",
             "sources": ["https://blog.exemple.fr/chantier"]},
            {"question": "Quelles aides pour isoler ?", "cited": "non", "sources": []}]},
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
    want = ["Synthèse", "Plan d'action", "Pages auditées", PAGE, "Page : exemple.fr", "Page : exemple.fr/contact",
            "Êtes-vous cité ?", "Accès des robots IA", "Autorité du domaine", "Méthode et limites"]
    assert h2s(out) == ["2 réponses d'IA sur 3 citent Atelier Exemple"] + want, h2s(out)
    targets = re.findall(r'<a href="#([^"]+)"', out[out.index("<nav"):out.index("</nav>")])
    assert len(targets) == len(want) and all('<section id="%s"' % x in out for x in targets), targets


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
    page = section(out, "Page : exemple.fr<")
    assert "Bloquant" in page and "/100" not in page and "C01" in page and "T04" in page, page


def test_coverage_shown():
    out = render.render(report(), CSS)
    assert "62 critères sur 80" in section(out, "Pages auditées")
    assert "62 critères sur 80" in section(out, PAGE)


def test_evidence_type_label():
    page = section(render.render(report(), CSS), PAGE)
    findings = re.findall(r"<h3>.*?(?=<h3>|$)", page, re.S)
    assert len(findings) == 2, findings
    assert findings[0].startswith("<h3>Élevé") and findings[1].startswith("<h3>Faible"), "sorted by severity"
    assert "Mesuré par un script" in findings[0] and "Jugé à la lecture" in findings[1], findings


def test_proof_is_behind_a_toggle():
    """The title and the fix show at load; the proof is in a closed <details>, all open in the PDF."""
    out = render.render(report(), CSS)
    article = [a for a in re.findall(r'<article class="finding">.*?</article>', out, re.S) if "O05" in a][0]
    visible = re.sub(r"<details.*?</details>", "", article, flags=re.S)
    assert "Pas de données structurées Service" in visible and "Ajouter ce bloc." in visible, visible
    assert "types JSON-LD : FAQPage" in article and "types JSON-LD : FAQPage" not in visible, article
    assert '<details class="proof"><summary>Preuve</summary>' in article, article
    assert "details::details-content" in out and "beforeprint" in out, "closed proofs still print"


def test_unknown_severity_is_kept():
    r = report()
    r["pages"][0]["findings"][0]["severity"] = "bizarre"
    assert "<h3>Bizarre <span>1</span></h3>" in section(render.render(r, CSS), PAGE)


def test_source_links_are_http_only():
    r = report()
    r["citation_test"]["questions"][0]["sources"] = ["javascript:alert(1)", 'https://exemple.fr/"onclick="x']
    out = render.render(r, CSS)
    assert 'href="javascript' not in out and "javascript:alert(1)" in out
    assert 'href="https://exemple.fr/&quot;onclick=&quot;x"' in out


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


def test_agent_search_only_on_cloudflare():
    off = section(render.render(report(), CSS), "Accès des robots IA")
    assert "Search for Agents" not in off, off
    r = report()
    r["domain_facts"]["agent_search"] = {"status": 404, "present": False, "cloudflare": True}
    on = section(render.render(r, CSS), "Accès des robots IA")
    para = [p for p in re.findall(r"<p>.*?</p>", on, re.S) if "Search for Agents" in p]
    assert para and "Information" in para[0] and "pas mesuré" in para[0], on


def test_failed_page_listed():
    r = report()
    r["pages"][2]["facts"]["errors"] = [{"step": "fetch", "message": "HTTP 404"}]
    table = section(render.render(r, CSS), "Pages auditées")
    row = [tr for tr in re.findall(r"<tr>.*?</tr>", table, re.S) if "/contact<" in tr][0]
    assert "HTTP 404" in row, row


def test_step_error_is_not_failed_collection():
    """Only a fetch or url error means the collection failed; another step error keeps the real reason."""
    for step, expected in (("fetch", True), ("url", True), ("citability", False)):
        r = report()
        r["pages"][2]["facts"]["errors"] = [{"step": step, "message": "panne"}]
        row = [tr for tr in re.findall(r"<tr>.*?</tr>", section(render.render(r, CSS), "Pages auditées"), re.S)
               if "/contact<" in tr][0]
        assert ("collecte en échec" in row) == expected, (step, row)


def test_thin_score_says_why():
    out = render.render(report(), CSS)
    page = section(out, PAGE)
    assert "Note non calculée" in page and "Expérience (Exp) : 1 sur 10" in page and "Autorité (A) : 1 sur 10" in page, page
    row = [tr for tr in re.findall(r"<tr>.*?</tr>", section(out, "Pages auditées"), re.S) if ">%s<" % URL in tr][0]
    assert "note non calculée" in row and "Autorité (A)" in row, row
    r = report()
    r["pages"][0]["score"].update(thin_dimensions=[], not_measured=["X%02d" % n for n in range(41)])
    page = section(render.render(r, CSS), PAGE)
    assert "Note non calculée" in page and "41 critères non mesurés" in page, page
    contact = section(out, "Page : exemple.fr/contact")
    assert "Page non notée : type de page hors grille" in contact and "non calculée" not in contact, contact


def test_code_blocks_wrap():
    out = render.render(report(), CSS)
    rules = re.findall(r"(?<![\w-])pre\s*\{([^}]*)\}", out)
    assert any("white-space: pre-wrap" in r and "overflow-wrap: anywhere" in r for r in rules), rules
    assert "googleapis" not in out, "system fonts only: no third-party call when the report opens"


def test_iframe_hosts_in_facts():
    r = report()
    r["pages"][0]["facts"]["iframes"] = ["https://app.exemple.fr/a", "https://app.exemple.fr/b",
                                         "https://cartes.exemple.net/x", "https://www.googletagmanager.com/ns.html?id=1"]
    out = render.render(r, CSS)
    assert ("<td>Contenu dans un cadre externe</td><td>app.exemple.fr, cartes.exemple.net — non lu</td>"
            in section(out, PAGE)), section(out, PAGE)
    assert "cadre externe" not in section(out, "Page : exemple.fr<")


def test_citation_page_or_domain():
    cit = section(render.render(report(), CSS), "Êtes-vous cité ?")
    assert "Claude (recherche web)" in cit and "<strong>2 sur 3</strong>" in cit, cit
    assert "une page auditée dans 1" in cit, cit
    cells = re.findall(r'<span class="cited[^"]*">([^<]*)</span>', cit)
    assert cells == ["page auditée", "sous-domaine", "non cité"], cells


def test_citation_compares_engines():
    """Both engines side by side, matched by question; a question one engine was not asked says so."""
    r = dict(report(), chatgpt=chatgpt())
    r["chatgpt"]["questions"][0].update(question="Combien coûte l'isolation des combles ?", cited_level="domaine")
    cit = section(render.render(r, CSS), "Êtes-vous cité ?")
    first = [a for a in re.findall(r'<article class="question">.*?</article>', cit, re.S) if "des combles" in a][0]
    assert re.findall(r'<span class="cited[^"]*">([^<]*)</span>', first) == ["Claude : page auditée",
                                                                            "ChatGPT : autre page"], first
    assert cit.count('<article class="question">') == 4 and "non posée" in cit, cit
    del r["citation_test"]
    cit = section(render.render(r, CSS), "Êtes-vous cité ?")
    assert "ChatGPT" in cit and "Claude" not in cit and "non mesuré" not in cit.lower(), cit


def chatgpt():
    return {"engine": "ChatGPT", "mode": "connecté", "observed_at": "2026-12-15", "error": None,
            "notes": ["Les guides publics dominent."], "questions": [
                {"question": "Combien coûte l'isolation ?", "forced": True, "queries": ["prix isolation 2026"],
                 "read": [{"url": "https://exemple.fr/", "title": "<b>Accueil</b>", "own": True},
                          {"url": "https://guide.example/a", "title": "Guide"},
                          {"url": "https://guide.example/b", "title": "Guide B"}],
                 "cited": [{"url": "https://guide.example/a", "title": "Guide"}],
                 "cited_level": "non", "read_level": "domaine"},
                {"question": "Quelles aides ?", "forced": False, "queries": [], "read": [], "cited": [],
                 "cited_level": None, "read_level": None}]}


def test_chatgpt_section():
    title = "Dans les coulisses de ChatGPT"
    assert title not in render.render(report(), CSS), "not run: no section"
    part = section(render.render(dict(report(), chatgpt=chatgpt()), CSS), title)
    assert "<b>3</b>" in part and "<b>1</b>" in part and "<b>0</b>" in part, "read, cited, yours"
    assert "Lues chez vous, jamais citées" in part and "exemple.fr" in part, part
    assert "prix isolation 2026" in part and "Les guides publics dominent." in part, part
    assert "lu, non cité" in part and "Aucune recherche web relevée" in part, part
    assert "<b>Accueil</b>" not in part and "&lt;b&gt;Accueil&lt;/b&gt;" in part, "escaped"
    assert re.search(r"guide\.example</span>.*?cité dans 1, lu dans 1", part), "domains: questions cited, questions read"


def many():
    """Claude, ChatGPT, and two more engines."""
    page = {"url": "https://exemple.fr/combles", "title": "<i>Combles</i>", "own": True}
    google = {"url": "https://guide.example/", "title": "Guide <b>", "exact": False}
    question = "Combien coûte l'isolation des combles ?"
    return dict(report(), chatgpt=chatgpt(), engines=[
        {"engine": "Google, Aperçu IA", "error": None, "questions": [
            {"question": question, "cited": [page, google], "cited_level": "page auditée", "read_level": "page auditée"},
            {"question": "Quelles aides pour isoler ?", "cited": [], "cited_level": "absent", "read_level": "absent"}]},
        {"engine": "Perplexity (API)", "error": "panne", "questions": [
            {"question": question, "cited": [google], "cited_level": "non", "read_level": "non"},
            {"question": "Quelles aides pour isoler ?", "cited": [], "cited_level": None, "read_level": None}]},
        {"engine": "Meta AI", "error": "onglet fermé", "questions": []}])


def test_many_engines_in_a_table():
    out = render.render(many(), CSS)
    cit = section(out, "Êtes-vous cité ?")
    heads = re.findall(r"<th>(.*?)</th>", cit)
    assert heads == ["Question", "Claude", "ChatGPT", "Google, Aperçu IA", "Perplexity"], heads
    row = [r for r in re.findall(r"<tr>.*?</tr>", cit) if "Quelles aides pour isoler" in r][0]
    assert re.findall(r'<span class="cited[^"]*">([^<]*)</span>', row) == ["non cité", "non posée", "pas de réponse IA", "non relevé"], row
    assert "Moteurs non relevés : Meta AI (onglet fermé)." in cit, cit
    assert "Pas de réponse IA : 1." in cit and "Relevé interrompu." in cit, cit
    top = out[out.index('class="verdict"'):out.index('class="cover-main')]
    rows = re.findall(r'<span>(.*?)</span><i style="--v:(\d+)%"></i><b>(\d+) sur (\d+)</b>', top)
    assert rows[0] == ("Google, Aperçu IA", "100", "1", "1") and ("Perplexity (API)", "0", "0", "1") in rows, rows
    assert [int(r[1]) for r in rows] == sorted((int(r[1]) for r in rows), reverse=True), rows
    assert "Meta AI" not in top and "site cité par" not in out, "an engine nobody could read has no row"
    assert "Guide &lt;b&gt; <small>guide.example</small>" in cit and 'href="https://guide.example/"' not in cit, "no address, no link"
    assert re.search(r'class="ours"><span>exemple.fr</span>.*?par \d moteur', cit), cit


def test_unread_answer_is_not_a_miss():
    """An answer that could not be read is left out of the totals, and never shown as "not cited"."""
    r = dict(report(), chatgpt=chatgpt())
    out = render.render(r, CSS)
    assert '<span>ChatGPT</span><i style="--v:0%"></i><b>0 sur 1</b>' in out, out[:4000]
    cit = section(out, "Êtes-vous cité ?")
    assert "<strong>0 sur 1</strong>" in cit and "Réponse non relevée : 1." in cit and "ChatGPT : non relevé" in cit, cit
    assert "mémoire" not in out
    for q in r["chatgpt"]["questions"]:
        q.update(cited_level=None, read_level=None, read=[], cited=[], queries=[])
    assert "<span>ChatGPT</span><i" not in render.render(r, CSS), "nothing read, no figure on the cover"


def test_verdict():
    def said(*levels):
        return {"brand": "<b>Exemple</b>", "citation_test": {"engine": "Claude", "questions": [
            {"question": "q%d" % i, "cited": x, "sources": []} for i, x in enumerate(levels)]}}
    assert "<h2>2 réponses d'IA sur 3 citent &lt;b&gt;Exemple&lt;/b&gt;</h2>" in render.verdict(said("domaine", "page auditée", "non"))
    assert "<h2>1 réponse d'IA sur 2 cite " in render.verdict(said("domaine", "non", None))
    assert "<h2>Aucune réponse d'IA ne cite &lt;b&gt;Exemple&lt;/b&gt;, sur 2</h2>" in render.verdict(said("non", "non"))
    assert render.verdict(said(None, None)) == "" == render.verdict({}), "no readable answer, no verdict"


def test_action_on_many_pages_folds_them():
    r = report()
    r["actions"] = [{"priority": 1, "title": "A", "pages": ["https://exemple.fr/%d" % i for i in range(5)]},
                    {"priority": 2, "title": "B", "pages": ["https://exemple.fr/x/seule"]}]
    plan = section(render.render(r, CSS), "Plan d'action")
    assert "<summary>5 pages</summary>" in plan and plan.count("<details") == 1 and "exemple.fr/x/seule" in plan, plan


def test_nav_names_the_last_part_of_the_address():
    out = render.render(report(), CSS)
    nav = out[out.index("<nav"):out.index("</nav>")]
    assert ">/isolation-combles</a>" in nav and ">/</a>" in nav, nav


def test_pdf_leaves_the_code_to_the_page():
    out = render.render(report(), CSS)
    assert ".low .proof, .proof.code { display: none; }" in out
    assert '<p class="print-only">' in section(out, "Méthode et limites")


def test_searches_without_a_page_read():
    r = dict(report(), chatgpt=chatgpt())
    r["chatgpt"]["questions"][1].update(queries=["aides 2026"], cited_level="non", read_level="non")
    part = section(render.render(r, CSS), "Dans les coulisses de ChatGPT")
    assert "laissée hors des totaux" not in part and "Recherches lancées (1)" in part, part


def test_same_question_typed_differently():
    r = dict(report(), chatgpt=chatgpt())
    r["chatgpt"]["questions"][0]["question"] = "combien coûte l’isolation\u00a0des combles ?"
    r["chatgpt"]["questions"].append(dict(r["chatgpt"]["questions"][0], cited_level="domaine"))
    cit = section(render.render(r, CSS), "Êtes-vous cité ?")
    assert cit.count('<article class="question">') == 4 and "<strong>0 sur 1</strong>" in cit, "merged; first one counts"


def test_loose_editorial_values():
    r = report()
    r["actions"] = [{"priority": "haute", "title": "B"}, {"priority": 1, "title": "A"}, {"title": "C"}]
    r["citation_test"]["questions"][0]["sources"] = [{"url": "https://exemple.fr/", "title": "x"}]
    out = render.render(r, CSS)
    assert out.index("<strong>A</strong>") < out.index("<strong>B</strong>")
    assert 'href="https://exemple.fr/"' in section(out, "Êtes-vous cité ?")


def test_chatgpt_without_account_says_so():
    chat = dict(chatgpt(), mode="sans compte", error="champ de question introuvable")
    part = section(render.render(dict(report(), chatgpt=chat), CSS), "Dans les coulisses de ChatGPT")
    assert "recherches lancées ne sont pas visibles sans compte" in part, part
    assert "champ de question introuvable" in part, part


def test_other_type_shows_profile():
    r = report()
    r["pages"][0]["page_type"] = "autre"
    r["pages"][0]["score"]["profile"] = "how-to-guide"
    out = render.render(r, CSS)
    assert "<p>Type : Guide pratique." in section(out, PAGE)
    assert "<td>Guide pratique</td>" in section(out, "Pages auditées")
    r["pages"][0]["score"]["profile"] = "profil-inconnu"
    assert "<p>Type : profil-inconnu." in section(render.render(r, CSS), PAGE)
    r["pages"][0]["score"] = None
    assert "<p>Type : Autre." in section(render.render(r, CSS), PAGE)
    assert all(p in render.PROFILES for p in json.loads(Path(CATALOG).read_text(encoding="utf-8"))
               ["frameworks"]["CORE-EEAT"]["profiles"]), "every catalog profile has a French label"


def test_scored_page_with_step_error_keeps_note():
    r = report()
    r["pages"][0]["score"] = score_page(run(T04="fail"), CATALOG)
    r["pages"][0]["facts"]["errors"] = [{"step": "citability", "message": "RuntimeError: panne"}]
    row = [tr for tr in re.findall(r"<tr>.*?</tr>", section(render.render(r, CSS), "Pages auditées"), re.S)
           if ">%s<" % URL in tr][0]
    assert "59/100" in row and "plafonnée" in row and "citability : RuntimeError: panne" in row, row


def test_missing_sections_render_non_mesure():
    r = report()
    for key in ("citation_test", "actions", "authority", "domain_facts", "limits", "summary"):
        del r[key]
    out = render.render(r, CSS)
    for title in ("Accès des robots IA", "Autorité du domaine", "Êtes-vous cité ?", "Plan d'action"):
        assert "non mesuré" in section(out, title).lower(), title


def test_robots_of_several_hosts():
    r = report()
    r["domain_facts"]["other_hosts"] = [{"domain": "pro.exemple.fr", "robots": {"bots": [
        {"token": "GPTBot", "allowed": True}]}, "llms_txt": {"present": True}}]
    part = section(render.render(r, CSS), "Accès des robots IA")
    assert "<th>exemple.fr</th><th>pro.exemple.fr</th>" in part, part
    assert re.search(r"<td>GPTBot</td><td>[^<]*</td><td>Bloqué</td><td>Autorisé</td>", part), part
    assert re.search(r"<td>OAI-SearchBot</td><td>[^<]*</td><td>Autorisé</td><td>inconnu</td>", part), part


def test_pdf_button_only_with_a_pdf():
    assert 'id="pdf"' not in render.render(report(), CSS)
    r = dict(report(), domain='exemple.fr"><script>')
    out = render.render(r, CSS, pdf=True)
    assert '<a id="pdf" class="button" href="rapport.pdf" download="audit-geo-exemple.fr-script.pdf"' in out, out[:3000]
    assert 'claude.use("downloads")' in out


def test_inline_script_parses():
    """One syntax error would leave every button dead."""
    node = shutil.which("node")
    if not node:
        return
    out = render.render(report(), CSS, pdf=True)
    script = out[out.rindex("<script>") + len("<script>"):out.rindex("</script>")]
    done = subprocess.run([node, "--check", "-"], input=script, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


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
        assert 'id="pdf"' not in Path(tmp, "out", "rapport.html").read_text(encoding="utf-8"), "no PDF, no button"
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
