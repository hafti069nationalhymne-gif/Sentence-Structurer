"""Benchmark local models for the only AI task: rewording a proof warmer or shorter.

Uses real proofs from the engine (English and German), the app's own prompts and the app's own checks.
Usage: uv run python scripts/benchmark_tone.py MODEL [MODEL ...] [--out results.json]
Needs a local Ollama at http://127.0.0.1:11434 with the models pulled.
"""
from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.engine import ai  # noqa: E402
from app.engine.context import build_context  # noqa: E402
from app.engine.recommend import build_one  # noqa: E402
from app.engine.select import choose, mandatory_appends, select  # noqa: E402
from app.engine.validate import Segment, check_segments  # noqa: E402
from app.knowledge import get_knowledge, split_ids  # noqa: E402
from app.library import get_library  # noqa: E402
from app.ollama_client import OllamaClient  # noqa: E402

TICKETS = [
    ("textile recycled content", {"segment_rules": ["TX01", "TX02", "EN03"], "audience": "consumers", "channel": "label",
      "topic": "recycled_content", "scope": "part", "part": "outer fabric", "evidence": "third_party_certificate",
      "facts": {"X": "60", "material": "polyester", "scheme": "Global Recycled Standard", "ID": "GRS-2025-0042"}}),
    ("packaging recyclability", {"segment_rules": ["PK01", "PK02"], "segment_name": "Packing", "audience": "consumers",
      "channel": "packaging", "topic": "recyclability", "scope": "part", "part": "bottle body", "evidence": "test_report",
      "method": "ppwr_not_adopted", "facts": {"collection_stream": "yellow_bin"}}),
    ("company net-zero target", {"segment": "company", "audience": "consumers", "channel": "website",
      "topic": "company_climate_target", "scope": "company", "evidence": "internal_measurement",
      "facts": {"X": "90", "target_year": "2040", "base_year": "2020", "interim_year": "2030", "Y": "50",
                "ghg_scope": "Scope 1, 2 and 3"}}),
    ("electronics substance limits (skipped by default)", {"segment_rules": ["EE01", "EN01"], "product_type": "electronics",
      "audience": "consumers", "channel": "website", "topic": "free_from_substances", "scope": "whole_product",
      "evidence": "supplier_declaration", "facts": {"substance": "lead", "product_category": "eee", "legal_act": "RoHS"}}),
    ("renewable electricity at a site", {"segment": "company", "audience": "consumers", "channel": "advertising",
      "topic": "renewable_electricity", "scope": "company", "evidence": "supplier_declaration", "method": "go",
      "facts": {"X": "80", "Y": "3"}}),
]


def segment_with(kb, rules, name=None):
    for row in kb.eclass:
        if set(rules) <= set(split_ids(row["product_rule_ids"])) and (name is None or name.lower() in row["segment_name"].lower()):
            return row["eclass_segment"]
    raise LookupError(rules)


def cases(kb, lib):
    out = []
    for label, a in TICKETS:
        a = dict(a)
        rules, name = a.pop("segment_rules", None), a.pop("segment_name", None)
        if rules:
            a["segment"] = segment_with(kb, rules, name)
        a["reference_year"] = "2025"
        for lang in ("en", "de"):
            ctx = build_context({**a, "language": lang, "use_date": "2026-12-01"}, kb, lib)
            usable, _, _ = select(ctx, lib, kb)
            appends, _ = mandatory_appends(ctx, lib, kb)
            for m in choose(usable, ctx)[:1]:
                b = build_one(m, ctx, lib, kb, appends, lang)
                if not b.problems:
                    out.append((label, lang, ctx, b))
    return out


def run(model: str, kb, lib, all_cases) -> dict:
    client = OllamaClient("http://127.0.0.1:11434", 600)
    t0 = time.perf_counter()
    client.warm_up(model)
    load_s = time.perf_counter() - t0
    rows = []
    for label, lang, ctx, b in all_cases:
        src, t = b.segments[0].text, b.match.template
        for tone in ai.TONES:
            def recheck(text, ctx=ctx, b=b, t=t, lang=lang):
                return check_segments([Segment(text, t)] + b.segments[1:], lang, ctx, lib, kb, b.values)
            t1 = time.perf_counter()
            out, log = ai.rewrite_tone(client, model, src, lang, tone, b.values, recheck)
            secs = time.perf_counter() - t1
            rows.append({"case": label, "lang": lang, "tone": tone, "source": src, "output": out,
                         "accepted": out is not None, "first_try": bool(out) and "attempt 1" in log[-1],
                         "seconds": round(secs, 1), "log": log})
            print(f"  {model:18s} {lang} {tone:5s} {'OK ' if out else 'REJ'} {secs:5.1f}s  {(out or log[-1])[:110]}", flush=True)
    client.unload(model)  # free the memory for the next model
    acc = [r for r in rows if r["accepted"]]
    shorts = [r for r in acc if r["tone"] == "short"]
    return {
        "model": model, "load_seconds": round(load_s, 1), "n": len(rows),
        "accepted": len(acc), "first_try": sum(r["first_try"] for r in rows),
        "accepted_en": sum(r["accepted"] for r in rows if r["lang"] == "en"),
        "accepted_de": sum(r["accepted"] for r in rows if r["lang"] == "de"),
        "median_seconds": round(statistics.median(r["seconds"] for r in rows), 1),
        "short_length_ratio": round(statistics.mean(len(r["output"]) / len(r["source"]) for r in shorts), 2) if shorts else None,
        "rows": rows,
    }


def main(argv: list[str]) -> int:
    out_path = Path(argv[argv.index("--out") + 1]) if "--out" in argv else None
    models = [a for a in argv[1:] if not a.startswith("--") and (out_path is None or a != str(out_path))]
    kb, lib = get_knowledge(), get_library()
    all_cases = [c for c in cases(kb, lib) if c[0] in ("textile recycled content", "packaging recyclability",
                                                     "company net-zero target")]
    print(f"{len(all_cases)} sentences x {len(ai.TONES)} tones per model")
    results = []
    for m in models:
        results.append(run(m, kb, lib, all_cases))
        r = results[-1]
        print(f"== {m}: accepted {r['accepted']}/{r['n']} (first try {r['first_try']}), EN {r['accepted_en']}, "
              f"DE {r['accepted_de']}, median {r['median_seconds']} s, load {r['load_seconds']} s, "
              f"short ratio {r['short_length_ratio']}", flush=True)
        if out_path:
            out_path.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
