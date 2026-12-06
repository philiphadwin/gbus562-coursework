"""Compare Claude models on the capstone user story generator (capstone/story_tool.py).

Every case in week-06/test-cases.csv runs through generate_stories() on each model named with
--models. PASS or FAIL uses the checks imported from week-06/evaluate.py: the code checks
always, and with --grade your own PASS or FAIL for needs_judgment cases that pass them.

Every case on every model appends exactly one JSON line to week-07/runs/compare.jsonl
(timestamp, model, case_id, input, output, input_tokens, output_tokens, seconds, result).
The file is only ever appended to. At the end the whole file is read and a table is printed
per model: passed (N of M over all its logged runs), average cost per run from
week-07/prices.csv, and average seconds per run.

The API key is read by story_tool.load_api_key(): ANTHROPIC_API_KEY, or "API-Key.txt" /
"API Key.txt" in the folder above the repository. It is never written to a file.

Usage (from the repo root):
    .venv\\Scripts\\python.exe week-07\\compare.py --models claude-sonnet-5 claude-haiku-5-5
    .venv\\Scripts\\python.exe week-07\\compare.py --models claude-haiku-5-5 --only T01
    .venv\\Scripts\\python.exe week-07\\compare.py --models claude-sonnet-5 --grade --save week-07\\runs\\compare-1.txt
"""

import argparse
import csv
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO / "week-06"))
from evaluate import code_checks, grade_by_hand  # noqa: E402  (also imports capstone/story_tool)
import story_tool  # noqa: E402  (the same module evaluate.py loaded)

CASES_FILE = REPO / "week-06" / "test-cases.csv"
PRICES_FILE = HERE / "prices.csv"
LOG_FILE = HERE / "runs" / "compare.jsonl"

printed = []  # every line printed to stdout, for --save


def out(line=""):
    print(line, flush=True)
    printed.append(line)


def load_prices():
    with PRICES_FILE.open(newline="", encoding="utf-8-sig") as f:
        return {row["model"].strip(): (float(row["input_per_million"]),
                                       float(row["output_per_million"]))
                for row in csv.DictReader(f)}


def load_cases(only):
    with CASES_FILE.open(newline="", encoding="utf-8-sig") as f:
        cases = list(csv.DictReader(f))
    if only:
        cases = [c for c in cases if c["id"].strip().upper() == only.strip().upper()]
        if not cases:
            sys.exit(f"No case with id {only} in {CASES_FILE.name}.")
    return cases


def append_log(entry):
    """Append exactly one line. The file is opened in append mode only, never rewritten."""
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def run_case(case, model, client, collection, glossary, grade):
    usage = story_tool.new_usage()
    start = time.perf_counter()
    try:
        result = story_tool.generate_stories(case["request"], client=client, collection=collection,
                                             verbose=False, usage=usage, model=model)
        reasons = code_checks(case, result, glossary)
        if (grade and not reasons
                and (case.get("needs_judgment") or "").strip().lower() == "yes"):
            reason = grade_by_hand(case, result)
            if reason:
                reasons = [reason]
    except (story_tool.anthropic.APIError, RuntimeError, ValueError, KeyError) as e:
        result = {"error": f"{type(e).__name__}: {e}"}
        reasons = [f"error: {type(e).__name__}: {e}"]
    seconds = usage.get("seconds", round(time.perf_counter() - start, 1))
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": model,
        "case_id": case["id"].strip(),
        "input": case["request"],
        "output": result,
        "input_tokens": int(usage["input"] + usage["cache_write"] + usage["cache_read"]),
        "output_tokens": int(usage["output"]),
        "seconds": seconds,
        "result": "FAIL" if reasons else "PASS",
    }
    return entry, reasons


def summary(prices):
    """Read the whole log and print one row per model."""
    stats = {}
    with LOG_FILE.open(encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                e = json.loads(line)
                s = stats.setdefault(e["model"], {"runs": 0, "passed": 0, "cost": 0.0, "secs": 0.0})
                in_p, out_p = prices.get(e["model"], (None, None))
                s["runs"] += 1
                s["passed"] += e["result"] == "PASS"
                s["secs"] += float(e["seconds"])
                if in_p is None:
                    s["cost"] = None
                elif s["cost"] is not None:
                    s["cost"] += (e["input_tokens"] * in_p + e["output_tokens"] * out_p) / 1_000_000
            except (ValueError, KeyError, TypeError) as err:
                print(f"warning: skipped line {n} of {LOG_FILE.name}: {err}", file=sys.stderr)

    headers = ["Model", "Passed", "Cost per run", "Avg seconds"]
    rows = [[m, f"{s['passed']} of {s['runs']}",
             f"${s['cost'] / s['runs']:.4f}" if s["cost"] is not None else "n/a",
             f"{s['secs'] / s['runs']:.1f}"] for m, s in stats.items()]
    widths = [max(len(x) for x in col) for col in zip(headers, *rows)]
    out()
    out(f"All runs in runs/{LOG_FILE.name}:")
    out("  ".join(h.ljust(w) for h, w in zip(headers, widths)))
    out("  ".join("-" * w for w in widths))
    for row in rows:
        out("  ".join(v.ljust(w) for v, w in zip(row, widths)))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Compare Claude models on the story generator.")
    parser.add_argument("--models", nargs="+", required=True, help="model IDs from prices.csv")
    parser.add_argument("--grade", action="store_true",
                        help="grade needs_judgment cases by hand after the code checks pass")
    parser.add_argument("--only", metavar="ID", help="run only this case")
    parser.add_argument("--save", metavar="PATH", help="also write everything printed to this file")
    args = parser.parse_args()

    prices = load_prices()
    unknown = [m for m in args.models if m not in prices]
    if unknown:
        sys.exit(f"Not in {PRICES_FILE.name}: {', '.join(unknown)}. "
                 f"Known models: {', '.join(prices)}.")
    cases = load_cases(args.only)

    try:
        client = story_tool.anthropic.Anthropic(api_key=story_tool.load_api_key())
    except RuntimeError as e:
        sys.exit(str(e))
    collection = story_tool.get_collection()
    glossary = story_tool.load_glossary()

    for model in args.models:
        for case in cases:
            print(f"running {model} {case['id'].strip()} ...", file=sys.stderr, flush=True)
            entry, reasons = run_case(case, model, client, collection, glossary, args.grade)
            append_log(entry)
            line = f"{model} {entry['case_id']} {entry['result']}"
            out(f"{line} - {'; '.join(reasons)}" if reasons else line)

    summary(prices)

    if args.save:
        path = Path(args.save)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(printed) + "\n", encoding="utf-8")
        print(f"Saved {path}", file=sys.stderr)


if __name__ == "__main__":
    main()
