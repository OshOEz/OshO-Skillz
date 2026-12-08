#!/usr/bin/env python3
"""Page score through the vendored aaron rubric calculator, and the global mean of pages.

Usage:
  python3 score.py page <run.json>
  python3 score.py global <score1.json> [<score2.json> ...]
"""
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CALCULATOR = HERE / "aaron" / "rubric-score.py"
CATALOG = HERE.parent / "references" / "aaron" / "framework-catalog.json"
NOT_OBSERVABLE = "not observable with the tools available"
MAX_UNKNOWN = 40  # osho-geo guard: beyond this, a page score says too little to be given


def score_page(run, catalog_path):
    """Score one judged page; `unknown` items are set aside as not measured instead of blocking the score."""
    catalog = json.loads(Path(catalog_path).read_text(encoding="utf-8"))
    framework = catalog["frameworks"][run["framework"]]
    items = run["items"]
    not_measured = sorted(i["id"] for i in items if i.get("state") == "unknown")
    vetoes_unknown = [i for i in not_measured if i in framework["veto_items"]]
    if vetoes_unknown:
        raise ValueError("un critère bloquant doit être observé (pass, partial ou fail) : %s"
                         % ", ".join(vetoes_unknown))
    scored = sum(1 for i in items if i.get("state") in ("pass", "partial", "fail"))
    page = {"target": run.get("target", ""), "profile": run.get("profile", ""), "score": None,
            "verdict": "UNDECIDED", "blocked": False, "capped": False,
            "coverage": {"scored": scored, "total": len(items)}, "dimensions": {},
            "not_measured": not_measured, "vetoes": [], "raw": {}}
    if len(not_measured) > MAX_UNKNOWN:
        return page

    # The calculator accepts `na` only for conditional items: derive a catalog where the unknown ones are.
    policies = framework.setdefault("item_policies", {})
    for item_id in not_measured:
        policies[item_id] = {**policies.get(item_id, {}), "applicability": "conditional",
                             "condition": NOT_OBSERVABLE}
    derived_run = dict(run, items=[
        {"id": i["id"], "state": "na", "reason": i.get("reason") or NOT_OBSERVABLE}
        if i.get("state") == "unknown" else i for i in items])
    with tempfile.TemporaryDirectory() as tmp:
        catalog_file, run_file = Path(tmp, "catalog.json"), Path(tmp, "run.json")
        catalog_file.write_text(json.dumps(catalog), encoding="utf-8")
        run_file.write_text(json.dumps(derived_run), encoding="utf-8")
        done = subprocess.run([sys.executable, "-B", str(CALCULATOR), "--catalog", str(catalog_file),
                               "score", str(run_file)], capture_output=True, text=True, timeout=60)
    if done.returncode != 0:
        raise ValueError("rubric-score.py refused the run: %s" % done.stderr.strip())
    raw = json.loads(done.stdout)
    page.update({"score": raw.get("final_overall_score"), "verdict": raw["verdict"],
                 "capped": raw["cap_applied"], "vetoes": raw["veto_items_failed"], "raw": raw,
                 "dimensions": {k: math.floor(v) for k, v in raw.get("dimension_scores", {}).items()}})
    page["blocked"] = raw["verdict"] == "BLOCK" and page["score"] is None
    return page


def aggregate(scores):
    """Global score: mean of the pages that have a score, rounded half up."""
    values = [s["score"] for s in scores if s.get("score") is not None]
    return {"score": math.floor(sum(values) / len(values) + 0.5) if values else None,
            "pages_scored": len(values),
            "pages_blocked": sum(1 for s in scores if s.get("blocked"))}


def main(argv):
    if len(argv) == 2 and argv[0] == "page":
        result = score_page(json.loads(Path(argv[1]).read_text(encoding="utf-8")), str(CATALOG))
    elif len(argv) >= 2 and argv[0] == "global":
        result = aggregate([json.loads(Path(p).read_text(encoding="utf-8")) for p in argv[1:]])
    else:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except ValueError as exc:
        print("error: %s" % exc, file=sys.stderr)
        sys.exit(1)
