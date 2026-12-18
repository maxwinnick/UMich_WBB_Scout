"""Run tests/assistant_benchmark.yaml through the AI Assistant for one or more models; report pass rate and latency.

    .venv/bin/python tests/run_assistant_benchmark.py --models claude-opus-5-5,claude-sonnet-5-5
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import assistant

NUM = re.compile(r"-?\d[\d,]*\.?\d*")


def grade(answer: str, item: dict) -> tuple[bool, list[str]]:
    misses = [f"missing '{s}'" for s in item.get("contains", []) if s.lower() not in answer.lower()]
    nums = [float(n.replace(",", "")) for n in NUM.findall(answer) if n.replace(",", "").replace(".", "").lstrip("-")]
    for want in item.get("numbers", []):
        # accept percentages written as fractions and vice versa (58.2% vs 0.582)
        if not any(abs(n - want["value"]) <= want.get("tol", 0) or abs(n * 100 - want["value"]) <= want.get("tol", 0)
                   for n in nums):
            misses.append(f"no number ≈ {want['value']}")
    return not misses, misses


def run(model: str, items: list[dict]) -> dict:
    rows = []
    for item in items:
        t0, text, tools, err, usage = time.time(), [], [], None, None
        for ev in assistant.chat([{"role": "user", "content": item["q"]}], model):
            if ev["type"] == "text":
                text.append(ev["text"])
            elif ev["type"] == "tool_start":
                tools.append(ev["name"])
            elif ev["type"] == "error":
                err = ev["message"]
            elif ev["type"] == "done":
                usage = ev["usage"]
        answer = "".join(text)
        ok, misses = (False, [err]) if err else grade(answer, item)
        rows.append({"id": item["id"], "ok": ok, "s": round(time.time() - t0, 1), "tools": tools, "misses": misses,
                     "usage": usage, "answer": answer})
        print(f"  {'PASS' if ok else 'FAIL'} {item['id']:<22} {rows[-1]['s']:>6}s  tools={len(tools)}  {'; '.join(misses)}",
              flush=True)
    lat = sorted(r["s"] for r in rows)
    return {"model": model, "pass_rate": sum(r["ok"] for r in rows) / len(rows), "median_s": lat[len(lat) // 2],
            "max_s": lat[-1], "rows": rows}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default=",".join(m["id"] for m in assistant.DEFAULT_MODELS))
    ap.add_argument("--only", help="comma-separated question ids")
    ap.add_argument("--out", default=str(Path(__file__).with_name("assistant_benchmark_results.json")))
    a = ap.parse_args()
    if not assistant.api_key():
        sys.exit("No Anthropic API key: set ANTHROPIC_API_KEY (or anthropic_api_key in wbb-scout/.env) to run the benchmark.")
    items = yaml.safe_load(Path(__file__).with_name("assistant_benchmark.yaml").read_text())["questions"]
    if a.only:
        items = [i for i in items if i["id"] in a.only.split(",")]
    results = []
    for m in a.models.split(","):
        print(f"\n== {m}")
        results.append(run(m, items))
    print("\nmodel                 pass   median s   max s")
    for r in results:
        print(f"{r['model']:<20} {r['pass_rate']:>5.0%} {r['median_s']:>10} {r['max_s']:>7}")
    Path(a.out).write_text(json.dumps(results, indent=1, default=str))
    print(f"\nDetails: {a.out}")


if __name__ == "__main__":
    main()
