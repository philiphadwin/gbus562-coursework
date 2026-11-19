"""A fixed pipeline for one supplier email, using the specialists in specialists.py.

  1. The supply analyst works out which orders are at risk.
  2. A customer notice for each order at risk (skipped if there are none).
  3. A reply to the supplier.

Every draft goes through the review step (writer, reviewer, up to 2 revisions, then the name
checks) and is saved in week-05/drafts. At the end it prints a summary: drafts saved, drafts
marked for a person, decisions for a person, and total tokens.

Run it from the top of the repository:
    .venv\\Scripts\\python.exe week-05\\pipeline.py --email week-05\\brookfield-bikes\\supplier-emails\\01-northgate-controller-delay.eml
Add --save run.txt to also write everything printed to a UTF-8 text file.
"""

import argparse
import asyncio
import sys
from pathlib import Path

import specialists as sp
import agents
from agents import ClaudeRefused, Tee, banner
from orgdata import OrgDataError


def print_summary(brief, results):
    """Shared with orchestrator.py. brief may be None if the analyst never ran."""
    brief = brief or {}
    saved = [r for r in results if r]
    flagged = [r for r in saved if r["needs_person"]]

    banner("Summary")
    print(f"\nDrafts saved: {len(saved)}")
    for r in saved:
        print(f"  - {r['label']}: {r['path']}")

    print(f"\nDrafts marked for a person: {len(flagged)}")
    for r in flagged:
        print(f"  - {r['label']}")
        for f in r["flags"]:
            print(f"      * {f}")

    decisions = brief.get("decisions_for_a_person", [])
    print(f"\nDecisions for a person: {len(decisions)}")
    for d in decisions:
        print(f"  - {d}")

    usage = sp.claude().usage
    inp, out = usage.totals()
    print(f"\nTotal tokens: {inp + out:,} ({inp:,} input, {out:,} output)\n")
    print(usage.table())


async def run(email_path):
    email = sp.load_email(email_path)
    tag = Path(email_path).stem
    banner(f"Pipeline for {Path(email_path).name}, company {agents.ORG_DIR.name}  "
           f"(model {sp.MODEL})")
    print(sp.data().org.describe_columns())

    banner("Step 1: supply analyst")
    brief = await sp.run_analyst(email)

    results = []
    at_risk = brief["orders_at_risk"]
    if at_risk:
        banner(f"Step 2: customer notices ({len(at_risk)} order(s) at risk)")
        for o in at_risk:
            r = sp.reviewed_customer_notice(sp.order_facts(o), tag)
            r["label"] = f"Customer notice for {o['order_id']}"
            results.append(r)
    else:
        banner("Step 2: customer notices - skipped, no orders at risk")

    banner("Step 3: reply to the supplier")
    r = sp.reviewed_supplier_reply(email, brief, tag)
    if r:
        r["label"] = "Supplier reply"
    results.append(r)

    print_summary(brief, results)


def cli(run_fn, description):
    """--email, --org and --save, shared with orchestrator.py. run_fn(email_path) is async."""
    p = argparse.ArgumentParser(description=description)
    p.add_argument("--email", required=True, help="path of one supplier email (.eml)")
    p.add_argument("--org", help="company folder: a path, or a folder name under week-05 "
                                 "(default: brookfield-bikes)")
    p.add_argument("--save", metavar="FILE", help="also write everything printed to this file")
    args = p.parse_args()

    if not Path(args.email).is_file():
        sys.exit(f"No such email file: {args.email}")
    try:
        sp.use_org(args.org)
        sp.data()  # read the CSV files now, so a bad folder fails before any Claude call
    except OrgDataError as e:
        sys.exit(f"Can't use that company folder: {e}")
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

    log = None
    if args.save:
        save = Path(args.save)
        save.parent.mkdir(parents=True, exist_ok=True)
        log = open(save, "w", encoding="utf-8")
        # stderr too, so the MCP server's log lines land in the file.
        sys.stdout, sys.stderr = Tee(sys.stdout, log), Tee(sys.stderr, log)
    try:
        asyncio.run(run_fn(args.email))
    except ClaudeRefused as e:
        print(f"\nStopped: {e}")
        sys.exit(1)
    finally:
        if log:
            sys.stdout, sys.stderr = sys.__stdout__, sys.__stderr__
            log.close()
            print(f"Saved the output to {Path(args.save).resolve()}")


def main():
    cli(run, "Run the specialists on one supplier email, in a fixed order.")


if __name__ == "__main__":
    main()
