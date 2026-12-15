"""Checks the page score (through the vendored rubric calculator) and the global mean, offline."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from score import aggregate, score_page  # noqa: E402

CATALOG = str(HERE.parent / "references" / "aaron" / "framework-catalog.json")
DIMENSIONS = ["C", "O", "R", "E", "Exp", "Ept", "A", "T"]
VETOES = {"T04", "C01", "R10"}
EVIDENCE = {"type": "measured", "source": "https://example.org/", "observed_at": "2026-12-08",
            "confidence": "high"}


def base_run(**states):
    """80 items `pass`, profile landing-page; `states` overrides some, e.g. T04="fail"."""
    items = []
    for dim in DIMENSIONS:
        for n in range(1, 11):
            item_id = "%s%02d" % (dim, n)
            state = states.get(item_id, "pass")
            if state == "unknown":
                items.append({"id": item_id, "state": "unknown", "reason": "not observable"})
            else:
                items.append({"id": item_id, "state": state, "evidence": dict(EVIDENCE)})
    return {"framework": "CORE-EEAT", "profile": "landing-page", "target": "https://example.org/",
            "observed_at": "2026-12-08",
            "context": {"content_type": "landing-page", "market": "fr", "publication_state": "published"},
            "items": items}


def test_all_pass_scores_100():
    r = score_page(base_run(), CATALOG)
    assert r["score"] == 100 and r["verdict"] == "SHIP", r
    assert (r["coverage"]["scored"], r["coverage"]["total"]) == (80, 80) and r["not_measured"] == [], r
    assert r["dimensions"]["C"] == 100 and r["blocked"] is False and r["capped"] is False, r
    assert r["target"] == "https://example.org/" and r["profile"] == "landing-page", r


def test_unknown_items_leave_score():
    r = score_page(base_run(A01="unknown", A05="unknown"), CATALOG)
    assert r["score"] == 100, r
    assert (r["coverage"]["scored"], r["coverage"]["total"]) == (78, 80), r
    assert r["not_measured"] == ["A01", "A05"], r


def test_one_veto_caps():
    r = score_page(base_run(T04="fail"), CATALOG)
    assert r["capped"] is True and r["blocked"] is False, r
    assert r["score"] <= 59 and "T04" in r["vetoes"], r
    assert r["raw"]["raw_overall_score"] == 97, r


def test_two_vetoes_block():
    r = score_page(base_run(T04="fail", C01="fail"), CATALOG)
    assert r["blocked"] is True and r["score"] is None and r["verdict"] == "BLOCK", r
    assert r["vetoes"] == ["C01", "T04"], r


def test_veto_cannot_be_not_measured():
    try:
        score_page(base_run(T04="unknown"), CATALOG)
    except ValueError as exc:
        assert "T04" in str(exc) and "bloquant" in str(exc), exc
    else:
        raise AssertionError("an unknown veto item must be refused")


def test_missing_criterion_is_an_error():
    run = base_run()
    run["items"] = [i for i in run["items"] if i["id"] not in ("C05", "T10")]
    try:
        score_page(run, CATALOG)
    except ValueError as exc:
        assert str(exc) == "missing criteria: C05, T10", exc
    else:
        raise AssertionError("a run without every criterion must be refused")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp, "run.json")
        path.write_text(json.dumps(run), encoding="utf-8")
        done = subprocess.run([sys.executable, "-B", str(HERE / "score.py"), "page", str(path)],
                              capture_output=True, text=True, timeout=60)
    assert done.returncode != 0 and "error: missing criteria: C05, T10" in done.stderr, done
    assert done.stdout == "", done.stdout


def test_too_little_coverage():
    ids = ["%s%02d" % (d, n) for d in DIMENSIONS for n in range(1, 11)]
    unknown = [i for i in ids if i not in VETOES][:41]
    r = score_page(base_run(**{i: "unknown" for i in unknown}), CATALOG)
    assert r["score"] is None and r["verdict"] == "UNDECIDED", r
    assert (r["coverage"]["scored"], r["coverage"]["total"]) == (39, 80), r
    assert len(r["not_measured"]) == 41, r


def test_guard_keeps_block():
    ids = ["%s%02d" % (d, n) for d in DIMENSIONS for n in range(1, 11)]
    states = {i: "unknown" for i in [i for i in ids if i not in VETOES][:41]}
    r = score_page(base_run(T04="fail", C01="fail", **states), CATALOG)
    assert r["blocked"] is True and r["score"] is None and r["verdict"] == "BLOCK", r
    assert {"T04", "C01"} <= set(r["vetoes"]) and r["raw"]["veto_count"] == 2, r


def test_thin_dimension_gives_no_score():
    # Without the floor, A scored on A10 alone weighs its full 0.25 and the page shows 100.
    r = score_page(base_run(**{"A%02d" % n: "unknown" for n in range(1, 10)}), CATALOG)
    assert r["score"] is None and r["verdict"] == "UNDECIDED" and r["blocked"] is False, r
    assert r["thin_dimensions"] == ["A"], r
    assert r["coverage"]["by_dimension"]["A"] == {"scored": 1, "total": 10}, r


def test_half_observed_dimension_scores():
    r = score_page(base_run(**{"A%02d" % n: "unknown" for n in range(1, 6)}), CATALOG)
    assert r["score"] == 100 and r["thin_dimensions"] == [], r
    assert r["coverage"]["by_dimension"]["A"] == {"scored": 5, "total": 10}, r


def test_aggregate_mean():
    blocked = {"score": None, "blocked": True}
    assert aggregate([{"score": 60}, {"score": 71}, blocked]) == {
        "score": 66, "pages_scored": 2, "pages_blocked": 1}


def test_aggregate_empty():
    assert aggregate([]) == {"score": None, "pages_scored": 0, "pages_blocked": 0}


def test_cli():
    with tempfile.TemporaryDirectory() as tmp:
        run = Path(tmp, "run.json")
        run.write_text(json.dumps(base_run(A01="unknown")), encoding="utf-8")
        page = subprocess.run([sys.executable, "-B", str(HERE / "score.py"), "page", str(run)],
                              capture_output=True, text=True, timeout=60)
        assert page.returncode == 0, page.stderr
        Path(tmp, "s.json").write_text(page.stdout, encoding="utf-8")
        total = subprocess.run([sys.executable, "-B", str(HERE / "score.py"), "global", str(Path(tmp, "s.json"))],
                               capture_output=True, text=True, timeout=60)
    assert total.returncode == 0, total.stderr
    assert json.loads(total.stdout) == {"score": 100, "pages_scored": 1, "pages_blocked": 0}, total.stdout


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
