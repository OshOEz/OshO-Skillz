#!/usr/bin/env python3
"""Representative sample of a site by page type, read from its sitemap.

Usage: python3 sample.py <site-url> [--per-type N]
Prints {"total", "by_type", "sample": [{"url", "type"}], "minutes": {"sample", "all"}};
exit 2 with {"error": "no-sitemap"} when the sitemap yields no URL. Standard library only.
"""
import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

SITEMAP = Path(__file__).resolve().parent / "aaron" / "sitemap.py"
TYPES = ("accueil", "service", "article", "a-propos", "contact", "autre")
# Any path segment matches, so a language prefix (/fr/blog/x) still classifies.
SEGMENTS = {
    "service": {"services", "service", "prestations", "produits", "produit", "solutions"},
    "article": {"blog", "actualites", "actualite", "news", "articles"},
    "a-propos": {"a-propos", "about", "about-us", "qui-sommes-nous"},
    "contact": {"contact", "nous-contacter"},
}
MINUTES = {"a-propos": 1, "contact": 1}  # every other type is a scored page: 4 minutes


def classify(url):
    segments = [s for s in urlsplit(url).path.lower().split("/") if s]
    if not segments:
        return "accueil"
    for segment in segments:
        for page_type, names in SEGMENTS.items():
            if segment in names:
                return page_type
    return "autre"


def _host(url):
    host = urlsplit(url).hostname or ""
    return host[4:] if host.startswith("www.") else host


def _language(url):
    """Language prefix of the path ("en" for /en/x), empty without one."""
    first = urlsplit(url).path.lower().split("/")[1:2]
    return first[0] if first and re.fullmatch(r"[a-z]{2}(-[a-z]{2})?", first[0]) else ""


def _minutes(urls):
    return sum(MINUTES.get(classify(u), 4) for u in urls)


def build(urls, per_type=3):
    urls = list(dict.fromkeys(urls))
    if urls:
        # The site is the host most URLs share; the sitemap may list foreign URLs.
        site = Counter(_host(u) for u in urls).most_common(1)[0][0]
        urls = [u for u in urls if _host(u) == site]
    groups = {}
    for url in urls:
        groups.setdefault(classify(url), []).append(url)
    # Main language: the most common prefix, unless the pages without one are at least half as many.
    languages = Counter(_language(u) for u in urls if classify(u) != "accueil")
    bare = languages.pop("", 0)
    top, count = languages.most_common(1)[0] if languages else ("", 0)
    main_language = "" if 2 * bare >= count else top
    picked = []
    for page_type in TYPES:
        # Main language, then shortest paths first, to prefer parent pages over their children.
        for url in sorted(groups.get(page_type, []),
                          key=lambda u: (_language(u) != main_language, len(urlsplit(u).path), u))[:per_type]:
            picked.append({"url": url, "type": page_type})
    return {
        "total": len(urls),
        "by_type": {t: len(groups[t]) for t in TYPES if t in groups},
        "sample": picked,
        "minutes": {"sample": _minutes(p["url"] for p in picked), "all": _minutes(urls)},
    }


def fetch_sitemap(site):
    run = subprocess.run([sys.executable, "-B", str(SITEMAP), site], capture_output=True, text=True)
    try:
        return [u["loc"] for u in json.loads(run.stdout).get("urls", [])]
    except ValueError:
        return []


def main(argv=None, fetch=fetch_sitemap):
    p = argparse.ArgumentParser(prog="sample.py", description=__doc__.splitlines()[0])
    p.add_argument("site", metavar="site-url")
    p.add_argument("--per-type", type=int, default=3)
    args = p.parse_args(argv)
    urls = fetch(args.site)
    if not urls:
        print(json.dumps({"error": "no-sitemap"}))
        return 2
    print(json.dumps(build(urls, args.per_type), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
