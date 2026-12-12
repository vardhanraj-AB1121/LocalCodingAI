"""Compare completed model evaluation reports, refusing invalid/incomplete comparisons."""
from __future__ import annotations
import argparse
import json
from pathlib import Path


def compare(a: dict, b: dict) -> dict:
    if not a.get("summary", {}).get("complete") or not b.get("summary", {}).get("complete"):
        raise ValueError("Both evaluations must be complete with Docker behavioral tests")
    ids_a = {x["id"] for x in a["results"]}
    ids_b = {x["id"] for x in b["results"]}
    if ids_a != ids_b or len(ids_a) != len(a["results"]) or len(ids_b) != len(b["results"]):
        raise ValueError("Reports must evaluate the same unique benchmark case IDs")
    sa, sb = a["summary"], b["summary"]
    if sa["infrastructure_errors"] or sb["infrastructure_errors"]:
        raise ValueError("Benchmark infrastructure errors must be resolved first")
    return {"baseline": a["model"], "candidate": b["model"],
            "baseline_passed": sa["passed"], "candidate_passed": sb["passed"],
            "baseline_pass_rate": sa["pass_rate"], "candidate_pass_rate": sb["pass_rate"],
            "pass_rate_change": round(sb["pass_rate"] - sa["pass_rate"], 4),
            "baseline_tokens_per_second": sa.get("mean_output_tokens_per_second"),
            "candidate_tokens_per_second": sb.get("mean_output_tokens_per_second"),
            "recommendation": "KEEP ORIGINAL by default; review sample-by-sample results before any model change"}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("baseline", type=Path)
    p.add_argument("candidate", type=Path)
    args = p.parse_args()
    print(json.dumps(compare(json.loads(args.baseline.read_text(encoding="utf-8")),
                             json.loads(args.candidate.read_text(encoding="utf-8"))), indent=2))

if __name__ == "__main__":
    main()
