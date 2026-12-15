"""Checks the ChatGPT reader on both known response shapes, wherever they come from. No browser, no network."""
import json
import sys
from pathlib import Path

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


def test_tokens_are_removed():
    clean = chatgpt.redact(STREAM + ' {"accessToken": "abc-def", "email": "a@exemple.fr"}')
    assert "eyJ" not in clean and "abc-def" not in clean and "a@exemple.fr" not in clean, clean
    assert "https://exemple.fr/combles" in clean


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
