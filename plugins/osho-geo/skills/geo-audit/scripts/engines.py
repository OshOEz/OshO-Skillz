#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["playwright>=1.40"]
# ///
"""Asks the same questions to several answer engines and records what each searched, read and cited.

Usage:
  uv run engines.py list                                         engines, and how each would be asked here
  uv run engines.py ask <questions.txt> --out <audit-dir> [--engines a,b,…] [--resume] [--no-keys | --api a,b,…]
      -> <audit-dir>/chatgpt.json for ChatGPT, <audit-dir>/moteurs/<engine>.json for the others;
         <audit-dir>/a-toi.json while a tab waits for the user

Without an account, in a visible Chrome: chatgpt and perplexity each open a fresh private window per question,
closed between questions, one at a time; google-apercu, google-ia, duckduckgo and meta share one window, a tab each, all at work together.
With an API key (see keys.py), through the official API: chatgpt, gemini, grok, perplexity, mistral; without its own
key, through OpenRouter's key: chatgpt, gemini, grok, perplexity. ChatGPT, open without an account, stays in the
browser even with a key, unless --api names it; Perplexity uses a key when there is one. --no-keys: browser only.
Not asked for: an engine is only run when it is named, or by default
chatgpt, google-apercu and google-ia. Perplexity answers two questions without an account, then asks to sign in.
The user solves the human checks and accepts the terms: the tab that needs them comes to the front, one at a time.
Nothing is ever clicked or worked around for them. Keys are read here only, sent only to their own provider, and never printed or written.
Only the browser needs Playwright; the rest is standard library.
"""
import argparse
import html
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chatgpt  # noqa: E402
import keys  # noqa: E402

DEFAULT = ("chatgpt", "google-apercu", "google-ia")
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
  let there = false;
  for (const e of document.querySelectorAll('strong, h1, h2, h3, [role=heading], div, span')) {
    if (e.children.length || !titles.test((e.textContent || '').trim())) continue;
    there = true;
    for (let up = e.parentElement; up && up !== document.body; up = up.parentElement)
      if (up.innerHTML.includes('/goto?url')) return {there, html: up.innerHTML};
  }
  return {there, html: ''};
}"""


def read_google(text):
    """`exact` false: Google gives the site and the title of a source, not its address."""
    text = html.unescape(text).replace("\\u003d", "=").replace("\\u0026", "&").replace("\\/", "/")
    pages = {}
    for form in (text, text.replace('\\\\\\"', "\u201d").replace('\\"', '"')):  # as such, or inside a script's string
        for title, site in CARD.findall(form):
            try:
                title = json.loads('"%s"' % title)
            except ValueError:
                pass
            pages.setdefault((site, title), {"url": site + "/", "title": title, "exact": False})
        if pages:
            break
    return {"queries": [], "read": list(pages.values()), "cited": list(pages.values())}


def ask_google(page, question, signed_in, site, desk):
    page.goto("https://www.google.com/search?hl=fr&gl=fr&q=" + quote(question) + site.home, wait_until="domcontentloaded")
    checked = lambda: "/sorry" in page.url  # noqa: E731
    looked = False  # on the results page, without any overview
    for _ in range(7):
        yield from chatgpt.person(page, site, desk, lambda: not checked(), checked)  # it may come late
        yield 3
        if chatgpt.refuse_cookies(page, beside_terms=True):  # Google's own banner
            yield 2
        consent = lambda: urlsplit(page.url).hostname == "consent.google.com"  # noqa: E731
        yield from chatgpt.person(page, site, desk, lambda: not consent(), consent)
        address = urlsplit(page.url)
        if checked() or (address.hostname, address.path) != ("www.google.com", "/search"):
            continue
        shown = {"there": True, "html": page.content()} if site.home else page.evaluate(OVERVIEW)
        found = read_google(shown["html"])
        if found["read"]:
            yield 3  # the last sources come with the end of the answer
            shown = {"html": page.content()} if site.home else page.evaluate(OVERVIEW)
            return "www.google.com", read_google(shown["html"]), []
        looked = not shown["there"]
    if looked:  # an answer without an overview is a fact; an overview that cannot be read is not
        return "www.google.com", dict(EMPTY, absent=True), []
    return None, dict(EMPTY), []


def _site(name, home, parse=None, gate=None, ask=chatgpt.ask, retry=None, fresh=False):
    return SimpleNamespace(name=name, home=home, parse=parse, gate=gate and re.compile(gate, re.I), ask=ask,
                           retry=retry, fresh=fresh)


SITES = {
    "chatgpt": chatgpt.CHATGPT,
    "google-apercu": _site("Google, Aperçu IA", "", ask=ask_google),
    "google-ia": _site("Google, Mode IA", "&udm=50", ask=ask_google),
    "perplexity": _site("Perplexity", "https://www.perplexity.ai/", read_perplexity, retry=chatgpt.CHATGPT.retry,
                        fresh=True),  # a new private window per question, past its 2-3 question limit without an account
    "duckduckgo": _site("DuckDuckGo (Duck.ai)", "https://duck.ai/", read_duckduckgo, r"^continuer$|^continue$",
                        retry=chatgpt.CHATGPT.retry),
    "meta": _site("Meta AI", "https://www.meta.ai/", read_meta, r"^continuer$|^continue$", retry=chatgpt.CHATGPT.retry),
}


# ---- Official APIs

def read_api(answer):
    """The providers' answers share their shapes: url_citation, web_search_call, search_results…"""
    found, pages, texts = Search(), {}, []
    for node in walk(answer):
        kind = node.get("type")
        if kind in ("url_citation", "tool_reference"):
            cite = node["url_citation"] if isinstance(node.get("url_citation"), dict) else node  # OpenRouter nests it
            found.page(found.cited, cite.get("url"), cite.get("title"))
        elif kind == "web_search_call":
            action = node.get("action") if isinstance(node.get("action"), dict) else {}
            found.query(action.get("queries") or action.get("query") or [])
            for page in action["sources"] if isinstance(action.get("sources"), list) else []:
                if isinstance(page, dict):
                    found.page(found.read, page.get("url"), page.get("title"))
        elif kind == "google_search_call":
            for inner in walk(node.get("arguments")):
                found.query(inner.get("queries") or [])
        elif kind == "search_results":
            found.query(node.get("queries") or [])
            for page in node["results"] if isinstance(node.get("results"), list) else []:
                if isinstance(page, dict):
                    number = page.get("id")
                    pages[number if isinstance(number, int) else len(pages) + 1] = (page.get("url"), page.get("title"))
                    found.page(found.read, page.get("url"), page.get("title"))
        elif kind == "output_text":
            texts.append(str(node.get("text") or ""))
    met = answer.get("citations") if isinstance(answer, dict) else None
    for url in met if isinstance(met, list) else []:  # xAI: every page met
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
# Through OpenRouter, the same models. Not Mistral: its native search is not offered, the answer would come from Exa.
OPENROUTER = {"chatgpt": "openai/gpt-6-luna", "gemini": "google/gemini-3.8-flash", "grok": "x-ai/grok-4.7",
              "perplexity": "perplexity/sonar"}
BROWSER_FIRST = ("chatgpt",)  # answers without an account: a key is only used when --api names it


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirection would carry the key to another address."""
    def redirect_request(self, *args):
        return None


def post(url, headers, body):
    request = urllib.request.Request(url, json.dumps(body).encode("utf-8"), dict(
        headers, **{"Content-Type": "application/json", "User-Agent": "osho-geo"}), method="POST")
    with urllib.request.build_opener(NoRedirect).open(request, timeout=180) as answer:
        return json.loads(answer.read().decode("utf-8"))


def api_site(engine, key, send=post, openrouter=False):
    """The API as a site, so that chatgpt.collect writes the same file. `openrouter`: `key` is OpenRouter's."""
    _, name, url, header, request = APIS[engine]
    if openrouter:  # "native": any other engine answers from Exa's index, not from the engine's own search
        name, url, header = name.replace("(API)", "(OpenRouter)"), "https://openrouter.ai/api/v1/responses", "Authorization"
        request = lambda q: {"model": OPENROUTER[engine], "input": q, "tools": [{  # noqa: E731
            "type": "openrouter:web_search", "parameters": {"engine": "native", "user_location": FRANCE}}]}

    def ask(page, question, signed_in, site, desk):
        yield 0.5
        for attempt in (1, 2):
            try:
                found = read_api(send(url, {header: ("Bearer " if header == "Authorization" else "") + key}, request(question)))
                if any("/grounding-api-redirect/" in p["url"] for p in found["cited"]):
                    raise chatgpt.Stop("%s masque l'adresse de ses sources : lecteur à adapter" % name)
                return urlsplit(url).hostname if any(found.values()) else None, found, []
            except urllib.error.HTTPError as exc:
                if exc.code in (429, 500, 502, 503, 529) and attempt == 1:
                    yield 20
                    continue
                detail = exc.read().decode("utf-8", "replace").replace(key, "[clé]")[:300]  # replaced before it is cut
                raise chatgpt.Stop("%s a répondu %d : %s" % (name, exc.code, " ".join(detail.split()))) from None
            except (OSError, ValueError) as exc:  # the text of such an error may hold the header, key included
                raise chatgpt.Stop("%s injoignable (%s)" % (name, type(exc).__name__)) from None

    return _site(name, url, ask=ask, retry=chatgpt.CHATGPT.retry)


# ---- Command line

def provider(engine, stored):
    """The key an engine would be asked with: its own, else OpenRouter's; None without any."""
    if engine in APIS and APIS[engine][0] in stored:
        return APIS[engine][0]
    return "openrouter" if engine in OPENROUTER and "openrouter" in stored else None


def how(engine, stored, api=()):
    """"clé", "navigateur" or "" (a key is needed). `api`: engines asked through their API all the same."""
    if engine in SITES and engine not in api and (engine in BROWSER_FIRST or not provider(engine, stored)):
        return "navigateur"
    return "clé" if provider(engine, stored) else ""


def ask(questions, out, engines, resume=False, use_keys=True, names=keys.names, read=keys.read, window=chatgpt.window,
        api=()):
    """One file per engine. The APIs first, then one Chrome window with a tab per site, all at work together.
    Returns {engine: error or None}."""
    stored = names() if use_keys else []
    ways = {engine: how(engine, stored, api) for engine in engines}
    paths = {e: out / "chatgpt.json" if e == "chatgpt" else out / "moteurs" / (e + ".json") for e in engines}
    (out / "moteurs").mkdir(parents=True, exist_ok=True)
    errors = {}
    if not resume:  # an earlier run must not pass for this one, even if this one is killed
        for path in paths.values():
            path.unlink(missing_ok=True)
    secret, refused = {}, None
    if "clé" in ways.values():
        try:
            secret = read()
        except PermissionError as exc:
            secret, refused = keys.from_environment(), str(exc)
    desk, apis, sites = chatgpt.Desk(out / "a-toi.json"), [], []
    for engine in engines:
        if ways[engine] == "navigateur":
            sites.append(engine)
            continue
        whose = provider(engine, stored)
        failed = None if whose in secret else refused if whose and refused else "clé API absente"
        through = whose == "openrouter"
        apis.append(chatgpt.collect(None, questions, paths[engine], api_site(engine, secret.get(whose, ""), openrouter=through),
                                    desk, resume=resume, mode="OpenRouter" if through else "API", failed=failed, errors=errors))
    chatgpt.drive(apis)

    def task(engine, page=None, failed=None):
        return chatgpt.collect(page, questions, paths[engine], SITES[engine], desk, resume=resume, failed=failed, errors=errors)

    def in_turn(page, same):
        for engine in same:
            yield from task(engine, page)

    fresh = [e for e in sites if getattr(SITES[e], "fresh", False)]
    for engine in fresh:  # a new private window per question, closed between; one at a time, never beside another Chrome
        tabs = []
        chatgpt.drive([chatgpt.collect(None, questions, paths[engine], SITES[engine], desk, resume=resume,
                                       errors=errors, window=window, pages=tabs)], tabs)
    shared = [e for e in sites if e not in fresh]
    if shared:
        google = [e for e in shared if e.startswith("google-")]  # one tab for both, so that one check is enough
        groups = ([google] if google else []) + [[e] for e in shared if e not in google]
        started = False
        try:
            with window() as tab:
                pages = [tab() for _ in groups]
                started = True
                chatgpt.drive([in_turn(page, same) for page, same in zip(pages, groups)], pages)
        except Exception as exc:  # Chrome or Playwright missing
            if started:
                raise
            print(str(exc).splitlines()[0][:300], file=sys.stderr)
            chatgpt.drive([task(e, failed=chatgpt.NO_CHROME) for e in shared])
    return {e: errors.get(paths[e], "relevé non terminé") for e in engines}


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
    a.add_argument("--api", default="", help="engines asked through their API even when the browser would do")
    args = p.parse_args(argv)
    every = list(dict.fromkeys(list(SITES) + list(APIS)))
    if args.command == "list":
        stored = keys.names()
        for engine in every:
            way, whose = how(engine, stored), provider(engine, stored)
            if way == "navigateur" and whose:
                way += " (clé %s par --api %s)" % (whose, engine)
            print("%-14s %s%s" % (engine, "clé %s" % whose if way == "clé" else way or "clé nécessaire (keys.py set %s%s)" % (
                APIS[engine][0], " ou openrouter" if engine in OPENROUTER else ""), ", par défaut" if engine in DEFAULT else ""))
        return 0
    engines = list(dict.fromkeys(e.strip() for e in args.engines.split(",") if e.strip()))
    unknown = [e for e in engines if e not in every]
    if unknown or not engines:
        p.error("unknown engine %s, among %s" % (", ".join(unknown), ", ".join(every)))
    api = [e.strip() for e in args.api.split(",") if e.strip()]
    if [e for e in api if e not in APIS] or (api and args.no_keys):
        p.error("--api takes engines among %s, and not with --no-keys" % ", ".join(APIS))
    lines = Path(args.questions).read_text(encoding="utf-8").splitlines()
    questions = list(dict.fromkeys(q.strip() for q in lines if q.strip()))
    if not questions:
        p.error("no question in %s" % args.questions)
    errors = ask(questions, Path(args.out), engines, args.resume, not args.no_keys, api=api)
    for engine in engines:
        if errors[engine] == "clé API absente":
            print("%s : enregistrer sa clé dans un Terminal, par keys.py set %s%s" % (
                engine, APIS[engine][0], " (ou openrouter)" if engine in OPENROUTER else ""), file=sys.stderr)
    return 1 if any(errors.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
