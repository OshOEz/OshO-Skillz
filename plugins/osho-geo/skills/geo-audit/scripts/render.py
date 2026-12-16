#!/usr/bin/env python3
# Modified for osho-geo: started from geo-seo-claude templates/geo-report-template.html (MIT, see NOTICE); the layout, the stylesheet and the inline script are now osho-geo's own: French text, proofs behind toggles, light and dark themes, everything open in the PDF.
"""Renders report.json as one self-contained HTML report with collapsible proofs, and a PDF through headless Chrome.

Usage:
  python3 render.py <report.json> --out <dir> [--pdf]   -> <dir>/rapport.html (and <dir>/rapport.pdf)
Without Chrome, --pdf prints one line and exits 0 with the HTML only. Standard library only.
"""
import argparse
import base64
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from datetime import date
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import logo as logo_file  # noqa: E402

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

# Toggles work without it: it only adds "open all", "copy" and the labels of stacked tables on a phone.
SCRIPT = """<script>
{
  document.querySelectorAll('.stack td').forEach(function(td) {
    td.dataset.l = td.closest('table').rows[0].cells[td.cellIndex].textContent;
  });
  document.querySelectorAll('[data-all]').forEach(function(button) {
    button.hidden = false;
    button.addEventListener('click', function() {
      var open = button.getAttribute('aria-pressed') !== 'true';
      var section = button.closest('section');
      section.querySelectorAll('details.proof:not(.facts)').forEach(function(d) { d.open = open; });
      if (open) section.querySelectorAll('details.group').forEach(function(d) { d.open = true; });
      button.setAttribute('aria-pressed', open);
      button.textContent = open ? 'Masquer toutes les preuves' : 'Afficher toutes les preuves';
    });
  });
  document.querySelectorAll('[data-copy]').forEach(function(button) {
    button.hidden = false;
    button.addEventListener('click', function() {
      navigator.clipboard.writeText(button.parentElement.querySelector('code').textContent).then(
        function() { button.textContent = 'Copié'; },
        function() { button.textContent = 'Copie refusée : sélectionnez le code'; });
    });
  });
  // Opened from a folder, the link downloads by itself; a published artifact must go through its host.
  var pdf = document.getElementById('pdf');
  if (pdf && window.claude && window.claude.use) {
    const status = pdf.parentElement.querySelector('[role=status]');
    const downloads = window.claude.use("downloads");
    pdf.addEventListener('click', async function(event) {
      event.preventDefault();
      status.textContent = 'Préparation du PDF…';
      try {
        var host = await Promise.race([downloads, new Promise(function(done) { setTimeout(done, 8000, null); })]);
        if (!host) {
          status.textContent = 'Téléchargement indisponible dans cette vue : connectez-vous à Claude, ou demandez le PDF à l’auteur.';
          return;
        }
        var answer = await fetch(pdf.getAttribute('href'));
        if (!answer.ok) throw new Error('PDF absent');
        await host.save({filename: pdf.download, data: await answer.blob()});
        status.textContent = 'PDF enregistré.';
      } catch (error) {
        status.textContent = error && error.code === 'declined' ? '' : 'Le PDF n’a pas pu être téléchargé.';
      }
    });
  }
  // The list of pages opens under the mouse, and on a tap or a key.
  if (document.getElementById('page-list')) {
    const button = document.querySelector('nav .tab'), list = document.getElementById('page-list');
    let timer;
    const isOpen = () => list.matches(':popover-open');
    const place = () => {
      if (!isOpen()) return;
      const box = button.getBoundingClientRect();
      list.style.left = Math.max(12, Math.min(box.left, innerWidth - list.offsetWidth - 12)) + 'px';
      list.style.top = box.bottom + 4 + 'px';
      list.style.maxHeight = Math.max(160, innerHeight - box.bottom - 16) + 'px';
    };
    const open = () => {
      clearTimeout(timer);
      if (isOpen()) return;
      list.showPopover();
      place();
      const current = list.querySelector('[aria-current]');
      if (current) list.scrollTop = current.offsetTop - list.clientHeight / 2;
      button.setAttribute('aria-expanded', 'true');
    };
    const close = () => {
      clearTimeout(timer);
      if (isOpen()) list.hidePopover();
      button.setAttribute('aria-expanded', 'false');
    };
    for (const zone of [button, list]) {
      zone.addEventListener('pointerenter', e => { if (e.pointerType === 'mouse') open(); });
      zone.addEventListener('pointerleave', e => { if (e.pointerType === 'mouse') timer = setTimeout(close, 250); });
    }
    // A mouse has already opened the list by hovering: its click must not close it.
    button.addEventListener('click', e => { if (e.pointerType !== 'mouse' && isOpen()) close(); else open(); });
    list.addEventListener('click', e => { if (e.target.closest('a')) close(); });
    document.addEventListener('pointerdown', e => { if (!button.contains(e.target) && !list.contains(e.target)) close(); });
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && isOpen()) { close(); button.focus(); } });
    list.addEventListener('focusout', e => { if (e.relatedTarget && e.relatedTarget !== button && !list.contains(e.relatedTarget)) close(); });
    addEventListener('scroll', place, {passive: true});
    addEventListener('resize', place);
  }
  // The tab of the section being read: the last one whose top has passed under the menu.
  const nav = document.querySelector('nav');
  const links = [...nav.querySelectorAll('a')].map(a => [a, document.getElementById(a.hash.slice(1))]);
  let selected, waiting;
  const select = () => {
    waiting = false;
    const line = nav.offsetHeight + 40;
    const atEnd = innerHeight + scrollY >= document.documentElement.scrollHeight - 2;
    const passed = links.filter(([, section]) => section.getBoundingClientRect().top <= line);
    const link = atEnd ? links.at(-1)[0] : passed.length ? passed.at(-1)[0] : null;
    if (link === selected) return;
    if (selected) selected.removeAttribute('aria-current');
    selected = link;
    if (link) link.setAttribute('aria-current', 'true');
    const tabOfPages = nav.querySelector('.tab'), inList = !!link && !!link.closest('#page-list');
    if (tabOfPages) tabOfPages.classList.toggle('current', inList);
    const tab = inList ? tabOfPages : link;
    if (tab) nav.scrollLeft += tab.getBoundingClientRect().left - (nav.clientWidth - tab.offsetWidth) / 2;
  };
  const later = () => { if (!waiting) { waiting = true; requestAnimationFrame(select); } };
  addEventListener('scroll', later, {passive: true});
  addEventListener('resize', later);
  select();
  window.addEventListener('beforeprint', function() {
    document.querySelectorAll('details').forEach(function(d) { d.open = true; });
  });
}
</script>"""
ALL_PROOFS = '<button type="button" data-all aria-pressed="false" hidden>Afficher toutes les preuves</button>'


def e(value):
    return escape("" if value is None else str(value))


def table(head, rows, plain=True):
    """`rows` hold HTML already escaped. `plain`: the last row is not a total (see rapport.css)."""
    th = "".join("<th>%s</th>" % h for h in head)
    body = "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % c for c in row) for row in rows)
    return '<div class="scroll"><table class="stack%s"><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>' % (
        " plain" if plain else "", th, body)


def link(url):
    """A clickable address only for http(s); anything else stays text."""
    if str(url).lower().startswith(("http://", "https://")):
        return '<a href="%s" rel="noopener noreferrer" target="_blank">%s</a>' % (e(url), e(url))
    return e(url)


def short(url):
    """Address without its scheme, for titles."""
    return re.sub(r"^https?://(www\.)?", "", str(url or "")).rstrip("/")


def toggle(label, content, kind=""):
    """`content` is HTML already escaped."""
    return '<details class="proof%s"><summary>%s</summary><div>%s</div></details>' % (kind and " " + kind, label, content)


def bars(dims):
    """One bar per dimension, in grid order; under 50 the bar is coral."""
    order = list(DIMENSIONS)  # grid order C O R E Exp Ept A T, not the calculator's alphabetical one
    rows = sorted(dims.items(), key=lambda kv: order.index(kv[0]) if kv[0] in order else 99)
    return '<div class="bars">%s</div>' % "".join(
        '<div%s><span>%s</span><i style="--v:%d%%"></i><b>%d</b></div>' % (
            ' class="low"' if v < 50 else "", DIMENSIONS.get(k, e(k)), v, v) for k, v in rows)


def mean_dimensions(report):
    """Mean of each dimension over the scored pages."""
    scores = [p["score"] for p in report.get("pages") or [] if (p.get("score") or {}).get("score") is not None]
    values = {}
    for score in scores:
        for k, v in (score.get("dimensions") or {}).items():
            values.setdefault(k, []).append(v)
    return {k: round(sum(v) / len(v)) for k, v in values.items()}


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
        return "critère bloquant en échec (%s), note plafonnée à 59 au plus" % e(", ".join(score.get("vetoes") or []))
    if score.get("score") is None:
        return e(why_no_score(score))
    return ""


def cover(report, pdf=False, logo=""):
    g = (report.get("global") or {}).get("score")
    badge = ('<span class="score-number">%d</span><span class="score-denom">/100</span>'
             '<span class="score-label">%s</span>' % (g, band(g)) if g is not None else
             '<span class="score-number">—</span><span class="score-label">non notée</span>')
    dims = mean_dimensions(report) if g is not None else {}
    chart = ('<div class="cover-chart"><p>Moyenne des pages notées, par dimension, sur 100</p>%s</div>' % bars(dims)
             if dims else "")
    pages = report.get("pages") or []
    meta = [("pages auditées", str(len(pages))),
            ("pages notées", e((report.get("global") or {}).get("pages_scored", ""))),
            ("constats", str(sum(len(p.get("findings") or []) for p in pages)))]
    bots = ((report.get("domain_facts") or {}).get("robots") or {}).get("bots") or []
    if bots:
        meta.append(("robots IA autorisés", "%d sur %d" % (sum(1 for b in bots if b.get("allowed")), len(bots))))
    items = "".join('<div class="cover-meta-item"><span class="value">%s</span><span class="label">%s</span></div>'
                    % (value, label) for label, value in meta if value)
    day = " · %s" % french_date(report["date"]) if report.get("date") else ""
    name = re.sub(r"[^a-z0-9.]+", "-", str(report.get("domain") or "site").lower()).strip("-")
    button = ('<p class="cover-tools"><a id="pdf" class="button" href="rapport.pdf" download="audit-geo-%s.pdf">'
              'Télécharger le PDF</a> <span role="status"></span></p>' % name) if pdf else ""
    image = '<img class="cover-logo" src="%s" alt="">' % e(logo) if logo else ""  # the name follows as the title
    return ('<header id="cover-section">%s<h1>%s</h1><p class="cover-domain">Audit de visibilité dans les moteurs de '
            'réponse IA (GEO) · %s%s</p>%s<div class="cover-main%s"><div class="geo-score-badge">%s</div>%s</div>'
            '<div class="cover-meta-grid">%s</div></header>'
            % (image, e(report.get("brand")) or "Rapport d'audit GEO", e(report.get("domain")), day, button,
               "" if chart else " alone", badge, chart, items))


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
    return '<h2>Synthèse</h2><p class="lead">%s</p><div class="cols">%s</div>' % (line, paras)


def pages_table(report):
    pages = report.get("pages") or []
    if not pages:
        return "<h2>Pages auditées</h2>" + NOT_MEASURED % "aucune page dans le rapport."
    rows = [['<a href="#page-%d">%s</a>' % (i, e(p.get("url"))), page_type(p),
             '<span class="note">%s</span>' % page_note(p),
             e(coverage(p.get("score"))), str(len(p.get("findings") or [])), remark(p)]
            for i, p in enumerate(pages, 1)]
    g = (report.get("global") or {}).get("score")
    rows.append(["Note globale (moyenne)", "", '<span class="note">%s</span>' % ("%d/100" % g if g is not None else "—"), "", "", ""])
    return "<h2>Pages auditées</h2>" + table(
        ["Page", "Type", "Note", "Critères notés", "Constats", "Remarque"], rows, plain=False)


def robots(report):
    facts = report.get("domain_facts") or {}
    bots = (facts.get("robots") or {}).get("bots") or []
    out = "<h2>Accès des robots IA</h2>"
    others = [h for h in facts.get("other_hosts") or [] if isinstance(h, dict)]
    if bots:
        access = {True: "Autorisé", False: "Bloqué"}
        out += ("<p>Bloquer un robot d'entraînement est un choix du propriétaire du site ; bloquer un robot de "
                "recherche retire le site des réponses de ce moteur. Ce sont des robots distincts.</p>")
        hosts = [{b.get("token"): b.get("allowed") for b in (h.get("robots") or {}).get("bots") or []} for h in others]
        out += table(["Robot", "Rôle"] + ([e(facts.get("domain"))] + [e(h.get("domain")) for h in others] if others
                                          else ["Accès"]), [
            [e(b.get("token")), e(BOTS.get(b.get("token"), b.get("note"))), access.get(b.get("allowed"), "inconnu")]
            + [access.get(h.get(b.get("token")), "inconnu") for h in hosts] for b in bots])
    else:
        out += NOT_MEASURED % "le fichier robots.txt n'a pas pu être lu."
    llms = facts.get("llms_txt") or {}
    if "present" in llms:
        state = "un fichier llms.txt est publié" if llms["present"] else "aucun fichier llms.txt n'est publié"
        out += ("<p><strong>Information</strong> : %s. Ce fichier n'a pas d'effet établi sur les moteurs de "
                "réponse : c'est une information, pas un défaut.</p>" % state)
    search = facts.get("agent_search") or {}
    # Only for a site already on Cloudflare: never push a change of host for an unproven option.
    if search.get("present"):
        out += ("<p><strong>Information</strong> : la recherche pour agents IA de Cloudflare (Search for Agents) "
                "est active. Son effet sur les moteurs de réponse n'est pas mesuré.</p>")
    elif search.get("cloudflare"):
        out += ("<p><strong>Information</strong> : le site passe par Cloudflare, qui propose d'activer d'un clic une "
                "recherche pour agents IA (Search for Agents, en bêta). Son effet sur les moteurs de réponse n'est "
                "pas mesuré et les requêtes sont facturées au propriétaire du site : c'est une option, pas un "
                "défaut.</p>")
    return out


def finding_html(f):
    """The fix stays visible; the proof and the code to paste sit behind toggles."""
    out = '<article class="finding"><h4>%s <small>%s</small></h4>' % (e(f.get("title")), e(f.get("id")))
    if f.get("fix"):
        out += "<p>%s</p>" % e(f["fix"])
    out += "<div>" + toggle("Preuve", "<small>%s</small><p>%s</p>" % (
        {"mesuré": "Mesuré par un script", "jugé": "Jugé à la lecture de la page"}.get(
            f.get("evidence_type"), e(f.get("evidence_type"))), e(f.get("evidence"))))
    if f.get("fix_code"):
        out += toggle("Code du correctif", '<button type="button" data-copy hidden>Copier le code</button>'
                      "<pre><code>%s</code></pre>" % e(f["fix_code"]), "code")
    return out + "</div></article>"


def findings_html(findings):
    """One group per severity, worst first; the "faible" group starts closed."""
    if not findings:
        return "<p>Aucun constat.</p>"
    css = dict(zip(SEVERITIES, ("critical", "high", "medium", "low")))
    others = [x for x in dict.fromkeys(str(f.get("severity") or "") for f in findings) if x not in css]
    out = ""
    for sev in list(SEVERITIES) + others:
        items = [f for f in findings if str(f.get("severity") or "") == sev]
        if items:
            out += '<details class="group %s"%s><summary><h3>%s <span>%d</span></h3></summary>%s</details>' % (
                css.get(sev, "low"), "" if sev == "faible" else " open", e(sev[:1].upper() + sev[1:]) or "Autre",
                len(items), "".join(finding_html(f) for f in items))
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
    hosts = list(dict.fromkeys(urlsplit(src).hostname or src for src in facts.get("iframes") or []
                               if "googletagmanager.com" not in src))  # a tracker, not content
    if hosts:
        rows.append(["Contenu dans un cadre externe", "%s — non lu" % e(", ".join(hosts))])
    return toggle("Faits mesurés", table(["Élément", "Relevé"], rows), "facts")


def page_section(page):
    score = page.get("score")
    note = page_note(page)
    out = "<h2>Page : %s</h2>" % e(short(page.get("url")))
    out += '<div class="page-grid"><aside>'
    if note.endswith("/100"):
        out += '<div class="page-score">%s<small>/100</small></div>' % note[:-4]
    out += "<p>Type : %s." % page_type(page)
    if score is None:
        out += " Page non notée : %s.</p>" % e(unjudged_reason(page))
    elif score.get("blocked"):
        out += (" Note : <strong>Bloquant</strong>, deux critères bloquants ou plus échouent (%s), la note n'est "
                "pas attribuée. Évalué sur %s.</p>" % (e(", ".join(score.get("vetoes") or [])), e(coverage(score))))
    elif score.get("score") is None:
        why = why_no_score(score)
        out += " %s (%s).</p>" % (e(why[:1].upper() + why[1:]), e(coverage(score)))
    else:
        out += " Noté sur %s.</p>" % e(coverage(score))
        if score.get("capped"):
            out += "<p>Critère bloquant en échec (%s) : la note ne peut pas dépasser 59.</p>" % e(
                ", ".join(score.get("vetoes") or []))
        out += bars(score.get("dimensions") or {})
    if score and score.get("not_measured"):
        out += "<p><em>Non mesuré</em> (hors note) : %s.</p>" % e(", ".join(score["not_measured"]))
    findings = page.get("findings") or []
    return out + "<p>%s</p>%s</aside><div><div class=\"bar-tools\"><h4>Constats</h4>%s</div>%s</div></div>" % (
        link(page.get("url")), facts_table(page.get("facts") or {}), ALL_PROOFS if findings else "",
        findings_html(findings))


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


def cited_kind(question):
    """CSS class of a citation level; empty when the site is not cited."""
    return {"page auditée": "page", "domaine": "site", "sous-domaine": "site"}.get(question.get("cited"), "")


def same_question(text):
    """Key that ignores the apostrophe, the spaces and the case."""
    return re.sub(r"\s+", " ", str(text or "").replace("’", "'")).strip().casefold()


def engines(report):
    """[(engine, {key: (question, level, sources)}, error)]. Level None: the answer could not be read; "absent":
    the engine gave no AI answer."""
    out = []
    test, chat = report.get("citation_test") or {}, report.get("chatgpt") or {}
    asked = [(test.get("engine") or "Claude", test, "cited", "sources"),
             (chat.get("engine") or "ChatGPT", chat, "cited_level", "cited")]
    asked += [(x.get("engine") or "Moteur sans nom", x, "cited_level", "cited") for x in report.get("engines") or []]
    for name, run, level, sources in asked:
        answers = {}
        for q in run.get("questions") or []:
            pages = [s if isinstance(s, dict) else {"url": s} for s in q.get(sources) or []]
            answers.setdefault(same_question(q.get("question")), (q.get("question"), q.get(level), pages))
        if answers:
            out.append((name, answers, run.get("error")))
    return out


def counted(answers):
    """Levels of the answers that say something: neither unread nor absent."""
    return [level for _, level, _ in answers.values() if level and level != "absent"]


def source(page):
    """Google's sources have a site and a title, no address."""
    if page.get("exact") is False:
        return "%s <small>%s</small>" % (e(page.get("title")), e(short(page.get("url"))))
    return link(page.get("url"))


LEVELS = {"page auditée": ("page", "page auditée"), "domaine": ("site", "autre page"), "sous-domaine": ("site", "sous-domaine"),
          "non": ("", "non cité"), "absent": ("none", "pas de réponse IA"), "non posée": ("none", "non posée"),
          None: ("none", "non relevé")}


def citation(report):
    """The same questions asked to each engine, side by side."""
    asked = engines(report)
    out = "<h2>Êtes-vous cité ?</h2>"
    if not asked:
        return out + NOT_MEASURED % "aucune question n'a été posée à un moteur de réponse."
    out += ("<p>Des questions que posent vos clients, sans nommer la marque. On regarde si le site est dans les "
            'sources de la réponse.</p><div class="engines">')
    for name, answers, error in asked:
        levels = [level for _, level, _ in answers.values()]
        kinds = sorted((cited_kind({"cited": level}) for level in counted(answers)), key=["page", "site", ""].index)
        notes = [text % n for n, text in ((levels.count(None), " Réponse non relevée : %d."),
                                          (levels.count("absent"), " Pas de réponse IA : %d.")) if n]
        if error:
            notes.append(" Relevé interrompu.")
        out += ('<div><h3>%s</h3><p>Site cité dans <strong>%d sur %d</strong> questions, une page auditée '
                'dans %d.%s</p><div class="squares" aria-hidden="true">%s</div></div>' % (
                    e(name), sum(1 for k in kinds if k), len(kinds), kinds.count("page"), "".join(notes),
                    "".join('<i class="%s"></i>' % k for k in kinds)))
    out += "</div>"
    silent = [x for x in [report.get("chatgpt") or {}] + (report.get("engines") or []) if x.get("error") and not x.get("questions")]
    if silent:
        out += "<p>Moteurs non relevés : %s.</p>" % " ; ".join(
            "%s (%s)" % (e(x.get("engine") or "moteur sans nom"), e(x["error"])) for x in silent)
    names = [name.partition(" (")[0] for name, _, _ in asked]
    wide, rows, articles = len(asked) > 2, [], ""
    for key in dict.fromkeys(k for _, answers, _ in asked for k in answers):
        pills, proofs, question = [], "", None
        for (name, answers, _), short_name in zip(asked, names):
            text, level, pages = answers.get(key, (None, "non posée", []))
            question = question or text
            kind, label = LEVELS.get(level, ("", level))
            pills.append('<span class="cited %s">%s%s</span>' % (
                kind, e(short_name) + " : " if len(asked) == 2 else "", e(label)))
            if pages:
                proofs += "<small>%s</small><ul>%s</ul>" % (e(name), "".join("<li>%s</li>" % source(x) for x in pages))
        rows.append([e(question)] + pills)
        articles += '<article class="question"><h4>%s</h4><div>%s</div>%s</article>' % (
            e(question), "" if wide else "".join(pills), toggle("Sources", proofs) if proofs else "")
    if not wide:
        return out + articles
    return out + '<div class="matrix">%s</div>%s<h4>Sources, question par question</h4>%s' % (
        table(["Question"] + [e(n) for n in names], rows), favourites(asked, report), articles)


def favourites(asked, report):
    """The sites the engines cite most, all engines together."""
    counts, reach = Counter(), {}
    for name, answers, _ in asked:
        for _, _, pages in answers.values():
            for host in {short(p.get("url")).partition("/")[0].lower() for p in pages}:
                counts[host] += 1
                reach.setdefault(host, set()).add(name)
    domain = short(report.get("domain")).lower()
    top = sorted(counts, key=lambda h: (-counts[h], h))[:12]
    if not top:
        return ""
    return '<h4>Les sites que les moteurs citent le plus, en nombre de réponses</h4><div class="sites">%s</div>' % "".join(
        '<div%s><span>%s</span><i style="--r:0%%;--c:%d%%"></i><small>%d, par %d moteur%s</small></div>' % (
            ' class="ours"' if domain and (h == domain or h.endswith("." + domain)) else "", e(h),
            100 * counts[h] // counts[top[0]], counts[h], len(reach[h]), "s" * (len(reach[h]) > 1)) for h in top)


def chatgpt(report):
    """What ChatGPT read before answering, and what it kept; empty when it was not asked."""
    chat = report.get("chatgpt") or {}
    questions = chat.get("questions") or []
    if not chat:
        return ""
    out = ("<h2>Dans les coulisses de ChatGPT</h2><p>Avant de répondre, ChatGPT ouvre des pages puis n'en cite que "
           "quelques-unes. Voici ce qu'il a lu, ce qu'il a retenu, et votre place à chaque étape.</p>")
    if chat.get("error"):
        out += "<p>Relevé interrompu après %d questions sur %s : %s.</p>" % (
            len(questions), e(chat.get("asked") or "?"), e(chat["error"]))
    if not questions:
        return out

    def host(page):
        return short(page.get("url")).partition("/")[0].lower()

    read = [p for q in questions for p in q.get("read") or []]
    cited = [p for q in questions for p in q.get("cited") or []]
    own_hosts = {host(p) for p in read + cited if p.get("own")}
    steps = [(len(read), "pages lues"), (len(cited), "pages citées"),
             (sum(1 for p in cited if p.get("own")), "citations de votre site")]
    out += '<div class="funnel">%s</div>' % "".join(
        '<div><i style="--v:%d%%"></i><b>%d</b><span>%s</span></div>' % (
            round(100 * n / len(read)) if read else 0, n, label) for n, label in steps)
    if chat.get("notes"):
        out += "<h4>Ce qui gagne</h4><ul>%s</ul>" % "".join("<li>%s</li>" % e(n) for n in chat["notes"])
    if read:
        reads, quotes = Counter(), Counter()
        for q in questions:
            reads.update({host(p) for p in q.get("read") or []})
            quotes.update({host(p) for p in q.get("cited") or []})
        top = sorted(reads, key=lambda d: (-quotes[d], -reads[d], d))[:12]
        out += '<h4>Les sites qui comptent, en nombre de questions</h4><div class="sites">%s</div>' % "".join(
            '<div%s><span>%s</span><i style="--r:%d%%;--c:%d%%"></i><small>cité dans %d, lu dans %d</small></div>' % (
                ' class="ours"' if d in own_hosts else "", e(d), 100 * reads[d] // len(questions),
                100 * quotes[d] // len(questions), quotes[d], reads[d]) for d in top)
        quoted = {p.get("url") for p in cited}
        missed = Counter(p.get("url") for p in read if p.get("own") and p.get("url") not in quoted)
        if missed:
            out += ("<h4>Lues chez vous, jamais citées</h4><p>ChatGPT a ouvert ces pages sans les retenir : vérifiez "
                    "qu'elles répondent clairement à la question posée.</p><ul>%s</ul>" % "".join(
                        "<li>%s, lue pour %d question%s</li>" % (link(u), n, "s" * (n > 1))
                        for u, n in missed.most_common(10)))
    out += "<h4>Question par question</h4>"
    for q in questions:
        level = q.get("cited_level")
        kind = cited_kind({"cited": level})
        label = (level if kind else "non relevé" if level is None else
                 "lu, non cité" if q.get("read_level") != "non" else "non cité")
        kept = {p.get("url") for p in q.get("cited") or []}
        blocks = ""
        if q.get("queries"):
            blocks += toggle("Recherches lancées (%d)" % len(q["queries"]),
                             "<ul>%s</ul>" % "".join("<li>%s</li>" % e(x) for x in q["queries"]))
        if q.get("read"):
            blocks += toggle("Pages lues (%d), citées (%d)" % (len(q["read"]), len(kept)), "<ul>%s</ul>" % "".join(
                "<li>%s<br>%s%s</li>" % (e(p.get("title")), link(p.get("url")),
                                         " <strong>citée</strong>" if p.get("url") in kept else "")
                for p in sorted(q["read"], key=lambda p: p.get("url") not in kept)))
        elif level is None:
            blocks += "<p>Aucune recherche web relevée : question laissée hors des totaux.</p>"
        out += '<article class="question"><h4>%s</h4><div><span class="cited %s">%s</span></div>%s</article>' % (
            e(q.get("question")), kind, e(label), blocks)
    return out + "<p><em>Relevé du %s, mode %s, une seule passe par question.%s</em></p>" % (
        french_date(chat.get("observed_at")), e(chat.get("mode")),
        " Les recherches lancées ne sont pas visibles sans compte." if chat.get("mode") == "sans compte" else "")


def actions(report):
    items = sorted(report.get("actions") or [],
                   key=lambda a: a["priority"] if isinstance(a.get("priority"), (int, float)) else 99)
    out = "<h2>Plan d'action</h2>"
    if not items:
        return out + NOT_MEASURED % "aucune action n'a été retenue."
    cards = ""
    for a in items:
        pages = [e(short(p)) for p in a.get("pages") or []]
        listed = "<br>".join(pages)
        cards += "<li><b>%s</b><strong>%s</strong><div><small>Effort : %s</small>%s</div></li>" % (
            e(a.get("priority")), e(a.get("title")), e(a.get("effort")),
            toggle("%d pages" % len(pages), listed) if len(pages) > 3 else "<small>%s</small>" % listed)
    return out + '<ol class="actions">%s</ol>' % cards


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
           "remplacent la note par « Bloquant ».</p>"
           "<p class=\"print-only\">Version PDF : le code prêt à coller et les preuves des constats faibles sont dans "
           "la version en ligne du rapport.</p>")
    limits = [e(x) for x in report.get("limits") or []]
    errors = ((report.get("domain_facts") or {}).get("errors")) or []
    limits += ["contrôle du domaine en échec, %s : %s" % (e(x.get("step")), e(x.get("message"))) for x in errors]
    if limits:
        out += "<h4>Limites</h4><ul>%s</ul>" % "".join("<li>%s</li>" % x for x in limits)
    return out


def menu(parts, pages):
    """One tab per section; the audited pages share theirs, in a list with their scores."""
    link_to = '<a href="#%s">%s</a>'
    hosts = {short(p.get("url")).partition("/")[0] for p in pages}
    rows = ""
    for i, p in enumerate(pages, 1):
        host, _, path = short(p.get("url")).partition("/")
        name = short(p.get("url")) if len(hosts) > 1 else "/" + path if path else "Accueil"
        rows += link_to % ("page-%d" % i, "<span>%s</span><b>%s</b>" % (e(name), page_note(p).replace("—", "non notée")))
    grouped = ('<button type="button" class="tab" aria-expanded="false" aria-controls="page-list">Pages auditées</button>'
               '<div id="page-list" popover="manual">%s%s</div>' % (link_to % ("pages", "Tableau de toutes les notes"), rows))
    return "".join(grouped if key == "pages" and pages else link_to % (key, e(label))
                   for key, label, _ in parts if not key.startswith("page-"))


def render(report, css, pdf=False, logo=""):
    """Complete HTML document; every value from the report is escaped. `pdf`: rapport.pdf sits beside the page.
    `logo`: the audited site's, as a data: address."""
    name = report.get("brand") or report.get("domain") or ""
    pages = report.get("pages") or []
    parts = [("synthese", "Synthèse", synthesis(report)), ("actions", "Plan d'action", actions(report)),
             ("pages", "Pages auditées", pages_table(report))]
    parts += [("page-%d" % i, "", page_section(p)) for i, p in enumerate(pages, 1)]
    parts += [("citation", "Êtes-vous cité ?", citation(report)), ("chatgpt", "Coulisses de ChatGPT", chatgpt(report)),
              ("robots", "Robots IA", robots(report)),
              ("autorite", "Autorité", authority(report)), ("methode", "Méthode et limites", method(report))]
    parts = [part for part in parts if part[2]]
    nav = menu(parts, pages)
    body = "".join('<section id="%s"%s>%s</section>' % (key, ' class="page"' if key.startswith("page-") else "", html)
                   for key, _, html in parts)
    return """<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Audit GEO — %s</title>
<meta name="claude:search" content="Rapport d'audit GEO du site %s : visibilité dans les moteurs de réponse IA. Note globale, notes des pages sur la grille CORE-EEAT, accès des robots IA, constats avec correctif et preuve à déplier, plan d'action. Couverture prune avec la note en très grand et une barre par dimension.">
<style>
%s
</style>
<style>
@page {
  @bottom-center { content: "Audit GEO"; font-family: system-ui, sans-serif; font-size: 7.5pt; color: #5a5a5a; }
  @bottom-right { content: "Page " counter(page) " sur " counter(pages); font-family: system-ui, sans-serif; font-size: 7.5pt; color: #5a5a5a; }
}
</style>
</head>
<body>
%s
<nav aria-label="Sections du rapport">%s</nav>
<main id="content">
%s
</main>
%s
</body>
</html>
""" % (e(name), e(report.get("domain")), css, cover(report, pdf, logo), nav, body, SCRIPT)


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
    css = CSS_PATH.read_text(encoding="utf-8")
    image = logo_file.saved(Path(args.report).resolve().parent)
    logo = "data:%s;base64,%s" % (logo_file.TYPES[image.suffix[1:]], base64.b64encode(image.read_bytes()).decode()) if image else ""
    page.write_text(render(report, css, logo=logo), encoding="utf-8")
    print(page)
    if not args.pdf:
        return 0
    exe = chrome(lookup)
    if not exe:
        print("Chrome introuvable : pas de PDF, imprimez rapport.html depuis le navigateur.", file=sys.stderr)
        return 0
    pdf = out / "rapport.pdf"
    pdf.unlink(missing_ok=True)  # an old PDF must not pass for this one if Chrome fails
    # Flags of geo-seo-claude/skills/geo-report-pdf step 4; the time budget lets the inline script run.
    done = subprocess.run([exe, "--headless=new", "--disable-gpu", "--no-sandbox",
                           "--print-to-pdf=%s" % pdf.resolve(), "--print-to-pdf-no-header", "--no-pdf-header-footer",
                           "--virtual-time-budget=5000", page.resolve().as_uri()],
                          capture_output=True, text=True, timeout=120)
    if done.returncode != 0 or not pdf.exists():
        print("Chrome a échoué : %s" % done.stderr.strip()[-300:], file=sys.stderr)
        return 1
    page.write_text(render(report, css, pdf=True, logo=logo), encoding="utf-8")  # the button, now that the file is there
    print(pdf)
    return 0


if __name__ == "__main__":
    sys.exit(main())
