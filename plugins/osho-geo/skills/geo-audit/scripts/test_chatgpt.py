"""Checks the ChatGPT reader on both known response shapes, wherever they come from. No browser, no network."""
import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import chatgpt  # noqa: E402

# Signed-in shape: one JSON document.
CONVERSATION = json.dumps({"title": "Combles", "mapping": {
    "a": {"message": {"author": {"role": "assistant"}, "content": {"content_type": "code", "text": json.dumps(
        {"search_query": [{"q": "isolation combles prix 2026"}], "image_query": [{"q": "combles photo"}]})}}},
    "b": {"message": {"metadata": {
        "search_model_queries": {"type": "search_model_queries", "queries": ["aides isolation combles"]},
        "search_result_groups": [{"type": "search_result_group", "domain": "exemple.fr", "entries": [
            {"type": "search_result", "url": "https://exemple.fr/combles", "title": "Isoler ses combles"},
            {"type": "search_result", "url": "https://autre.example/guide", "title": "Guide"}]}]}}},
    "c": {"message": {"metadata": {"content_references": [
        {"type": "image_group", "images": [{"url": "https://photos.example/1.png"}]},
        {"type": "grouped_webpages", "items": [
            {"url": "https://exemple.fr/combles?utm_source=chatgpt.com#prix", "title": "Isoler ses combles"}]}]}}}}})

# Signed-out shape: one JSON object per line.
STREAM = "\n".join(json.dumps(x) for x in [
    {"type": "control", "stopConduitToken": "eyJhbGciOiJFUzI1NiJ9.eyJhIjoxfQ.c2lnbmF0dXJl"},
    {"type": "reasoning", "status": {"reasoning": {"items": [{"searchSources": {"groups": [{"entries": [
        {"url": "https://exemple.fr/combles", "title": "Isoler ses combles"},
        {"url": "https://autre.example/guide", "title": "Guide"}]}]}}]}}},
    {"type": "content", "references": [{"modelDilV2": {"appData": {"opGenui": {"componentResults": {"x": {"state": {
        "items": [{"url": "https://exemple.fr/combles?utm_source=chatgpt.com", "title": "Isoler ses combles"}],
        "images": [{"url": "https://photos.example/fiche", "title": "Photo"}]}}}}}}}]}])


def urls(pages):
    return [p["url"] for p in pages]


def test_signed_in_shape():
    out = chatgpt.parse(CONVERSATION)
    assert out["queries"] == ["isolation combles prix 2026", "aides isolation combles"], out
    assert urls(out["read"]) == ["https://exemple.fr/combles", "https://autre.example/guide"], out
    assert urls(out["cited"]) == ["https://exemple.fr/combles"], out
    assert out["read"][0]["title"] == "Isoler ses combles", out


def test_signed_out_shape():
    out = chatgpt.parse(STREAM)
    assert out["queries"] == [], out
    assert urls(out["read"]) == ["https://exemple.fr/combles", "https://autre.example/guide"], out
    assert urls(out["cited"]) == ["https://exemple.fr/combles"], out


def test_server_sent_events_shape():
    out = chatgpt.parse("\n\n".join("event: delta\ndata: " + line for line in STREAM.split("\n")) + "\n\ndata: [DONE]")
    assert urls(out["cited"]) == ["https://exemple.fr/combles"], out


def test_cited_page_is_also_read():
    only_cited = json.dumps({"content_references": [{"items": [{"url": "https://exemple.fr/a", "title": "A"}]}]})
    assert urls(chatgpt.parse(only_cited)["read"]) == ["https://exemple.fr/a"]


def test_address_cut_by_the_stream_is_dropped():
    """A link still being written shows a cut address, titled with the bare host."""
    items = [{"url": "https://exemple.fr/comb", "title": "exemple.fr"},
             {"url": "https://exemple.fr/combles", "title": "Isoler ses combles"},
             {"url": "https://exemple.fr/", "title": "exemple.fr"},
             {"url": "https://autre.example/seul", "title": "autre.example"}]
    out = chatgpt.parse(json.dumps({"content_references": items}))
    assert urls(out["cited"]) == ["https://exemple.fr/combles", "https://exemple.fr/", "https://autre.example/seul"], out
    assert urls(out["read"]) == urls(out["cited"]), out


def test_not_a_conversation():
    for text in ("", "<html>", "[1, 2]", '{"items": [{"url": "https://exemple.fr/"}]}', '"x"'):
        assert chatgpt.parse(text) == {"queries": [], "read": [], "cited": []}, text


def test_found_by_content_not_by_address():
    """The address may change: the response that holds the search wins, whatever its URL."""
    bodies = [("https://chatgpt.com/backend-api/conversation/123", '{"title": "x"}'),
              ("https://chatgpt.com/nouvelle-adresse/v9", STREAM),
              ("https://chatgpt.com/autre", json.dumps({"search_result_groups": [{"entries": [
                  {"url": "https://exemple.fr/combles", "title": "x"}]}]}))]
    where, found = chatgpt.best(bodies)
    assert where == "https://chatgpt.com/nouvelle-adresse/v9" and len(found["read"]) == 2, (where, found)
    assert chatgpt.best(bodies[:1]) == (None, {"queries": [], "read": [], "cited": []})


def test_pictures_of_the_service_are_not_sources():
    items = [{"url": "https://images.openai.com/static-rsc/x", "title": ""}, {"url": "https://exemple.fr/a", "title": "A"},
             {"url": "https://openai.com/policies", "title": "Policies"}]
    assert urls(chatgpt.parse(json.dumps({"content_references": items}))["cited"]) == [
        "https://exemple.fr/a", "https://openai.com/policies"]


def test_cut_address_is_compared_with_the_pages_read():
    text = json.dumps({"search_result_groups": [{"entries": [{"url": "https://exemple.fr/combles", "title": "Combles"}]}],
                       "content_references": [{"url": "https://exemple.fr/comb", "title": "exemple.fr"}]})
    assert chatgpt.parse(text)["cited"] == []


def test_address_kept_byte_for_byte():
    for url, want in (("https://a.example/?page-12&utm_source=chatgpt.com#x", "https://a.example/?page-12"),
                      ("https://a.example/%E9t%C3%A9?q=%E9", "https://a.example/%E9t%C3%A9?q=%E9"),
                      ("https://a.example/?utm_source=chatgpt.com", "https://a.example/")):
        assert chatgpt.clean_url(url) == want, chatgpt.clean_url(url)


def test_outline_holds_addresses_only():
    """What is written to disk when no response is recognised: no token, no account data."""
    text = json.dumps({"user": {"name": "Jane Doe", "phone_number": "+33600000000", "email": "j@exemple.fr",
                                "picture": "https://lh3.googleusercontent.com/abc"},
                       "accessToken": "abc-def", "headers": {"authorization": "Bearer zzz"},
                       "nested": json.dumps({"accessToken": "ghi-jkl", "nouvelle_cle": [
                           {"lien": "https://exemple.fr/combles?session=secret"}]}),
                       "6b210616-5a0c": {"lien": "https://autre.example/guide"}})
    lines = chatgpt.outline(text)
    assert lines == ["[].nested{json}.nouvelle_cle[].lien: https://exemple.fr/combles",
                     "[].*.lien: https://autre.example/guide"], lines


class Clock:
    """Time that only moves when a page waits."""
    def __init__(self):
        self.now = 1000.0

    def __enter__(self):
        self.real, chatgpt.time = chatgpt.time, SimpleNamespace(time=lambda: self.now, sleep=self.move)
        return self

    def __exit__(self, *_):
        chatgpt.time = self.real

    def move(self, seconds):
        self.now += seconds


class FakePage:
    """A tab. `text(t)` is what it shows, `box(t)` whether the message box is there, `gate(t)` whether a terms
    button is; t counts from the start."""
    def __init__(self, clock, text=lambda t: "", box=lambda t: True, gate=lambda t: False):
        self.clock, self.start, self.text, self.box, self.gate = clock, clock.now, text, box, gate
        self.fronts, self.clicks, self.closed = [], [], False
        self.label, self.panel = "Refuser", False
        self.about = "En cliquant, vous acceptez nos conditions d'utilisation"

    def age(self):
        return self.clock.now - self.start

    def wait_for_timeout(self, ms):
        self.clock.move(ms / 1000)

    def is_closed(self):
        return self.closed

    def bring_to_front(self):
        self.fronts.append(self.age())

    def locator(self, selector):
        shown = {chatgpt.BOX: self.box, chatgpt.PANEL: lambda t: self.panel}.get(selector, lambda t: True)
        one = SimpleNamespace(is_visible=lambda: shown(self.age()), inner_text=lambda: self.text(self.age()),
                              click=lambda timeout: None)
        one.first = one
        return one

    def get_by_role(self, role, name):
        shown = self.gate if any(name.search(x) for x in ("continuer", "refuser", "fermer")) else lambda t: False
        one = SimpleNamespace(is_visible=lambda: shown(self.age()), click=lambda timeout=0: self.clicks.append(name.pattern),
                              evaluate=lambda script: self.about, inner_text=lambda: self.label)
        one.first = one
        return one


def site(**kw):
    return SimpleNamespace(**dict(dict(name="X", home="https://x.example/", gate=None, retry=None, parse=chatgpt.parse), **kw))


def test_a_still_page_is_not_an_answer_yet():
    """The page does not move while ChatGPT searches: the search must have come, or a minute gone."""
    for text, found, low, high in ((lambda t: "Recherche sur le web" if t < 30 else "Réponse", lambda p: p.age() > 32, 32, 50),
                                   (lambda t: "Réponse de mémoire", lambda p: None, 60, 72)):
        with Clock() as clock:
            page = FakePage(clock, text)
            chatgpt.drive([chatgpt.wait_answer(page, lambda: found(page), site(), chatgpt.Desk())], [page])
            assert low < page.age() < high, page.age()


def person(page, clock, desk, ready, stuck, name="X"):
    try:
        yield from chatgpt.person(page, site(name=name), desk, ready, stuck)
        page.result = "ok"
    except chatgpt.Stop as exc:
        page.result = str(exc)


def silent(call):
    """Runs `call` without macOS notifications; returns what was said."""
    real, chatgpt.subprocess = chatgpt.subprocess, SimpleNamespace(Popen=lambda *a: None)
    said = io.StringIO()
    try:
        with contextlib.redirect_stderr(said):
            call()
    finally:
        chatgpt.subprocess = real
    return said.getvalue()


def test_tabs_come_to_the_user_one_at_a_time():
    """Two tabs stuck at once: the second comes to the front when the first is settled, with its full delay."""
    with Clock() as clock:
        desk = chatgpt.Desk()
        a, b, free = FakePage(clock), FakePage(clock), FakePage(clock)
        a.until, b.until = 150, 300
        tasks = [person(p, clock, desk, lambda p=p: p.age() > p.until, lambda: True, n) for p, n in ((a, "A"), (b, "B"))]
        tasks.append(person(free, clock, desk, lambda: True, lambda: False, "C"))
        said = silent(lambda: chatgpt.drive(tasks, [a, b, free]))
    assert len(a.fronts) == len(b.fronts) == 1 and a.fronts[0] < 2 and 150 <= b.fronts[0] < 153, (a.fronts, b.fronts)
    assert a.result == b.result == free.result == "ok" and not free.fronts, (a.result, b.result)
    assert said.count("attend une action") == 2, said


def test_the_call_is_written_down_while_it_lasts():
    """a-toi.json exists only while a tab waits for the user; one left by a killed run goes at the start."""
    with tempfile.TemporaryDirectory() as tmp, Clock() as clock:
        path = Path(tmp, "a-toi.json")
        path.write_text("{}", encoding="utf-8")
        desk = chatgpt.Desk(path)
        assert not path.exists()
        page, other = FakePage(clock), FakePage(clock)
        silent(lambda: desk.call(page, site(name="Perplexity")))
        called = json.loads(path.read_text(encoding="utf-8"))
        assert called["engine"] == "Perplexity" and "attend" in called["text"] and called["since"] == 1000, called
        desk.release(other)
        assert path.exists()
        desk.release(page)
        assert not path.exists()
    chatgpt.Desk().release(None)  # without a path, nothing is written


def test_unanswered_check_stops_that_tab_only():
    with Clock() as clock:
        desk = chatgpt.Desk()
        a, b = FakePage(clock), FakePage(clock)
        silent(lambda: chatgpt.drive([person(a, clock, desk, lambda: False, lambda: True),
                                      person(b, clock, desk, lambda: b.age() > 200, lambda: True)], [a, b]))
    assert "sans réponse" in a.result and b.result == "ok" and desk.front is None, (a.result, b.result)


def test_terms_are_never_accepted_for_the_user():
    """A terms button that shows after the question: the tab comes to the front, nothing is clicked."""
    gate = chatgpt.re.compile("^continuer$", chatgpt.re.I)
    with Clock() as clock:
        page = FakePage(clock, lambda t: "Réponse" if t > 70 else "Conditions", gate=lambda t: 4 <= t < 60)
        silent(lambda: chatgpt.drive([chatgpt.wait_answer(page, lambda: page.age() > 75, site(gate=gate), chatgpt.Desk())], [page]))
    assert page.fronts and 60 < page.age() < 100 and page.clicks == [], (page.fronts, page.clicks, page.age())


def test_wall_wordings():
    for text, wall in (("Connectez-vous pour continuer à utiliser X", True), ("Sign in to continue", True),
                       ("Connectez-vous ou créez un compte pour l\u2019envoyer. Votre prompt est enregistré", True),
                       ("Connectez-vous pour enregistrer l'activité", False), ("Se connecter", False)):
        assert bool(chatgpt.WALL.search(text)) == wall, text


def test_sign_in_wall_is_handed_to_the_user():
    with Clock() as clock:
        page, result = FakePage(clock, lambda t: "Réponse. Connectez-vous pour enregistrer" if t < 10 else
                                "Connectez-vous pour continuer à utiliser X"), []

        def task():
            try:
                yield from chatgpt.wait_answer(page, lambda: None, site(), chatgpt.Desk())
            except chatgpt.Stop as exc:
                result.append(str(exc))
        silent(lambda: chatgpt.drive([task()], [page]))
    assert page.fronts and page.fronts[0] >= 10 and "connexion demandée" in result[0] and page.clicks == [], (page.fronts, result)


def test_only_terms_hold_the_tab_and_only_cookies_are_refused():
    gate = chatgpt.re.compile("^continuer$", chatgpt.re.I)
    with Clock() as clock:
        page = FakePage(clock, gate=lambda t: True)
        assert chatgpt.at_gate(page, site(gate=gate)) and not chatgpt.refuse_cookies(page) and page.clicks == []
        page.about = "Reprendre votre lecture ?"
        assert not chatgpt.at_gate(page, site(gate=gate)) and not chatgpt.refuse_cookies(page) and page.clicks == []
        page.about = "Nos conditions d'utilisation et nos cookies"
        assert not chatgpt.refuse_cookies(page) and page.clicks == []
        page.about = "Cookies et politique de confidentialité"
        assert not chatgpt.refuse_cookies(page) and page.clicks == []
        page.label = "Refuser les cookies non essentiels"
        assert chatgpt.refuse_cookies(page) and len(page.clicks) == 1
        page.about, page.label = "Nous utilisons des cookies pour mesurer l'audience", "Refuser"
        assert chatgpt.refuse_cookies(page) and len(page.clicks) == 2


def test_enter_never_presses_a_panel():
    """A panel takes the focus while the question is typed, or shows "Fermer" beside its terms."""
    pressed = []
    with Clock() as clock:
        page = FakePage(clock, gate=lambda t: True)
        page.goto = lambda url, wait_until: None
        page.on = page.remove_listener = lambda *a: None
        page.keyboard = SimpleNamespace(insert_text=lambda text: None, press=pressed.append)
        page.evaluate = lambda script: False
        got = []

        def task():
            got.append((yield from chatgpt.ask(page, "q", False, site(), chatgpt.Desk())))
        silent(lambda: chatgpt.drive([task()], [page]))
    assert pressed == [] and page.clicks == [] and got[0][0] is None, (pressed, page.clicks, got)


def test_answer_already_there_survives_the_wall():
    with Clock() as clock:
        page = FakePage(clock, lambda t: "Réponse. Connectez-vous pour continuer")
        chatgpt.drive([chatgpt.wait_answer(page, lambda: "v", site(), chatgpt.Desk())], [page])
    assert not page.fronts and page.age() < 20, (page.fronts, page.age())


def test_closed_tab_is_said_in_french():
    def ask(page, question, signed_in, site, desk):
        yield 0
        page.closed = True
        raise RuntimeError("Target page, context or browser has been closed")
    with Clock() as clock, tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(io.StringIO()):
        out, errors = Path(tmp, "c.json"), {}
        chatgpt.drive([chatgpt.collect(FakePage(clock), ["q"], out, site(ask=ask), chatgpt.Desk(), errors=errors)])
        saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["error"] == errors[out] == "onglet fermé", saved


def test_resume_in_another_mode_keeps_the_answers():
    old = {"engine": "X", "mode": "sans compte", "error": "onglet fermé", "questions": [{"question": "q1", "found_at": "u"}]}
    asked, errors = [], {}
    with Clock(), tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp, "c.json")
        out.write_text(json.dumps(old), encoding="utf-8")
        chatgpt.drive([chatgpt.collect(None, ["q1", "q2"], out, site(ask=answering(asked, None)), chatgpt.Desk(),
                                       resume=True, mode="API", errors=errors)])
        saved = json.loads(out.read_text(encoding="utf-8"))
    assert asked == [] and saved == old and "sans --resume" in errors[out], (saved, errors)


def test_slow_tab_does_not_hold_the_others():
    """Side by side, not one after the other."""
    def work(page, seconds):
        for _ in range(10):
            yield seconds
        page.end = page.age()
    with Clock() as clock:
        a, b = FakePage(clock), FakePage(clock)
        chatgpt.drive([work(a, 1), work(b, 5)], [a, b])
    assert a.end < 12 and b.end < 52, (a.end, b.end)


def answering(asked, answer):
    def ask(page, question, signed_in, site, desk):
        asked.append(question)
        yield 0
        return answer
    return ask


def test_stops_after_ten_unread_questions_in_a_row():
    asked, limit = [], chatgpt.UNREAD_LIMIT
    questions = ["q%d" % i for i in range(limit + 2)]  # more than enough to reach the limit
    unread = (None, {"queries": [], "read": [], "cited": []}, [])
    with Clock() as clock, tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp, "c.json")
        chatgpt.drive([chatgpt.collect(FakePage(clock), questions, out, site(
            retry=" Cherche sur le web.", ask=answering(asked, unread)), chatgpt.Desk())])
        saved = json.loads(out.read_text(encoding="utf-8"))
    assert len(asked) == 2 * limit and ("%d questions" % limit) in saved["error"], (asked, saved)  # each unread one is retried once
    assert [q["found_at"] for q in saved["questions"]] == [None] * limit, saved


def test_resume_asks_only_what_is_missing():
    """The answers already read are kept, in the order of the file; unread and new questions are asked."""
    old = {"mode": "sans compte", "questions": [
        {"question": "q1", "found_at": "u", "read": [{"url": "https://exemple.fr/"}]}, {"question": "q2", "found_at": None}]}
    asked = []
    answer = ("v", {"queries": [], "read": [{"url": "https://exemple.fr/", "title": ""}], "cited": []}, [])
    with Clock() as clock, tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp, "c.json")
        out.write_text(json.dumps(old), encoding="utf-8")
        kept = chatgpt.already_read(out, "sans compte")
        assert chatgpt.already_read(out, "connecté") == {} == chatgpt.already_read(Path(tmp, "absent"), "connecté")
        for broken in ("[1]", "{", '{"mode": "sans compte"}', '{"mode": "sans compte", "questions": ["x"]}'):
            Path(tmp, "b.json").write_text(broken, encoding="utf-8")
            assert chatgpt.already_read(Path(tmp, "b.json"), "sans compte") == {}, broken
        assert list(kept) == ["q1"], kept
        chatgpt.drive([chatgpt.collect(FakePage(clock), ["q1", "q2", "q3"], out, site(ask=answering(asked, answer)),
                                       chatgpt.Desk(), resume=True)])
        result = json.loads(out.read_text(encoding="utf-8"))
    assert asked == ["q2", "q3"], asked
    assert [(q["question"], q["found_at"]) for q in result["questions"]] == [("q1", "u"), ("q2", "v"), ("q3", "v")], result
    assert result["error"] is None, result


def test_a_fresh_window_per_question():
    """ChatGPT and Perplexity get a new private window for each question, closed before the next one opens."""
    opened, closed, asked = [], [], []
    answer = ("u", {"queries": [], "read": [{"url": "https://e.fr/", "title": ""}], "cited": []}, [])

    @contextlib.contextmanager
    def window():
        opened.append(len(closed))  # how many were closed before this one opened: none open at a time
        try:
            yield lambda: FakePage(clock)
        finally:
            closed.append(True)

    with Clock() as clock, tempfile.TemporaryDirectory() as tmp:
        out, pages = Path(tmp, "c.json"), []
        chatgpt.drive([chatgpt.collect(None, ["q1", "q2"], out, site(ask=answering(asked, answer)),
                                       chatgpt.Desk(), window=window, pages=pages)], pages)
        saved = json.loads(out.read_text(encoding="utf-8"))
    assert opened == [0, 1] and len(closed) == 2, (opened, closed)  # each window closed before the next opened
    assert asked == ["q1", "q2"] and pages == [], (asked, pages)
    assert [q["question"] for q in saved["questions"]] == ["q1", "q2"] and saved["error"] is None, saved


def test_a_window_that_will_not_open_is_no_chrome():
    def window():
        raise RuntimeError("Chrome introuvable")
    with Clock(), tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(io.StringIO()):
        out, errors = Path(tmp, "c.json"), {}
        chatgpt.drive([chatgpt.collect(None, ["q"], out, site(), chatgpt.Desk(), errors=errors, window=window, pages=[])])
        saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["error"] == errors[out] == chatgpt.NO_CHROME, (saved, errors)


def test_unfinished_run_says_so():
    """Killed or unable to start: the file never looks complete, and an older one is replaced."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp, "chatgpt.json")
        out.write_text('{"error": null, "questions": [{"question": "hier"}]}', encoding="utf-8")
        Path(tmp, "a-toi.json").write_text("{}", encoding="utf-8")
        sys.modules["playwright"] = None  # the import fails, as without Playwright
        try:
            error = chatgpt.run(["q"], out, False)
        finally:
            del sys.modules["playwright"]
        saved = json.loads(out.read_text(encoding="utf-8"))
        assert not Path(tmp, "a-toi.json").exists(), "an old call must not outlive its run"
    assert error and saved["error"] == error and saved["questions"] == [] and saved["asked"] == 1, saved


if __name__ == "__main__":
    failed = 0
    for name, test in [(k, v) for k, v in list(globals().items()) if k.startswith("test_") and callable(v)]:
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                test()
        except Exception as exc:
            failed += 1
            print("FAIL %s: %r" % (name, exc))
    if failed:
        sys.exit(1)
    print("OK")
