#!/usr/bin/env python3
"""Live dashboard of an audit: a small local server whose page follows the audit folder as it fills.

Usage:
  python3 suivi.py <audit-dir> [--no-open]   -> prints the address, opens it in the browser
The progress is read from the audit's own files at each request, never from a file the model writes, so it
cannot say more than what is done; a report older than these files is the one of an earlier run. A folder that does not exist yet is accepted. The server listens on
127.0.0.1 only and stops by itself after 15 minutes without a request. Standard library only.
"""
import argparse
import json
import sys
import time
import webbrowser
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

sys.dont_write_bytecode = True  # nothing written next to the plugin
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from render import SEVERITIES, unjudged_reason  # noqa: E402

PAGE = HERE.parent / "assets" / "suivi.html"
IDLE = 15 * 60
STALE = 10 * 60  # no engine file written for this long, with nobody asked to act: the engines were stopped
ALERT = 240  # the engines wait 180 s for the user: an older a-toi.json was left by a killed run
NO_SEARCH = "aucun outil de recherche web"  # in limites.txt when Claude could not search (test-citation.md)
RUNNING = "relevé non terminé"  # engines.py / chatgpt.py write it while they ask
CITED = ("page auditée", "domaine", "sous-domaine")
TYPES = {"html": "text/html; charset=utf-8", "json": "application/json; charset=utf-8", "pdf": "application/pdf"}


def _json(path, kind):
    """JSON of `path` if it is whole and of `kind`, else None: a file half written is read at the next turn."""
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    return value if isinstance(value, kind) else None


def _dict(value):
    return value if isinstance(value, dict) else {}


def _dicts(value):
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def _text(value):
    return value if isinstance(value, str) and value else None


def _score(value):
    """A score from 0 to 100, else None: JSON also lets NaN, infinity and true through."""
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 100 else None


def _lines(path):
    try:
        return [x.strip() for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    except (OSError, ValueError):
        return []


def _mtime(path):
    try:
        return path.stat().st_mtime
    except OSError:
        return 0


def _cited(levels):
    """(questions where the site is cited, questions with an answer to judge)."""
    judged = [x for x in levels if x not in (None, "absent")]
    return sum(x in CITED for x in judged), len(judged)


def _page(folder, report):
    facts = _json(folder / "page.json", dict) or {}
    score = _json(folder / "score.json", dict)
    findings = [f for f in _dicts(_json(folder / "findings.json", list)) if f.get("severity") in SEVERITIES]
    counts = Counter(f["severity"] for f in findings)
    out = {"url": _text(facts.get("url")) or folder.name, "type": _text(facts.get("page_type")) or "autre", "note": None,
           "reason": None, "counts": {s: counts[s] for s in SEVERITIES}}
    why = unjudged_reason({"page_type": out["type"], "facts": {"errors": _dicts(facts.get("errors")),
                                                               "ssr": _dict(facts.get("ssr"))}})
    judging = (folder / "run.json").exists()
    if score:
        note = _score(score.get("score"))
        out["state"] = "jugée"
        out["note"] = "Bloquant" if score.get("blocked") else None if note is None else str(note)
        out["reason"] = None if out["note"] else "trop de critères non mesurés pour noter"
    elif judging or why == "page non jugée":
        out["state"] = "non jugée" if report else "en jugement" if judging else "à juger"
    else:
        out["state"], out["reason"] = "non jugée", why
    return out, findings


def _alert(path, now):
    alert = _json(path, dict) or {}
    since = alert.get("since")
    if isinstance(since, bool) or not isinstance(since, (int, float)) or not now - ALERT <= since <= now:
        return None
    return {"engine": _text(alert.get("engine")), "text": _text(alert.get("text")), "since": since}


def state(audit, now=None):
    """Everything the page shows, deduced from the files of `audit`; never raises on a missing or broken file."""
    audit, now = Path(audit), now or time.time()
    answers = [audit / "chatgpt.json"] + sorted((audit / "moteurs").glob("*.json"))
    inputs = [audit / "claude.json"] + answers + [
        f for name in ("page", "run", "findings", "score") for f in (audit / "pages").glob("*/%s.json" % name)]
    newest = max(map(_mtime, inputs))

    def fresh(name, than=newest):  # written after everything it is made from, so of this run
        return _mtime(audit / name) >= max(than, 1)

    report = _json(audit / "report.json", dict) if fresh("report.json") else None
    made = max(newest, _mtime(audit / "report.json"))
    html, pdf = fresh("rapport.html", made), fresh("rapport.pdf", made)
    alert = _alert(audit / "a-toi.json", now)
    times = [t for t in map(_mtime, [audit / "urls.txt", audit / "brand.txt", audit / "questions.txt"]) if t]

    pages, recent = [], []
    folders = sorted(p for p in (audit / "pages").glob("*/") if (p / "page.json").exists())
    for folder in folders:
        page, findings = _page(folder, report)
        pages.append(page)
        times.append(_mtime(folder / "page.json") or now)
        when = _mtime(folder / "findings.json")
        recent += [(-when, SEVERITIES.index(f["severity"]), page["url"], f) for f in findings
                   if f["severity"] in SEVERITIES[:2]]
    seen = {p["url"] for p in pages}
    pages += [{"url": u, "type": None, "state": "à collecter", "note": None, "reason": None, "counts": {}}
              for u in _lines(audit / "urls.txt") if u not in seen]

    questions = _lines(audit / "questions.txt")
    result = report or {}
    by_name = {_text(e.get("engine")): e for e in _dicts(result.get("engines")) + [_dict(result.get("chatgpt"))]}
    stopped = not alert and now - max(map(_mtime, answers)) > STALE
    engines = []
    for path in answers:
        data = _json(path, dict)
        if data is None:
            continue
        asked, total = _dicts(data.get("questions")), data.get("asked")
        error = data.get("error")
        if error is None:
            run = "terminé"
        elif error != RUNNING:
            run = "arrêté"
        else:
            run = "interrompu" if report or stopped else "en cours"
        done = by_name.get(_text(data.get("engine")))
        cited = _cited([q.get("cited_level") for q in _dicts(done.get("questions"))]) if done else (None, None)
        engines.append({"name": _text(data.get("engine")) or path.stem, "mode": _text(data.get("mode")), "asked": len(asked),
                        "total": total if type(total) is int and len(asked) <= total < 1000 else len(asked),
                        "read": sum(bool(q.get("found_at")) for q in asked),
                        "state": run, "error": (_text(error) or "raison inconnue") if run == "arrêté" else None,
                        "cited": cited[0], "judged": cited[1]})
    files = len(engines)
    claude = _json(audit / "claude.json", list)
    searched = bool(claude) and len(claude) >= len(questions)
    if claude is not None:
        total = max(len(questions), len(claude))
        test = _dicts(_dict(result.get("citation_test")).get("questions"))
        cited = _cited([q.get("cited") for q in test]) if test else (None, None)
        engines.append({"name": "Claude (recherche web)", "mode": "recherche web", "asked": len(claude),
                        "total": total, "read": len(claude), "error": None, "cited": cited[0], "judged": cited[1],
                        "state": "terminé" if searched else "interrompu" if report else "en cours"})
    # Without a report, nothing says which engines were planned: at least one, and Claude unless it has no search tool.
    complete = report or files and (searched or any(NO_SEARCH in x for x in _lines(audit / "limites.txt")))

    pending = [p for p in pages if p["state"] in ("à collecter", "à juger", "en jugement")]
    runs = {e["state"] for e in engines}
    steps = {
        "pages": "à venir" if not pages else "en cours" if pending and not report
        else "interrompue" if any(p["state"] == "à collecter" for p in pages) else "terminée",
        "moteurs": ("en cours" if questions and not report else "à venir") if not engines
        else "en cours" if "en cours" in runs or alert else "interrompue" if "interrompu" in runs
        else "en cours" if not complete else "interrompue" if "arrêté" in runs else "terminée",
        "rapport": "terminée" if html else "en cours" if report or fresh("editorial.json") else "à venir",
    }
    order = {"en jugement": 0, "à juger": 1, "jugée": 2, "non jugée": 3, "à collecter": 4}
    return {
        "site": (_lines(audit / "brand.txt") or [""])[0] or _text(result.get("domain")) or audit.name,
        "folder": str(audit), "now": now, "started": min(times) if times else None,
        "finished": _mtime(audit / "rapport.html") if html else None,
        "alert": alert, "steps": steps, "score": _score(_dict(result.get("global")).get("score")),
        "pages": sorted(pages, key=lambda p: order[p["state"]]),
        "questions": len(questions), "engines": engines,
        "findings": [{"page": url, "severity": f["severity"], "title": _text(f.get("title"))}
                     for _, _, url, f in sorted(recent, key=lambda x: (x[1], x[0]))[:6]],
        "report": {"html": html, "pdf": pdf},
    }


def handler(audit, port, seen):
    hosts = {"127.0.0.1:%d" % port, "localhost:%d" % port}
    files = {"/": PAGE, "/rapport.html": audit / "rapport.html", "/rapport.pdf": audit / "rapport.pdf"}
    good = {}  # the last state that could be read

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen[0] = time.monotonic()
            if self.headers.get("Host") not in hosts:  # DNS rebinding: another site's name on our address
                return self.send_error(403)
            path = urlsplit(self.path).path
            if path == "/etat.json":
                try:
                    good.update(state(audit))
                except Exception as exc:  # a file nobody foresaw must not take the dashboard down
                    print("état illisible : %r" % exc, file=sys.stderr, flush=True)
                    if not good:
                        return self.send_error(500)
                body, kind = json.dumps(dict(good, now=time.time())).encode("utf-8"), "json"
            elif path in files and files[path].is_file():
                body, kind = files[path].read_bytes(), files[path].suffix[1:] or "html"
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", TYPES[kind])
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return Handler


def serve(audit, idle=IDLE, show=print):
    """Serves until `idle` seconds pass without a request; `show` gets the address once listening."""
    seen = [time.monotonic()]
    server = ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    port = server.server_address[1]
    server.RequestHandlerClass = handler(Path(audit), port, seen)
    server.daemon_threads = True
    server.timeout = min(idle, 2)
    show("http://127.0.0.1:%d" % port)
    with server:
        while time.monotonic() - seen[0] < idle:
            server.handle_request()


def main(argv=None):
    p = argparse.ArgumentParser(prog="suivi.py", description=__doc__.splitlines()[0])
    p.add_argument("audit_dir", metavar="audit-dir")
    p.add_argument("--no-open", action="store_true", help="print the address without opening the browser")
    args = p.parse_args(argv)

    def show(url):
        print("Tableau de bord : %s" % url, flush=True)
        if not args.no_open:
            webbrowser.open(url)

    serve(Path(args.audit_dir).resolve(), show=show)
    print("Tableau de bord arrêté : 15 minutes sans visite.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
