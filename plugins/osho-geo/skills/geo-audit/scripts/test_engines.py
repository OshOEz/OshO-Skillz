"""Checks the readers of each engine on made-up answers shaped like the real ones. No browser, no network, no key."""
import contextlib
import html
import io
import json
import sys
import tempfile
import urllib.error
from pathlib import Path
from types import SimpleNamespace

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import chatgpt  # noqa: E402
import engines  # noqa: E402

A, B, C = "https://exemple.fr/combles", "https://guide.example/a", "https://autre.example/b"


def urls(pages):
    return [p["url"] for p in pages]


def test_perplexity():
    out = engines.read_perplexity(json.dumps({"entries": [{"blocks": [
        {"workflow_block": {"steps": [{"items": [{"payload": {"queries_payload": {"queries": ["prix combles"]}}}]}]}},
        {"web_result_block": {"web_results": [{"name": "Un", "url": B, "meta_data": {"images": ["https://i.example/1.png"]}},
                                              {"name": "Deux", "url": A}, {"name": "Trois", "url": C}]}},
        {"plan_block": {"goals": [{"description": "Entre 20 et 30 euros.[2][3] Autre phrase.[2]"}]}}]}]}))
    assert out["queries"] == ["prix combles"] and urls(out["read"]) == [B, A, C] and urls(out["cited"]) == [A, C], out
    assert out["cited"][0]["title"] == "Deux", out


def test_meta():
    out = engines.read_meta(json.dumps({"data": {"message": {
        "sources": [{"source_url": B, "source_subtitle": "Un", "favicon": {"url": "https://f.example/i.png"}}],
        "inline_entities": [{"metadata": {"reference_url": A, "reference_title": "Combles",
                                          "sources": [{"source_url": A, "source_subtitle": "Combles"}]}}]}}}))
    assert urls(out["cited"]) == [A] and urls(out["read"]) == [B, A], out


def test_duckduckgo():
    out = engines.read_duckduckgo("\n\n".join("data: " + x for x in (
        "[PING]", json.dumps({"role": "tool-invocation", "toolName": "WebSearch", "toolArguments": json.dumps({"query": "combles"})}),
        json.dumps({"state": "result", "data": {"sources": [{"id": "1", "url": B, "title": "Un"}, {"id": "2", "url": A, "title": "Deux"}]}}),
        json.dumps({"message": "Vingt euros <citation src=\"2\">"}), json.dumps({"message": "</citation>."}), "[DONE]")))
    assert out["queries"] == ["combles"] and urls(out["read"]) == [B, A] and urls(out["cited"]) == [A], out


def card(title, site, n=1):
    record = [["%08d-aaaa-bbbb-cccc-ddddeeeeffff" % n, [title, "Un extrait", None, "https://t.example/icone?url=" + site,
                                                       site, ["Nom"], "/goto?url=CAES" + "x" * 20]]]
    return "<div><!--TgQ|||kB|" + html.escape(json.dumps(record, separators=(",", ":"), ensure_ascii=False)) + "--></div>"


def test_google():
    page = card("Isoler ses combles | Exemple", "https://exemple.fr") + card("Le \u2019guide\u2019", "https://guide.example", 2)
    out = engines.read_google("<html>" + page + page + "</html>")
    assert [(p["url"], p["title"], p["exact"]) for p in out["cited"]] == [
        ("https://exemple.fr/", "Isoler ses combles | Exemple", False), ("https://guide.example/", "Le \u2019guide\u2019", False)], out
    assert engines.read_google("<html>rien</html>") == engines.EMPTY


class GooglePage:
    """A results page whose human check lasts `sorry` seconds; `overview` is the HTML around the AI answer, or None."""
    def __init__(self, overview, sorry=0):
        self.overview, self.sorry, self.clock = overview, sorry, 0

    @property
    def url(self):
        return "https://www.google.com/" + ("sorry/index" if self.clock < self.sorry else "search")

    def goto(self, url, wait_until):
        assert "o%C3%B9%20l%27isoler" in url, url

    def bring_to_front(self):
        pass

    def wait_for_timeout(self, ms):
        self.clock += ms / 1000

    def get_by_role(self, role, name):
        return SimpleNamespace(first=self)

    def wait_for(self, timeout):
        raise RuntimeError("no consent banner")

    def evaluate(self, script):
        return self.overview

    def content(self):
        return self.overview or ""


def asked(page, engine):
    real, engines.time.time = engines.time.time, lambda: page.clock
    try:
        with contextlib.redirect_stderr(io.StringIO()) as said:
            return engines.ask_google(page, "où l'isoler ?", False, engines.SITES[engine]), said.getvalue()
    finally:
        engines.time.time = real


def test_google_without_overview_is_a_fact():
    (where, found, _), _ = asked(GooglePage(None), "google-apercu")
    assert where and found.get("absent") and not found["read"], (where, found)
    (where, found, _), _ = asked(GooglePage(None), "google-ia")
    assert where is None and "absent" not in found, "an AI Mode page that cannot be read is a failure"


def test_google_waits_for_the_person():
    (where, found, _), said = asked(GooglePage(card("Combles", "https://exemple.fr"), sorry=30), "google-apercu")
    assert where and urls(found["cited"]) == ["https://exemple.fr/"] and "action dans la fenêtre" in said, (found, said)
    try:
        asked(GooglePage("", sorry=10 ** 6), "google-apercu")
        raise AssertionError("must stop")
    except chatgpt.Stop:
        pass


def test_api_shapes():
    openai = {"output": [{"type": "web_search_call", "action": {"type": "search", "query": "combles", "sources": [{"url": B}, {"url": A}]}},
                         {"type": "message", "content": [{"type": "output_text", "text": "x", "annotations": [
                             {"type": "url_citation", "url": A + "?utm_source=openai", "title": "Combles"}]}]}]}
    out = engines.read_api(openai)
    assert out["queries"] == ["combles"] and urls(out["read"]) == [B, A] and urls(out["cited"]) == [A], out
    gemini = {"steps": [{"type": "google_search_call", "arguments": {"queries": ["a", "b"]}},
                        {"type": "model_output", "content": [{"type": "text", "annotations": [{"type": "url_citation", "url": A, "title": "T"}]}]}]}
    out = engines.read_api(gemini)
    assert out["queries"] == ["a", "b"] and urls(out["cited"]) == [A], out
    grok = {"citations": [B, A], "output": [{"type": "message", "content": [{"type": "output_text", "annotations": [
        {"type": "url_citation", "url": A}]}]}]}
    out = engines.read_api(grok)
    assert urls(out["read"]) == [B, A] and urls(out["cited"]) == [A], out
    perplexity = {"output": [{"type": "search_results", "queries": ["q"], "results": [{"id": 1, "url": B}, {"id": 2, "url": A}]},
                             {"type": "message", "content": [{"type": "output_text", "text": "Vingt euros [2]."}]}]}
    out = engines.read_api(perplexity)
    assert urls(out["read"]) == [B, A] and urls(out["cited"]) == [A], out
    mistral = {"outputs": [{"type": "message.output", "content": [{"type": "text", "text": "x"}, {"type": "tool_reference", "url": A, "title": "T"}]}]}
    assert urls(engines.read_api(mistral)["cited"]) == [A]


KEY = "cle-secrete-123"


def test_key_goes_only_in_its_header():
    sent = []
    site = engines.api_site("gemini", KEY, lambda url, headers, body: (sent.append((url, headers, body)), {"steps": []})[1])
    site.ask(None, "q", False, site)
    (url, headers, body), = sent
    assert headers == {"x-goog-api-key": KEY} and KEY not in url + json.dumps(body), sent


def test_key_never_in_an_error():
    def refuse(url, headers, body):
        raise urllib.error.HTTPError(url, 401, "no", {}, io.BytesIO(("bad key " + KEY).encode()))
    with tempfile.TemporaryDirectory() as tmp:
        site = engines.api_site("grok", KEY, refuse)
        with contextlib.redirect_stdout(io.StringIO()):
            result = chatgpt.run(["q"], Path(tmp, "grok.json"), False, False, site, engines.no_window, "API")
        saved = Path(tmp, "grok.json").read_text(encoding="utf-8")
    assert "401" in result["error"] and KEY not in saved and "[clé]" in result["error"], result


def test_redirection_never_carries_the_key():
    assert engines.NoRedirect().redirect_request(None, None, 302, "", {}, "https://ailleurs.example/") is None


def test_each_engine_its_way():
    """Key when stored, browser otherwise, a clear message when neither; one window for both Google engines."""
    ran, windows = [], []

    def run(questions, path, signed_in, resume, site, opened, mode):
        with opened(False):
            ran.append((path.relative_to(tmp).as_posix(), site.name, mode))
        return {"error": None}

    @contextlib.contextmanager
    def window(signed_in=False):
        windows.append(1)
        yield SimpleNamespace()

    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        errors = engines.ask(["q"], tmp, ["chatgpt", "google-apercu", "perplexity", "google-ia", "gemini", "mistral"],
                             names=lambda: ["perplexity", "gemini"], read=lambda: {"perplexity": "a", "gemini": "b"}, run=run, window=window)
    assert ran == [("chatgpt.json", "ChatGPT", None), ("moteurs/google-apercu.json", "Google, Aperçu IA", None),
                   ("moteurs/google-ia.json", "Google, Mode IA", None), ("moteurs/perplexity.json", "Perplexity (API)", "API"),
                   ("moteurs/gemini.json", "Gemini (API)", "API")], ran
    assert len(windows) == 2 and "keys.py set mistral" in errors["mistral"], (windows, errors)


def test_refused_keychain_stops_only_the_apis():
    def refused():
        raise PermissionError("accès au trousseau refusé")
    ran = []
    with tempfile.TemporaryDirectory() as tmp:
        errors = engines.ask(["q"], Path(tmp), ["gemini", "meta"], names=lambda: ["gemini"], read=refused,
                             run=lambda *a: (ran.append(a[4].name), {"error": None})[1], window=None)
    assert ran == ["Meta AI"] and "refusé" in errors["gemini"] and errors["meta"] is None, (ran, errors)


if __name__ == "__main__":
    failed = 0
    for name, test in [(k, v) for k, v in list(globals().items()) if k.startswith("test_") and callable(v)]:
        try:
            test()
        except Exception as exc:
            failed += 1
            print("FAIL %s: %r" % (name, exc))
    if failed:
        sys.exit(1)
    print("OK")
