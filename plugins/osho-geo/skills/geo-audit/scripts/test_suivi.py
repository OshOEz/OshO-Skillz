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
    write(a / "pages" / "b" / "score.json", '{"score": 4')
    write(a / "questions.txt", "un\ndeux\ntrois\n")
    write(a / "chatgpt.json", engine("ChatGPT", ["un"], "relevé non terminé"))
    write(a / "a-toi.json", {"engine": "ChatGPT", "text": "Résous le test anti-robot.", "since": 1})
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
        assert status == 200 and json.loads(body)["site"] == "Atelier Exemple"
        assert get(base + "/rapport.html")[2].endswith(b"rapport</p>")
        assert get(base + "/rapport.pdf")[0] == 404  # not made yet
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
