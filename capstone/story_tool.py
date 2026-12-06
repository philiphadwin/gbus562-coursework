"""SkillsGate user story generator (GBUS 562 capstone).

A business analyst's rough requirement notes go in; draft user stories come out as JSON.

The flow for one set of notes:
  0. Personal-data check, in code: notes with an SSN or a license number are refused without
     calling Claude, so the numbers are never sent anywhere or repeated.
  1. Retrieve: user-guide.md is split into chunks, one per section (one per screen in
     "Screens and fields"), never mid-sentence, and indexed with Chroma. The 4 chunks most
     relevant to the notes are retrieved. glossary.json is always sent with them.
  2. Write: one Claude call with prompts/writer.txt, the chunks, the glossary, and the notes
     (thinking at WRITER_EFFORT, at most WRITER_MAX_TOKENS).
  3. Review: one Claude call with prompts/reviewer.txt, the same chunks, the notes, and the
     draft, but not the glossary: names are checked in code (thinking off, at most
     REVIEWER_MAX_TOKENS). It returns APPROVE, or REVISE with reasons. Checks in code add a
     REVISE reason for any item that isn't a glossary name and doesn't start with "NEW: ".
     On REVISE the writer revises, at most MAX_REVISIONS times, so at most 4 Claude calls.
     If any reply is cut off at its token limit, nothing is retried: the result is status
     "held" with held_because "response cut off at token limit".
  4. Output guardrail, in code, on the final draft: every name in every items list must be a
     glossary name for its touchpoint or start with "NEW: ". A name that differs only in capital
     letters gets the glossary spelling; any other name gets "NEW: " and an open question. If
     the reviewer still says REVISE after the last revision, a warning goes at the start of
     message and the reviewer's last reasons go in open_questions.
Every request, including one that fails, appends one line to runs/log.jsonl: timestamp, model,
input (the notes, redacted), output (the full result), input_tokens, output_tokens, seconds,
then status, claude_calls, review_rounds, verdict, guardrail_tripped. runs/run-log.jsonl is the
older log, kept as history and no longer written.

The prompts are read from their files on every run. The API key is read at run time from
ANTHROPIC_API_KEY, or from "API-Key.txt" / "API Key.txt" in the folder above the repository.
It is never printed or written to a file.

Usage (from the repo root):
    .venv\\Scripts\\python.exe capstone\\story_tool.py --notes "Schedulers need to cancel a test..."

From another program:
    from story_tool import generate_stories
    result = generate_stories("Schedulers need to cancel a test...")
"""

import argparse
import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import anthropic

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
GUIDE_FILE = HERE / "data" / "user-guide.md"
GLOSSARY_FILE = HERE / "data" / "glossary.json"
PROMPTS_DIR = HERE / "prompts"
RUN_LOG = HERE / "runs" / "log.jsonl"  # append only; runs/run-log.jsonl is old history
DB_DIR = HERE / "chroma_db"  # ignored by Git; rebuilt automatically when the guide changes
COLLECTION = "skillsgate_guide_sections"
# The key sits in the folder above the repository, never inside it.
KEY_FILES = [REPO.parent / "API-Key.txt", REPO.parent / "API Key.txt"]

MODEL = "claude-haiku-5-5"  # chosen in Week 7; --model overrides it
WRITER_EFFORT = "low"        # writer thinks, briefly
WRITER_MAX_TOKENS = 6000
REVIEWER_EFFORT = "medium"
REVIEWER_MAX_TOKENS = 500    # reviewer runs with thinking off, so this is all verdict
MAX_REVISIONS = 1
HELD_CUT_OFF = "response cut off at token limit"
TOP_K = 4
# Prices in dollars per million tokens, by model, for the cost estimate printed after each
# request. A model not listed here gets tokens and seconds only, with no $ figure.
PRICES = {"claude-haiku-5-5": (0.10, 0.50),   # (input, output), as in week-07/prices.csv
          "claude-sonnet-5": (2.00, 10.00)}

TOUCHPOINTS = ["roles", "permissions", "screens", "fields", "workflows", "reports",
               "web services", "business rules", "notifications", "event logging"]

PERSONAL_DATA = {
    "an SSN": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "a license number": re.compile(
        r"\blicen[cs]e\s*(?:number|no\.?|#)?\s*:?\s*[A-Z]{0,3}\d{5,}\b", re.IGNORECASE),
}


# ---------- output format (structured outputs: Claude's JSON always matches it) ----------

IMPACT = {
    "type": "object",
    "properties": {"affected": {"type": "boolean"},
                   "items": {"type": "array", "items": {"type": "string"}},
                   "reason": {"type": "string"}},
    "required": ["affected", "items", "reason"],
    "additionalProperties": False,
}
STORY = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "story": {"type": "string"},
        "acceptance_criteria": {"type": "array", "items": {"type": "string"}},
        "open_questions": {"type": "array", "items": {"type": "string"}},
        "impacts": {"type": "object",
                    "properties": {t: {"$ref": "#/$defs/impact"} for t in TOUCHPOINTS},
                    "required": TOUCHPOINTS, "additionalProperties": False},
    },
    "required": ["title", "story", "acceptance_criteria", "open_questions", "impacts"],
    "additionalProperties": False,
}
DRAFT_SCHEMA = {
    "type": "object",
    "$defs": {"impact": IMPACT},
    "properties": {
        "status": {"type": "string", "enum": ["stories", "needs_clarification", "refused"]},
        "message": {"type": "string"},
        "questions": {"type": "array", "items": {"type": "string"}},
        "stories": {"type": "array", "items": STORY},
    },
    "required": ["status", "message", "questions", "stories"],
    "additionalProperties": False,
}
REVIEW_SCHEMA = {
    "type": "object",
    "properties": {"verdict": {"type": "string", "enum": ["APPROVE", "REVISE"]},
                   "reasons": {"type": "array", "items": {"type": "string"}}},
    "required": ["verdict", "reasons"],
    "additionalProperties": False,
}


# ---------- glossary and prompts ----------

def load_glossary():
    data = json.loads(GLOSSARY_FILE.read_text(encoding="utf-8-sig"))
    return {k: v for k, v in data.items() if isinstance(v, list)}


def system_prompt(name, glossary=None):
    """The role prompt (read from its file on every run), followed by the glossary if given."""
    prompt = (PROMPTS_DIR / f"{name}.txt").read_text(encoding="utf-8-sig").strip()
    if glossary is None:
        return prompt
    return f"{prompt}\n\nGlossary (the only allowed names):\n{json.dumps(glossary, indent=1)}"


# ---------- retrieval (Chroma, as in week-03) ----------

def guide_chunks():
    """One chunk per "## N." section of the guide, except "Screens and fields", which gets one
    chunk per screen. Chunks only break at headings and between paragraphs, never mid-sentence."""
    text = GUIDE_FILE.read_text(encoding="utf-8-sig")
    chunks = []
    for part in re.split(r"(?m)^(?=## )", text):
        m = re.match(r"## (?:\d+\.\s*)?(.+)", part)
        if not m:
            continue  # the title and introduction before the first section
        heading = m.group(1).strip()
        body = part[m.end():].replace("\n---", "").strip()
        if heading.lower() == "screens and fields":
            for para in re.split(r"\n\s*\n", body):
                s = re.match(r"\*\*(.+?)\*\*", para.strip())
                if s:
                    chunks.append({"title": f"Screen: {s.group(1)}", "text": para.strip()})
        else:
            chunks.append({"title": heading, "text": body})
    return chunks


def get_collection():
    """The Chroma collection for the guide, rebuilt when the guide changes."""
    import chromadb
    from chromadb.config import Settings

    fp = hashlib.sha256(GUIDE_FILE.read_bytes()).hexdigest()
    db = chromadb.PersistentClient(path=str(DB_DIR), settings=Settings(anonymized_telemetry=False))
    try:
        col = db.get_collection(COLLECTION)
        if (col.metadata or {}).get("fingerprint") == fp:
            return col
        db.delete_collection(COLLECTION)
    except Exception:
        pass  # no index yet
    col = db.create_collection(COLLECTION, configuration={"hnsw": {"space": "cosine"}},
                               metadata={"fingerprint": fp})
    chunks = guide_chunks()
    col.add(ids=[f"c{i}" for i in range(len(chunks))],
            documents=[f"{c['title']}\n{c['text']}" for c in chunks],
            metadatas=[{"title": c["title"]} for c in chunks])
    print(f"Indexed {len(chunks)} user guide chunks.", file=sys.stderr)
    return col


ALWAYS_SENT = "Business rules"  # the glossary has only the rule IDs, so the rule text always goes


def retrieve(notes, collection=None):
    """The TOP_K chunks most relevant to the notes, not counting the Business rules section,
    followed by the Business rules section, always: [(title, text), ...]."""
    res = (collection or get_collection()).query(query_texts=[notes], n_results=TOP_K + 1)
    chunks = [(m["title"], d) for m, d in zip(res["metadatas"][0], res["documents"][0])
              if m["title"] != ALWAYS_SENT][:TOP_K]
    rules = next(c for c in guide_chunks() if c["title"] == ALWAYS_SENT)
    return chunks + [(ALWAYS_SENT, f"{ALWAYS_SENT}\n{rules['text']}")]


# ---------- Claude ----------

def load_api_key():
    k = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if k:
        return k
    for path in KEY_FILES:
        if path.is_file():
            k = path.read_text(encoding="utf-8-sig").strip()
            if k:
                return k
    raise RuntimeError(f"No API key found. Set ANTHROPIC_API_KEY or put the key in "
                       f"{KEY_FILES[0].name} in {REPO.parent}.")


def new_usage():
    return {"calls": 0, "input": 0, "output": 0, "cache_write": 0, "cache_read": 0}


def cost(usage, model):
    """Estimated dollars at the model's prices, or None if the model isn't in PRICES.
    (Caching is off, so every input token is charged at the input price.)"""
    if model not in PRICES:
        return None
    in_price, out_price = PRICES[model]
    total_in = usage["input"] + usage["cache_write"] + usage["cache_read"]
    return (total_in * in_price + usage["output"] * out_price) / 1_000_000


class CutOff(Exception):
    """A reply hit its max_tokens limit. Not retried: the request is held."""


def call_claude(client, system, user_text, schema, usage, say, label, max_tokens, effort,
                thinking_off=False, model=MODEL):
    """One Claude call with structured output. Prints the tokens used. Returns the parsed JSON.
    Raises CutOff if the reply hits max_tokens (its tokens are still counted)."""
    extra = {"thinking": {"type": "disabled"}} if thinking_off else {}
    response = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
        system=system,
        messages=[{"role": "user", "content": user_text}],
        **extra,
    )
    u = response.usage
    step = {"input": u.input_tokens or 0, "output": u.output_tokens or 0,
            "cache_write": u.cache_creation_input_tokens or 0,
            "cache_read": u.cache_read_input_tokens or 0}
    usage["calls"] += 1
    for k, v in step.items():
        usage[k] += v
    total_in = step["input"] + step["cache_write"] + step["cache_read"]
    say(f"     {label}: {total_in:,} input tokens ({step['cache_read']:,} from cache), "
        f"{step['output']:,} output tokens")
    if response.stop_reason == "refusal":
        raise RuntimeError(f"Claude declined the {label} request.")
    if response.stop_reason == "max_tokens":
        raise CutOff(label)
    return json.loads("".join(b.text for b in response.content if b.type == "text"))


def context_text(chunks, notes):
    excerpts = "\n\n".join(f"### {title}\n{text}" for title, text in chunks)
    return f"User guide excerpts:\n\n{excerpts}\n\n<notes>\n{notes}\n</notes>"


# ---------- checks in code ----------

def name_problems(draft, glossary):
    """Items that aren't glossary names for their touchpoint and don't start with "NEW: "."""
    problems = []
    if draft["status"] == "stories" and not draft["stories"]:
        problems.append("Status is stories, but there are no stories.")
    if draft["status"] != "stories" and draft["stories"]:
        problems.append(f"Status is {draft['status']}, so there must be no stories.")
    for i, story in enumerate(draft["stories"], 1):
        for t in TOUCHPOINTS:
            allowed = set(glossary.get(t, []))
            bad = [n for n in story["impacts"][t]["items"]
                   if n not in allowed and not n.startswith("NEW: ")]
            if bad:
                problems.append(f'Story {i}, {t}: not {t} names in the glossary and not marked '
                                f'"NEW: ": {", ".join(bad)}')
    return problems


UNAPPROVED_WARNING = ("The reviewer did not approve this draft after {n} revision(s); check it "
                      "before using it.")


def warn_unapproved(draft, reasons):
    """Output guardrail: the reviewer still said REVISE after the last revision. Puts a warning
    at the start of message and the reviewer's last reasons in every story's open_questions
    (in questions when there are no stories), so the BA sees why."""
    draft["message"] = f"{UNAPPROVED_WARNING.format(n=MAX_REVISIONS)} {draft['message']}".strip()
    notes = [f"Reviewer: {r}" for r in reasons]
    for story in draft["stories"]:
        story["open_questions"] += notes
    if not draft["stories"]:
        draft["questions"] += notes


def enforce_glossary(draft, glossary):
    """Output guardrail: every name in every items list ends up a glossary name for its
    touchpoint or starts with "NEW: ". A name that differs only in capital letters gets the
    glossary spelling; any other name gets "NEW: " and an open question for the BA.
    Returns what was changed (empty list = nothing tripped)."""
    changes = []
    for i, story in enumerate(draft["stories"], 1):
        for t in TOUCHPOINTS:
            spelling = {n.lower(): n for n in glossary.get(t, [])}
            items = story["impacts"][t]["items"]
            for j, name in enumerate(items):
                if name in spelling.values() or name.startswith("NEW: "):
                    continue
                if name.lower() in spelling:
                    items[j] = spelling[name.lower()]
                    changes.append(f"story {i}, {t}: {name} -> {items[j]}")
                else:
                    items[j] = f"NEW: {name}"
                    story["open_questions"].append(
                        f"{name} ({t}) is not in the glossary; confirm it as new or replace "
                        "it with a glossary name.")
                    changes.append(f"story {i}, {t}: {name} -> NEW: {name}")
    return changes


def personal_data(notes):
    return [what for what, pattern in PERSONAL_DATA.items() if pattern.search(notes)]


def redact(notes):
    for pattern in PERSONAL_DATA.values():
        notes = pattern.sub("[REDACTED]", notes)
    return notes


# ---------- the whole flow ----------

def generate_stories(notes, client=None, collection=None, verbose=True, usage=None, model=MODEL):
    """Notes in, the result dict out (status, message, questions, stories, review).
    Prints each handoff and the tokens used (verbose=False to keep quiet). Pass a dict from
    new_usage() as usage to get back the token totals across every Claude call and, in
    usage["seconds"], the time for the whole request. model is the Claude model ID for every
    call (default MODEL). Appends one line to runs/log.jsonl, also when the request fails
    (then the error is raised again after logging)."""
    say = (lambda m: print(m, file=sys.stderr, flush=True)) if verbose else (lambda m: None)
    usage = usage if usage is not None else new_usage()
    start = time.perf_counter()
    rounds, verdict, held, guardrail, error = 0, "NOT RUN", False, False, None
    try:
        result, rounds, verdict, guardrail = _run(notes, client, collection, say, usage, model)
    except Exception as e:
        error = e
        result = {"status": "error", "error": f"{type(e).__name__}: {e}"}

    seconds = round(time.perf_counter() - start, 1)
    usage["seconds"] = seconds
    total_in = usage["input"] + usage["cache_write"] + usage["cache_read"]
    dollars = cost(usage, model)
    say(f"-> Done: {result['status']}, review {verdict} after {rounds} round(s), "
        f"{total_in:,} input + {usage['output']:,} output tokens, "
        + (f"about ${dollars:.4f}, " if dollars is not None else "") + f"{seconds}s")

    RUN_LOG.parent.mkdir(parents=True, exist_ok=True)
    entry = {"timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "model": model, "input": redact(notes), "output": result,
             "input_tokens": total_in, "output_tokens": usage["output"], "seconds": seconds,
             "status": result["status"], "claude_calls": usage["calls"],
             "review_rounds": rounds, "verdict": verdict, "guardrail_tripped": guardrail}
    with RUN_LOG.open("a", encoding="utf-8") as f:  # append only, never rewritten
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    if error is not None:
        raise error
    return result


def _run(notes, client, collection, say, usage, model):
    """The flow for one request. Returns (result, review rounds, verdict, guardrail tripped)."""
    rounds, verdict, held = 0, "NOT RUN", False

    found = personal_data(notes)
    if found:
        say(f"-> Personal data ({' and '.join(found)}) found: refused in code, no Claude call.")
        draft = {"status": "refused", "questions": [], "stories": [],
                 "message": f"These notes contain personal details ({' and '.join(found)}), so "
                            "no stories were written. Please resend the requirement without them."}
    else:
        glossary = load_glossary()
        client = client or anthropic.Anthropic(api_key=load_api_key())
        chunks = retrieve(notes, collection)
        say(f"-> Retriever: {len(chunks)} chunks: {'; '.join(t for t, _ in chunks)}")
        context = context_text(chunks, notes)
        # The reviewer doesn't get the glossary: names are checked in code (name_problems).
        writer, reviewer = system_prompt("writer", glossary), system_prompt("reviewer")
        write = dict(max_tokens=WRITER_MAX_TOKENS, effort=WRITER_EFFORT, model=model)
        review = dict(max_tokens=REVIEWER_MAX_TOKENS, effort=REVIEWER_EFFORT, thinking_off=True,
                      model=model)

        try:
            say("-> Writer: drafting")
            draft = call_claude(client, writer, context, DRAFT_SCHEMA, usage, say, "Writer", **write)
            say(f"   Writer -> Reviewer: status {draft['status']}, {len(draft['stories'])} stories")
            while True:
                rounds += 1
                rv = call_claude(client, reviewer,
                                 f"{context}\n\nDraft:\n{json.dumps(draft, indent=1)}",
                                 REVIEW_SCHEMA, usage, say, f"Reviewer (round {rounds})", **review)
                code = name_problems(draft, glossary)
                reasons = rv["reasons"] + [f"Code check: {p}" for p in code]
                verdict = "REVISE" if code else rv["verdict"]
                say(f"   Reviewer: {verdict}" + "".join(f"\n     - {r}" for r in reasons
                                                       if verdict == "REVISE"))
                if verdict == "APPROVE" or rounds > MAX_REVISIONS:
                    break
                say(f"   Reviewer -> Writer: revision {rounds} of {MAX_REVISIONS}")
                draft = call_claude(
                    client, writer,
                    f"{context}\n\nYour previous draft:\n{json.dumps(draft, indent=1)}\n\n"
                    "The reviewer asked for these changes:\n" + "\n".join(f"- {r}" for r in reasons)
                    + "\n\nWrite the revised draft.",
                    DRAFT_SCHEMA, usage, say, f"Writer (revision {rounds})", **write)
                say(f"   Writer -> Reviewer: status {draft['status']}, {len(draft['stories'])} stories")
        except CutOff as e:
            held = True
            say(f"-> {e} reply cut off at its token limit: held, not retried.")
            draft = {"status": "held", "held_because": HELD_CUT_OFF,
                     "message": "", "questions": [], "stories": []}

    # Output guardrail, in code, on the final draft before anyone uses it.
    fixes = enforce_glossary(draft, glossary) if not (found or held) else []
    for f in fixes:
        say(f"-> Output guardrail: name fixed: {f}")
    if verdict == "REVISE" and not held:
        warn_unapproved(draft, reasons)
        say("-> Output guardrail: the reviewer never approved; warning and reasons added.")
    guardrail = bool(fixes) or verdict == "REVISE"

    result = {**draft, "review": {"rounds": rounds, "verdict": verdict}}
    return result, rounds, verdict, guardrail


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Draft SkillsGate user stories from BA notes.")
    parser.add_argument("--notes", required=True, help="The requirement notes, in quotes.")
    parser.add_argument("--model", default=MODEL, help=f"Claude model ID (default {MODEL}).")
    args = parser.parse_args()
    if not args.notes.strip():
        sys.exit("The notes are empty.")
    try:
        result = generate_stories(args.notes.strip(), model=args.model)
    except anthropic.AuthenticationError:
        sys.exit("The API key was rejected.")
    except anthropic.APIStatusError as e:
        sys.exit(f"API error {e.status_code}: {e.message}")
    except anthropic.APIConnectionError:
        sys.exit("Could not reach the API. Check the internet connection.")
    except (RuntimeError, json.JSONDecodeError) as e:
        sys.exit(f"Error: {e}")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
