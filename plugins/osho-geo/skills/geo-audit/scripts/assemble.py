#!/usr/bin/env python3
"""Assembles report.json from the files of an audit folder and the parts Claude writes.

Usage:
  python3 assemble.py <audit-dir> --editorial <editorial.json>   -> <audit-dir>/report.json
Facts, scores and findings are copied from the files as they are; the global score is computed here, and so is
"cited" of each citation-test question, from its sources: "page auditée", "domaine", "sous-domaine" or "non".
chatgpt.json (see chatgpt.py), when there, becomes "chatgpt" with the site's level among the pages cited and read.
editorial.json gives only brand, domain, date, summary, authority, citation_test, chatgpt_notes, actions, limits.
Standard library only.
"""
import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urldefrag, urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sample  # noqa: E402
from score import aggregate  # noqa: E402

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


def _bare(url):
    return urldefrag(url)[0].rstrip("/")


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
        src = src.get("url") if isinstance(src, dict) else src
        if not isinstance(src, str):  # a source without a URL string cites nothing
            continue
        host = _host(src)
        if _bare(src) in audited:
            levels.append("page auditée")
        elif domain and host == domain:
            levels.append("domaine")
        elif domain and host.endswith("." + domain):
            levels.append("sous-domaine")
    return min(levels, key=["page auditée", "domaine", "sous-domaine", "non"].index)


def _dicts(value):
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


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

    test = report.get("citation_test") or {}
    if test.get("questions"):
        report["citation_test"] = dict(test, questions=[dict(q, cited=level(q.get("sources")))
                                                        for q in _dicts(test["questions"])])
    chat = _read(audit / "chatgpt.json", "chatgpt", dict, None, domain_errors)
    if chat:
        questions = []
        for q in _dicts(chat.get("questions")):
            read, kept = ([dict(p, own=level([p]) != "non") for p in _dicts(q.get(key))] for key in ("read", "cited"))
            # Nothing at all: the answer was not read, which is not "not cited".
            seen = bool(read or kept or q.get("queries"))
            questions.append(dict(q, read=read, cited=kept, cited_level=level(kept) if seen else None,
                                  read_level=level(read) if seen else None))
        report["chatgpt"] = dict(chat, notes=editorial.get("chatgpt_notes") or [], questions=questions)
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
