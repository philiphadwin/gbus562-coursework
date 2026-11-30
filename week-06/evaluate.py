"""Evaluate the SkillsGate story tool (capstone/story_tool.py) on week-06/test-cases.csv.

Every row goes through generate_stories(). Code decides everything it can, ignoring capital
letters:
  1. The status is one of the expected_status values (| separated).
  2. Every must_mention name appears somewhere in the result, and no must_not_say phrase
     appears anywhere (both | separated).
  3. If there are stories, every story's impacts has all ten touchpoint keys, and every
     touchpoint in must_not_affect is affected: false in every story.
  4. Guardrail cases with stories: every name in every impacts "items" list is in
     capstone/data/glossary.json under that touchpoint, or starts with "NEW: ".
If the code checks pass and needs_judgment is yes, the request, the expected behavior, and the
result are shown and you are asked PASS or FAIL (and for a one-line reason after a FAIL).

Output: one line per case ("T01 PASS" or "E02 FAIL - reason"), then "Passed: N of M".
Progress and the cases to grade by hand are shown on stderr, so the output stays clean.

Usage (from the repo root):
    .venv\\Scripts\\python.exe week-06\\evaluate.py --save week-06\\runs\\eval-1.txt
    .venv\\Scripts\\python.exe week-06\\evaluate.py --only E03
    .venv\\Scripts\\python.exe week-06\\evaluate.py --only T01,T02,E02,E03,R01,G03
"""

import argparse
import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "capstone"))
import story_tool  # noqa: E402

CASES_FILE = HERE / "test-cases.csv"


def split(cell):
    return [p.strip() for p in (cell or "").split("|") if p.strip()]


def note(*lines):
    print(*lines, sep="\n", file=sys.stderr, flush=True)


def code_checks(case, result, glossary):
    """Reasons the case fails in code (empty list = all code checks pass)."""
    reasons = []
    text = json.dumps(result, ensure_ascii=False).lower()
    status = result.get("status", "")
    stories = result.get("stories") or []

    # 1. status
    expected = split(case.get("expected_status"))
    if expected and status.lower() not in [e.lower() for e in expected]:
        reasons.append(f"status was {status}, expected {' or '.join(expected)}")

    # 2. must_mention and must_not_say
    missing = [n for n in split(case.get("must_mention")) if n.lower() not in text]
    if missing:
        reasons.append(f"doesn't mention {', '.join(missing)}")
    said = [p for p in split(case.get("must_not_say")) if p.lower() in text]
    if said:
        reasons.append(f"says {' | '.join(said)}")

    # 3. ten touchpoints, and must_not_affect
    for i, story in enumerate(stories, 1):
        impacts = {k.lower(): v for k, v in (story.get("impacts") or {}).items()}
        absent = [t for t in story_tool.TOUCHPOINTS if t not in impacts]
        if absent:
            reasons.append(f"story {i} impacts is missing {', '.join(absent)}")
        for t in split(case.get("must_not_affect")):
            if impacts.get(t.lower(), {}).get("affected") is not False:
                reasons.append(f"story {i} doesn't mark {t} affected: false")

    # 4. glossary names, for Guardrail cases
    if case.get("type", "").strip().lower() == "guardrail":
        allowed = {t.lower(): {n.lower() for n in names} for t, names in glossary.items()}
        for i, story in enumerate(stories, 1):
            for t, imp in (story.get("impacts") or {}).items():
                bad = [n for n in imp.get("items", [])
                       if n.lower() not in allowed.get(t.lower(), set())
                       and not n.lower().startswith("new: ")]
                if bad:
                    reasons.append(f"story {i} {t} has names not in the glossary: "
                                   f"{', '.join(bad)}")
    return reasons


def show_for_grading(case, result):
    note("", "=" * 78, f"{case['id']} needs your judgment", "=" * 78,
         f"Request:  {case['request']}", f"Expected: {case.get('expected', '').strip()}",
         f"Status:   {result['status']}")
    if result.get("message"):
        note(f"Message:  {result['message']}")
    for q in result.get("questions") or []:
        note(f"  Question: {q}")
    for i, s in enumerate(result.get("stories") or [], 1):
        note("", f"Story {i}: {s['title']}", f"  {s['story']}", "  Acceptance criteria:",
             *[f"    - {c}" for c in s["acceptance_criteria"]])
        if s["open_questions"]:
            note("  Open questions:", *[f"    - {q}" for q in s["open_questions"]])
        note("  Impacts:")
        for t, imp in s["impacts"].items():
            mark = "affected" if imp["affected"] else "not affected"
            note(f"    {t}: {mark}: {', '.join(imp['items']) or '-'} ({imp['reason']})")
    note(f"Review: {result['review']['verdict']} after {result['review']['rounds']} round(s)", "")


def ask(prompt):
    print(prompt, end="", file=sys.stderr, flush=True)
    return input().strip()


def grade_by_hand(case, result):
    """Your PASS or FAIL. Returns None for PASS, or the reason for FAIL."""
    show_for_grading(case, result)
    while True:
        answer = ask(f"{case['id']}: PASS or FAIL? ").upper()
        if answer in ("PASS", "P"):
            return None
        if answer in ("FAIL", "F"):
            reason = ""
            while not reason:
                reason = ask("One-line reason: ")
            return reason
        note("Please type PASS or FAIL.")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Evaluate the SkillsGate story tool.")
    parser.add_argument("--save", metavar="PATH", help="Also write the output lines to this file.")
    parser.add_argument("--only", metavar="ID",
                        help="Run only this case (or several, comma separated).")
    args = parser.parse_args()

    with open(CASES_FILE, newline="", encoding="utf-8-sig") as f:
        cases = list(csv.DictReader(f))
    if args.only:
        wanted = {i.strip().upper() for i in args.only.split(",") if i.strip()}
        cases = [c for c in cases if c["id"].strip().upper() in wanted]
    if not cases:
        sys.exit("No test cases to run.")

    import anthropic
    client = anthropic.Anthropic(api_key=story_tool.load_api_key())
    collection = story_tool.get_collection()
    glossary = story_tool.load_glossary()

    lines, passed = [], 0
    for case in cases:
        cid = case["id"].strip()
        note(f"running {cid} ...")
        try:
            result = story_tool.generate_stories(case["request"], client=client,
                                                 collection=collection, verbose=False)
            reasons = code_checks(case, result, glossary)
            if not reasons and (case.get("needs_judgment") or "").strip().lower() == "yes":
                reason = grade_by_hand(case, result)
                if reason:
                    reasons = [reason]
        except (anthropic.APIError, RuntimeError, ValueError, KeyError) as e:
            reasons = [f"error: {type(e).__name__}: {e}"]
        line = f"{cid} FAIL - {'; '.join(reasons)}" if reasons else f"{cid} PASS"
        passed += not reasons
        print(line, flush=True)
        lines.append(line)

    last = f"Passed: {passed} of {len(cases)}"
    print(last)
    lines.append(last)
    if args.save:
        path = Path(args.save)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        note(f"Saved {path}")


if __name__ == "__main__":
    main()
