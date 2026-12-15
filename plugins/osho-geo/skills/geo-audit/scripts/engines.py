#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["playwright>=1.40"]
# ///
"""Asks the same questions to several answer engines and records what each searched, read and cited.

Usage:
  uv run engines.py list                                         engines, and how each would be asked here
  uv run engines.py ask <questions.txt> --out <audit-dir> [--engines a,b,…] [--resume] [--no-keys]
      -> <audit-dir>/chatgpt.json for ChatGPT, <audit-dir>/moteurs/<engine>.json for the others

In a visible Chrome, without an account: chatgpt, google-apercu, google-ia, perplexity, duckduckgo, meta.
With an API key (see keys.py), through the official API: chatgpt, gemini, grok, perplexity, mistral. An engine that
has both uses its key, unless --no-keys. Not asked for: an engine is only run when it is named, or by default
chatgpt, google-apercu, google-ia and perplexity.
The user solves the human checks and accepts the terms in the window; nothing is ever clicked or worked around for
them. Keys are read here only, sent only to their own provider, and never printed or written.
Only the browser needs Playwright; the rest is standard library.
"""
import argparse
import html
import json
import re
import sys
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chatgpt  # noqa: E402
import keys  # noqa: E402

DEFAULT = ("chatgpt", "google-apercu", "google-ia", "perplexity")
EMPTY = {"queries": [], "read": [], "cited": []}


def walk(node):
    """Every dict of a JSON value, JSON kept inside strings included."""
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)
    elif isinstance(node, str) and node[:1] == "{" and node[-1:] == "}":
        try:
            yield from walk(json.loads(node))
        except ValueError:
            pass


class Search:
    """Queries, pages read and pages cited, in order and without doubles."""
    def __init__(self):
        self.queries, self.read, self.cited = {}, {}, {}

    def page(self, zone, url, title):
        if isinstance(url, str) and url.startswith(("http://", "https://")):
            try:
                url = chatgpt.clean_url(url)
            except ValueError:
                return
            zone[url] = zone.get(url) or (title if isinstance(title, str) else "")

    def query(self, value):
        self.queries.update(dict.fromkeys(q.strip() for q in chatgpt.query_texts(value) if q.strip()))

    def result(self):
        for url, title in self.cited.items():  # a cited page was read
            self.read[url] = self.read.get(url) or title
        return {"queries": list(self.queries), "read": [{"url": u, "title": t} for u, t in self.read.items()],
                "cited": [{"url": u, "title": t} for u, t in self.cited.items()]}


def numbered(found, pages, texts):
    """Adds to the pages cited those whose number is in an answer, as [3]. `pages`: {number: (url, title)}."""
    for number in re.findall(r"\[(\d{1,3})\]", " ".join(texts)):
        if int(number) in pages:
            found.page(found.cited, *pages[int(number)])


# ---- Readers of the sites' own traffic

def read_perplexity(text):
    found, pages, answers = Search(), {}, []
    for node in (n for doc in chatgpt.documents(text) for n in walk(doc)):
        if isinstance(node.get("queries_payload"), dict):
            found.query(node["queries_payload"].get("queries"))
        block = node.get("web_result_block")
        if isinstance(block, dict) and not pages:
            for i, page in enumerate(p for p in block.get("web_results") or [] if isinstance(p, dict)):
                pages[i + 1] = (page.get("url"), page.get("name"))
                found.page(found.read, page.get("url"), page.get("name"))
        if isinstance(node.get("plan_block"), dict):
            answers += [str(g.get("description") or "") for g in node["plan_block"].get("goals") or []
                        if isinstance(g, dict)]
        if isinstance(node.get("markdown_block"), dict):
            answers.append(str(node["markdown_block"].get("answer") or ""))
    numbered(found, pages, answers)
    return found.result()


def read_meta(text):
    found = Search()

    def sources(node, zone):
        for page in node.get("sources") or []:
            if isinstance(page, dict):
                found.page(zone, page.get("source_url") or page.get("url"), page.get("source_subtitle") or page.get("title"))

    for node in (n for doc in chatgpt.documents(text) for n in walk(doc)):
        if node.get("reference_url"):
            found.page(found.cited, node["reference_url"], node.get("reference_title"))
        if isinstance(node.get("sources"), list):
            sources(node, found.read)
        if isinstance(node.get("searchQuery"), str):
            found.query(node["searchQuery"])
    return found.result()


def read_duckduckgo(text):
    """Server-sent events: the tool calls hold the searches, their results the numbered sources."""
    found, pages, answer = Search(), {}, []
    for doc in chatgpt.documents(text):
        if not isinstance(doc, dict):
            continue
        answer.append(str(doc.get("message") or ""))
        if doc.get("toolName"):
            for node in walk(doc.get("toolArguments")):
                found.query(node.get("query"))
        for node in walk(doc.get("data")):
            if node.get("url"):
                number = node.get("id", node.get("index", node.get("src", len(pages) + 1)))
                pages[int(number) if str(number).isdigit() else len(pages) + 1] = (node["url"], node.get("title"))
                found.page(found.read, node["url"], node.get("title"))
    for number in re.findall(r'<citation src=\\?"([\d, ]+)', "".join(answer)):
        for n in re.findall(r"\d+", number):
            if int(n) in pages:
                found.page(found.cited, *pages[int(n)])
    return found.result()


# ---- Google: the sources are in the page itself, each with its title, its site and an encrypted address

CARD = re.compile(r'\["[0-9a-f]{8}-[0-9a-f-]{27}",\["((?:[^"\\]|\\.){3,300})","'  # an identifier, then the title
                  r'(?:(?!\["[0-9a-f]{8}-).){0,3000}?'
                  r'"(https?://[^"/]+)/?",\["[^"]*"\],"/goto\?url=', re.S)  # its site, its name, the encrypted address
OVERVIEW = """() => {
  const titles = /^(Aperçu IA|Aperçu généré par l.IA|AI Overview)$/;
  for (const e of document.querySelectorAll('strong, h1, h2, h3, [role=heading], div, span')) {
    if (e.children.length || !titles.test((e.textContent || '').trim())) continue;
    for (let up = e.parentElement; up && up !== document.body; up = up.parentElement)
      if (up.innerHTML.includes('/goto?url')) return up.innerHTML;
  }
  return null;
}"""


def read_google(text):
    """`exact` false: Google gives the site and the title of a source, not its address."""
    text = html.unescape(text).replace("\\u003d", "=").replace("\\u0026", "&").replace("\\/", "/").replace('\\"', '"')
    pages = {}
    for title, site in CARD.findall(text):
        pages.setdefault((site, title), {"url": site + "/", "title": title, "exact": False})
    return {"queries": [], "read": list(pages.values()), "cited": list(pages.values())}


def ask_google(page, question, signed_in, site):
    page.goto("https://www.google.com/search?hl=fr&gl=fr&q=" + quote(question) + site.home, wait_until="domcontentloaded")
    start = time.time()
    if "/sorry" in page.url:
        chatgpt.announce(site)
        page.bring_to_front()
    while "/sorry" in page.url:
        if time.time() - start > chatgpt.HUMAN_LIMIT:
            raise chatgpt.Stop("contrôle humain de Google non résolu")
        page.wait_for_timeout(1000)
    refuse = page.get_by_role("button", name=re.compile(r"tout refuser|reject all", re.I)).first
    try:
        refuse.wait_for(timeout=4000)
        refuse.click()
    except Exception:
        pass  # no consent banner
    for _ in range(6):
        page.wait_for_timeout(3000)
        content = page.content() if site.home else page.evaluate(OVERVIEW)
        found = read_google(content or "")
        if found["read"]:
            page.wait_for_timeout(3000)  # the last sources come with the end of the answer
            content = page.content() if site.home else page.evaluate(OVERVIEW)
            return "www.google.com", read_google(content or ""), []
    if not site.home:  # an answer without an overview is a fact, not a failed reading
        return "www.google.com", dict(EMPTY, absent=True), []
    return None, dict(EMPTY), []


def _site(name, home, parse=None, gate=None, ask=chatgpt.ask, retry=None):
    return SimpleNamespace(name=name, home=home, parse=parse, gate=gate and re.compile(gate, re.I), ask=ask, retry=retry)


SITES = {
    "chatgpt": chatgpt.CHATGPT,
    "google-apercu": _site("Google, Aperçu IA", "", ask=ask_google),
    "google-ia": _site("Google, Mode IA", "&udm=50", ask=ask_google),
    "perplexity": _site("Perplexity", "https://www.perplexity.ai/", read_perplexity),
    "duckduckgo": _site("DuckDuckGo (Duck.ai)", "https://duck.ai/", read_duckduckgo, r"^continuer$|^continue$"),
    "meta": _site("Meta AI", "https://www.meta.ai/", read_meta, r"^continuer$|^continue$"),
}


# ---- Official APIs

def read_api(answer):
    """The providers' answers share their shapes: url_citation, web_search_call, search_results…"""
    found, pages, texts = Search(), {}, []
    for node in walk(answer):
        kind = node.get("type")
        if kind in ("url_citation", "tool_reference"):
            found.page(found.cited, node.get("url"), node.get("title"))
        elif kind == "web_search_call":
            action = node.get("action") if isinstance(node.get("action"), dict) else {}
            found.query(action.get("queries") or action.get("query") or [])
            for page in action.get("sources") or []:
                if isinstance(page, dict):
                    found.page(found.read, page.get("url"), page.get("title"))
        elif kind == "google_search_call":
            found.query((node.get("arguments") or {}).get("queries") or [])
        elif kind == "search_results":
            found.query(node.get("queries") or [])
            for page in node.get("results") or []:
                if isinstance(page, dict):
                    number = page.get("id")
                    pages[number if isinstance(number, int) else len(pages) + 1] = (page.get("url"), page.get("title"))
                    found.page(found.read, page.get("url"), page.get("title"))
        elif kind == "output_text":
            texts.append(str(node.get("text") or ""))
    for url in answer.get("citations") or [] if isinstance(answer, dict) else []:  # xAI: every page met
        found.page(found.read, url, "")
    numbered(found, pages, texts)
    return found.result()


FRANCE = {"type": "approximate", "country": "FR"}
SEARCH = {"type": "web_search"}
APIS = {  # engine: (provider in keys.py, name, address, headers, request)
    "chatgpt": ("openai", "ChatGPT (API)", "https://api.openai.com/v1/responses", "Authorization", lambda q: {
        "model": "gpt-6-luna", "input": q, "tools": [dict(SEARCH, user_location=FRANCE)],
        "include": ["web_search_call.action.sources"]}),
    "gemini": ("gemini", "Gemini (API)", "https://generativelanguage.googleapis.com/v1beta/interactions", "x-goog-api-key",
               lambda q: {"model": "gemini-3.8-flash", "input": q, "tools": [{"type": "google_search"}]}),
    "grok": ("xai", "Grok (API)", "https://api.x.ai/v1/responses", "Authorization", lambda q: {
        "model": "grok-4.7", "input": [{"role": "user", "content": q}], "tools": [dict(SEARCH, user_location=FRANCE)]}),
    "perplexity": ("perplexity", "Perplexity (API)", "https://api.perplexity.ai/v1/agent", "Authorization", lambda q: {
        "model": "perplexity/sonar", "input": q, "tools": [dict(SEARCH, user_location={"country": "FR"})]}),
    "mistral": ("mistral", "Mistral (API)", "https://api.mistral.ai/v1/conversations", "Authorization", lambda q: {
        "model": "mistral-medium-latest", "inputs": q, "tools": [SEARCH], "stream": False}),
}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirection would carry the key to another address."""
    def redirect_request(self, *args):
        return None


def post(url, headers, body):
    request = urllib.request.Request(url, json.dumps(body).encode("utf-8"), dict(
        headers, **{"Content-Type": "application/json", "User-Agent": "osho-geo"}), method="POST")
    with urllib.request.build_opener(NoRedirect).open(request, timeout=180) as answer:
        return json.loads(answer.read().decode("utf-8"))


def api_site(engine, key, send=post):
    """The API as a site, so that chatgpt.run writes the same file."""
    _, name, url, header, request = APIS[engine]

    def ask(page, question, signed_in, site):
        for attempt in (1, 2):
            try:
                found = read_api(send(url, {header: ("Bearer " if header == "Authorization" else "") + key}, request(question)))
                return urlsplit(url).hostname, found, []
            except urllib.error.HTTPError as exc:
                if exc.code in (429, 500, 502, 503, 529) and attempt == 1:
                    page.wait_for_timeout(20000)
                    continue
                detail = exc.read().decode("utf-8", "replace")[:300].replace(key, "[clé]")
                raise chatgpt.Stop("%s a répondu %d : %s" % (name, exc.code, " ".join(detail.split())))
            except (OSError, ValueError) as exc:
                raise chatgpt.Stop("%s injoignable : %s" % (name, str(exc).replace(key, "[clé]")[:200]))

    return _site(name, url, ask=ask)


@contextmanager
def no_window(signed_in=False):
    yield SimpleNamespace(wait_for_timeout=lambda ms: time.sleep(min(ms, 20000) / 1000 if ms > 8000 else 0.5))


# ---- Command line

def how(engine, stored):
    """"clé", "navigateur" or "" (a key is needed)."""
    if engine in APIS and APIS[engine][0] in stored:
        return "clé"
    return "navigateur" if engine in SITES else ""


def ask(questions, out, engines, resume=False, use_keys=True, names=keys.names, read=keys.read, run=chatgpt.run,
        window=chatgpt.window):
    """One file per engine. Returns {engine: error or None}."""
    stored = names() if use_keys else []
    ways = {engine: how(engine, stored) for engine in engines}
    secret, errors = {}, {}
    if "clé" in ways.values():
        try:
            secret = read()
        except PermissionError as exc:
            for engine, way in ways.items():
                if way == "clé":
                    errors[engine] = str(exc)
    (out / "moteurs").mkdir(parents=True, exist_ok=True)

    def one(engine, site, opened, mode):
        path = out / "chatgpt.json" if engine == "chatgpt" else out / "moteurs" / (engine + ".json")
        errors[engine] = run(questions, path, False, resume, site, opened, mode)["error"]

    google = [e for e in engines if e.startswith("google-")]
    for engine in engines:
        way = ways[engine]
        if engine in errors:
            continue
        if not way:
            errors[engine] = "clé API nécessaire : python3 keys.py set %s, dans un Terminal" % APIS[engine][0]
        elif way == "clé":
            one(engine, api_site(engine, secret[APIS[engine][0]]), no_window, "API")
        elif engine in google:  # one window for both, so that one human check is enough
            try:
                with window() as page:
                    for same in google:
                        one(same, SITES[same], lambda signed_in: shared(page), None)
            except Exception as exc:
                for same in google:
                    errors.setdefault(same, str(exc).splitlines()[0][:300])
        else:
            one(engine, SITES[engine], window, None)
    return errors


@contextmanager
def shared(page):
    yield page


def main(argv=None):
    p = argparse.ArgumentParser(prog="engines.py", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    a = sub.add_parser("ask")
    a.add_argument("questions", help="text file, one question per line")
    a.add_argument("--out", required=True, help="audit folder")
    a.add_argument("--engines", default=",".join(DEFAULT))
    a.add_argument("--resume", action="store_true")
    a.add_argument("--no-keys", action="store_true", help="browser only, even where a key is stored")
    args = p.parse_args(argv)
    every = list(dict.fromkeys(list(SITES) + list(APIS)))
    if args.command == "list":
        stored = keys.names()
        for engine in every:
            print("%-14s %s%s" % (engine, how(engine, stored) or "clé nécessaire (keys.py set %s)" % APIS[engine][0],
                                  ", par défaut" if engine in DEFAULT else ""))
        return 0
    engines = list(dict.fromkeys(e.strip() for e in args.engines.split(",") if e.strip()))
    unknown = [e for e in engines if e not in every]
    if unknown or not engines:
        p.error("unknown engine %s, among %s" % (", ".join(unknown), ", ".join(every)))
    lines = Path(args.questions).read_text(encoding="utf-8").splitlines()
    questions = list(dict.fromkeys(q.strip() for q in lines if q.strip()))
    if not questions:
        p.error("no question in %s" % args.questions)
    errors = ask(questions, Path(args.out), engines, args.resume, not args.no_keys)
    for engine, error in errors.items():
        print("%s : %s" % (engine, error or "complet"), file=sys.stderr if error else sys.stdout)
    return 1 if any(errors.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
