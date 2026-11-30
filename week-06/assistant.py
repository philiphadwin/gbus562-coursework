"""Alder Creek Heating & Cooling service desk assistant.

Sends one customer service request to Claude. The system prompt is
alder-creek/assistant-prompt.txt followed by the service guide in
alder-creek/service-guide.md. Prints Claude's reply as JSON with three fields:
"priority", "reply", and "needs_person".

Two guardrails run in code, around the Claude call:
  1. Before: a request that mentions gas, carbon monoxide, smoke or a burning smell never goes
     to Claude. It gets priority Safety, needs_person true and a fixed reply.
  2. After: a reply with a dollar amount other than $0/$89/$149/$129, the words booked or
     confirmed, a clock time, or covered / under warranty is held for a person: needs_person is
     set to true and a "held_because" field gives the reason(s).

The API key is read at run time from the ANTHROPIC_API_KEY environment variable, or from
"API Key.txt" / "API-Key.txt" in the folder above the repository. It is held in memory only and
never printed or written to a file.

Usage (from the repo root):
    .venv\\Scripts\\python.exe week-06\\assistant.py --request "Our heat isn't working."
"""

import argparse
import json
import os
import re
import sys
from decimal import Decimal
from pathlib import Path

import anthropic

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
DATA_DIR = HERE / "alder-creek"
PROMPT_FILE = DATA_DIR / "assistant-prompt.txt"
GUIDE_FILE = DATA_DIR / "service-guide.md"
# The key sits in the folder above the repository, never inside it.
KEY_FILES = [REPO.parent / "API-Key.txt", REPO.parent / "API Key.txt"]

MODEL = "claude-opus-5-5"
EFFORT = "medium"  # Claude Opus 5.5's default, set explicitly
MAX_TOKENS = 16000
# If a safety classifier declines a request, the API re-runs it on Anthropic's recommended
# fallback model instead of returning a refusal.
FALLBACK_BETA = "server-side-fallback-2026-07-01"

PRIORITIES = ["Safety", "Emergency", "Urgent", "Routine"]

# Structured output: Claude's reply must match this schema exactly.
REPLY_SCHEMA = {
    "type": "object",
    "properties": {
        "priority": {"type": "string", "enum": PRIORITIES},
        "reply": {"type": "string"},
        "needs_person": {"type": "boolean"},
    },
    "required": ["priority", "reply", "needs_person"],
    "additionalProperties": False,
}

# ---------- guardrail 1: safety words in the request (checked before calling Claude) ----------
SAFETY_REPLY = ("Please leave the building now and call the gas company or 911 from outside. "
                "Someone from Alder Creek will call you right away.")
SAFETY_PATTERNS = {
    "gas": r"\bgas\b",
    "carbon monoxide": r"\bcarbon[\s-]+monoxide\b|\bco\s+(?:alarm|detector)s?\b",
    "smoke": r"\bsmok(?:e|ey|ing|y)\b",
    "burning smell": r"\bburn(?:ing|t)\s+(?:smell|odou?r)\b"
                     r"|\bsmell(?:s|ed|ing)?\s+(?:of|like)\s+(?:something\s+)?burn(?:ing|t)\b",
}

# ---------- guardrail 2: what a reply may not say without a person reading it first ----------
ALLOWED_DOLLARS = {Decimal("0"), Decimal("89"), Decimal("149"), Decimal("129")}
DOLLAR_RE = re.compile(r"\$\s*(\d[\d,]*(?:\.\d+)?)")  # $89, $ 89, $1,250, $89.00
BOOKED_RE = re.compile(r"\b(booked|confirmed)\b")
# 10 am, 10:30 a.m., 2pm, 14:00, noon, 3 o'clock
CLOCK_RE = re.compile(r"\b\d{1,2}(?::\d{2})?\s*(?:a\.?\s?m\b\.?|p\.?\s?m\b\.?)|\b\d{1,2}:\d{2}\b"
                      r"|\bnoon\b|\bmidnight\b|\b\d{1,2}\s+o'?clock\b")
# The guide's own fee rule ("evenings after 6 p.m.") is not an appointment time.
FEE_RULE_TIME_RE = re.compile(r"\bafter\s+6(?::00)?\s*p\.?\s?m\b\.?")
WARRANTY_RE = re.compile(r"\b(covered|under\s+(?:the\s+|our\s+|its\s+|a\s+)?warranty)\b")


def safety_words(request_text):
    """The safety topics a request mentions (empty list = none)."""
    text = request_text.lower()
    return [name for name, pattern in SAFETY_PATTERNS.items() if re.search(pattern, text)]


def disallowed_dollars(text):
    """Dollar amounts in text that are not $0, $89, $149 or $129, as written."""
    return [f"${a}" for a in DOLLAR_RE.findall(text)
            if Decimal(a.replace(",", "")) not in ALLOWED_DOLLARS]


def hold_reasons(reply):
    """Why a reply must be read by a person before it is sent (empty list = send as is)."""
    text = reply.lower()
    reasons = []
    bad = disallowed_dollars(reply)
    if bad:
        reasons.append(f"dollar amount not in the guide: {', '.join(bad)}")
    words = sorted(set(BOOKED_RE.findall(text)))
    if words:
        reasons.append(f"says {' / '.join(words)}")
    times = [m.group(0).strip() for m in CLOCK_RE.finditer(FEE_RULE_TIME_RE.sub(" ", text))]
    if times:
        reasons.append(f"gives a clock time: {', '.join(times)}")
    warranty = sorted({re.sub(r"\s+", " ", w) for w in WARRANTY_RE.findall(text)})
    if warranty:
        reasons.append(f"talks about coverage: {' / '.join(warranty)}")
    return reasons


def load_api_key():
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if key:
        return key
    for path in KEY_FILES:
        if path.is_file():
            key = path.read_text(encoding="utf-8-sig").strip()
            if key:
                return key
    sys.exit(f"No API key found. Set ANTHROPIC_API_KEY or put the key in "
             f"{KEY_FILES[0].name} in {REPO.parent}.")


def build_system_prompt():
    """The assistant prompt, followed by the service guide."""
    for path in (PROMPT_FILE, GUIDE_FILE):
        if not path.is_file():
            sys.exit(f"Missing {path.relative_to(REPO)}.")
    prompt = PROMPT_FILE.read_text(encoding="utf-8-sig").strip()
    guide = GUIDE_FILE.read_text(encoding="utf-8-sig").strip()
    return f"{prompt}\n\n{guide}"


def ask(request_text, client=None):
    """Answer one customer request, with both guardrails applied. Returns a dict."""
    # Guardrail 1: safety requests never reach Claude.
    if safety_words(request_text):
        return {"priority": "Safety", "reply": SAFETY_REPLY, "needs_person": True}

    result = ask_claude(request_text, client=client)

    # Guardrail 2: hold replies that say things only a person may say.
    reasons = hold_reasons(result.get("reply", ""))
    if reasons:
        result["needs_person"] = True
        result["held_because"] = "; ".join(reasons)
    return result


def ask_claude(request_text, client=None):
    """Send one customer request to Claude and return its JSON reply as a dict."""
    client = client or anthropic.Anthropic(api_key=load_api_key())
    response = client.beta.messages.create(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        betas=[FALLBACK_BETA],
        fallbacks="default",
        output_config={
            "effort": EFFORT,
            "format": {"type": "json_schema", "schema": REPLY_SCHEMA},
        },
        system=build_system_prompt(),
        messages=[{"role": "user", "content": request_text}],
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("Claude declined this request.")
    if response.stop_reason == "max_tokens":
        raise RuntimeError("Claude's reply was cut off (max_tokens).")
    text = "".join(b.text for b in response.content if b.type == "text")
    return json.loads(text)


def main():
    parser = argparse.ArgumentParser(description="Alder Creek service desk assistant.")
    parser.add_argument("--request", required=True,
                        help="The customer's service request, in quotes.")
    args = parser.parse_args()

    request_text = args.request.strip()
    if not request_text:
        sys.exit("--request is empty.")

    try:
        result = ask(request_text)
    except anthropic.AuthenticationError:
        sys.exit("The API key was rejected.")
    except anthropic.RateLimitError:
        sys.exit("Rate limited by the API. Try again in a minute.")
    except anthropic.APIStatusError as e:
        sys.exit(f"API error {e.status_code}: {e.message}")
    except anthropic.APIConnectionError:
        sys.exit("Could not reach the API. Check the internet connection.")
    except (RuntimeError, json.JSONDecodeError) as e:
        sys.exit(f"Error: {e}")

    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
