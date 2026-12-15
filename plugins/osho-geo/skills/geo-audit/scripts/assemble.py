#!/usr/bin/env python3
"""Assembles report.json from the files of an audit folder and the parts Claude writes.

Usage:
  python3 assemble.py <audit-dir> --editorial <editorial.json>   -> <audit-dir>/report.json
Facts, scores and findings are copied from the files as they are; the global score is computed here, and so is
"cited" of each citation-test question, from its sources: "page auditée", "domaine", "sous-domaine" or "non".
moteurs/*.json (see engines.py) become "engines", in the same form, in the order of engines.py.
chatgpt.json (see chatgpt.py), when there, becomes "chatgpt" with the site's level among the pages cited and read.
claude.json ([{"question", "sources"}], Claude's web search), when there, is the citation test; else editorial.json's.
editorial.json gives only brand, domain, date, summary, authority, citation_test, chatgpt_notes, actions, limits.
Standard library only.
"""
import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import urldefrag, urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sample  # noqa: E402
from score import aggregate  # noqa: E402

ENGINES = ("google-apercu", "google-ia", "perplexity", "gemini", "grok", "mistral", "duckduckgo", "meta")
EDITORIAL = ("brand", "domain", "date", "summary", "authority", "citation_test", "actions", "limits")


def _read(path, kind, expected, default, errors):
    """JSON of `path`, or `default` when absent; a broken file goes into `errors`, never a crash."""
    if not path.exists():
        return default
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        errors.append({"step": kind, "message": "%s illisible : %s" % (path.name, exc)})
        return default
    if not isinstance(value, expected):
        errors.append({"step": kind, "message": "%s n'a pas la forme attendue" % path.name})
        return default
    return value


def page(folder):
    errors = []
    facts = _read(folder / "page.json", "page", dict, {}, errors)
    facts.setdefault("errors", [])
    score = _read(folder / "score.json", "score", dict, None, errors)
    findings = _read(folder / "findings.json", "findings", list, [], errors)
    facts["errors"] += errors
    return {"url": facts.get("url", folder.name), "page_type": facts.get("page_type", "autre"),
            "score": score, "facts": facts, "findings": findings}


TRACKERS = re.compile(r"^(utm_|gad_|gclid|gbraid|wbraid|fbclid|msclkid|mc_[ce]id)", re.I)


def _bare(url):
    """Same page, same text: without scheme, www, fragment, tracking parameters nor final slash."""
    address, _, query = re.sub(r"^https?://(www\.)?", "", urldefrag(url)[0], flags=re.I).partition("?")
    kept = "&".join(x for x in query.split("&") if x and not TRACKERS.match(x))
    return address.rstrip("/") + ("?" + kept if kept else "")


def _host(url):
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:  # a broken source URL is simply not cited
        return ""
    return host[4:] if host.startswith("www.") else host


def cited(sources, audited, domain):
    """Best match among the sources: an audited page, the domain (www ignored), a subdomain, or none."""
    audited = {_bare(u) for u in audited}
    domain = _host("https://" + domain)
    levels = ["non"]
    for src in sources:
        located = not (isinstance(src, dict) and src.get("exact") is False)  # else only its site is known
        src = src.get("url") if isinstance(src, dict) else src
        if not isinstance(src, str):  # a source without a URL string cites nothing
            continue
        host = _host(src)
        if located and _bare(src) in audited:
            levels.append("page auditée")
        elif domain and host == domain:
            levels.append("domaine")
        elif domain and host.endswith("." + domain):
            levels.append("sous-domaine")
    return min(levels, key=["page auditée", "domaine", "sous-domaine", "non"].index)


def _dicts(value):
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def _words(title):
    """A title as Google may reshape it: case, punctuation and separators do not count."""
    return re.sub(r"[\W_]+", " ", str(title or "")).strip().casefold()


def _titles(facts):
    onpage = facts.get("onpage") or {}
    return [onpage.get("title")] + list((onpage.get("headings") or {}).get("h1") or [])


def _forms(title, host):
    """(the whole title, the same without the site's name that pages or Google add at its end, or None)"""
    parts = re.split(r"\s+[-–—|·]\s+", str(title or ""))
    brand = host.split(".")[-2] if host.count(".") else host
    named = len(parts) > 1 and brand in _words(parts[-1]).split()
    return _words(title), (_words(" ".join(parts[:-1])) if named else "") or None


def _located(sources, titles):
    """Google gives a source's site and title, not its address: an audited page is recognised by both."""
    out = []
    for p in sources:
        if p.get("exact") is False:
            cut, site = str(p.get("title") or "").rstrip().endswith(("...", "…")), _host(str(p.get("url")))
            whole, short = _forms(p.get("title"), site)
            # Never short against short: "Tarifs - Exemple Pro" is not "Tarifs - Exemple Particuliers".
            same = {url for host, title, shorter, url in titles if whole and host == site and (
                whole in (title, shorter) or short == title or cut and len(whole) > 15 and title.startswith(whole))}
            if len(same) == 1:  # two audited pages with the same title: no telling which
                p = dict(p, url=same.pop(), exact=True)
        out.append(p)
    return out


def build(audit_dir, editorial):
    audit = Path(audit_dir)
    folders = sorted(p for p in (audit / "pages").glob("*") if (p / "page.json").exists())
    order = {t: i for i, t in enumerate(sample.TYPES)}
    pages = sorted((page(f) for f in folders), key=lambda p: (order.get(p["page_type"], len(order)), p["url"]))
    domain_errors = []
    report = {key: editorial[key] for key in EDITORIAL if key in editorial}
    report["global"] = aggregate([p["score"] for p in pages if p["score"]])
    report["pages"] = pages
    # the URL reached after a redirect is the same audited page
    audited = [p["url"] for p in pages] + [p["facts"].get("final_url") or p["url"] for p in pages]

    def level(sources):
        return cited(sources or [], audited, editorial.get("domain") or "")

    claude = _read(audit / "claude.json", "claude", list, None, domain_errors)
    if claude:
        report["citation_test"] = {"engine": "Claude (recherche web)", "questions": claude}
    test = report.get("citation_test") or {}
    if test.get("questions"):
        questions = []
        for q in _dicts(test["questions"]):
            listed = isinstance(q.get("sources"), list)
            if not listed:  # the answer was not read, which is not "not cited"
                domain_errors.append({"step": "claude", "message": "sources illisibles (liste attendue) : %s" % q.get("question")})
            questions.append(dict(q, sources=q["sources"] if listed else [], cited=level(q["sources"]) if listed else None))
        report["citation_test"] = dict(test, questions=questions)
    titles = [(_host(p["url"]),) + _forms(title, _host(p["url"])) + (p["url"],) for p in pages
              for title in _titles(p["facts"]) if _words(title)]

    def answers(chat):
        questions = []
        for q in _dicts(chat.get("questions")):
            read, kept = ([dict(p, own=level([p]) != "non") for p in _located(_dicts(q.get(key)), titles)]
                          for key in ("read", "cited"))
            # Nothing at all: the answer was not read, which is not "not cited".
            seen = bool(read or kept or q.get("queries"))
            # An engine that gave no AI answer to this question: a fact, kept apart from a failed reading.
            none = "absent" if q.get("absent") else None
            questions.append(dict(q, read=read, cited=kept, cited_level=level(kept) if seen else none,
                                  read_level=level(read) if seen else none))
        return dict(chat, questions=questions)

    chat = _read(audit / "chatgpt.json", "chatgpt", dict, None, domain_errors)
    if chat:
        report["chatgpt"] = dict(answers(chat), notes=editorial.get("chatgpt_notes") or [])
    files = sorted((audit / "moteurs").glob("*.json"), key=lambda f: (ENGINES.index(f.stem) if f.stem in ENGINES else 99, f.stem))
    others = [_read(f, f.stem, dict, None, domain_errors) for f in files]
    if any(others):
        report["engines"] = [answers(chat) for chat in others if chat]
    report["domain_facts"] = _read(audit / "domain.json", "domain", dict, {}, domain_errors)
    if domain_errors:
        report["domain_facts"]["errors"] = (report["domain_facts"].get("errors") or []) + domain_errors
    return report


def main(argv=None):
    p = argparse.ArgumentParser(prog="assemble.py", description=__doc__.splitlines()[0])
    p.add_argument("audit_dir", metavar="audit-dir")
    p.add_argument("--editorial", required=True)
    args = p.parse_args(argv)
    editorial = json.loads(Path(args.editorial).read_text(encoding="utf-8"))
    out = Path(args.audit_dir, "report.json")
    out.write_text(json.dumps(build(args.audit_dir, editorial), indent=2, ensure_ascii=False), encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
