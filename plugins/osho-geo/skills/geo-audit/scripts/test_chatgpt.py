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


class FakePage:
    """Just enough of a page to run ask_all and wait_answer."""
    def __init__(self, texts):
        self.texts, self.clock = texts, 0

    def wait_for_timeout(self, ms):
        self.clock += ms / 1000

    def locator(self, _):
        return self

    def inner_text(self):
        return self.texts(self.clock)


def with_clock(page, call):
    real = chatgpt.time.time
    chatgpt.time.time = lambda: page.clock
    try:
        return call()
    finally:
        chatgpt.time.time = real


def test_a_still_page_is_not_an_answer_yet():
    """The page does not move while ChatGPT searches: the search must have come, or a minute gone."""
    page = FakePage(lambda t: "Recherche sur le web" if t < 30 else "Réponse")
    with_clock(page, lambda: chatgpt.wait_answer(page, lambda: page.clock > 32))
    assert 32 < page.clock < 50, page.clock
    page = FakePage(lambda t: "Réponse de mémoire")
    with_clock(page, lambda: chatgpt.wait_answer(page, lambda: None))
    assert 60 <= page.clock < 70, page.clock


def test_stops_after_two_unread_questions():
    empty = {"queries": [], "read": [], "cited": []}
    asked, result = [], {"questions": []}
    site = SimpleNamespace(name="X", retry=" Cherche sur le web.", ask=lambda page, question, signed_in, site: (
        asked.append(question), (None, dict(empty), []))[1])
    try:
        with tempfile.TemporaryDirectory() as tmp:
            chatgpt.ask_all(FakePage(lambda t: ""), ["q1", "q2", "q3"], False, result, lambda: None, Path(tmp, "c.json"),
                            site=site)
        raise AssertionError("must stop")
    except chatgpt.Stop:
        pass
    assert len(asked) == 4 and [q["found_at"] for q in result["questions"]] == [None, None], (asked, result)


def test_resume_asks_only_what_is_missing():
    """The answers already read are kept, in the order of the file; unread and new questions are asked."""
    old = {"mode": "sans compte", "questions": [
        {"question": "q1", "found_at": "u", "read": [{"url": "https://exemple.fr/"}]}, {"question": "q2", "found_at": None}]}
    asked = []
    site = SimpleNamespace(name="X", retry=None, ask=lambda page, question, signed_in, site: (asked.append(question), (
        "v", {"queries": [], "read": [{"url": "https://exemple.fr/", "title": ""}], "cited": []}, []))[1])
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp, "c.json")
        out.write_text(json.dumps(old), encoding="utf-8")
        kept = chatgpt.already_read(out, "sans compte")
        assert chatgpt.already_read(out, "connecté") == {} == chatgpt.already_read(Path(tmp, "absent"), "connecté")
        for broken in ("[1]", "{", '{"mode": "sans compte"}', '{"mode": "sans compte", "questions": ["x"]}'):
            Path(tmp, "b.json").write_text(broken, encoding="utf-8")
            assert chatgpt.already_read(Path(tmp, "b.json"), "sans compte") == {}, broken
        result = {"questions": []}
        chatgpt.ask_all(FakePage(lambda t: ""), ["q1", "q2", "q3"], False, result, lambda: None, out, kept, site)
    assert asked == ["q2", "q3"], asked
    assert [(q["question"], q["found_at"]) for q in result["questions"]] == [("q1", "u"), ("q2", "v"), ("q3", "v")], result


def test_unfinished_run_says_so():
    """Killed or unable to start: the file never looks complete, and an older one is replaced."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp, "chatgpt.json")
        out.write_text('{"error": null, "questions": [{"question": "hier"}]}', encoding="utf-8")
        sys.modules["playwright"] = None  # the import fails, as without Playwright
        try:
            result = chatgpt.run(["q"], out, False)
        finally:
            del sys.modules["playwright"]
        saved = json.loads(out.read_text(encoding="utf-8"))
    assert result["error"] and saved["error"] and saved["questions"] == [] and saved["asked"] == 1, saved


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
