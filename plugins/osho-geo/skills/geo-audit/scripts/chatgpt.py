#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["playwright>=1.40"]
# ///
"""Asks ChatGPT each question in a visible Chrome and records what it searched, read and cited.

Usage:
  uv run chatgpt.py ask <questions.txt> --out <chatgpt.json> [--signed-in]
  uv run chatgpt.py login        opens Chrome on the script's own profile; sign in there, then close the window

Signed out (default): fresh temporary profile, no account; gives the pages read and cited.
--signed-in: uses the profile of `login`; also gives the search queries, which only that mode returns.
The network address is never relied on: every response is read and the one that holds the search is kept.
A response that cannot be recognised is saved without its tokens in <out>-brut/ for inspection.
A captcha or a sign-in wall is never worked around: the window waits for the user, then the script stops.
Only `ask` needs Playwright; the parsing is standard library.
"""
import argparse
import json
import re
import subprocess
import sys
import tempfile
import time
from datetime import date
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

HOME = "https://chatgpt.com/"
PROFILE = Path.home() / ".osho-geo" / "chatgpt-profile"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
BOX = "textarea:visible, [contenteditable=true]:visible, [role=textbox]:visible"
ANSWER_LIMIT = 180  # seconds for one answer
HUMAN_LIMIT = 180  # seconds left to the user in front of a captcha
PAUSE = 8  # seconds between two questions

READ_KEYS = {"search_result_groups", "searchSources", "search_sources"}
CITED_KEYS = {"content_references", "references", "componentResults", "citations"}
QUERY_KEYS = {"search_query", "search_queries", "search_model_queries"}
SKIPPED_KEYS = {"images", "image_query", "image_results", "thumbnail", "thumbnails"}


def documents(text):
    """JSON values of a body: one document, one per line, or server-sent events."""
    try:
        return [json.loads(text)]
    except ValueError:
        pass
    found = []
    for line in text.splitlines():
        line = line[5:].strip() if line.startswith("data:") else line.strip()
        if line[:1] in ("{", "["):
            try:
                found.append(json.loads(line))
            except ValueError:
                continue
    return found


def clean_url(url):
    """Address without its fragment and the utm_source ChatGPT adds."""
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "utm_source"]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


def query_texts(value):
    """Search texts of a query field: strings, {"q": …} or {"queries": […]}."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [t for x in value for t in query_texts(x)]
    if isinstance(value, dict):
        return query_texts(value.get("q") or value.get("queries") or [])
    return []


def whole(pages):
    """{address: title} without the addresses cut while the answer was being written: titled with the bare
    host, and the start of another one."""
    return {url: title for url, title in pages.items()
            if title != urlsplit(url).hostname or urlsplit(url).path in ("", "/")
            or not any(other != url and other.startswith(url) for other in pages)}


def parse(text):
    """{"queries", "read", "cited"} of a response body; three empty lists when it holds no search."""
    queries, read, cited = {}, {}, {}

    def walk(node, zone):
        if isinstance(node, list):
            for item in node:
                walk(item, zone)
        elif isinstance(node, dict):
            if node.get("type") == "search_result_group":
                zone = read
            url = node.get("url")
            if zone is not None and isinstance(url, str) and url.startswith(("http://", "https://")):
                try:
                    url = clean_url(url)
                except ValueError:
                    url = None
                title = node.get("title")
                if url and not zone.get(url):
                    zone[url] = title if isinstance(title, str) else ""
            for key, value in node.items():
                if key in SKIPPED_KEYS:
                    continue
                if key in QUERY_KEYS:
                    queries.update(dict.fromkeys(q.strip() for q in query_texts(value) if q.strip()))
                else:
                    walk(value, read if key in READ_KEYS else cited if key in CITED_KEYS else zone)
        elif isinstance(node, str) and node[:1] == "{" and node[-1:] == "}":
            try:  # a tool call is JSON inside a string
                walk(json.loads(node), zone)
            except ValueError:
                pass

    walk(documents(text), None)
    cited = whole(cited)
    for url, title in cited.items():  # a cited page was read, even when the read list leaves it out
        read[url] = read.get(url) or title
    read = whole(read)
    return {"queries": list(queries), "read": [{"url": u, "title": t} for u, t in read.items()],
            "cited": [{"url": u, "title": t} for u, t in cited.items()]}


def best(bodies):
    """(address, search) of the response that holds the most; (None, empty) when none does."""
    found = [(url, parse(text)) for url, text in bodies]
    size = [len(f["queries"]) + len(f["read"]) + len(f["cited"]) for _, f in found]
    if not any(size):
        return None, {"queries": [], "read": [], "cited": []}
    return found[size.index(max(size))]


def redact(text):
    """Body without signed tokens, secrets and e-mail addresses."""
    text = re.sub(r"eyJ[\w-]+\.[\w-]+\.[\w-]+", "[jeton]", text)
    text = re.sub(r'("[^"]*(?:token|secret|cookie)[^"]*"\s*:\s*")[^"]*', r"\1[retiré]", text, flags=re.I)
    return re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "[adresse]", text)


class Stop(Exception):
    """The run cannot go on; what was collected is kept."""


def open_chat(page):
    """New chat, message box ready. The user solves what the site asks of a human."""
    page.goto(HOME, wait_until="domcontentloaded")
    for limit in (20, HUMAN_LIMIT):
        try:
            page.locator(BOX).first.wait_for(timeout=limit * 1000)
            break
        except Exception:
            if limit == HUMAN_LIMIT:
                raise Stop("champ de question introuvable : contrôle humain, connexion demandée ou page modifiée")
            print("ChatGPT attend une action dans la fenêtre Chrome (contrôle humain ?)", file=sys.stderr, flush=True)
    page.wait_for_timeout(3000)  # the consent banner and the sign-in panel come late
    for name in (re.compile(r"refuser|reject|decline", re.I), re.compile(r"^(fermer|close)$", re.I)):
        button = page.get_by_role("button", name=name)
        if button.count() and button.first.is_visible():
            button.first.click()
            page.wait_for_timeout(500)


def wait_answer(page):
    """Until the page text has not moved for 8 seconds."""
    start, last, still = time.time(), None, 0
    page.wait_for_timeout(5000)
    while time.time() - start < ANSWER_LIMIT:
        text = page.locator("body").inner_text()
        still = still + 2 if text == last else 0
        last = text
        if still >= 8:
            return
        page.wait_for_timeout(2000)


def bodies(finished):
    """(address without its query, text) of the finished responses that may hold JSON."""
    out = []
    for request in finished:
        try:
            response = request.response()
            kind = response.headers.get("content-type", "")
            if not re.search(r"json|event-stream|openai|text/plain", kind):
                continue
            out.append((request.url.split("?")[0], response.body().decode("utf-8", "replace")))
        except Exception:  # redirected, aborted or evicted: that response is lost, another may do
            continue
    return out


def ask(page, question, signed_in):
    """(address, search, bodies) for one question, in a new chat."""
    open_chat(page)
    finished = []

    def keep(request):
        if request.resource_type in ("fetch", "xhr", "eventsource"):
            finished.append(request)

    page.on("requestfinished", keep)
    try:
        page.locator(BOX).first.click()
        page.keyboard.insert_text(question)
        page.wait_for_timeout(500)
        page.keyboard.press("Enter")
        wait_answer(page)
        seen = bodies(list(finished))
        if signed_in:  # the saved conversation, queries included, only comes on a reload
            finished.clear()
            page.reload(wait_until="domcontentloaded")
            page.wait_for_timeout(8000)
            seen += bodies(list(finished))
    finally:
        page.remove_listener("requestfinished", keep)
    where, found = best(seen)
    return where, found, seen


def run(questions, out, signed_in):
    from playwright.sync_api import sync_playwright

    result = {"engine": "ChatGPT", "mode": "connecté" if signed_in else "sans compte",
              "observed_at": date.today().isoformat(), "questions": [], "error": None}

    def save():
        out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, sync_playwright() as p:
        options = {"channel": "chrome", "headless": False, "viewport": {"width": 1280, "height": 900}}
        if signed_in:  # the sign-in was made in plain Chrome, with the real keychain
            options["ignore_default_args"] = ["--use-mock-keychain"]
        context = p.chromium.launch_persistent_context(str(PROFILE) if signed_in else tmp, **options)
        page = context.pages[0] if context.pages else context.new_page()
        try:
            for i, question in enumerate(questions, 1):
                if i > 1:
                    page.wait_for_timeout(PAUSE * 1000)
                forced = False
                where, found, seen = ask(page, question, signed_in)
                if not found["read"]:  # answered from memory: ask once more for a web search
                    forced = True
                    page.wait_for_timeout(PAUSE * 1000)
                    where, found, seen = ask(page, question + " Cherche sur le web.", signed_in)
                if not where:
                    raw = out.parent / (out.stem + "-brut")
                    raw.mkdir(exist_ok=True)
                    for n, (url, text) in enumerate(sorted(seen, key=lambda b: -len(b[1]))[:5], 1):
                        (raw / ("question-%d-%d.txt" % (i, n))).write_text(url + "\n" + redact(text), encoding="utf-8")
                result["questions"].append(dict(question=question, forced=forced, found_at=where, **found))
                save()
                print("%d/%d : %d recherches, %d pages lues, %d citées" % (
                    i, len(questions), len(found["queries"]), len(found["read"]), len(found["cited"])), flush=True)
        except Exception as exc:
            result["error"] = str(exc).splitlines()[0][:300]
        finally:
            save()
            try:
                context.close()
            except Exception:  # the user closed the window
                pass
    return result


def login():
    """Plain Chrome on the script's own profile: the user signs in by hand."""
    PROFILE.mkdir(parents=True, exist_ok=True, mode=0o700)
    print("Connecte-toi à ChatGPT dans la fenêtre, puis quitte ce Chrome (Cmd+Q).", flush=True)
    return subprocess.run([CHROME, "--user-data-dir=%s" % PROFILE, "--no-first-run", HOME],
                          capture_output=True).returncode


def main(argv=None):
    p = argparse.ArgumentParser(prog="chatgpt.py", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("login")
    a = sub.add_parser("ask")
    a.add_argument("questions", help="text file, one question per line")
    a.add_argument("--out", required=True)
    a.add_argument("--signed-in", action="store_true")
    args = p.parse_args(argv)
    if args.command == "login":
        return login()
    questions = [q.strip() for q in Path(args.questions).read_text(encoding="utf-8").splitlines() if q.strip()]
    if not questions:
        p.error("no question in %s" % args.questions)
    if args.signed_in and not PROFILE.exists():
        p.error("no signed-in profile: run `chatgpt.py login` first")
    result = run(questions, Path(args.out), args.signed_in)
    if result["error"]:
        print("arrêt : %s" % result["error"], file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
