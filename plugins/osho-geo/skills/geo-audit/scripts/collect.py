#!/usr/bin/env python3
"""Collects the facts of one page, or of one domain, into JSON files.

Usage:
  python3 collect.py page <url> --out <dir>                  -> <dir>/<slug>/page.html and page.json
  python3 collect.py pages <urls-file> --out <dir>           -> the same for each URL of the file, one per line
  python3 collect.py domain <url> --brand <name> --out <dir> -> <dir>/domain.json, and <dir>/logo.<ext> when the home page shows one
  python3 collect.py domain <url> --brand-file <file> [--urls-file <file>] --out <dir>
Exit 0 even when a fetch fails: the failure goes into "status" and "errors". A URL that is not plain
http(s) or holds a space, a double quote or a shell character is not fetched: "errors" says why. Standard library only.
"""
import argparse
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from html import unescape
from urllib.parse import urljoin, urlsplit

HERE = Path(__file__).resolve().parent
AARON = HERE / "aaron"
sys.path.insert(0, str(HERE))
import check_page  # noqa: E402
import citability  # noqa: E402
import logo  # noqa: E402
import sample  # noqa: E402


def _vendored(name):
    # The aaron scripts load their siblings through _loader.py, so they are not a package;
    # exec the source like _loader does, so no .pyc lands next to them.
    path = AARON / (name + ".py")
    module = importlib.util.module_from_spec(importlib.util.spec_from_file_location("geo_" + name, path))
    exec(compile(path.read_bytes(), str(path), "exec", dont_inherit=True), module.__dict__)
    return module


onpage = _vendored("onpage")
schema_lint = _vendored("schema_lint")
http_get = onpage._http.get

LANG = re.compile(r"<html\b[^>]*?\blang\s*=\s*[\"']?([a-zA-Z]{2,3})", re.I)
CHARSET = re.compile(r"charset=[\"']?([\w-]+)", re.I)
UNSAFE = re.compile(r"[\s\"$`;|<>\\]")  # no shell sees a URL any more: & and ' are allowed
IFRAME_SRC = re.compile(r"<iframe\b[^>]*?\ssrc\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>]+))", re.I)
STEPS = (
    ("onpage", lambda html, url: onpage.analyze(html, {"mode": "url", "final_url": url})),
    ("schema", lambda html, url: schema_lint.lint_html(html, source=url)),
    ("answer_first", lambda html, url: check_page.analyze(html)),
    ("citability", lambda html, url: citability.analyze_html(html)),
    ("ssr", lambda html, url: citability.ssr_hint(html)),
)


def _error(step, exc):
    return {"step": step, "message": "%s: %s" % (type(exc).__name__, exc)}


def _empty(url):
    facts = {"url": url, "page_type": sample.classify(url), "lang": ""}
    facts.update({key: {} for key, _ in STEPS})
    facts["iframes"] = []
    facts["errors"] = []
    return facts


def page_facts(html, url):
    """Facts of one page from its HTML; pure, no network. A failing step lands in "errors"."""
    facts = _empty(url)
    lang = LANG.search(html[:20000])  # the <html> tag sits at the top
    facts["lang"] = lang.group(1).lower() if lang else ""
    # Main content drawn in a frame is not in this HTML: the report says so.
    srcs = (unescape("".join(m.groups(""))).strip() for m in IFRAME_SRC.finditer(html))
    try:
        facts["iframes"] = [urljoin(url, src) for src in srcs if src]
    except ValueError as exc:  # e.g. a broken IPv6 bracket in a src
        facts["errors"].append(_error("iframes", exc))
    for key, step in STEPS:
        try:
            facts[key] = step(html, url)
        except Exception as exc:  # one broken step must not lose the others
            facts["errors"].append(_error(key, exc))
    return facts


def slug(url):
    """Stable ASCII folder name, 80 characters at most; the hash keeps distinct URLs apart."""
    parts = urlsplit(url)
    words = re.sub(r"[^a-z0-9]+", "-", (parts.netloc + parts.path).lower()).strip("-")
    return "%s-%s" % (words[:71].rstrip("-") or "page", hashlib.sha1(url.encode("utf-8")).hexdigest()[:8])


def _host(url):
    host = urlsplit(url).hostname or ""
    return host[4:] if host.startswith("www.") else host


def _decode(body, ctype):
    charset = CHARSET.search(ctype or "")
    try:
        return body.decode(charset.group(1) if charset else "utf-8", "replace")
    except LookupError:  # unknown charset name
        return body.decode("utf-8", "replace")


def unsafe(url):
    """Why a URL is refused before any fetch, or None: URLs come from the audited site (sitemap)."""
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:  # e.g. a broken IPv6 bracket
        return "not a plain http(s) URL"
    if parts.scheme not in ("http", "https") or not host:
        return "not a plain http(s) URL"
    if UNSAFE.search(url):
        return "URL holds a space, double quote or shell character"
    return None


def _save(url, out, html, facts):
    folder = Path(out, slug(url))
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "page.html").write_text(html, encoding="utf-8")
    (folder / "page.json").write_text(json.dumps(facts, indent=2, ensure_ascii=False), encoding="utf-8")


def collect_page(url, out, get):
    problem = unsafe(url)
    if problem:
        facts = _empty(url)
        facts["errors"].append({"step": "url", "message": problem})
        facts.update(final_url="", status=0, fetched_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        _save(url, out, "", facts)
        return
    r = get(url)
    ctype = r["headers"].get("Content-Type") or r["headers"].get("content-type") or ""
    final = r["url"] or url
    html = _decode(r["body"], ctype) if r["body"] else ""
    if r["status"] != 200 or r["error"]:
        problem = r["error"] or "HTTP %s" % r["status"]
    elif _host(final) != _host(url):
        problem = "redirected to another domain: %s" % final
    elif ctype and "html" not in ctype.lower():
        problem = "not an HTML page: %s" % ctype
    else:
        problem = None
    if problem:
        facts = _empty(url)
        facts["errors"].append({"step": "fetch", "message": problem})
    else:
        facts = page_facts(html, final)
        facts["url"] = url
    facts.update(final_url=final, status=r["status"],
                 fetched_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    _save(url, out, html, facts)


def run_script(script, *args):
    """Runs a vendored aaron CLI and returns its JSON output (printed even when it exits 2)."""
    r = subprocess.run([sys.executable, "-B", str(AARON / script), *args],
                       capture_output=True, text=True, timeout=180)
    try:
        return json.loads(r.stdout)
    except ValueError:
        raise RuntimeError("%s exited %s: %s" % (script, r.returncode, r.stderr.strip()[-300:]))


def host_facts(origin, get, run, errors):
    """AI bots in robots.txt and llms.txt of one host."""
    facts = {"domain": urlsplit(origin).hostname or "", "robots": {}, "llms_txt": {}}
    try:
        robots = run("robots.py", origin, "--check-ai-bots")
        # The note tells training crawlers from search and user-triggered ones.
        facts["robots"] = {"status": robots.get("status"), "bots": [
            {"token": b["bot"], "note": b["owner_note"], "allowed": b["allowed"]} for b in robots.get("ai_bots", [])]}
        _unreachable("robots", robots, errors)
    except Exception as exc:
        errors.append(_error("robots", exc))
    try:
        r = get(origin + "/llms.txt")
        ctype = (r["headers"].get("Content-Type") or r["headers"].get("content-type") or "").lower()
        # A 200 HTML page is a catch-all route, not an llms.txt.
        facts["llms_txt"] = {"status": r["status"],
                             "present": r["status"] == 200 and bool(r["body"].strip()) and "html" not in ctype}
        _unreachable("llms_txt", r, errors)
    except Exception as exc:
        errors.append(_error("llms_txt", exc))
    try:
        # Cloudflare's Search for Agents endpoint; the headers also tell whether the site sits behind Cloudflare.
        r = get(origin + "/.well-known/search?q=contact")
        headers = {k.lower(): v for k, v in r["headers"].items()}
        facts["agent_search"] = {
            "status": r["status"],
            "present": r["status"] == 200 and bool(r["body"].strip())
            and "html" not in (headers.get("content-type") or "").lower(),
            "cloudflare": "cf-ray" in headers or (headers.get("server") or "").lower() == "cloudflare"}
        _unreachable("agent_search", r, errors)
    except Exception as exc:
        errors.append(_error("agent_search", exc))
    return facts


def _unreachable(step, result, errors):
    if result.get("status") == 0 and result.get("error"):
        errors.append({"step": step, "message": result["error"]})


def _bare_host(url):
    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def save_logo(origin, get, out):
    """The site's logo for the dashboard. Only a decoration: without one, nothing is said."""
    def fetch(address):
        r = None if unsafe(address) else get(address)
        return r["body"] if r and r["status"] == 200 and not r["error"] else None

    try:
        r = get(origin + "/")
        ctype = r["headers"].get("Content-Type") or r["headers"].get("content-type") or ""
        found = logo.find(_decode(r["body"] or b"", ctype), r["url"] or origin, fetch) if r["status"] == 200 else None
    except Exception:
        found = None
    if found:
        for old in Path(out).glob("logo.*"):
            old.unlink()
        Path(out, "logo." + found[0]).write_bytes(found[1])


def collect_domain(url, brand, out, get, run, urls=()):
    """`urls`: the audited pages; each host among them other than the domain's gets its own facts."""
    parts = urlsplit(url if "://" in url else "https://" + url)
    origin = "%s://%s" % (parts.scheme, parts.netloc)
    errors = []
    domain = dict(host_facts(origin, get, run, errors), kg={}, errors=errors)
    others = {}
    for page in urls:
        if not unsafe(page) and _bare_host(page) != _bare_host(origin):
            others.setdefault(_bare_host(page), "%s://%s" % (urlsplit(page).scheme, urlsplit(page).netloc))
    if others:
        domain["other_hosts"] = [host_facts(o, get, run, errors) for o in others.values()]
    try:
        domain["kg"] = run("kg.py", "search", brand, "--lang", "fr")
        _unreachable("kg", domain["kg"], errors)
    except Exception as exc:
        errors.append(_error("kg", exc))
    Path(out).mkdir(parents=True, exist_ok=True)
    save_logo(origin, get, out)
    Path(out, "domain.json").write_text(json.dumps(domain, indent=2, ensure_ascii=False), encoding="utf-8")


def main(argv=None, get=http_get, run=run_script):
    p = argparse.ArgumentParser(prog="collect.py", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    pp = sub.add_parser("page", help="facts of one page")
    pp.add_argument("url")
    pp.add_argument("--out", required=True)
    ps = sub.add_parser("pages", help="facts of each page listed in a file, one URL per line")
    ps.add_argument("urls_file", metavar="urls-file")
    ps.add_argument("--out", required=True)
    dp = sub.add_parser("domain", help="robots.txt AI bots, llms.txt, knowledge graph")
    dp.add_argument("url")
    brand = dp.add_mutually_exclusive_group(required=True)
    brand.add_argument("--brand")
    brand.add_argument("--brand-file", help="file holding the brand name, so it never goes on a command line")
    dp.add_argument("--urls-file", help="audited URLs: robots.txt and llms.txt of their other hosts are read too")
    dp.add_argument("--out", required=True)
    args = p.parse_args(argv)
    if args.cmd == "page":
        collect_page(args.url, args.out, get)
    elif args.cmd == "pages":
        for line in Path(args.urls_file).read_text(encoding="utf-8").splitlines():
            if line.strip():
                collect_page(line.strip(), args.out, get)
    else:
        name = args.brand if args.brand is not None else Path(args.brand_file).read_text(encoding="utf-8").strip()
        urls = Path(args.urls_file).read_text(encoding="utf-8").split("\n") if args.urls_file else []
        collect_domain(args.url, name, args.out, get, run, [u.strip() for u in urls if u.strip()])
    return 0


if __name__ == "__main__":
    sys.exit(main())
