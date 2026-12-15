#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["playwright>=1.40"]
# ///
"""Asks ChatGPT each question in a visible Chrome and records what it searched, read and cited.

Usage:
  uv run chatgpt.py ask <questions.txt> --out <chatgpt.json> [--signed-in] [--resume]
  uv run chatgpt.py login        opens Chrome on the script's own profile; sign in there, then close the window

Signed out (default): fresh temporary profile, no account; gives the pages read and cited.
--resume: keeps the answers already read in <chatgpt.json> and asks the other questions.
--signed-in: uses the profile of `login`; also gives the search queries, which only that mode returns.
The network address is never relied on: every response is read and the one that holds the search is kept.
When none is recognised, <out>-inconnu.txt lists the key paths that hold web addresses, and nothing else of the
responses: they carry tokens and account data. A question left unread has three empty lists and "found_at" null.
A captcha or a sign-in wall is never worked around: the window waits for the user, then the script stops. It also
stops after two unread questions in a row. "error" is null only when every question was asked.
Only `ask` needs Playwright; the parsing is standard library.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit, urlunsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from render import chrome  # noqa: E402

HOME = "https://chatgpt.com/"
PROFILE = Path.home() / ".osho-geo" / "chatgpt-profile"
BOX = "textarea:visible, [contenteditable=true]:visible, [role=textbox]:visible, input[type=text]:visible"
ANSWER_LIMIT = 180  # seconds for one answer
SILENT_LIMIT = 60  # seconds before a still page without any search counts as answered
HUMAN_LIMIT = 180  # seconds left to the user in front of a captcha
PAUSE = 8  # seconds between two questions

READ_KEYS = {"search_result_groups", "searchSources", "search_sources"}
CITED_KEYS = {"content_references", "references", "componentResults", "citations"}
QUERY_KEYS = {"search_query", "search_queries", "search_model_queries"}
PICTURES = re.compile(r"^https?://(images\.openai\.com|[^/]*\.(oaiusercontent|oaistatic)\.com)/")  # not sources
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
    """Address without its fragment and the utm_source ChatGPT adds; the rest stays byte for byte."""
    parts = urlsplit(url)
    query = "&".join(x for x in parts.query.split("&") if not x.startswith("utm_source="))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))


def query_texts(value):
    """Search texts of a query field: strings, {"q": …} or {"queries": […]}."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [t for x in value for t in query_texts(x)]
    if isinstance(value, dict):
        return query_texts(value.get("q") or value.get("queries") or [])
    return []


def whole(pages, known):
    """{address: title} without the addresses cut while the answer was being written: titled with the bare
    host, and the start of another known one."""
    return {url: title for url, title in pages.items()
            if title != urlsplit(url).hostname or urlsplit(url).path in ("", "/")
            or not any(other != url and other.startswith(url) for other in known)}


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
            if zone is not None and isinstance(url, str) and url.startswith(("http://", "https://")) and not PICTURES.match(url):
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
    known = {**read, **cited}
    read, cited = whole(read, known), whole(cited, known)
    for url, title in cited.items():  # a cited page was read, even when the read list leaves it out
        read[url] = read.get(url) or title
    return {"queries": list(queries), "read": [{"url": u, "title": t} for u, t in read.items()],
            "cited": [{"url": u, "title": t} for u, t in cited.items()]}


def best(bodies, reader=parse):
    """(address, search) of the response that holds the most; (None, empty) when none does."""
    found = [(url, reader(text)) for url, text in bodies]
    size = [len(f["queries"]) + len(f["read"]) + len(f["cited"]) for _, f in found]
    if not any(size):
        return None, {"queries": [], "read": [], "cited": []}
    return found[size.index(max(size))]


def outline(text):
    """Distinct "key path: address" lines of a body, without query strings: what repairing the reader needs.
    No other value is kept, and the addresses of the service and of account pictures are left out."""
    lines = {}

    def walk(node, path):
        if isinstance(node, list):
            for item in node:
                walk(item, path + "[]")
        elif isinstance(node, dict):
            for key, value in node.items():
                walk(value, path + "." + (key if re.fullmatch(r"[A-Za-z_]{1,40}", key) else "*"))
        elif isinstance(node, str) and node.startswith(("http://", "https://")):
            try:
                parts = urlsplit(node)
            except ValueError:
                return
            if not re.search(r"(openai|chatgpt|oaiusercontent|oaistatic|gravatar|googleusercontent|auth0)\.com$",
                             parts.hostname or ""):
                lines.setdefault(path, "%s: %s://%s%s" % (path, parts.scheme, parts.hostname, parts.path))
        elif isinstance(node, str) and node[:1] == "{" and node[-1:] == "}":
            try:
                walk(json.loads(node), path + "{json}")
            except ValueError:
                pass

    walk(documents(text), "")
    return list(lines.values())


class Stop(Exception):
    """The run cannot go on; what was collected is kept."""


def announce(site):
    print("%s attend une action dans la fenêtre Chrome : contrôle humain, ou conditions à accepter" % site.name,
          file=sys.stderr, flush=True)


def wait_gate(page, site):
    """Terms of use are the user's to accept: the button is left to them, never clicked here."""
    if not site.gate:
        return
    button = page.get_by_role("button", name=site.gate).first
    try:
        button.wait_for(timeout=4000)
    except Exception:
        return
    announce(site)
    page.bring_to_front()
    try:
        button.wait_for(state="hidden", timeout=HUMAN_LIMIT * 1000)
    except Exception:
        raise Stop("conditions d'utilisation non acceptées")


def wait_box(page, site):
    """The message box, or Stop: the user solves what the site asks of a human, the script never does."""
    for limit in (20, HUMAN_LIMIT):
        try:
            page.locator(BOX).first.wait_for(timeout=limit * 1000)
            return
        except Exception:
            if page.is_closed():
                raise Stop("fenêtre fermée")
            if limit == 20:
                announce(site)
    raise Stop("champ de question introuvable : contrôle humain, connexion demandée ou page modifiée")


def open_chat(page, site):
    """New chat, message box ready."""
    page.goto(site.home, wait_until="domcontentloaded")
    wait_gate(page, site)
    wait_box(page, site)
    page.wait_for_timeout(3000)  # the consent banner and the sign-in panel come late
    for name in (re.compile(r"refuser|reject|decline|uniquement n.cessaires|only necessary", re.I), re.compile(r"^(fermer|close)$", re.I)):
        button = page.get_by_role("button", name=name)
        if button.count() and button.first.is_visible():
            button.first.click()
            page.wait_for_timeout(500)


def wait_answer(page, found):
    """Until the page text has not moved for 8 seconds and `found()`: while it searches, the page is still too.
    Without any search, a still page counts as answered after SILENT_LIMIT."""
    start, last, still = time.time(), None, 0
    page.wait_for_timeout(5000)
    while time.time() - start < ANSWER_LIMIT:
        text = page.locator("body").inner_text()
        still = still + 2 if text == last else 0
        last = text
        if still >= 8 and (time.time() - start >= SILENT_LIMIT or found()):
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


def ask(page, question, signed_in, site):
    """(address, search, bodies) for one question, in a new chat."""
    open_chat(page, site)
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
        wait_gate(page, site)  # some ask for their terms only now
        wait_answer(page, lambda: best(bodies(list(finished)), site.parse)[0])
        seen = bodies(list(finished))
        if signed_in:  # the saved conversation, queries included, only comes on a reload
            finished.clear()
            page.reload(wait_until="domcontentloaded")
            page.wait_for_timeout(8000)
            seen += bodies(list(finished))
    finally:
        page.remove_listener("requestfinished", keep)
    where, found = best(seen, site.parse)
    if not where:
        wait_box(page, site)  # a captcha may have come after the question
    return where, found, seen


def already_read(out, mode):
    """{question: record} of the answers an interrupted run did read, in the same mode."""
    try:
        old = json.loads(out.read_text(encoding="utf-8"))
        return {q["question"]: q for q in old["questions"] if q.get("found_at")} if old["mode"] == mode else {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):  # absent, or not one of our files
        return {}


CHATGPT = SimpleNamespace(name="ChatGPT", home=HOME, parse=parse, gate=None, ask=ask, retry=" Cherche sur le web.")


@contextmanager
def window(signed_in=False):
    """A page in a visible Chrome: a fresh temporary profile, or the signed-in one."""
    if sys.platform == "darwin":  # a sleeping Mac freezes the run; ends with this process
        subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
    from playwright.sync_api import sync_playwright

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, sync_playwright() as p:
        options = {"channel": "chrome", "headless": False, "locale": "fr-FR", "viewport": {"width": 1280, "height": 900}}
        if signed_in:  # the sign-in was made in plain Chrome, with the real keychain
            options["ignore_default_args"] = ["--use-mock-keychain"]
        context = p.chromium.launch_persistent_context(str(PROFILE) if signed_in else tmp, **options)
        try:
            yield context.pages[0] if context.pages else context.new_page()
        finally:
            try:
                context.close()
            except Exception:  # the user closed the window
                pass


def run(questions, out, signed_in, resume=False, site=CHATGPT, opened=window, mode=None):
    """Asks every question to `site` and writes `out` after each one. `opened(signed_in)` gives the page."""
    result = {"engine": site.name, "mode": mode or ("connecté" if signed_in else "sans compte"),
              "observed_at": date.today().isoformat(), "asked": len(questions), "questions": [],
              "error": "relevé non terminé"}

    def save():
        out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")

    kept = already_read(out, result["mode"]) if resume else {}
    result["questions"] = [kept[q] for q in questions if q in kept]
    save()  # an earlier run must not pass for this one
    try:
        if len(kept) < len(questions):
            with opened(signed_in) as page:
                ask_all(page, questions, signed_in, result, save, out, kept, site)
        result["error"] = None
    except Exception as exc:
        result["error"] = (str(exc).splitlines() or [type(exc).__name__])[0][:300]
    save()
    return result


def ask_all(page, questions, signed_in, result, save, out, kept=(), site=CHATGPT):
    records = dict(kept)
    unread = 0  # in a row
    for i, question in enumerate(questions, 1):
        if question in kept:
            continue
        if len(records) > len(kept):
            page.wait_for_timeout(PAUSE * 1000)
        forced = False
        where, found, seen = site.ask(page, question, signed_in, site)
        if not found["read"] and site.retry:  # answered from memory, or unread: ask once more, for a web search
            forced = True
            page.wait_for_timeout(PAUSE * 1000)
            where, found, seen = site.ask(page, question + site.retry, signed_in, site)
        records[question] = dict(question=question, forced=forced, found_at=where, **found)
        result["questions"] = [records[q] for q in questions if q in records]
        save()
        print("%s %d/%d : %s" % (site.name, i, len(questions), "%d recherches, %d pages lues, %d citées" % (
            len(found["queries"]), len(found["read"]), len(found["cited"])) if where else "non relevée"), flush=True)
        unread = 0 if where else unread + 1
        if not where:
            lines = ["# %s\n%s" % (url, "\n".join(outline(text))) for url, text in seen if outline(text)]
            (out.parent / (out.stem + "-inconnu.txt")).write_text("\n\n".join(lines) + "\n", encoding="utf-8")
        if unread == 2:
            raise Stop("deux questions de suite sans réponse lisible : limite atteinte, ou format changé")


def login():
    """Plain Chrome on the script's own profile: the user signs in by hand."""
    exe = chrome(shutil.which)
    if not exe:
        print("Google Chrome introuvable", file=sys.stderr)
        return 1
    PROFILE.mkdir(parents=True, exist_ok=True, mode=0o700)
    print("Connecte-toi à ChatGPT dans la fenêtre, puis quitte ce Chrome (Cmd+Q).", flush=True)
    return subprocess.run([exe, "--user-data-dir=%s" % PROFILE, "--no-first-run", HOME],
                          capture_output=True).returncode


def main(argv=None):
    p = argparse.ArgumentParser(prog="chatgpt.py", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("login")
    a = sub.add_parser("ask")
    a.add_argument("questions", help="text file, one question per line")
    a.add_argument("--out", required=True)
    a.add_argument("--signed-in", action="store_true")
    a.add_argument("--resume", action="store_true")
    args = p.parse_args(argv)
    if args.command == "login":
        return login()
    lines = Path(args.questions).read_text(encoding="utf-8").splitlines()
    questions = list(dict.fromkeys(q.strip() for q in lines if q.strip()))
    if not questions:
        p.error("no question in %s" % args.questions)
    if args.signed_in and not PROFILE.exists():
        p.error("no signed-in profile: run `chatgpt.py login` first")
    result = run(questions, Path(args.out), args.signed_in, args.resume)
    if result["error"]:
        print("arrêt : %s" % result["error"], file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
