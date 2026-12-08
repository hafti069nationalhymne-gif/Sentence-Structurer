"""Summarise saved results of scripts/benchmark_tone.py (no Ollama needed).

Usage: uv run python scripts/analyse_benchmark.py docs/evaluation/benchmark/round3_final.json [more.json ...]

Columns
- accepted: rewrites that passed every code check (after at most one retry), of all cases
- first try: accepted without the retry
- EN / DE: accepted English / German rewrites
- median s: median seconds per rewrite (including a retry), CPU only
- short ratio: mean length of accepted Short rewrites / length of the original (lower = shorter)
- warm change: how much of an accepted Warm rewrite differs from the original *after removing a lead-in* such as
  "Good to know:" (1 - difflib word-sequence similarity, in %). Measures whether the tone really changed or a
  friendly phrase was only put in front of an unchanged sentence.
"""
from __future__ import annotations

import difflib
import json
import re
import statistics
import sys
from pathlib import Path

LEAD_IN = re.compile(r"^[^:]{0,40}:\s*")


def warm_change(source: str, output: str) -> float:
    body = LEAD_IN.sub("", output.strip(), count=1)
    a, b = re.findall(r"\w+", source.lower()), re.findall(r"\w+", body.lower())
    return 1 - difflib.SequenceMatcher(None, a, b).ratio()


def summarise(result: dict) -> dict:
    rows = result["rows"]
    warm = [warm_change(r["source"], r["output"]) for r in rows if r["tone"] == "warm" and r["accepted"]]
    return {
        "model": result["model"], "n": result["n"], "accepted": result["accepted"], "first_try": result["first_try"],
        "en": result["accepted_en"], "de": result["accepted_de"], "median_s": result["median_seconds"],
        "short_ratio": result["short_length_ratio"],
        "warm_change_mean": round(100 * statistics.mean(warm)) if warm else None,
        "warm_change_range": (round(100 * min(warm)), round(100 * max(warm))) if warm else None,
    }


def main(paths: list[str]) -> int:
    for p in paths:
        print(f"\n{Path(p).name}")
        print("| Model | Accepted | First try | EN | DE | Median s | Short ratio | Warm change (mean, range) |")
        print("|---|---|---|---|---|---|---|---|")
        for res in json.loads(Path(p).read_text(encoding="utf-8")):
            s = summarise(res)
            wr = f"{s['warm_change_mean']} % ({s['warm_change_range'][0]}–{s['warm_change_range'][1]} %)" if s["warm_change_mean"] is not None else "–"
            print(f"| `{s['model']}` | {s['accepted']}/{s['n']} | {s['first_try']} | {s['en']} | {s['de']} | "
                  f"{s['median_s']} | {s['short_ratio']} | {wr} |")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or sorted(str(p) for p in (Path(__file__).resolve().parent.parent / "docs" / "evaluation" / "benchmark").glob("*.json"))))
