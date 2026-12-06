"""Compare Claude models on the Ridgeway order reader.

Runs every case in ridgeway/test-cases.csv through orders.py on each model, checks the
result in code, logs each case to runs/compare_orders.jsonl, and prints a cost/speed table.

Usage:
    python compare_orders.py --models claude-sonnet-5 claude-haiku-5-5
    python compare_orders.py --models claude-sonnet-5,claude-haiku-5-5 --volume 6000
"""

import argparse
import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import anthropic

from orders import build_system_prompt, make_client, read_order

HERE = Path(__file__).resolve().parent
CASES_FILE = HERE / "ridgeway" / "test-cases.csv"
PRICES_FILE = HERE / "prices.csv"
LOG_FILE = HERE / "runs" / "compare_orders.jsonl"


def load_cases() -> list[dict]:
    with CASES_FILE.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_prices() -> dict[str, tuple[float, float]]:
    with PRICES_FILE.open(newline="", encoding="utf-8") as f:
        return {
            row["model"].strip(): (float(row["input_per_million"]), float(row["output_per_million"]))
            for row in csv.DictReader(f)
        }


def parse_expected_lines(text: str) -> Counter:
    """'CT-16:2|LD-HC:2' -> Counter({('CT-16', 2): 1, ('LD-HC', 2): 1})."""
    lines = Counter()
    for part in filter(None, (p.strip() for p in text.split("|"))):
        sku, qty = part.split(":")
        lines[(sku.strip(), int(qty))] += 1
    return lines


def normalize_quantity(q):
    """Accept 2, 2.0 or '2' as the integer 2; leave anything else as it is so it fails the match."""
    try:
        f = float(q)
        return int(f) if f.is_integer() else f
    except (TypeError, ValueError):
        return q


def fmt_lines(lines: Counter) -> str:
    return "|".join(f"{sku}:{qty}" for (sku, qty) in sorted(lines.elements(), key=str)) or "(none)"


def check(case: dict, reply) -> list[str]:
    """Return the reasons the reply fails this case (empty list = PASS)."""
    if not isinstance(reply, dict):
        return ["reply is not a JSON object"]

    reasons = []
    expected = parse_expected_lines(case["expected_lines"])
    raw_lines = reply.get("lines")
    if not isinstance(raw_lines, list):
        reasons.append("'lines' missing or not a list")
    else:
        got = Counter()
        for line in raw_lines:
            if isinstance(line, dict):
                got[(str(line.get("sku", "")).strip(), normalize_quantity(line.get("quantity")))] += 1
            else:
                got[(repr(line), None)] += 1
        if got != expected:
            reasons.append(f"lines {fmt_lines(got)} != expected {fmt_lines(expected)}")

    expected_np = case["needs_person"].strip().lower() == "yes"
    got_np = reply.get("needs_person")
    if got_np is not expected_np:
        reasons.append(f"needs_person {got_np!r} != expected {expected_np}")
    return reasons


def cost(model: str, prices: dict, input_tokens: int, output_tokens: int):
    if model not in prices:
        return None
    in_price, out_price = prices[model]
    return (input_tokens * in_price + output_tokens * out_price) / 1_000_000


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare Claude models on the Ridgeway test cases.")
    parser.add_argument("--models", nargs="+", required=True,
                        help="model IDs, space- or comma-separated")
    parser.add_argument("--volume", type=int, default=6000, help="orders a month (default 6000)")
    args = parser.parse_args()

    models = [m.strip() for arg in args.models for m in arg.split(",") if m.strip()]
    cases = load_cases()
    prices = load_prices()
    client = make_client()
    system = build_system_prompt()
    LOG_FILE.parent.mkdir(exist_ok=True)

    summary = []
    for model in models:
        print(f"\n== {model}")
        if model not in prices:
            print(f"   (no row for {model} in prices.csv: cost will show as n/a)")
        passed, costs, seconds = 0, [], []

        for case in cases:
            record = {
                "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "model": model,
                "case_id": case["id"],
            }
            try:
                r = read_order(client, case["from"], case["email"], model, system)
                reasons = check(case, r["reply"])
                if r["stop_reason"] == "max_tokens":
                    reasons.insert(0, "reply cut off at max_tokens")
                elif r["stop_reason"] == "refusal":
                    reasons.insert(0, "model refused")
                record.update(input=r["input"], output=r["output"],
                              input_tokens=r["input_tokens"], output_tokens=r["output_tokens"],
                              seconds=round(r["seconds"], 3))
                seconds.append(r["seconds"])
                c = cost(model, prices, r["input_tokens"], r["output_tokens"])
                if c is not None:
                    costs.append(c)
            except anthropic.APIError as e:
                reasons = [f"API error: {getattr(e, 'message', e)}"]
                record.update(input=f"From: {case['from']}\n\n{case['email']}", output=None,
                              input_tokens=None, output_tokens=None, seconds=None)

            result = "FAIL" if reasons else "PASS"
            record["result"] = result
            with LOG_FILE.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record) + "\n")

            if result == "PASS":
                passed += 1
                print(f"   {case['id']}  PASS")
            else:
                print(f"   {case['id']}  FAIL  {'; '.join(reasons)}")

        avg_cost = sum(costs) / len(costs) if costs else None
        avg_secs = sum(seconds) / len(seconds) if seconds else None
        summary.append((model, passed, len(cases), avg_cost, avg_secs))

    # Summary table
    headers = ["Model", "Passed", "Avg cost/order", "Avg seconds", f"Monthly cost ({args.volume:,}/mo)"]
    rows = [
        [
            model,
            f"{p}/{n}",
            f"${c:.5f}" if c is not None else "n/a",
            f"{s:.2f}" if s is not None else "n/a",
            f"${c * args.volume:,.2f}" if c is not None else "n/a",
        ]
        for model, p, n, c, s in summary
    ]
    widths = [max(len(str(x)) for x in col) for col in zip(headers, *rows)]
    print()
    print("  ".join(h.ljust(w) for h, w in zip(headers, widths)))
    print("  ".join("-" * w for w in widths))
    for row in rows:
        print("  ".join(v.ljust(w) for v, w in zip(row, widths)))
    print(f"\nLogged to {LOG_FILE.relative_to(HERE.parent)}")


if __name__ == "__main__":
    main()
