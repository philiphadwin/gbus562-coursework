"""An orchestrator for one supplier email: here Claude decides which specialists to use.

The agent (claude-sonnet-5, system prompt prompts/orchestrator.txt) gets the email and four tools:

  run_supply_analyst               runs the analyst; returns its brief
  draft_supplier_reply             supplier reply through the review step (needs the brief)
  draft_customer_notice(order_id)  notice for one order at risk, through the review step
  finish(summary, decision_needed) ends the job

It stops after MAX_TOOL_CALLS tool calls. Each choice is printed, and at the end the same
summary as pipeline.py.

Run it from the top of the repository:
    .venv\\Scripts\\python.exe week-05\\orchestrator.py --email week-05\\brookfield-bikes\\supplier-emails\\01-northgate-controller-delay.eml
Add --save run.txt to also write everything printed to a UTF-8 text file.
"""

import json
from contextlib import AsyncExitStack
from pathlib import Path

import agents
import specialists as sp
from agents import ServerLog, banner, open_mcp, read_prompt, response_text
from pipeline import cli, print_summary

AGENT = "orchestrator"
MAX_TOOL_CALLS = 10


def _tool(name, description, properties=None, required=None):
    return {
        "name": name,
        "description": description,
        "strict": True,
        "input_schema": {"type": "object", "properties": properties or {},
                         "required": required or [], "additionalProperties": False},
    }


TOOLS = [
    _tool("run_supply_analyst",
          "Run the supply analyst on the email. Returns its brief as JSON: the part, what "
          "changed, the orders at risk (order_id, units_short, ship_day, ready_day, "
          "late_penalty), the supplier's options, decisions for a person, and the supplier's "
          "questions."),
    _tool("draft_supplier_reply",
          "Draft a reply to the supplier from the email and the analyst's brief (run the "
          "analyst first). The draft is reviewed and saved. Returns where it was saved and "
          "whether a person must check it."),
    _tool("draft_customer_notice",
          "Draft a notice to the customer of one order at risk in the analyst's brief. The "
          "draft is reviewed and saved. Returns where it was saved and whether a person must "
          "check it.",
          {"order_id": {"type": "string", "description": "An order_id from orders_at_risk."}},
          ["order_id"]),
    _tool("finish",
          "End the job with a short summary for the company's purchasing manager.",
          {"summary": {"type": "string", "description": "What was done and what to look at."},
           "decision_needed": {"type": "boolean",
                               "description": "True if a person must make a decision."}},
          ["summary", "decision_needed"]),
]


class Job:
    """State for one email: the brief and the drafts made so far."""

    def __init__(self, email, tag, session):
        self.email, self.tag, self.session = email, tag, session
        self.brief = None
        self.results = []          # draft results, for the summary
        self.notices = {}          # order_id -> result, so a notice isn't drafted twice
        self.supplier_reply = None
        self.finished = None       # finish's input

    async def run_supply_analyst(self):
        if self.brief is not None:
            return {"note": "The analyst already ran; here is its brief again.",
                    "brief": self.brief}
        self.brief = await sp.run_analyst(self.email, self.session)
        return self.brief

    def draft_supplier_reply(self):
        if self.brief is None:
            raise ValueError("Run the supply analyst first.")
        if self.supplier_reply is not None:
            return {"note": "Already drafted.", **_short(self.supplier_reply)}
        r = sp.reviewed_supplier_reply(self.email, self.brief, self.tag)
        if r is None:
            self.supplier_reply = {"saved": False, "note": "No reply needed; nothing saved."}
            return self.supplier_reply
        r["label"] = "Supplier reply"
        self.results.append(r)
        self.supplier_reply = r
        return _short(r)

    def draft_customer_notice(self, order_id):
        if self.brief is None:
            raise ValueError("Run the supply analyst first.")
        order_id = order_id.strip().upper()
        if order_id in self.notices:
            return {"note": "Already drafted.", **_short(self.notices[order_id])}
        match = [o for o in self.brief["orders_at_risk"] if o["order_id"] == order_id]
        if not match:
            at_risk = [o["order_id"] for o in self.brief["orders_at_risk"]] or "none"
            raise ValueError(f"{order_id} is not an order at risk. Orders at risk: {at_risk}.")
        r = sp.reviewed_customer_notice(sp.order_facts(match[0]), self.tag)
        r["label"] = f"Customer notice for {order_id}"
        self.results.append(r)
        self.notices[order_id] = r
        return _short(r)

    def finish(self, summary, decision_needed):
        self.finished = {"summary": summary, "decision_needed": decision_needed}
        return {"ok": True}


def _short(r):
    """What the orchestrator hears back about a draft."""
    return {k: r[k] for k in ("path", "approved", "needs_person", "flags") if k in r}


async def run(email_path):
    email = sp.load_email(email_path)
    tag = Path(email_path).stem
    banner(f"Orchestrator for {Path(email_path).name}, company {agents.ORG_DIR.name}  "
           f"(model {sp.MODEL})")
    print(sp.data().org.describe_columns())

    async with AsyncExitStack() as stack:
        log = stack.enter_context(ServerLog())
        job = Job(email, tag, await open_mcp(stack, log))
        sp.handoff("user", AGENT, "supplier email")
        messages = [{"role": "user", "content": f"Supplier email:\n\n{email}"}]
        calls = 0

        while job.finished is None and calls < MAX_TOOL_CALLS:
            r = sp._call(AGENT, read_prompt("orchestrator"), messages, tools=TOOLS)
            messages.append({"role": "assistant", "content": r.content})
            uses = [b for b in r.content if b.type == "tool_use"]
            said = response_text(r)
            if said:
                print(f"\n[{AGENT}] says: {said}")
            if r.stop_reason != "tool_use" or not uses:
                print(f"\n[{AGENT}] stopped without calling finish.")
                break

            results = []
            for b in uses:
                if calls >= MAX_TOOL_CALLS or job.finished is not None:
                    results.append({"type": "tool_result", "tool_use_id": b.id, "is_error": True,
                                    "content": "Not run: the job has ended."})
                    continue
                calls += 1
                args = json.dumps(b.input, ensure_ascii=False) if b.input else ""
                banner(f"CHOICE {calls} of {MAX_TOOL_CALLS}: {b.name}({args})")
                try:
                    fn = getattr(job, b.name)
                    out = await fn(**b.input) if b.name == "run_supply_analyst" else fn(**b.input)
                    content, is_error = json.dumps(out, ensure_ascii=False), False
                except Exception as e:
                    content, is_error = f"Error: {e}", True
                    print(f"\n[{AGENT}] tool error: {e}")
                results.append({"type": "tool_result", "tool_use_id": b.id,
                                "content": content, "is_error": is_error})
            messages.append({"role": "user", "content": results})

        if job.finished is None and calls >= MAX_TOOL_CALLS:
            print(f"\n[{AGENT}] stopped: reached the limit of {MAX_TOOL_CALLS} tool calls "
                  "without calling finish.")

    banner("Orchestrator's summary")
    if job.finished:
        print(f"\n{job.finished['summary']}")
        print(f"\nA person must make a decision: "
              f"{'YES' if job.finished['decision_needed'] else 'no'}")
    else:
        print("\n(The orchestrator did not call finish, so there is no summary from it.)")
    print(f"Tool calls used: {calls} of {MAX_TOOL_CALLS}")

    print_summary(job.brief, job.results)


def main():
    cli(run, "Let Claude choose the specialists for one supplier email.")


if __name__ == "__main__":
    main()
