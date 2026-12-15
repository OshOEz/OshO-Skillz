#!/usr/bin/env python3
"""Live dashboard of an audit: a small local server whose page follows the audit folder as it fills.

Usage:
  python3 suivi.py <audit-dir> [--no-open]   -> prints the address, opens it in the browser
The progress is read from the audit's own files at each request, never from a file the model writes, so it
cannot say more than what is done. A folder that does not exist yet is accepted. The server listens on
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
STALE = 10 * 60  # an engine file not written for this long, with nobody asked to act, was stopped
RUNNING = "relevé non terminé"  # engines.py / chatgpt.py write it while they ask
CITED = ("page auditée", "domaine", "sous-domaine")
TYPES = {"html": "text/html; charset=utf-8", "json": "application/json; charset=utf-8", "pdf": "application/pdf"}


def _json(path, kind):
    """JSON of `path` if it is whole and of `kind`, else None: a file half written is read at the next turn."""
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, kind) else None


def _lines(path):
    try:
        return [x.strip() for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    except (OSError, ValueError):
        return []


def _mtime(path):
    try:
        return path.stat().st_mtime
    except OSError:
        return None


def _cited(levels):
    """(questions where the site is cited, questions with an answer to judge)."""
    judged = [x for x in levels if x not in (None, "absent")]
    return sum(x in CITED for x in judged), len(judged)


def _page(folder, report):
    facts = _json(folder / "page.json", dict) or {}
    score = _json(folder / "score.json", dict)
    findings = [f for f in _json(folder / "findings.json", list) or [] if isinstance(f, dict)]
    counts = Counter(f.get("severity") for f in findings)
    out = {"url": facts.get("url") or folder.name, "type": facts.get("page_type") or "autre", "note": None,
           "reason": None, "counts": {s: counts[s] for s in SEVERITIES}}
    if score:
        out["state"] = "jugée"
        out["note"] = "Bloquant" if score.get("blocked") else None if score.get("score") is None else str(score["score"])
        out["reason"] = None if out["note"] else "trop de critères non mesurés pour noter"
    elif (folder / "run.json").exists() or unjudged_reason({"page_type": out["type"], "facts": facts}) == "page non jugée":
        out["state"] = "non jugée" if report else "en jugement"
    else:
        out["state"], out["reason"] = "non jugée", unjudged_reason({"page_type": out["type"], "facts": facts})
    return out, findings


def state(audit, now=None):
    """Everything the page shows, deduced from the files of `audit`; never raises on a missing or broken file."""
    audit, now = Path(audit), now or time.time()
    report = _json(audit / "report.json", dict)
    alert = _json(audit / "a-toi.json", dict)
    times = [t for t in map(_mtime, [audit / "urls.txt", audit / "brand.txt", audit / "questions.txt"]) if t]

    pages, recent = [], []
    folders = sorted(p for p in (audit / "pages").glob("*/") if (p / "page.json").exists())
    for folder in folders:
        page, findings = _page(folder, report)
        pages.append(page)
        times.append(_mtime(folder / "page.json") or now)
        when = _mtime(folder / "findings.json") or 0
        recent += [(-when, SEVERITIES.index(f["severity"]), page["url"], f) for f in findings
                   if f.get("severity") in SEVERITIES[:2]]
    seen = {p["url"] for p in pages}
    pages += [{"url": u, "type": None, "state": "à collecter", "note": None, "reason": None, "counts": {}}
              for u in _lines(audit / "urls.txt") if u not in seen]

    questions = _lines(audit / "questions.txt")
    by_name = {e.get("engine"): e for e in (report or {}).get("engines") or [] if isinstance(e, dict)}
    if isinstance((report or {}).get("chatgpt"), dict):
        by_name[report["chatgpt"].get("engine")] = report["chatgpt"]
    engines = []
    for path in [audit / "chatgpt.json"] + sorted((audit / "moteurs").glob("*.json")):
        data = _json(path, dict)
        if data is None:
            continue
        asked = [q for q in data.get("questions") or [] if isinstance(q, dict)]
        error = data.get("error")
        if error is None:
            run = "terminé"
        elif error != RUNNING:
            run = "arrêté"
        elif report or (not alert and now - (_mtime(path) or now) > STALE):
            run = "interrompu"
        else:
            run = "en cours"
        done = by_name.get(data.get("engine"))
        cited = _cited([q.get("cited_level") for q in done.get("questions") or [] if isinstance(q, dict)]) if done else (None, None)
        engines.append({"name": data.get("engine") or path.stem, "mode": data.get("mode"), "asked": len(asked),
                        "total": data.get("asked") or len(asked), "read": sum(bool(q.get("found_at")) for q in asked),
                        "state": run, "error": error if run == "arrêté" else None,
                        "cited": cited[0], "judged": cited[1]})
    claude = _json(audit / "claude.json", list)
    if claude is not None:
        total = max(len(questions), len(claude))
        test = ((report or {}).get("citation_test") or {}).get("questions") if report else None
        cited = _cited([q.get("cited") for q in test if isinstance(q, dict)]) if test else (None, None)
        engines.append({"name": "Claude (recherche web)", "mode": "recherche web", "asked": len(claude),
                        "total": total, "read": len(claude), "error": None, "cited": cited[0], "judged": cited[1],
                        "state": "terminé" if len(claude) >= total else "interrompu" if report else "en cours"})

    pending = [p for p in pages if p["state"] in ("à collecter", "en jugement")]
    runs = {e["state"] for e in engines}
    steps = {
        "pages": "à venir" if not pages else "en cours" if pending and not report
        else "interrompue" if any(p["state"] == "à collecter" for p in pages) else "terminée",
        "moteurs": ("en cours" if questions and not report else "à venir") if not engines
        else "en cours" if "en cours" in runs or alert else "interrompue" if runs & {"interrompu", "arrêté"}
        else "terminée",
        "rapport": "terminée" if (audit / "rapport.html").exists()
        else "en cours" if report or (audit / "editorial.json").exists() else "à venir",
    }
    order = {"en jugement": 0, "jugée": 1, "non jugée": 2, "à collecter": 3}
    return {
        "site": (_lines(audit / "brand.txt") or [""])[0] or (report or {}).get("domain") or audit.name,
        "folder": str(audit), "now": now, "started": min(times) if times else None,
        "finished": _mtime(audit / "rapport.html"),
        "alert": {k: alert.get(k) for k in ("engine", "text", "since")} if alert else None,
        "steps": steps, "score": ((report or {}).get("global") or {}).get("score"),
        "pages": sorted(pages, key=lambda p: order[p["state"]]),
        "questions": len(questions), "engines": engines,
        "findings": [{"page": url, "severity": f["severity"], "title": f.get("title")}
                     for _, _, url, f in sorted(recent, key=lambda x: (x[1], x[0]))[:6]],
        "report": {"html": (audit / "rapport.html").exists(), "pdf": (audit / "rapport.pdf").exists()},
    }


def handler(audit, port, seen):
    hosts = {"127.0.0.1:%d" % port, "localhost:%d" % port}
    files = {"/": PAGE, "/rapport.html": audit / "rapport.html", "/rapport.pdf": audit / "rapport.pdf"}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen[0] = time.monotonic()
            if self.headers.get("Host") not in hosts:  # DNS rebinding: another site's name on our address
                return self.send_error(403)
            path = urlsplit(self.path).path
            if path == "/etat.json":
                body, kind = json.dumps(state(audit), ensure_ascii=False).encode("utf-8"), "json"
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
