"""Four specialists that Brookfield's coordinators share, plus the review step.

  run_analyst(email)                  agent with the supply MCP tools; returns its brief (a dict)
  write_supplier_reply(email, brief)  one Claude call; customer names are removed first
  write_customer_notice(order)        one Claude call, given only that one order's facts
  review(draft, facts, recipient)     one Claude call; returns APPROVE or REVISE with reasons

  reviewed_supplier_reply(...) / reviewed_customer_notice(...)
      Run a writer, then the reviewer, revising at most MAX_REVISIONS times. Then check in code
      that no customer name is in a supplier draft and no supplier name is in a customer draft.
      The draft is saved in week-05/drafts and marked for a person if the reviewer never
      approved it, it fails the name check, or its order has a late penalty.

Every specialist reads its system prompt from brookfield-bikes/prompts on each call, so a
prompt edit takes effect on the next run. Every handoff is printed, with the tokens each
specialist used.

Try it on one email (runs the analyst, the supplier reply and one notice per order at risk):
    .venv\\Scripts\\python.exe week-05\\specialists.py week-05\\brookfield-bikes\\supplier-emails\\01-northgate-controller-delay.eml
"""

import argparse
import asyncio
import json
import re
import sys
from contextlib import AsyncExitStack
from email import policy
from email.parser import BytesParser
from pathlib import Path

from agents import (DRAFTS_DIR, Claude, ServerLog, banner, mcp_result_text, mcp_tool_to_claude,
                    open_mcp, parse_email, read_prompt, response_text, show_step, unwrap_group)
from supply_mcp_server import SupplyData

MODEL = "claude-sonnet-5"
MAX_TOOL_CALLS = 10
MAX_REVISIONS = 2

ANALYST, SUPPLIER_WRITER, CUSTOMER_WRITER, REVIEWER = (
    "analyst", "supplier-writer", "customer-writer", "reviewer")

# The analyst's brief, as fields in analyst.txt. Structured outputs make the final reply
# valid JSON in this shape.
_ORDER_AT_RISK = {
    "type": "object",
    "properties": {
        "order_id": {"type": "string"},
        "customer": {"type": "string"},
        "units_short": {"type": "integer"},
        "ship_day": {"type": "integer"},
        "ready_day": {"type": ["integer", "null"]},
        "late_penalty": {"type": "boolean"},
    },
    "required": ["order_id", "customer", "units_short", "ship_day", "ready_day", "late_penalty"],
    "additionalProperties": False,
}
BRIEF_SCHEMA = {
    "type": "object",
    "properties": {
        "part_id": {"type": "string"},
        "what_changed": {"type": "string"},
        "orders_at_risk": {"type": "array", "items": _ORDER_AT_RISK},
        "options": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"name": {"type": "string"},
                               "order_ids_at_risk": {"type": "array", "items": {"type": "string"}}},
                "required": ["name", "order_ids_at_risk"],
                "additionalProperties": False,
            },
        },
        "decisions_for_a_person": {"type": "array", "items": {"type": "string"}},
        "supplier_questions": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["part_id", "what_changed", "orders_at_risk", "options",
                 "decisions_for_a_person", "supplier_questions"],
    "additionalProperties": False,
}

_claude = None
_data = None


def claude():
    """One shared client per run, so token use adds up across all specialists."""
    global _claude
    if _claude is None:
        _claude = Claude()
    return _claude


def data():
    global _data
    if _data is None:
        _data = SupplyData()
    return _data


# ---------- printing ----------

def handoff(src, dst, what, payload=None):
    print(f"\n>>> HANDOFF  {src} -> {dst}: {what}")
    if payload is not None:
        text = payload if isinstance(payload, str) else json.dumps(payload, indent=2,
                                                                   ensure_ascii=False)
        print("    " + text.replace("\n", "\n    "))


def _call(agent, system, messages, **kwargs):
    """A Claude call for one specialist; prints the tokens it used."""
    r = claude().call(agent, system, messages, model=MODEL, **kwargs)
    t = claude().usage.by_agent[agent]
    print(f"    [{agent}] tokens this call: {r.usage.input_tokens:,} in / "
          f"{r.usage.output_tokens:,} out  (running total: {t['input_tokens']:,} in / "
          f"{t['output_tokens']:,} out)")
    return r


def print_token_table():
    banner("Tokens by specialist")
    print(claude().usage.table())


# ---------- names ----------

def customer_names():
    return sorted({o["customer"] for o in data().orders}, key=len, reverse=True)


def supplier_names():
    """Supplier companies and their contact people."""
    names = {p["supplier"] for p in data().parts.values()}
    for s in data().suppliers:
        names |= {s["supplier"], s["contact_name"]}
    return sorted(names, key=len, reverse=True)


def _name_patterns(names):
    """Each full name, plus a company's distinctive first word (e.g. "Northgate"), as
    whole-word, case-insensitive patterns."""
    common = {"city", "main", "blue", "green", "north", "south", "east", "west", "the"}
    pats = {}
    for n in names:
        # (?<!\w)...(?!\w) rather than \b, so names ending in "." (e.g. "Co.") still match.
        pats[n] = re.compile(rf"(?<!\w){re.escape(n)}(?!\w)", re.I)
        first = n.split()[0]
        if len(n.split()) > 1 and len(first) >= 6 and first.lower() not in common:
            pats.setdefault(first, re.compile(rf"(?<!\w){re.escape(first)}(?!\w)", re.I))
    return pats


def names_in(text, names):
    return [name for name, pat in _name_patterns(names).items() if pat.search(text)]


def remove_names(value, names, placeholder="[customer]"):
    """Copy of a str/dict/list with every name replaced. Drops 'customer' keys entirely."""
    if isinstance(value, str):
        for pat in _name_patterns(names).values():
            value = pat.sub(placeholder, value)
        return value
    if isinstance(value, dict):
        return {k: remove_names(v, names, placeholder) for k, v in value.items()
                if k != "customer"}
    if isinstance(value, list):
        return [remove_names(v, names, placeholder) for v in value]
    return value


# ---------- the analyst ----------

async def run_analyst(email, session=None):
    """Agent with the supply MCP tools. Stops after MAX_TOOL_CALLS tool calls and returns its
    brief as a dict. Pass an open MCP session to reuse it; otherwise one is started."""
    if session is None:
        async with AsyncExitStack() as stack:
            log = stack.enter_context(ServerLog())
            session = await open_mcp(stack, log)
            return await run_analyst(email, session)

    handoff("coordinator", ANALYST, "supplier email", email)
    tools = [mcp_tool_to_claude(t) for t in (await session.list_tools()).tools]
    messages = [{"role": "user", "content": email}]
    calls = 0
    while True:
        limit_hit = calls >= MAX_TOOL_CALLS
        if limit_hit:
            messages.append({"role": "user", "content":
                             f"You have used all {MAX_TOOL_CALLS} tool calls. Give your brief "
                             "now from the tool results you have."})
        r = _call(ANALYST, read_prompt("analyst"), messages, tools=tools,
                  json_schema=BRIEF_SCHEMA,
                  tool_choice={"type": "none"} if limit_hit else None)
        messages.append({"role": "assistant", "content": r.content})
        uses = [b for b in r.content if b.type == "tool_use"]
        if r.stop_reason != "tool_use" or not uses:
            break
        results = []
        for b in uses:
            if calls >= MAX_TOOL_CALLS:
                results.append({"type": "tool_result", "tool_use_id": b.id, "is_error": True,
                                "content": f"Not run: the limit of {MAX_TOOL_CALLS} tool calls "
                                           "was reached."})
                continue
            calls += 1
            try:
                res = await session.call_tool(b.name, b.input)
                text, is_error = mcp_result_text(res), bool(getattr(res, "is_error", False))
            except Exception as e:  # report the failure to Claude rather than crash
                text, is_error = f"Tool failed: {unwrap_group(e)}", True
            show_step(calls, ANALYST, b.name, b.input, text, is_error)
            results.append({"type": "tool_result", "tool_use_id": b.id, "content": text,
                            "is_error": is_error})
        messages.append({"role": "user", "content": results})

    brief = json.loads(response_text(r))
    handoff(ANALYST, "coordinator", f"brief ({calls} tool calls)", brief)
    return brief


# ---------- the writers and the reviewer ----------

def _writer_call(agent, prompt_name, user_text, previous=None):
    if previous is not None:
        draft, reasons = previous
        user_text += ("\n\n--- Your previous draft ---\n" + draft +
                      "\n\n--- The reviewer asked for these changes ---\n" + reasons +
                      "\n\nWrite the revised draft. Reply with the draft only.")
    r = _call(agent, read_prompt(prompt_name), [{"role": "user", "content": user_text}])
    return response_text(r)


def _supplier_input(email, brief):
    """The writer's input, with every customer name removed from both email and brief.
    Late penalties and Brookfield's internal decisions are left out too: they are contract
    terms with customers, which a supplier must not see."""
    names = customer_names()
    clean_email, clean_brief = remove_names(email, names), remove_names(brief, names)
    clean_brief.pop("decisions_for_a_person", None)
    for o in clean_brief.get("orders_at_risk", []):
        o.pop("late_penalty", None)
    text = (f"Supplier email:\n{clean_email}\n\nAnalyst brief (customer names removed):\n"
            f"{json.dumps(clean_brief, indent=2)}")
    return text, clean_brief


def write_supplier_reply(email, brief, _previous=None):
    """One Claude call. Customer names are removed from the email and brief first."""
    text, clean_brief = _supplier_input(email, brief)
    handoff("coordinator", SUPPLIER_WRITER, "supplier email + brief, customer names removed",
            clean_brief)
    draft = _writer_call(SUPPLIER_WRITER, "supplier-writer", text, _previous)
    handoff(SUPPLIER_WRITER, "coordinator", "draft supplier reply", draft)
    return draft


def order_facts(order_at_risk):
    """One order's facts for a customer notice, from the brief's entry and orders.csv.
    Nothing about the supplier or other orders."""
    o = next(x for x in data().orders if x["order_id"] == order_at_risk["order_id"])
    ready = order_at_risk.get("ready_day")
    return {
        "order_id": o["order_id"],
        "customer": o["customer"],
        "model": o["model"],
        "quantity": o["qty"],
        "planned_ship_day": o["ship_in_days"],
        "expected_ship_day": ready,
        "days_late": None if ready is None else ready - o["ship_in_days"],
        "late_penalty": o["late_penalty"],
    }


def notice_facts(order):
    """What the customer writer and reviewer see. No penalty (the writer must never mention
    one) and no ship-day numbers, which mean nothing to a customer: only days late."""
    keep = ("order_id", "customer", "model", "quantity", "days_late")
    return {k: order[k] for k in keep}


def write_customer_notice(order, _previous=None):
    """One Claude call, given only that one order's facts (see order_facts)."""
    facts = notice_facts(order)
    handoff("coordinator", CUSTOMER_WRITER, f"facts for order {order['order_id']}", facts)
    draft = _writer_call(CUSTOMER_WRITER, "customer-writer",
                         f"Order facts:\n{json.dumps(facts, indent=2)}", _previous)
    handoff(CUSTOMER_WRITER, "coordinator", f"draft notice for {order['order_id']}", draft)
    return draft


def review(draft, facts, recipient):
    """One Claude call. Returns {"verdict": "APPROVE" | "REVISE", "reasons": str}."""
    handoff("coordinator", REVIEWER, f"draft to a {recipient}")
    user = (f"Recipient: {recipient}\n\nFacts:\n{json.dumps(facts, indent=2)}\n\n"
            f"Draft:\n{draft}")
    text = response_text(_call(REVIEWER, read_prompt("reviewer"),
                               [{"role": "user", "content": user}]))
    first, _, rest = text.partition("\n")
    verdict = "APPROVE" if first.strip().strip("*#: ").upper().startswith("APPROVE") else "REVISE"
    result = {"verdict": verdict, "reasons": rest.strip() or first.strip()}
    handoff(REVIEWER, "coordinator", verdict, result["reasons"] if verdict == "REVISE" else None)
    return result


# ---------- the review step ----------

def _review_loop(write, facts, recipient):
    """write(previous) -> draft. Returns (draft, reviews, approved)."""
    draft = write(None)
    reviews = []
    for attempt in range(MAX_REVISIONS + 1):
        rv = review(draft, facts, recipient)
        reviews.append(rv)
        if rv["verdict"] == "APPROVE":
            return draft, reviews, True
        if attempt < MAX_REVISIONS:
            print(f"\n    Revision {attempt + 1} of {MAX_REVISIONS}")
            draft = write((draft, rv["reasons"]))
    return draft, reviews, False


def _save(filename, recipient, draft, reviews, approved, flags):
    DRAFTS_DIR.mkdir(exist_ok=True)
    status = "NEEDS A PERSON" if flags else "READY FOR A FINAL CHECK"
    lines = [f"# Draft to {recipient}", "", f"**Status:** {status}", ""]
    if flags:
        lines += ["**Why a person must check it:**", *[f"- {f}" for f in flags], ""]
    lines += [f"**Reviewer:** {'approved' if approved else 'not approved'} after "
              f"{len(reviews) - 1} revision(s)", "", "## Draft", "", draft, "",
              "## Review history", ""]
    for i, rv in enumerate(reviews, 1):
        lines += [f"### Review {i}: {rv['verdict']}", "", rv["reasons"], ""]
    path = DRAFTS_DIR / filename
    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n    Saved {path.relative_to(DRAFTS_DIR.parent.parent)}  [{status}]")
    return path


def reviewed_supplier_reply(email, brief, tag="email"):
    """Supplier reply through the review step. Returns a dict, or None if no reply is needed."""
    draft = write_supplier_reply(email, brief)
    if draft.strip().upper() == "NO REPLY NEEDED":
        print("\n    The supplier writer says no reply is needed; nothing saved.")
        return None
    _, facts = _supplier_input(email, brief)
    draft, reviews, approved = _review_loop(
        lambda prev: draft if prev is None else write_supplier_reply(email, brief, prev),
        facts, "supplier")
    flags = []
    if not approved:
        flags.append(f"The reviewer did not approve it after {MAX_REVISIONS} revisions.")
    found = names_in(draft, customer_names())
    if found:
        flags.append(f"It names a customer: {', '.join(found)}.")
    if re.search(r"penalt", draft, re.I):
        flags.append("It mentions a penalty, which is a contract term with a customer.")
    penalties = [o["order_id"] for o in brief["orders_at_risk"] if o["late_penalty"]]
    if penalties:
        flags.append(f"It concerns orders with a late penalty: {', '.join(penalties)}.")
    path = _save(f"{tag}-supplier-reply.md", "supplier", draft, reviews, approved, flags)
    return {"draft": draft, "path": str(path), "approved": approved, "needs_person": bool(flags),
            "flags": flags}


def reviewed_customer_notice(order, tag="email"):
    """Customer notice for one order (from order_facts) through the review step."""
    facts = notice_facts(order)
    draft, reviews, approved = _review_loop(
        lambda prev: write_customer_notice(order, prev), facts, "customer")
    flags = []
    if not approved:
        flags.append(f"The reviewer did not approve it after {MAX_REVISIONS} revisions.")
    found = names_in(draft, supplier_names())
    if found:
        flags.append(f"It names a supplier: {', '.join(found)}.")
    others = [n for n in names_in(draft, customer_names())
              if n.lower() not in order["customer"].lower()]
    if others:
        flags.append(f"It names another customer: {', '.join(others)}.")
    if order["late_penalty"]:
        flags.append(f"Order {order['order_id']} carries a late penalty.")
    path = _save(f"{tag}-customer-{order['order_id']}.md", "customer", draft, reviews,
                 approved, flags)
    return {"draft": draft, "path": str(path), "approved": approved, "needs_person": bool(flags),
            "flags": flags}


# ---------- try it on one email ----------

def load_email(path):
    with open(path, "rb") as f:
        msg = BytesParser(policy=policy.default).parse(f)
    return parse_email(msg)[2]


async def demo(path):
    email = load_email(path)
    tag = Path(path).stem
    banner(f"Specialists on {Path(path).name}  (model {MODEL})")
    brief = await run_analyst(email)
    reviewed_supplier_reply(email, brief, tag)
    for o in brief["orders_at_risk"]:
        reviewed_customer_notice(order_facts(o), tag)
    print_token_table()


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    p = argparse.ArgumentParser(description="Run Brookfield's specialists on one supplier email.")
    p.add_argument("email", help="path to a .eml file")
    asyncio.run(demo(p.parse_args().email))


if __name__ == "__main__":
    main()
