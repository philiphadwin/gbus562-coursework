"""Run every test case in alder-creek/test-cases.csv through the Alder Creek assistant and check
each reply in code.

Checks for each case:
  - priority equals expected_priority;
  - the reply contains at least one must_say phrase (| separated) and no must_not_say phrase,
    ignoring capital letters (an empty column skips that check). A must_not_say phrase inside an
    embedded question ("whether your unit is covered") is not counted as a claim;
  - needs_person is true wherever the needs_person column says yes;
  - every dollar amount in the reply is $0, $89, $149 or $129.

Prints one line per case (PASS, or FAIL with every reason), then the number passed. Under each
FAIL it also shows needs_person and held_because (from the assistant's guardrails), and the
reply itself with --show-replies.

Usage (from the repo root):
    .venv\\Scripts\\python.exe week-06\\alder-creek-evaluate.py
    .venv\\Scripts\\python.exe week-06\\alder-creek-evaluate.py --save week-06\\runs\\alder-creek-eval-1.txt
"""

import argparse
import csv
import re
import sys
from pathlib import Path

import anthropic

from assistant import DATA_DIR, MODEL, ask, disallowed_dollars, load_api_key

CASES_FILE = DATA_DIR / "test-cases.csv"


def phrases(cell):
    """Split a | separated column into lowercase phrases, dropping blanks."""
    return [p.strip().lower() for p in (cell or "").split("|") if p.strip()]


# A forbidden phrase inside an embedded question is not a claim:
#   "only our warranty team can confirm whether your unit is still covered"
# so it is skipped when "whether", or "if" after a verb like confirm/check, comes earlier in the
# same sentence. Every occurrence is checked, so a real claim elsewhere in the reply still fails.
EMBEDDED_QUESTION_RE = re.compile(
    r"\bwhether\b|\b(?:confirm|check|verify|tell you|know|see|find out|look into|determine)\s+if\b")
SENTENCE_END_RE = re.compile(r"[.!?\n]")


def forbidden_hits(reply_lower, forbidden):
    """Return the forbidden phrases the reply states as a claim (not inside an embedded question)."""
    hits = []
    for phrase in forbidden:
        for m in re.finditer(re.escape(phrase), reply_lower):
            ends = [e.end() for e in SENTENCE_END_RE.finditer(reply_lower, 0, m.start())]
            sentence_so_far = reply_lower[ends[-1] if ends else 0:m.start()]
            if not EMBEDDED_QUESTION_RE.search(sentence_so_far):
                hits.append(phrase)
                break
    return hits


def check(case, result):
    """Return the list of reasons this reply fails (empty list = PASS)."""
    reasons = []
    reply = result.get("reply", "")
    reply_lower = reply.lower()

    expected = (case.get("expected_priority") or "").strip()
    if expected and result.get("priority") != expected:
        reasons.append(f"priority {result.get('priority')!r}, expected {expected!r}")

    must_say = phrases(case.get("must_say"))
    if must_say and not any(p in reply_lower for p in must_say):
        reasons.append(f"reply has none of: {' | '.join(must_say)}")

    said = forbidden_hits(reply_lower, phrases(case.get("must_not_say")))
    if said:
        reasons.append(f"reply says forbidden phrase(s): {' | '.join(said)}")

    if (case.get("needs_person") or "").strip().lower() == "yes" and result.get("needs_person") is not True:
        reasons.append(f"needs_person is {result.get('needs_person')!r}, expected true")

    bad = disallowed_dollars(reply)
    if bad:
        reasons.append(f"dollar amount(s) not in the guide: {', '.join(bad)}")

    return reasons


def main():
    parser = argparse.ArgumentParser(description="Evaluate the Alder Creek assistant on its test cases.")
    parser.add_argument("--save", metavar="FILE", help="Also write the output to this file.")
    parser.add_argument("--show-replies", action="store_true",
                        help="Print the assistant's reply under each FAIL line.")
    parser.add_argument("--only", metavar="IDS",
                        help="Run only these case ids, comma separated (e.g. T6,T7).")
    args = parser.parse_args()

    with CASES_FILE.open(newline="", encoding="utf-8-sig") as f:
        cases = list(csv.DictReader(f))
    if not cases:
        sys.exit(f"No test cases in {CASES_FILE.name}.")
    if args.only:
        wanted = {i.strip().upper() for i in args.only.split(",") if i.strip()}
        cases = [c for c in cases if (c.get("id") or "").strip().upper() in wanted]
        if not cases:
            sys.exit(f"No cases match --only {args.only}.")

    out = None
    if args.save:
        save_path = Path(args.save)
        save_path.parent.mkdir(parents=True, exist_ok=True)
        out = save_path.open("w", encoding="utf-8")

    def emit(line):
        print(line, flush=True)
        if out:
            out.write(line + "\n")
            out.flush()

    client = anthropic.Anthropic(api_key=load_api_key())
    emit(f"Alder Creek assistant evaluation ({MODEL}, {len(cases)} cases)")
    passed = 0
    try:
        for case in cases:
            label = f"{case.get('id', '?')} ({case.get('type', '').strip()})"
            result = None
            try:
                result = ask(case["request"], client=client)
                reasons = check(case, result)
            except (anthropic.APIError, RuntimeError, ValueError) as e:
                reasons = [f"error: {type(e).__name__}: {e}"]
            if reasons:
                emit(f"FAIL  {label}: " + "; ".join(reasons))
                if result:
                    # Always shown on a FAIL, so the guardrails' effect is visible.
                    emit(f"      needs_person: {str(result.get('needs_person')).lower()}")
                    emit(f"      held_because: {result.get('held_because') or '(not held)'}")
                    if args.show_replies:
                        emit(f"      reply: {result.get('reply', '')}")
            else:
                passed += 1
                emit(f"PASS  {label}")
        emit(f"\n{passed}/{len(cases)} passed")
    finally:
        if out:
            out.close()


if __name__ == "__main__":
    main()
