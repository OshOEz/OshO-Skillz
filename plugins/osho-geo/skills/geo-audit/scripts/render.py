#!/usr/bin/env python3
# Modified for osho-geo: built from geo-seo-claude templates/geo-report-template.html (MIT, see NOTICE); no pandoc, the HTML is built here with the template's ids and classes; French text; inline script reads French severities, keeps code blocks dark, has no "$" in its regex; a page set aside by score.py says why; code blocks wrap; a page typed "autre" shows its profile; the citation test tells an audited page from the domain.
"""Renders report.json as one self-contained HTML report in the geo-seo-claude style, and a PDF through headless Chrome.

Usage:
  python3 render.py <report.json> --out <dir> [--pdf]   -> <dir>/rapport.html (and <dir>/rapport.pdf)
Without Chrome, --pdf prints one line and exits 0 with the HTML only. Standard library only.
"""
import argparse
import json
import shutil
import subprocess
import sys
from datetime import date
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
CSS_PATH = HERE.parent / "assets" / "rapport.css"
CHROMES = ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
           "/Applications/Chromium.app/Contents/MacOS/Chromium",
           "google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome")

DIMENSIONS = {"C": "Contenu", "O": "Organisation", "R": "Recherche et sources", "E": "Exclusivité",
              "Exp": "Expérience", "Ept": "Expertise", "A": "Autorité", "T": "Confiance"}
SEVERITIES = ("critique", "élevé", "moyen", "faible")
PAGE_TYPES = {"accueil": "Accueil", "service": "Service", "article": "Article", "a-propos": "À propos",
              "contact": "Contact", "autre": "Autre"}
PROFILES = {"landing-page": "Page d'atterrissage", "how-to-guide": "Guide pratique", "comparison": "Comparatif",
            "blog-post": "Article de blog", "faq-page": "Foire aux questions", "product-review": "Avis sur un produit",
            "alternative": "Alternative à un concurrent", "best-of": "Sélection des meilleurs",
            "testimonial": "Témoignage client"}
BOTS = {"GPTBot": "entraînement des modèles d'OpenAI",
        "OAI-SearchBot": "résultats de recherche de ChatGPT",
        "ChatGPT-User": "page lue quand un utilisateur de ChatGPT la demande",
        "ClaudeBot": "entraînement des modèles d'Anthropic",
        "Claude-SearchBot": "résultats de recherche de Claude",
        "PerplexityBot": "index de recherche de Perplexity",
        "Google-Extended": "entraînement et ancrage de Gemini (ni Google Search, ni AI Overviews)",
        "CCBot": "corpus ouvert Common Crawl, utilisé pour entraîner des modèles",
        "Bytespider": "entraînement des modèles de ByteDance"}
MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
          "novembre", "décembre")
NOT_MEASURED = '<p><em>Non mesuré</em> : %s</p>'

# Inline script of geo-report-template.html: French severity words, no "$" in the score regex.
SCRIPT = """<script>
// Color-code table cells containing score values (e.g. "40/100", "58/100")
// and apply severity classes to finding sections
(function() {
  function scoreColor(n) {
    if (n >= 80) return 'excellent';
    if (n >= 65) return 'good';
    if (n >= 50) return 'fair';
    if (n >= 35) return 'poor';
    return 'critical';
  }

  // Color-code table cells with "XX/100" patterns
  document.querySelectorAll('td').forEach(function(td) {
    var text = td.textContent.trim();
    var m = text.match(/^(\\d{1,3})\\/100/);
    if (m && m[0].length === text.length) {
      var score = parseInt(m[1]);
      td.classList.add('score-' + scoreColor(score));
      // Also style the row
      var tr = td.parentElement;
      tr.classList.add('score-' + scoreColor(score));
    }
  });

  // Style finding sections by the severity word that opens their h3 heading
  var severities = {'critique': 'critical', 'élevé': 'high', 'moyen': 'medium', 'faible': 'low'};
  document.querySelectorAll('h3').forEach(function(h3) {
    var text = h3.textContent.toLowerCase();
    var severity = null;
    Object.keys(severities).forEach(function(word) {
      if (text.indexOf(word) === 0) severity = severities[word];
    });

    if (severity) {
      // Wrap following paragraphs/lists until next heading
      var sibling = h3.nextElementSibling;
      while (sibling && !['H1','H2','H3','H4'].includes(sibling.tagName)) {
        // A code block keeps its dark ground: a light finding ground would hide its light text.
        if (sibling.tagName !== 'PRE') sibling.classList.add('finding-' + severity);
        sibling = sibling.nextElementSibling;
      }
    }
  });

  // Add section-break class to major h2s that should start on new page
  var breakBefore = ['page :', "plan d'action"];
  document.querySelectorAll('h2').forEach(function(h2) {
    var text = h2.textContent.toLowerCase();
    breakBefore.forEach(function(kw) {
      if (text.indexOf(kw) === 0) h2.classList.add('section-break');
    });
  });
})();
</script>"""


def e(value):
    return escape("" if value is None else str(value))


def table(head, rows, plain=True):
    """`rows` hold HTML already escaped. `plain`: the last row is not a total (see rapport.css)."""
    th = "".join("<th>%s</th>" % h for h in head)
    body = "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % c for c in row) for row in rows)
    return '<table%s><thead><tr>%s</tr></thead><tbody>%s</tbody></table>' % (
        ' class="plain"' if plain else "", th, body)


def french_date(value):
    try:
        d = date.fromisoformat(str(value))
    except ValueError:
        return e(value)
    return "%d %s %d" % (d.day, MONTHS[d.month - 1], d.year)


def band(score):
    """The colour bands of the template script, in French."""
    return next(label for floor, label in ((80, "Excellent"), (65, "Bon"), (50, "Moyen"), (35, "Faible"),
                                           (0, "Critique")) if score >= floor)


def coverage(score):
    cov = (score or {}).get("coverage") or {}
    return "%s critères sur %s" % (cov["scored"], cov["total"]) if cov else ""


def page_type(page):
    """French type; for "autre", the profile the auditor chose."""
    kind = page.get("page_type")
    profile = (page.get("score") or {}).get("profile")
    if kind == "autre" and profile:
        return e(PROFILES.get(profile, profile))
    return e(PAGE_TYPES.get(kind, kind))


def page_note(page):
    """Note cell: "68/100", "Bloquant" or "—"."""
    score = page.get("score")
    if score and score.get("blocked"):
        return "Bloquant"
    if score and score.get("score") is not None:
        return "%d/100" % score["score"]
    return "—"


def unjudged_reason(page):
    facts = page.get("facts") or {}
    if any(x.get("step") in ("fetch", "url") for x in facts.get("errors") or []):
        return "collecte en échec"
    if (facts.get("ssr") or {}).get("hint") == "client":
        return "contenu rendu dans le navigateur, absent du HTML servi"
    if page.get("page_type") in ("a-propos", "contact"):
        return "type de page hors grille"
    return "page non jugée"


def why_no_score(score):
    """Why score.py set the score aside (its MAX_UNKNOWN and thin-dimension guards), in French."""
    by_dim = (score.get("coverage") or {}).get("by_dimension") or {}
    thin = ["%s (%s) : %s sur %s" % (DIMENSIONS.get(k, k), k, by_dim.get(k, {}).get("scored", "?"),
                                    by_dim.get(k, {}).get("total", "?")) for k in score.get("thin_dimensions") or []]
    unknown = len(score.get("not_measured") or [])
    reasons = []
    if thin:
        reasons.append("moins de la moitié des critères observés dans les dimensions %s" % ", ".join(thin))
    if unknown > 40:
        reasons.append("%d critères non mesurés, plus de 40" % unknown)
    if not reasons:
        return "trop de critères non mesurés pour noter"
    return "note non calculée : " + " ; ".join(reasons)


def remark(page):
    """What the score says, then the step errors on their own lines."""
    errors = (page.get("facts") or {}).get("errors") or []
    return "<br>".join([x for x in [score_remark(page)] if x] +
                       ["%s : %s" % (e(x.get("step")), e(x.get("message"))) for x in errors])


def score_remark(page):
    score = page.get("score")
    if score is None:
        return e(unjudged_reason(page))
    if score.get("blocked"):
        return "critères bloquants en échec : %s" % e(", ".join(score.get("vetoes") or []))
    if score.get("capped"):
        return "note plafonnée à 59 (critère bloquant %s)" % e(", ".join(score.get("vetoes") or []))
    if score.get("score") is None:
        return e(why_no_score(score))
    return ""


def cover(report):
    g = (report.get("global") or {}).get("score")
    badge = ('<span class="score-number">%d</span><span class="score-denom">/100</span>'
             '<span class="score-label">%s</span>' % (g, band(g)) if g is not None else
             '<span class="score-number">—</span><span class="score-label">non notée</span>')
    meta = [("Date de l'audit", french_date(report["date"]) if report.get("date") else ""),
            ("Pages auditées", str(len(report.get("pages") or []))),
            ("Pages notées", e((report.get("global") or {}).get("pages_scored", "")))]
    items = "".join('<div class="cover-meta-item"><span class="label">%s</span><span class="value">%s</span></div>'
                    % (label, value) for label, value in meta if value)
    return ('<div id="cover-section"><p class="cover-eyebrow">Audit de visibilité dans les moteurs de réponse IA'
            ' (GEO)</p><h1>%s</h1><p class="cover-domain">%s</p><div class="geo-score-badge">%s</div>'
            '<div class="cover-meta-grid">%s</div></div>'
            % (e(report.get("brand")) or "Rapport d'audit GEO", e(report.get("domain")), badge, items))


def synthesis(report):
    g = report.get("global") or {}
    if g.get("score") is not None:
        n = g.get("pages_scored") or 0
        line = "<strong>Note globale : %d/100</strong>, moyenne de %d page%s notée%s sur la grille CORE-EEAT." % (
            g["score"], n, "s" * (n > 1), "s" * (n > 1))
    else:
        line = "<strong>Note globale : non attribuée</strong>, aucune page n'a pu être notée."
    if g.get("pages_blocked"):
        line += " Pages bloquées par un critère éliminatoire : %s." % e(g["pages_blocked"])
    paras = "".join("<p>%s</p>" % e(p.strip()) for p in (report.get("summary") or "").split("\n\n") if p.strip())
    return "<h2>Synthèse</h2><blockquote><p>%s</p></blockquote>%s" % (line, paras)


def pages_table(report):
    pages = report.get("pages") or []
    if not pages:
        return "<h2>Pages auditées</h2>" + NOT_MEASURED % "aucune page dans le rapport."
    rows = [[e(p.get("url")), page_type(p), page_note(p),
             e(coverage(p.get("score"))), str(len(p.get("findings") or [])), remark(p)] for p in pages]
    g = (report.get("global") or {}).get("score")
    rows.append(["Note globale (moyenne)", "", "%d/100" % g if g is not None else "—", "", "", ""])
    return "<h2>Pages auditées</h2>" + table(
        ["Page", "Type", "Note", "Critères notés", "Constats", "Remarque"], rows, plain=False)


def robots(report):
    facts = report.get("domain_facts") or {}
    bots = (facts.get("robots") or {}).get("bots") or []
    out = "<h2>Accès des robots IA</h2>"
    if bots:
        access = {True: "Autorisé", False: "Bloqué"}
        out += ("<p>Bloquer un robot d'entraînement est un choix du propriétaire du site ; bloquer un robot de "
                "recherche retire le site des réponses de ce moteur. Ce sont des robots distincts.</p>")
        out += table(["Robot", "Rôle", "Accès"], [
            [e(b.get("token")), e(BOTS.get(b.get("token"), b.get("note"))), access.get(b.get("allowed"), "inconnu")]
            for b in bots])
    else:
        out += NOT_MEASURED % "le fichier robots.txt n'a pas pu être lu."
    llms = facts.get("llms_txt") or {}
    if "present" in llms:
        state = "un fichier llms.txt est publié" if llms["present"] else "aucun fichier llms.txt n'est publié"
        out += ("<p><strong>Information</strong> : %s. Ce fichier n'a pas d'effet établi sur les moteurs de "
                "réponse : c'est une information, pas un défaut.</p>" % state)
    return out


def findings_html(findings):
    if not findings:
        return "<p>Aucun constat.</p>"
    order = {s: i for i, s in enumerate(SEVERITIES)}
    out = ""
    for f in sorted(findings, key=lambda f: order.get(f.get("severity"), len(order))):
        sev = str(f.get("severity") or "")
        out += "<h3>%s — %s · %s</h3>" % (e(sev[:1].upper() + sev[1:]), e(f.get("id")), e(f.get("title")))
        out += "<p><strong>Preuve</strong> (%s) : %s</p>" % (e(f.get("evidence_type")), e(f.get("evidence")))
        if f.get("fix"):
            out += "<p><strong>Correctif</strong> : %s</p>" % e(f["fix"])
        if f.get("fix_code"):
            out += "<pre><code>%s</code></pre>" % e(f["fix_code"])
    return out


def facts_table(facts):
    onpage = facts.get("onpage") or {}
    if not onpage:
        return ""
    heads = onpage.get("headings") or {}
    first = facts.get("answer_first") or {}
    cit = facts.get("citability") or {}
    hint = (facts.get("ssr") or {}).get("hint")
    rows = [["Balise title", e(onpage.get("title")) or "absente"],
            ["Méta-description", e(onpage.get("meta_description")) or "absente"],
            ["Titre principal (H1)", e(" / ".join(heads.get("h1") or [])) or "absent"],
            ["Données structurées (JSON-LD)", e(", ".join((onpage.get("json_ld") or {}).get("types") or [])) or
             "aucune"]]
    if "words_before_h2" in first:
        rows.append(["Texte avant le premier H2", "%s mots" % e(first["words_before_h2"])])
    if cit.get("blocks"):
        rows.append(["Citabilité des passages (à part de la note)",
                     "%s sur 100 en moyenne, %d passages" % (e(round(cit.get("average") or 0)), len(cit["blocks"]))])
    if hint in ("client", "server"):
        rows.append(["Rendu du contenu", "dans le navigateur, absent du HTML servi" if hint == "client"
                     else "présent dans le HTML servi"])
    hosts = list(dict.fromkeys(urlsplit(src).hostname or src for src in facts.get("iframes") or []))
    if hosts:
        rows.append(["Contenu dans un cadre externe", "%s — non lu" % e(", ".join(hosts))])
    return "<h4>Faits mesurés</h4>" + table(["Élément", "Relevé"], rows)


def page_section(page):
    score = page.get("score")
    out = "<h2>Page : %s</h2><p>Type : %s." % (e(page.get("url")), page_type(page))
    if score is None:
        out += " Page non notée : %s.</p>" % e(unjudged_reason(page))
    elif score.get("blocked"):
        out += (" Note : <strong>Bloquant</strong>, deux critères bloquants ou plus échouent (%s), la note n'est "
                "pas attribuée. Évalué sur %s.</p>" % (e(", ".join(score.get("vetoes") or [])), e(coverage(score))))
    elif score.get("score") is None:
        why = why_no_score(score)
        out += " %s (%s).</p>" % (e(why[:1].upper() + why[1:]), e(coverage(score)))
    else:
        out += " Note : <strong>%d/100</strong>, sur %s.</p>" % (score["score"], e(coverage(score)))
        if score.get("capped"):
            out += "<p>Note plafonnée à 59 : critère bloquant en échec (%s).</p>" % e(
                ", ".join(score.get("vetoes") or []))
        dims = score.get("dimensions") or {}
        order = list(DIMENSIONS)  # grid order C O R E Exp Ept A T, not the calculator's alphabetical one
        rows = [["%s (%s)" % (DIMENSIONS.get(k, e(k)), e(k)), "%d/100" % v]
                for k, v in sorted(dims.items(), key=lambda kv: order.index(kv[0]) if kv[0] in order else 99)]
        rows.append(["Note de la page", "%d/100" % score["score"]])
        out += table(["Dimension", "Note"], rows, plain=False)
    if score and score.get("not_measured"):
        out += "<p><em>Non mesuré</em> (hors note) : %s.</p>" % e(", ".join(score["not_measured"]))
    out += facts_table(page.get("facts") or {})
    return out + "<h4>Constats</h4>" + findings_html(page.get("findings") or [])


def authority(report):
    auth = report.get("authority")
    out = "<h2>Autorité du domaine</h2>"
    if not auth:
        return out + NOT_MEASURED % "l'autorité du domaine n'a pas été évaluée."
    if auth.get("connector"):
        score = auth.get("score")
        score = score.get("score") if isinstance(score, dict) else score
        out += "<p>Note d'autorité (grille CITE, données %s) : <strong>%s</strong>.</p>" % (
            e(auth["connector"]), "%d/100" % score if score is not None else "non attribuée")
    else:
        out += NOT_MEASURED % ("aucun connecteur Ahrefs ou Semrush n'était disponible, l'autorité n'est pas "
                               "notée. Les constats ci-dessous viennent des sources gratuites (Wikidata, robots.txt).")
    return out + findings_html(auth.get("findings") or [])


def citation(report):
    test = report.get("citation_test") or {}
    questions = test.get("questions") or []
    out = "<h2>Test de citation</h2>"
    if not questions:
        return out + NOT_MEASURED % "aucune question n'a été posée à un moteur de réponse."
    pages = sum(1 for q in questions if q.get("cited") == "page auditée")
    site = sum(1 for q in questions if q.get("cited") in ("page auditée", "domaine", "sous-domaine"))
    out += ("<p>Moteur interrogé : %s. <strong>Pages auditées citées : %d sur %d questions ; site cité "
            "(page auditée, domaine ou sous-domaine) : %d</strong>.</p>" % (e(test.get("engine")), pages, len(questions), site))
    return out + table(["Question", "Cité", "Sources de la réponse"], [
        [e(q.get("question")), e(q.get("cited")), "<br>".join(e(s) for s in q.get("sources") or [])]
        for q in questions])


def actions(report):
    items = sorted(report.get("actions") or [], key=lambda a: a.get("priority") or 0)
    out = "<h2>Plan d'action</h2>"
    if not items:
        return out + NOT_MEASURED % "aucune action n'a été retenue."
    return out + table(["Priorité", "Action", "Pages concernées", "Effort"], [
        [e(a.get("priority")), e(a.get("title")), "<br>".join(e(p) for p in a.get("pages") or []), e(a.get("effort"))]
        for a in items])


def method(report):
    out = ("<h2>Méthode et limites</h2>"
           "<p>Chaque page jugée est notée sur la grille CORE-EEAT : 80 critères répartis en 8 dimensions. La note "
           "globale est la moyenne des notes des pages notées. L'autorité du domaine et la citabilité des passages "
           "sont présentées à part et n'entrent pas dans cette note.</p><ul>"
           "<li><strong>mesuré</strong> : relevé par un script sur la page ou sur le domaine.</li>"
           "<li><strong>jugé</strong> : évalué à la lecture de la page, avec un extrait de la page comme preuve.</li>"
           "<li><strong>non mesuré</strong> : aucune source disponible ne permet de l'observer ; le critère est "
           "retiré de la note et listé.</li></ul>"
           "<p>Un critère bloquant en échec plafonne la note de la page à 59 ; deux critères bloquants en échec "
           "remplacent la note par « Bloquant ».</p>")
    limits = [e(x) for x in report.get("limits") or []]
    errors = ((report.get("domain_facts") or {}).get("errors")) or []
    limits += ["contrôle du domaine en échec, %s : %s" % (e(x.get("step")), e(x.get("message"))) for x in errors]
    if limits:
        out += "<h4>Limites</h4><ul>%s</ul>" % "".join("<li>%s</li>" % x for x in limits)
    return out


def render(report, css):
    """Complete HTML document; every value from the report is escaped."""
    name = report.get("brand") or report.get("domain") or ""
    body = "".join([synthesis(report), pages_table(report), robots(report),
                    "".join(page_section(p) for p in report.get("pages") or []),
                    authority(report), citation(report), actions(report), method(report)])
    return """<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Audit GEO — %s</title>
<meta name="claude:search" content="Rapport d'audit GEO du site %s : visibilité dans les moteurs de réponse IA. Note globale, notes des pages sur la grille CORE-EEAT, accès des robots IA, constats avec preuve et correctif, plan d'action. Rapport imprimable à couverture bleu marine.">
<style>
%s
</style>
<style>
@page {
  @bottom-center { content: "Audit GEO"; font-family: 'Inter', sans-serif; font-size: 7.5pt; color: #94a3b8; }
  @bottom-right { content: "Page " counter(page) " sur " counter(pages); font-family: 'Inter', sans-serif; font-size: 7.5pt; color: #94a3b8; }
}
</style>
</head>
<body>
%s
<div id="content">
%s
</div>
%s
</body>
</html>
""" % (e(name), e(report.get("domain")), css, cover(report), body, SCRIPT)


def chrome(lookup):
    return next((found for found in map(lookup, CHROMES) if found), None)


def main(argv=None, lookup=shutil.which):
    p = argparse.ArgumentParser(prog="render.py", description=__doc__.splitlines()[0])
    p.add_argument("report")
    p.add_argument("--out", required=True)
    p.add_argument("--pdf", action="store_true", help="also print rapport.pdf with headless Chrome")
    args = p.parse_args(argv)
    report = json.loads(Path(args.report).read_text(encoding="utf-8"))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    page = out / "rapport.html"
    page.write_text(render(report, CSS_PATH.read_text(encoding="utf-8")), encoding="utf-8")
    print(page)
    if not args.pdf:
        return 0
    exe = chrome(lookup)
    if not exe:
        print("Chrome introuvable : pas de PDF, imprimez rapport.html depuis le navigateur.", file=sys.stderr)
        return 0
    pdf = out / "rapport.pdf"
    pdf.unlink(missing_ok=True)  # an old PDF must not pass for this one if Chrome fails
    # Flags of geo-seo-claude/skills/geo-report-pdf step 4; the time budget lets the colouring script run.
    done = subprocess.run([exe, "--headless=new", "--disable-gpu", "--no-sandbox",
                           "--print-to-pdf=%s" % pdf.resolve(), "--print-to-pdf-no-header", "--no-pdf-header-footer",
                           "--virtual-time-budget=5000", page.resolve().as_uri()],
                          capture_output=True, text=True, timeout=120)
    if done.returncode != 0 or not pdf.exists():
        print("Chrome a échoué : %s" % done.stderr.strip()[-300:], file=sys.stderr)
        return 1
    print(pdf)
    return 0


if __name__ == "__main__":
    sys.exit(main())
