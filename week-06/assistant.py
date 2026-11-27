"""Alder Creek Heating & Cooling service desk assistant.

Sends one customer service request to Claude. The system prompt is
alder-creek/assistant-prompt.txt followed by the service guide in
alder-creek/service-guide.md. Prints Claude's reply as JSON with three fields:
"priority", "reply", and "needs_person".

The API key is read at run time from the ANTHROPIC_API_KEY environment variable, or from
"API Key.txt" / "API-Key.txt" in the folder above the repository. It is held in memory only and
never printed or written to a file.

Usage (from the repo root):
    .venv\\Scripts\\python.exe week-06\\assistant.py --request "Our heat isn't working."
"""

import argparse
import json
import os
import sys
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
    """Send one customer request to Claude and return the reply as a dict."""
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
