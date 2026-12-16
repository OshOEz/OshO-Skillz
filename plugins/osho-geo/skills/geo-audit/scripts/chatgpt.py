#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["playwright>=1.40"]
# ///
"""Asks ChatGPT each question in a visible Chrome and records what it searched, read and cited.

Usage:
  uv run chatgpt.py ask <questions.txt> --out <chatgpt.json> [--signed-in] [--resume]
  uv run chatgpt.py login        opens Chrome on the script's own profile; sign in there, then close the window

Signed out (default): a fresh temporary profile per question, no account, each window closed before the next
opens; gives the pages read and cited. Signed in keeps one window open for every question.
--resume: keeps the answers already read in <chatgpt.json> and asks the other questions.
--signed-in: uses the profile of `login`; also gives the search queries, which only that mode returns.
The network address is never relied on: every response is read and the one that holds the search is kept.
When none is recognised, <out>-inconnu.txt lists the key paths that hold web addresses, and nothing else of the
responses: they carry tokens and account data. A question left unread has three empty lists and "found_at" null.
A captcha or a sign-in wall is never worked around: the window waits for the user, then the script stops. It also
stops after ten unread questions in a row. "error" is null only when every question was asked.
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
UNREAD_LIMIT = 10  # consecutive unreadable questions before giving up; each starts a fresh private window anyway
# A site that stops answering without an account. The user may sign in.
WALL = re.compile(r"(connectez-vous|inscrivez-vous|sign in|sign up|log in)( (ou|or) [^.]{3,30})? (pour|to) (continu|l.envoyer|send)", re.I)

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


NO_CHROME = "Google Chrome ou Playwright indisponible"


class Stop(Exception):
    """The run cannot go on; what was collected is kept."""


# The functions below that `yield` give back a number of seconds to wait: `drive` runs several of them side by
# side, one per tab, so that a slow answer or a human check in one tab does not hold the others.

class Desk:
    """One tab at a time in front of the user: the next one comes when the first is settled. `path`: a-toi.json,
    which says so to the dashboard while it lasts."""
    def __init__(self, path=None):
        self.front, self.path = None, path
        if path:
            path.unlink(missing_ok=True)  # left by a run that was killed

    def call(self, page, site):
        if self.front is None:
            self.front = page
            text = "%s attend une action dans la fenêtre Chrome : contrôle humain, ou conditions à accepter" % site.name
            print(text, file=sys.stderr, flush=True)
            if self.path:
                self.path.write_text(json.dumps({"engine": site.name, "text": text, "since": int(time.time())},
                                                ensure_ascii=False), encoding="utf-8")
            page.bring_to_front()
            if sys.platform == "darwin":  # the names come from this file, never from a page
                subprocess.Popen(["osascript", "-e", 'display notification "%s" with title "Audit GEO"' % text])
        return self.front is page

    def release(self, page):
        if self.front is page:
            self.front = None
            if self.path:
                self.path.unlink(missing_ok=True)


def visible(locator):
    try:
        return locator.first.is_visible()
    except Exception:
        return False


def around(button):
    """The text a button is about: its dialog's, else that of its nearest ancestor that says something."""
    try:
        return button.first.evaluate("""e => { let p = e.closest('dialog, [role=dialog], [aria-modal=true]');
            if (p) return (p.innerText || '').slice(0, 3000);
            p = e; while (p.parentElement && p.parentElement !== document.body
            && (p.innerText || '').length < 60) p = p.parentElement; return (p.innerText || '').slice(0, 3000); }""")
    except Exception:
        return ""


def at_gate(page, site):
    """Terms of use and sign-in are the user's to settle: their buttons are left to them, never clicked here."""
    if WALL.search(page.locator("body").inner_text()):
        return True
    if not site.gate:
        return False
    button = page.get_by_role("button", name=site.gate)
    return visible(button) and bool(re.search(r"conditions|terms|confidentialit|privacy", around(button), re.I))


TERMS = re.compile(r"conditions|terms|confidentialit|privacy|j.accepte|vous acceptez|you (accept|agree)|i agree", re.I)


def refuse_cookies(page, beside_terms=False):
    """Clicks the refusal of a cookie banner, and only there: what else a panel asks is the user's to answer.
    `beside_terms`: for a banner known to mention its terms of use next to the cookies."""
    button = page.get_by_role("button", name=re.compile(
        r"refuser|reject|decline|uniquement n.cessaires|only necessary|nécessaires uniquement", re.I))
    if not visible(button):
        return False
    text, name = around(button), button.first.inner_text()
    if not re.search(r"cookie", text, re.I):
        return False
    if TERMS.search(text) and not beside_terms and not re.search(r"cookie", name, re.I):
        return False
    button.first.click(timeout=5000)
    return True


def person(page, site, desk, ready, stuck):
    """Until `ready()`. After 20 seconds, or at once if `stuck()`, the tab is handed to the user, who solves what
    the site asks of a human; the script never does."""
    start, shown = time.time(), None
    try:
        while page.is_closed() or not ready():
            if page.is_closed():
                raise Stop("onglet fermé")
            if (stuck() or time.time() - start > 20) and desk.call(page, site):
                shown = shown or time.time()
                if time.time() - shown > HUMAN_LIMIT:
                    raise Stop("sans réponse de l'utilisateur : contrôle humain, conditions ou connexion demandée, "
                               "ou page modifiée")
            yield 1
    finally:
        desk.release(page)


def settled(page, site, desk):
    """The message box is there and nothing is in front of it."""
    yield from person(page, site, desk, lambda: not at_gate(page, site) and visible(page.locator(BOX)),
                      lambda: at_gate(page, site))


def open_chat(page, site, desk):
    """New chat in the same tab, message box ready."""
    page.goto(site.home, wait_until="domcontentloaded")
    yield from settled(page, site, desk)
    yield 3  # the consent banner, the terms and the sign-in panel come late
    if refuse_cookies(page):
        yield 0.5
    close = page.get_by_role("button", name=re.compile(r"^(fermer|close)$", re.I))
    if visible(close) and not TERMS.search(around(close)):  # the sign-in panel
        close.first.click(timeout=5000)
        yield 0.5
    yield from settled(page, site, desk)


def wait_answer(page, found, site, desk):
    """Until the page text has not moved for 8 seconds and `found()`: while it searches, the page is still too.
    Without any search, a still page counts as answered after SILENT_LIMIT."""
    yield 4
    start, last, still = time.time(), None, 0
    while time.time() - start < ANSWER_LIMIT:
        # Some ask for their terms, or to sign in, only after a question. An answer already there is kept.
        if at_gate(page, site) and not found():
            yield from person(page, site, desk, lambda: not at_gate(page, site), lambda: True)
            start, still = time.time(), 0
        text = page.locator("body").inner_text()
        still = still + 2 if text == last else 0
        last = text
        if still >= 8 and (time.time() - start >= SILENT_LIMIT or found()):
            return
        yield 2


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


PANEL = "dialog[open], [role=dialog], [aria-modal=true]"
IN_A_FIELD = """() => { const e = document.activeElement;  // the message box, not a panel's e-mail field or button
  return !!e && !e.closest('%s') && (e.isContentEditable || e.matches('textarea, input[type=text], [role=textbox]')); }""" % PANEL


def ask(page, question, signed_in, site, desk):
    """Returns (address, search, bodies) for one question, in a new chat."""
    finished = []

    def keep(request):
        if request.resource_type in ("fetch", "xhr", "eventsource"):
            finished.append(request)

    page.on("requestfinished", keep)
    try:
        for _ in range(3):
            yield from open_chat(page, site, desk)
            finished.clear()
            page.locator(BOX).first.click(timeout=5000)
            yield 0.5  # some swap their field for another one on the first click
            if not page.evaluate(IN_A_FIELD):
                continue
            page.keyboard.insert_text(question)
            yield 0.5
            if page.evaluate(IN_A_FIELD):
                page.keyboard.press("Enter")
                break
        else:  # something keeps the focus: Enter would press its button. If it is a panel, the user settles it
            yield from person(page, site, desk, lambda: not visible(page.locator(PANEL)), lambda: True)
            return None, {"queries": [], "read": [], "cited": []}, []
        yield from wait_answer(page, lambda: best(bodies(list(finished)), site.parse)[0], site, desk)
        seen = bodies(list(finished))
        if signed_in:  # the saved conversation, queries included, only comes on a reload
            finished.clear()
            page.reload(wait_until="domcontentloaded")
            yield 8
            seen += bodies(list(finished))
    finally:
        page.remove_listener("requestfinished", keep)
    where, found = best(seen, site.parse)
    if not where:
        yield from settled(page, site, desk)  # a captcha may have come after the question
    return where, found, seen


def already_read(out, mode):
    """{question: record} of the answers an interrupted run did read, in the same mode."""
    try:
        old = json.loads(out.read_text(encoding="utf-8"))
        return {q["question"]: q for q in old["questions"] if q.get("found_at")} if old["mode"] == mode else {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):  # absent, or not one of our files
        return {}


CHATGPT = SimpleNamespace(name="ChatGPT", home=HOME, parse=parse, gate=None, ask=ask, retry=" Cherche sur le web.",
                          fresh=True)  # signed out: a new private window per question


@contextmanager
def window(signed_in=False):
    """A visible Chrome: a fresh temporary profile, or the signed-in one. Gives the function that opens a tab."""
    if sys.platform == "darwin":  # a sleeping Mac freezes the run; ends with this process
        subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
    from playwright.sync_api import sync_playwright

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, sync_playwright() as p:
        options = {"channel": "chrome", "headless": False, "locale": "fr-FR", "viewport": {"width": 1280, "height": 900}}
        if signed_in:  # the sign-in was made in plain Chrome, with the real keychain
            options["ignore_default_args"] = ["--use-mock-keychain"]
        context = p.chromium.launch_persistent_context(str(PROFILE) if signed_in else tmp, **options)
        blank = list(context.pages)
        try:
            yield lambda: blank.pop() if blank else context.new_page()
        finally:
            try:
                context.close()
            except Exception:  # the user closed the window
                pass


def drive(tasks, pages=()):
    """Runs the generators side by side until all are done. Waiting goes through a live tab, which keeps the
    events of all of them coming."""
    due = {task: 0.0 for task in tasks}
    while due:
        task = min(due, key=due.get)
        wait = due[task] - time.time()
        if wait > 0:
            alive = next((p for p in pages if not p.is_closed()), None)
            try:
                alive.wait_for_timeout(wait * 1000) if alive else time.sleep(wait)
            except Exception:  # that tab was closed meanwhile
                time.sleep(0.2)
            continue
        try:
            due[task] = time.time() + next(task)
        except StopIteration:
            del due[task]


def collect(page, questions, out, site, desk, signed_in=False, resume=False, mode=None, failed=None, errors=None,
            window=None, pages=None):
    """Asks every question to `site` in the tab `page` and writes `out` after each one. Never raises: the reason
    of a stop goes into "error", and into `errors[out]`. `failed`: why nothing can be asked at all. `window`: a
    fresh private window per question (then `page` is None); `pages` is the live list `drive` watches."""
    errors = {} if errors is None else errors
    result = {"engine": site.name, "mode": mode or ("connecté" if signed_in else "sans compte"),
              "observed_at": date.today().isoformat(), "asked": len(questions), "questions": [],
              "error": "relevé non terminé"}

    def save():
        out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")

    kept = already_read(out, result["mode"]) if resume else {}
    other = next((m for m in ("sans compte", "connecté", "API", "OpenRouter") if resume and m != result["mode"] and already_read(out, m)), None)
    if other:  # never erase, nor mark, answers the user asked to keep
        errors[out] = "déjà relevé en mode « %s », laissé tel quel : relancer sans --resume pour tout reprendre en mode « %s »" % (
            other, result["mode"])
        print("%s : %s" % (site.name, errors[out]), flush=True)
        return
    result["questions"] = [kept[q] for q in questions if q in kept]
    save()  # an earlier run must not pass for this one
    try:
        if failed:
            raise Stop(failed)
        yield from ask_all(page, questions, signed_in, result, save, out, kept, site, desk, window, pages)
        result["error"] = None
    except Stop as exc:
        result["error"] = str(exc)[:300]
    except Exception as exc:  # this text reaches the client's report
        closed = page is not None and page.is_closed()
        result["error"] = "onglet fermé" if closed else "page modifiée ou trop lente (%s)" % type(exc).__name__
        print("%s : %s" % (site.name, (str(exc).splitlines() or [""])[0][:300]), file=sys.stderr, flush=True)
    save()
    errors[out] = result["error"]
    print("%s : %s" % (site.name, result["error"] or "complet"), flush=True)


def ask_one(page, question, signed_in, site, desk):
    """One question in a ready tab: asks, and asks once more for a web search when the answer held no source.
    Returns (record, bodies seen, address or None)."""
    forced = False
    where, found, seen = yield from site.ask(page, question, signed_in, site, desk)
    if not found["read"] and site.retry:  # answered from memory, or unread: ask once more, for a web search
        forced = True
        yield PAUSE
        where, found, seen = yield from site.ask(page, question + site.retry, signed_in, site, desk)
    return dict(question=question, forced=forced, found_at=where, **found), seen, where


def ask_all(page, questions, signed_in, result, save, out, kept, site, desk, window=None, pages=None):
    """Asks every question not already kept. With `window` (a context manager giving a tab factory), each question
    gets a fresh private window, opened and closed around it; `pages` is the live list `drive` watches, kept in
    step. Without `window`, every question is asked in the tab `page`."""
    records = dict(kept)
    unread = 0  # in a row
    for i, question in enumerate(questions, 1):
        if question in kept:
            continue
        if window is None and len(records) > len(kept):  # fresh: opening a new window is the pause between questions
            yield PAUSE
        if window is not None:  # a fresh private window per question, closed as soon as it is answered
            try:
                manager = window()
                tab = manager.__enter__()
            except Exception:
                raise Stop(NO_CHROME)  # Chrome or Playwright could not start
            page = tab()
            pages.append(page)
            try:
                record, seen, where = yield from ask_one(page, question, signed_in, site, desk)
            finally:
                pages.remove(page)
                try:
                    manager.__exit__(None, None, None)
                except Exception:  # the user closed the window
                    pass
        else:
            record, seen, where = yield from ask_one(page, question, signed_in, site, desk)
        records[question] = record
        result["questions"] = [records[q] for q in questions if q in records]
        save()
        print("%s %d/%d : %s" % (site.name, i, len(questions), "%d recherches, %d pages lues, %d citées" % (
            len(record["queries"]), len(record["read"]), len(record["cited"])) if where else "non relevée"), flush=True)
        unread = 0 if where else unread + 1
        if not where:
            lines = ["# %s\n%s" % (url, "\n".join(outline(text))) for url, text in seen if outline(text)]
            (out.parent / (out.stem + "-inconnu.txt")).write_text("\n\n".join(lines) + "\n", encoding="utf-8")
        if unread == UNREAD_LIMIT:
            raise Stop("%d questions de suite sans réponse lisible : limite atteinte, ou format changé" % UNREAD_LIMIT)


def run(questions, out, signed_in, resume=False):
    """ChatGPT alone. Signed out: a fresh private window per question, opened inside collect. Signed in: its own
    window kept open, so the account is not asked to sign in again. Returns the reason of a stop, or None."""
    errors, desk = {}, Desk(out.parent / "a-toi.json")
    if not signed_in:
        pages = []
        drive([collect(None, questions, out, CHATGPT, desk, False, resume, errors=errors,
                       window=lambda: window(False), pages=pages)], pages)
        return errors[out]
    started = False
    try:
        with window(True) as tab:
            page, started = tab(), True
            drive([collect(page, questions, out, CHATGPT, desk, True, resume, errors=errors)], [page])
    except Exception as exc:
        if started:
            raise
        print(str(exc).splitlines()[0][:300], file=sys.stderr)
        drive([collect(None, questions, out, CHATGPT, desk, True, resume, failed=NO_CHROME, errors=errors)])
    return errors[out]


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
    return 1 if run(questions, Path(args.out), args.signed_in, args.resume) else 0


if __name__ == "__main__":
    sys.exit(main())
