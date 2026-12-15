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
import keys  # noqa: E402
import test_chatgpt  # noqa: E402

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
    quoted = 'Le "Guide" des combles'
    plain, script = card(quoted, "https://exemple.fr"), json.dumps(html.unescape(card(quoted, "https://exemple.fr")))
    assert engines.read_google(plain)["read"][0]["title"] == quoted, engines.read_google(plain)
    assert "Guide" in engines.read_google(script)["read"][0]["title"], engines.read_google(script)
    escaped = card("Chauffage", "https://exemple.fr").replace("Chauffage", "R\\u00e9novation")
    assert engines.read_google(escaped)["read"][0]["title"] == "Rénovation", engines.read_google(escaped)


class GooglePage:
    """A results page. `overview`: the HTML around the AI answer, or None. The human check lasts from `late` to
    `late + sorry` seconds; `where`: another address the page is stuck on."""
    def __init__(self, clock, overview, sorry=0, late=0, where=None):
        self.clock, self.start, self.overview, self.fronts = clock, clock.now, overview, 0
        self.sorry, self.late, self.where = sorry, late, where

    @property
    def url(self):
        if self.sorry and self.late <= self.clock.now - self.start < self.late + self.sorry:
            return "https://www.google.com/sorry/index"
        return self.where or "https://www.google.com/search?q=x"

    def goto(self, url, wait_until):
        assert "o%C3%B9%20l%27isoler" in url, url

    def bring_to_front(self):
        self.fronts += 1

    def is_closed(self):
        return False

    def wait_for_timeout(self, ms):
        self.clock.move(ms / 1000)

    def get_by_role(self, role, name):
        return SimpleNamespace(first=SimpleNamespace(is_visible=lambda: False))

    def evaluate(self, script):
        return {"there": self.overview is not None, "html": self.overview or ""}

    def content(self):
        return self.overview or ""


def asked(overview, engine, **kw):
    """(what ask_google returns, the page) ; a Stop is raised."""
    got = []

    def task(page):
        try:
            got.append((yield from engines.ask_google(page, "où l'isoler ?", False, engines.SITES[engine], chatgpt.Desk())))
        except chatgpt.Stop as exc:
            got.append(exc)
    with test_chatgpt.Clock() as clock:
        page = GooglePage(clock, overview, **kw)
        test_chatgpt.silent(lambda: chatgpt.drive([task(page)], [page]))
    if isinstance(got[0], chatgpt.Stop):
        raise got[0]
    return got[0], page


def test_google_without_overview_is_a_fact():
    (where, found, _), _ = asked(None, "google-apercu")
    assert where and found.get("absent") and not found["read"], (where, found)
    (where, found, _), _ = asked(None, "google-ia")
    assert where is None and "absent" not in found, "an AI Mode page that cannot be read is a failure"


def test_google_unreadable_is_not_absent():
    """Stuck on the consent page, or an overview whose sources cannot be read: a failure, not a fact."""
    (where, found, _), _ = asked("<b>nouveau format</b>", "google-apercu")
    assert where is None and "absent" not in found, (where, found)
    try:
        asked(None, "google-apercu", where="https://consent.google.com/m?x")
        raise AssertionError("must stop")
    except chatgpt.Stop:
        pass


def test_google_late_check():
    (where, found, _), page = asked(card("Combles", "https://exemple.fr"), "google-apercu", sorry=40, late=2)
    assert where and urls(found["cited"]) == ["https://exemple.fr/"] and page.fronts == 1, (found, page.fronts)


def test_google_waits_for_the_person():
    (where, found, _), page = asked(card("Combles", "https://exemple.fr"), "google-apercu", sorry=30)
    assert where and urls(found["cited"]) == ["https://exemple.fr/"] and page.fronts == 1, (found, page.fronts)
    try:
        asked("", "google-apercu", sorry=10 ** 6)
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
    openrouter = {"output": [{"type": "message", "content": [{"type": "output_text", "text": "x", "annotations": [
        {"type": "url_citation", "url_citation": {"url": A, "title": "Combles"}}]}]}]}
    assert engines.read_api(openrouter)["cited"] == [{"url": A, "title": "Combles"}], engines.read_api(openrouter)


KEY = "cle-secrete-123"


def through_api(tmp, engine, send, openrouter=False):
    out = Path(tmp, engine + ".json")
    with test_chatgpt.Clock():
        chatgpt.drive([chatgpt.collect(None, ["q"], out, engines.api_site(engine, KEY, send, openrouter), chatgpt.Desk(), mode="API")])
    return out.read_text(encoding="utf-8")


def test_key_goes_only_in_its_header():
    sent = []
    with tempfile.TemporaryDirectory() as tmp:
        saved = through_api(tmp, "gemini", lambda url, headers, body: (sent.append((url, headers, body)), {"steps": []})[1])
    url, headers, body = sent[0]
    assert headers == {"x-goog-api-key": KEY} and KEY not in url + json.dumps(body) + saved, sent


def test_openrouter_key_goes_only_to_openrouter():
    """Native search only: any other engine would answer for Gemini from another index."""
    sent = []
    with tempfile.TemporaryDirectory() as tmp:
        saved = through_api(tmp, "gemini", lambda url, headers, body: (sent.append((url, headers, body)), {"output": []})[1], True)
    url, headers, body = sent[0]
    assert url == "https://openrouter.ai/api/v1/responses" and headers == {"Authorization": "Bearer " + KEY}, sent
    assert body["model"] == "google/gemini-3.8-flash" and body["tools"] == [{"type": "openrouter:web_search", "parameters": {
        "engine": "native", "user_location": {"type": "approximate", "country": "FR"}}}], body
    assert json.loads(saved)["engine"] == "Gemini (OpenRouter)" and KEY not in url + json.dumps(body) + saved, saved


def test_key_never_in_an_error():
    def refuse(url, headers, body):
        raise urllib.error.HTTPError(url, 401, "no", {}, io.BytesIO(("bad key " + KEY).encode()))
    with tempfile.TemporaryDirectory() as tmp:
        saved = through_api(tmp, "grok", refuse)
    assert "401" in saved and KEY not in saved and "[clé]" in saved, saved

    def cut_across(url, headers, body):
        raise urllib.error.HTTPError(url, 401, "no", {}, io.BytesIO(("x" * 292 + KEY).encode()))

    def header(url, headers, body):
        raise ValueError("Invalid header value %r" % headers)
    for send in (cut_across, header):
        with tempfile.TemporaryDirectory() as tmp:
            saved = through_api(tmp, "grok", send)
        assert KEY[:6] not in saved, saved


def test_nothing_recognised_is_unread():
    for answer in ({}, [], {"status": "failed"}, {"citations": 3, "steps": [{"type": "google_search_call", "arguments": "x"}]}):
        with tempfile.TemporaryDirectory() as tmp:
            saved = json.loads(through_api(tmp, "grok", lambda *a: answer))
        assert saved["questions"][0]["found_at"] is None, (answer, saved)


def test_masked_addresses_stop_the_engine():
    masked = {"steps": [{"type": "url_citation", "url": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/AB", "title": "exemple.fr"}]}
    with tempfile.TemporaryDirectory() as tmp:
        assert "masque" in through_api(tmp, "gemini", lambda *a: masked)


def test_redirection_never_carries_the_key():
    assert engines.NoRedirect().redirect_request(None, None, 302, "", {}, "https://ailleurs.example/") is None


def ran(engines_asked, names, read, window_fails=False, before=None, resume=False, api=(), sent=None):
    """Runs engines.ask with fake sites and APIs; returns (errors, {file: content}, tabs opened). A call left by a
    killed run is there at the start. `sent`: gets (engine, key, through OpenRouter) of each API asked."""
    tabs, answer = [], ("v", {"queries": [], "read": [{"url": A, "title": ""}], "cited": []}, [])

    def fake_ask(page, question, signed_in, site, desk):
        yield 0
        return answer

    @contextlib.contextmanager
    def window():
        if window_fails:
            raise RuntimeError("Chrome introuvable")
        yield lambda: tabs.append(test_chatgpt.FakePage(clock)) or tabs[-1]

    sites, apis = engines.SITES, engines.api_site
    engines.SITES = {k: SimpleNamespace(**dict(vars(v), ask=fake_ask)) for k, v in sites.items()}
    engines.api_site = lambda engine, key, openrouter=False: (sent.append((engine, key, openrouter)) if sent is not None else None,
                                                             SimpleNamespace(**dict(vars(apis(engine, key, openrouter=openrouter)),
                                                                                    ask=fake_ask, retry=None)))[1]
    try:
        with tempfile.TemporaryDirectory() as tmp, test_chatgpt.Clock() as clock:
            for name, content in dict({"a-toi.json": {}}, **(before or {})).items():
                Path(tmp, name).parent.mkdir(exist_ok=True)
                Path(tmp, name).write_text(json.dumps(content), encoding="utf-8")
            errors = engines.ask(["q"], Path(tmp), engines_asked, resume, names=lambda: names, read=read, window=window, api=api)
            files = {f.relative_to(tmp).as_posix(): json.loads(f.read_text(encoding="utf-8")) for f in Path(tmp).rglob("*.json")}
    finally:
        engines.SITES, engines.api_site = sites, apis
    return errors, files, tabs


def test_each_engine_its_way():
    """Key when stored, browser otherwise, a clear message when neither; one tab for both Google engines."""
    errors, files, tabs = ran(["chatgpt", "google-apercu", "perplexity", "google-ia", "gemini", "mistral"],
                              ["perplexity", "gemini"], lambda: {"perplexity": "a", "gemini": "b"})
    assert {k: (v["engine"], v["mode"]) for k, v in files.items()} == {
        "chatgpt.json": ("ChatGPT", "sans compte"), "moteurs/google-apercu.json": ("Google, Aperçu IA", "sans compte"),
        "moteurs/google-ia.json": ("Google, Mode IA", "sans compte"), "moteurs/perplexity.json": ("Perplexity (API)", "API"),
        "moteurs/gemini.json": ("Gemini (API)", "API"), "moteurs/mistral.json": ("Mistral (API)", "API")}, files
    assert len(tabs) == 2 and errors["mistral"] == "clé API absente", (len(tabs), errors)
    assert [e for e, error in errors.items() if error] == ["mistral"], errors
    assert "a-toi.json" not in files, "an old call must not outlive its run"


def test_browser_first_where_it_needs_no_account():
    """ChatGPT stays in the browser with a key, unless --api names it; Perplexity takes its key."""
    stored = {"openai": "o", "perplexity": "p"}
    _, files, _ = ran(["chatgpt", "perplexity"], list(stored), lambda: stored)
    assert (files["chatgpt.json"]["mode"], files["moteurs/perplexity.json"]["mode"]) == ("sans compte", "API"), files
    _, files, _ = ran(["chatgpt"], list(stored), lambda: stored, api=["chatgpt"])
    assert files["chatgpt.json"]["engine"] == "ChatGPT (API)", files
    errors, files, _ = ran(["chatgpt"], [], lambda: {}, api=["chatgpt"])
    assert errors["chatgpt"] == "clé API absente", errors


def test_openrouter_when_there_is_no_direct_key():
    """Each engine its own key first; OpenRouter for the others, never for Mistral nor Google."""
    sent, stored = [], {"gemini": "g", "openrouter": "r"}
    errors, files, _ = ran(["gemini", "grok", "mistral", "perplexity", "google-ia"], list(stored), lambda: stored, sent=sent)
    assert sorted(x for x in sent if x[1]) == [("gemini", "g", False), ("grok", "r", True), ("perplexity", "r", True)], sent
    assert (files["moteurs/grok.json"]["engine"], files["moteurs/grok.json"]["mode"]) == ("Grok (OpenRouter)", "OpenRouter"), files
    assert files["moteurs/gemini.json"]["mode"] == "API" and files["moteurs/google-ia.json"]["mode"] == "sans compte", files
    assert [e for e, error in errors.items() if error] == ["mistral"], errors


def test_refused_keychain_stops_only_the_apis():
    def refused():
        raise keys.Damaged("accès au trousseau refusé")
    errors, files, _ = ran(["gemini", "meta"], ["gemini"], refused)
    assert "refusé" in errors["gemini"] and errors["meta"] is None, errors
    assert files["moteurs/gemini.json"]["questions"] == [], files


def test_resume_never_marks_what_it_keeps():
    """Read in the browser, then a key is stored: the answers stay as they are, and the run says so."""
    old = {"engine": "ChatGPT", "mode": "sans compte", "error": None, "questions": [{"question": "q", "found_at": "u"}]}
    errors, files, _ = ran(["chatgpt"], ["openai"], lambda: {"openai": "k"}, before={"chatgpt.json": old}, resume=True,
                           api=["chatgpt"])
    assert files["chatgpt.json"] == old and "laissé tel quel" in errors["chatgpt"], (files, errors)
    errors, files, _ = ran(["chatgpt"], ["openai"], lambda: {"openai": "k"}, before={"chatgpt.json": old}, api=["chatgpt"])
    assert files["chatgpt.json"]["mode"] == "API" and errors["chatgpt"] is None, files
    old = dict(old, engine="Grok (API)", mode="API")
    errors, files, _ = ran(["grok"], ["openrouter"], lambda: {"openrouter": "r"}, before={"moteurs/grok.json": old}, resume=True)
    assert files["moteurs/grok.json"] == old and "« API »" in errors["grok"], (files, errors)


def test_no_chrome_is_written_down():
    errors, files, _ = ran(["chatgpt", "gemini"], ["gemini"], lambda: {"gemini": "b"}, window_fails=True)
    assert errors == {"chatgpt": chatgpt.NO_CHROME, "gemini": None}, errors
    assert files["chatgpt.json"]["error"] == chatgpt.NO_CHROME, files


if __name__ == "__main__":
    failed = 0
    for name, test in [(k, v) for k, v in list(globals().items()) if k.startswith("test_") and callable(v)]:
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                test()
        except Exception as exc:
            failed += 1
            print("FAIL %s: %r" % (name, exc))
    if failed:
        sys.exit(1)
    print("OK")
