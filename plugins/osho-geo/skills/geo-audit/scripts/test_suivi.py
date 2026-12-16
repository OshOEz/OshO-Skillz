"""Checks the live dashboard: the state read from an audit folder at each moment, and the server's routes."""
import json
import os
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import suivi  # noqa: E402

SCORE = {"score": 62, "blocked": False, "capped": False}
FINDINGS = [{"id": "O02", "severity": "élevé", "title": "Aucun résumé en tête de page"},
            {"id": "C01", "severity": "critique", "title": "Question principale sans réponse"},
            {"id": "T03", "severity": "faible", "title": "Date absente"}]


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False), encoding="utf-8")


def engine(name, questions, error, asked=3):
    return {"engine": name, "mode": "sans compte", "asked": asked, "error": error,
            "questions": [{"question": q, "found_at": "https://moteur.example/", "cited": []} for q in questions]}


def midway(tmp):
    """Three URLs: one judged, one being judged (its score half written), one not collected yet; ChatGPT waits."""
    a = Path(tmp)
    write(a / "brand.txt", "Atelier Exemple\n")
    write(a / "urls.txt", "https://exemple.fr/\nhttps://exemple.fr/services\nhttps://exemple.fr/contact\n")
    write(a / "pages" / "a" / "page.json", {"url": "https://exemple.fr/", "page_type": "accueil", "errors": []})
    write(a / "pages" / "a" / "score.json", SCORE)
    write(a / "pages" / "a" / "findings.json", FINDINGS)
    write(a / "pages" / "b" / "page.json", {"url": "https://exemple.fr/services", "page_type": "service", "errors": []})
    write(a / "pages" / "b" / "run.json", {"items": []})
    write(a / "pages" / "b" / "score.json", '{"score": 4')
    write(a / "questions.txt", "un\ndeux\ntrois\n")
    write(a / "chatgpt.json", engine("ChatGPT", ["un"], "relevé non terminé"))
    write(a / "a-toi.json", {"engine": "ChatGPT", "text": "Résous le test anti-robot.", "since": int(time.time())})
    return a


def test_empty_folder():
    with tempfile.TemporaryDirectory() as tmp:
        s = suivi.state(Path(tmp, "pas-encore"))
        assert s["steps"] == {"pages": "à venir", "moteurs": "à venir", "rapport": "à venir"}, s["steps"]
        assert s["pages"] == [] and s["engines"] == [] and s["alert"] is None and s["score"] is None


def test_midway():
    with tempfile.TemporaryDirectory() as tmp:
        s = suivi.state(midway(tmp))
        assert s["site"] == "Atelier Exemple"
        assert s["steps"] == {"pages": "en cours", "moteurs": "en cours", "rapport": "à venir"}, s["steps"]
        pages = {p["url"]: p for p in s["pages"]}
        assert pages["https://exemple.fr/"]["state"] == "jugée" and pages["https://exemple.fr/"]["note"] == "62"
        assert pages["https://exemple.fr/"]["counts"] == {"critique": 1, "élevé": 1, "moyen": 0, "faible": 1}
        assert pages["https://exemple.fr/services"]["state"] == "en jugement"  # half-written score ignored
        assert pages["https://exemple.fr/contact"]["state"] == "à collecter"
        assert s["alert"]["engine"] == "ChatGPT" and s["alert"]["text"] == "Résous le test anti-robot."
        chat = s["engines"][0]
        assert (chat["name"], chat["asked"], chat["total"], chat["state"]) == ("ChatGPT", 1, 3, "en cours"), chat
        assert [f["severity"] for f in s["findings"]] == ["critique", "élevé"]


def test_stale_engine_is_interrupted():
    with tempfile.TemporaryDirectory() as tmp:
        a = midway(tmp)
        (a / "a-toi.json").unlink()
        old = time.time() - 3600
        os.utime(a / "chatgpt.json", (old, old))
        s = suivi.state(a)
        assert s["engines"][0]["state"] == "interrompu" and s["steps"]["moteurs"] == "interrompue", s


def test_finished():
    with tempfile.TemporaryDirectory() as tmp:
        a = midway(tmp)
        (a / "a-toi.json").unlink()
        write(a / "pages" / "b" / "score.json", {"score": None, "blocked": True, "vetoes": ["C01", "T04"]})
        write(a / "pages" / "c" / "page.json", {"url": "https://exemple.fr/contact", "page_type": "contact", "errors": []})
        write(a / "chatgpt.json", engine("ChatGPT", ["un", "deux", "trois"], None))
        write(a / "moteurs" / "meta.json", engine("Meta AI", ["un", "deux"], "deux questions de suite sans réponse"))
        write(a / "claude.json", [{"question": q, "sources": []} for q in ("un", "deux", "trois")])
        levels = ["page auditée", "non", None]
        write(a / "report.json", {
            "global": {"score": 58},
            "chatgpt": {"engine": "ChatGPT", "questions": [{"cited_level": x} for x in levels]},
            "engines": [{"engine": "Meta AI", "questions": [{"cited_level": "non"}, {"cited_level": "domaine"}]}],
            "citation_test": {"questions": [{"cited": "non"}] * 3}})
        write(a / "rapport.html", "<!DOCTYPE html>")
        s = suivi.state(a)
        assert s["steps"] == {"pages": "terminée", "moteurs": "interrompue", "rapport": "terminée"}, s["steps"]
        assert s["score"] == 58 and s["report"] == {"html": True, "pdf": False} and s["finished"]
        pages = {p["url"]: p for p in s["pages"]}
        assert pages["https://exemple.fr/services"]["note"] == "Bloquant"
        assert pages["https://exemple.fr/contact"]["reason"] == "type de page hors grille"
        names = {e["name"]: e for e in s["engines"]}
        assert (names["ChatGPT"]["cited"], names["ChatGPT"]["judged"]) == (1, 2)
        assert names["Meta AI"]["state"] == "arrêté" and names["Meta AI"]["cited"] == 1
        assert names["Claude (recherche web)"]["asked"] == 3 and names["Claude (recherche web)"]["cited"] == 0


def finished(tmp):
    """A whole audit, every file older than now: inputs, then editorial.json, report.json and rapport.* in this order."""
    a = midway(tmp)
    (a / "a-toi.json").unlink()
    write(a / "pages" / "b" / "score.json", SCORE)
    write(a / "pages" / "c" / "page.json", {"url": "https://exemple.fr/contact", "page_type": "contact", "errors": []})
    write(a / "chatgpt.json", engine("ChatGPT", ["un", "deux", "trois"], None))
    write(a / "claude.json", [{"question": q, "sources": []} for q in ("un", "deux", "trois")])
    old = time.time() - 7200
    for path in a.rglob("*"):
        os.utime(path, (old, old))
    for i, name in enumerate(("editorial.json", "report.json", "rapport.html", "rapport.pdf"), 1):
        write(a / name, {"global": {"score": 58}})
        os.utime(a / name, (old + i, old + i))
    return a


DONE = {"pages": "terminée", "moteurs": "terminée", "rapport": "terminée"}


def test_rerun_ignores_the_old_report():
    with tempfile.TemporaryDirectory() as tmp:
        a = finished(tmp)
        s = suivi.state(a)
        assert s["steps"] == DONE and s["score"] == 58 and s["finished"] and s["report"] == {"html": True, "pdf": True}, s
        # page b is judged again
        (a / "pages" / "b" / "score.json").unlink()
        write(a / "pages" / "b" / "run.json", {"items": []})
        s = suivi.state(a)
        assert s["steps"] == {"pages": "en cours", "moteurs": "terminée", "rapport": "à venir"}, s["steps"]
        assert s["score"] is None and s["finished"] is None and s["report"] == {"html": False, "pdf": False}
        assert {p["url"]: p["state"] for p in s["pages"]}["https://exemple.fr/services"] == "en jugement"
    with tempfile.TemporaryDirectory() as tmp:
        a = finished(tmp)
        write(a / "chatgpt.json", engine("ChatGPT", ["un"], "relevé non terminé"))  # --resume
        s = suivi.state(a)
        assert s["engines"][0]["state"] == "en cours" and s["steps"]["moteurs"] == "en cours" and s["score"] is None, s
    with tempfile.TemporaryDirectory() as tmp:
        a = finished(tmp)
        write(a / "report.json", {"global": {"score": 60}})  # assembled again, not rendered yet
        s = suivi.state(a)
        assert s["score"] == 60 and s["steps"]["rapport"] == "en cours" and not s["report"]["html"], s


OURS, OTHER = [{"url": "https://exemple.fr/prix", "title": "Prix"}], [{"url": "https://autre.example/", "title": "Autre"}]


def answered(name, cited, error="relevé non terminé", asked=3):
    """An engine's file with one answer per item of `cited` (its sources; None: an answer that could not be read)."""
    data = engine(name, ["question %d" % i for i in range(len(cited))], error, asked)
    for q, sources in zip(data["questions"], cited):
        q["cited"] = sources or []
    return data


def test_live_score_and_citations():
    """Before the report, the figures are the ones assemble.py will put in it."""
    with tempfile.TemporaryDirectory() as tmp:
        a = midway(tmp)
        write(a / "domain.json", {"domain": "exemple.fr"})
        write(a / "chatgpt.json", answered("ChatGPT", [OURS, OTHER, None]))
        write(a / "claude.json", [{"question": "un", "sources": ["https://www.exemple.fr/"]}, {"question": "deux", "sources": []}])
        s = suivi.state(a)
        assert s["score"] is None and s["mean"] == {"score": 62, "pages": 1}, s["mean"]
        chat, claude = s["engines"]
        assert [m["level"] for m in chat["marks"]] == ["cité", "non cité", "non relevé"], chat["marks"]
        assert (chat["cited"], chat["judged"]) == (1, 2) and chat["marks"][0]["question"] == "question 0"
        assert [m["level"] for m in claude["marks"]] == ["cité", "non cité"] and claude["cited"] == 1


def test_domain_from_the_folder_name():
    with tempfile.TemporaryDirectory() as tmp:
        a = midway(Path(tmp, "audit-exemple.fr-2026-12-08"))
        write(a / "chatgpt.json", answered("ChatGPT", [OURS]))
        assert suivi.state(a)["engines"][0]["cited"] == 1


def texts(events):
    return [e["text"] for e in events]


def test_stream_follows_the_files():
    with tempfile.TemporaryDirectory() as tmp:
        a = midway(tmp)
        write(a / "domain.json", {"domain": "exemple.fr"})
        write(a / "chatgpt.json", answered("ChatGPT", [OURS, OTHER]))
        journal = suivi.Journal()
        first = journal.add(suivi.state(a))
        assert "ChatGPT : 2 réponses relevées, 1 cite le site" in texts(first), texts(first)  # no time per question: one line
        assert "Page notée 62/100, 1 constat critique, 1 élevé" in texts(first), texts(first)
        assert sum(t == "Page lue" for t in texts(first)) == 2
        assert "Question principale sans réponse" in texts(first) and "Aucun résumé en tête de page" not in texts(first)
        assert all(x["at"] >= y["at"] for x, y in zip(first, first[1:])), "latest first"
        assert journal.add(suivi.state(a)) == first, "nothing new, nothing added"
        write(a / "chatgpt.json", '{"engine": "Chat')  # read while it is written
        assert journal.add(suivi.state(a)) == first
        write(a / "chatgpt.json", answered("ChatGPT", [OURS, OTHER, OURS], None))
        os.utime(a / "chatgpt.json", (time.time() + 5,) * 2)
        now = journal.add(suivi.state(a))
        assert len(now) == len(first) + 1 and now[0]["text"] == "ChatGPT cite le site" and now[0]["ref"] == "question 2", now[0]


def test_stream_of_a_finished_audit():
    with tempfile.TemporaryDirectory() as tmp:
        events = suivi.Journal().add(suivi.state(finished(tmp)))
        assert events[0]["text"] == "Rapport prêt, en HTML et en PDF", texts(events)
        assert len(texts(events)) == len(set((e["text"], e["ref"]) for e in events)) < 12, texts(events)


def test_skin_is_added_when_installed():
    before = suivi.SKIN
    with tempfile.TemporaryDirectory() as tmp:
        try:
            suivi.SKIN = Path(tmp, "suivi.css")
            assert suivi.page() == suivi.PAGE.read_bytes()
            write(suivi.SKIN, ":root { --accent: #123456; }")
            body = suivi.page().decode("utf-8")
            assert body.index("--accent: #123456") > body.index("</style>") and body.index("--accent: #123456") < body.index("</head>")
        finally:
            suivi.SKIN = before


def test_waiting_engine_is_not_interrupted():
    """With --resume, an engine waits for its tab while another one is at work."""
    with tempfile.TemporaryDirectory() as tmp:
        a = midway(tmp)
        (a / "a-toi.json").unlink()
        write(a / "moteurs" / "google-ia.json", engine("Google, Mode IA", ["un"], "relevé non terminé"))
        old = time.time() - 3600
        os.utime(a / "moteurs" / "google-ia.json", (old, old))
        assert {e["state"] for e in suivi.state(a)["engines"]} == {"en cours"}


def test_engines_step_waits_for_claude_and_for_an_engine():
    claude = [{"question": q, "sources": []} for q in ("un", "deux", "trois")]
    cases = (  # ChatGPT's file is there, claude.json, limites.txt, expected
        (True, None, "", "en cours"),
        (False, claude, "", "en cours"),
        (True, claude[:2], "", "en cours"),
        (True, claude, "", "terminée"),
        (True, None, "Test de citation non mesuré : aucun outil de recherche web disponible.\n", "terminée"),
        (True, None, "Audit sur un échantillon de 3 pages.\n", "en cours"))
    for chat, answers, limits, expected in cases:
        with tempfile.TemporaryDirectory() as tmp:
            a = midway(tmp)
            (a / "a-toi.json").unlink()
            (a / "chatgpt.json").unlink()
            if chat:
                write(a / "chatgpt.json", engine("ChatGPT", ["un", "deux", "trois"], None))
            if answers:
                write(a / "claude.json", answers)
            write(a / "limites.txt", limits)
            got = suivi.state(a)["steps"]["moteurs"]
            assert got == expected, (chat, answers, limits, got)


def test_leftover_alert_is_ignored():
    now = time.time()
    with tempfile.TemporaryDirectory() as tmp:
        a = midway(tmp)
        for since, shown in ((now - 100, True), (now - 241, False), (now + 60, False), ("hier", False), (None, False),
                             (True, False), (float("nan"), False), ([1], False)):
            write(a / "a-toi.json", {"engine": "ChatGPT", "text": "Résous.", "since": since})
            assert bool(suivi.state(a, now)["alert"]) == shown, since


def test_collected_page_is_to_judge():
    with tempfile.TemporaryDirectory() as tmp:
        a = midway(tmp)
        (a / "pages" / "b" / "run.json").unlink()
        s = suivi.state(a)
        assert {p["url"]: p["state"] for p in s["pages"]}["https://exemple.fr/services"] == "à juger"
        assert s["steps"]["pages"] == "en cours"


def test_odd_scores_are_no_score():
    for odd in (float("nan"), float("inf"), float("-inf"), True, "62", [62], 10 ** 400):
        with tempfile.TemporaryDirectory() as tmp:
            a = finished(tmp)
            write(a / "pages" / "a" / "score.json", {"score": odd})
            write(a / "report.json", {"global": {"score": odd}})
            s = suivi.state(a)
            page = {p["url"]: p for p in s["pages"]}["https://exemple.fr/"]
            assert page["note"] is None and page["reason"] and s["score"] is None, (odd, page, s["score"])
            json.dumps(s, allow_nan=False)


def test_odd_types_never_raise():
    """Every value of every file read, replaced in turn by each JSON type."""
    odd = (None, True, 3, 10 ** 400, float("nan"), "x", "\ud800", [], ["x"], [[1]], {}, {"x": [1]})

    def spots(value, way=()):
        yield way
        for key, child in value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ():
            yield from spots(child, way + (key,))

    def swapped(value, way, new):
        if not way:
            return new
        copy = value.copy()
        copy[way[0]] = swapped(value[way[0]], way[1:], new)
        return copy

    level = {"engine": "ChatGPT", "questions": [{"cited_level": "domaine"}]}
    files = {
        "pages/b/page.json": {"url": "https://exemple.fr/services", "page_type": "service",
                              "errors": [{"step": "onpage", "message": "x"}], "ssr": {"hint": "server"}},
        "pages/a/score.json": SCORE, "pages/a/findings.json": FINDINGS,
        "chatgpt.json": engine("ChatGPT", ["un"], "relevé non terminé"),
        "claude.json": [{"question": "un", "sources": []}],
        "a-toi.json": {"engine": "ChatGPT", "text": "Résous.", "since": int(time.time())},
        "report.json": {"domain": "exemple.fr", "global": {"score": 58}, "chatgpt": level, "engines": [level],
                        "citation_test": {"questions": [{"cited": "non"}]}}}
    with tempfile.TemporaryDirectory() as tmp:
        a = finished(tmp)
        (a / "brand.txt").unlink()  # the name then comes from report.json
        (a / "pages" / "b" / "run.json").unlink()
        (a / "pages" / "b" / "score.json").unlink()
        for name, good in files.items():
            before = (a / name).read_text(encoding="utf-8") if (a / name).exists() else None
            for way in spots(good):
                for new in odd:
                    write(a / name, json.dumps(swapped(good, way, new)))
                    write(a / "report.json", files["report.json"] if name != "report.json" else (a / name).read_text())
                    try:
                        s = suivi.state(a)
                        json.dumps([s, suivi.Journal().add(s)], allow_nan=False)
                        texts = [s["site"]] + [p[k] for p in s["pages"] for k in ("url", "type")] + \
                            [e[k] for e in s["engines"] for k in ("name", "mode", "error")] + [f["title"] for f in s["findings"]]
                        assert all(t is None or isinstance(t, str) for t in texts), texts
                    except Exception as exc:
                        raise AssertionError("%s %s = %.40r: %r" % (name, way, new, exc))
            write(a / name, "[" * 100000)  # nested too deep for the parser
            suivi.state(a)
            (a / name).unlink() if before is None else write(a / name, before)


def test_last_good_state_is_served():
    with tempfile.TemporaryDirectory() as tmp:
        a, urls, real = midway(tmp), [], suivi.state
        thread = threading.Thread(target=suivi.serve, args=(a,), kwargs={"idle": 1, "show": urls.append})
        thread.start()
        while not urls:
            time.sleep(0.05)

        def broken(*args):
            raise TypeError("unforeseen")
        try:
            suivi.state = broken
            assert get(urls[0] + "/etat.json")[0] == 500  # nothing good yet: the page says so and asks again
            suivi.state = real
            first = json.loads(get(urls[0] + "/etat.json")[2])
            suivi.state = broken
            status, _, body = get(urls[0] + "/etat.json")
            again = json.loads(body)
            assert status == 200 and again["now"] > first["now"] and dict(again, now=0) == dict(first, now=0)
        finally:
            suivi.state = real
            thread.join(10)


def get(url, host=None, method="GET"):
    req = urllib.request.Request(url, method=method, headers={"Host": host} if host else {})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), b""


def test_server_routes():
    with tempfile.TemporaryDirectory() as tmp:
        a = midway(tmp)
        write(a / "rapport.html", "<!DOCTYPE html><p>rapport</p>")
        urls = []
        thread = threading.Thread(target=suivi.serve, args=(a,), kwargs={"idle": 2, "show": urls.append})
        thread.start()
        while not urls:
            time.sleep(0.05)
        base = urls[0]
        status, headers, body = get(base + "/")
        assert status == 200 and b"<!DOCTYPE html>" in body and headers["Cache-Control"] == "no-store"
        status, _, body = get(base + "/etat.json?t=1")
        assert status == 200 and json.loads(body)["site"] == "Atelier Exemple" and json.loads(body)["events"]
        assert get(base + "/rapport.html")[2].endswith(b"rapport</p>")
        assert get(base + "/rapport.pdf")[0] == 404  # not made yet
        assert get(base + "/logo")[0] == 404 and not json.loads(body)["logo"]
        write(a / "logo.svg", "<svg xmlns='http://www.w3.org/2000/svg'/>")
        status, headers, _ = get(base + "/logo")
        assert (status, headers["Content-Type"]) == (200, "image/svg+xml") and "sandbox" in headers["Content-Security-Policy"]
        assert json.loads(get(base + "/etat.json")[2])["logo"] is True
        for path in ("/urls.txt", "/../brand.txt", "/%2e%2e/brand.txt", "/pages/a/page.json"):
            assert get(base + path)[0] == 404, path
        assert get(base + "/etat.json", host="evil.example:80")[0] == 403
        assert get(base + "/etat.json", host="localhost:" + base.rsplit(":", 1)[1])[0] == 200
        assert get(base + "/etat.json", method="POST")[0] == 501
        thread.join(10)
        assert not thread.is_alive(), "the server must stop by itself when nobody asks"


if __name__ == "__main__":
    tests = [v for k, v in list(globals().items()) if k.startswith("test_") and callable(v)]
    failed = 0
    for test in tests:
        try:
            test()
        except Exception as exc:  # report every failing test, then exit non-zero
            failed += 1
            print("FAIL %s: %r" % (test.__name__, exc))
    if failed:
        sys.exit(1)
    print("OK")
