"""Ridgeway order reader: turn a customer's emailed order into JSON order lines.

Usage:
    python orders.py --from orders@blueherondiner.example --email "Just send our usual order."
    python orders.py --from hello@pinestreetcafe.example --email "..." --model claude-sonnet-5-5

The API key is read at runtime from ANTHROPIC_API_KEY, or else from the key file in the
folder above the repository. It is never written anywhere.
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

import anthropic

HERE = Path(__file__).resolve().parent
DATA = HERE / "ridgeway"
REPO_PARENT = HERE.parent.parent  # the folder above gbus562-coursework/
KEY_FILES = ["API Key.txt", "API-Key.txt"]


def load_api_key() -> str:
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if key:
        return key
    for name in KEY_FILES:
        path = REPO_PARENT / name
        if path.is_file():
            key = path.read_text(encoding="utf-8").strip()
            if key:
                return key
    sys.exit(f"No API key: set ANTHROPIC_API_KEY or put it in {REPO_PARENT / KEY_FILES[0]}")


def build_system_prompt() -> str:
    prompt = (DATA / "order-prompt.txt").read_text(encoding="utf-8").strip()
    catalog = (DATA / "catalog.csv").read_text(encoding="utf-8").strip()
    standing = (DATA / "standing-orders.csv").read_text(encoding="utf-8").strip()
    return (
        f"{prompt}\n\n"
        f"Catalog (catalog.csv):\n{catalog}\n\n"
        f"Standing orders (standing-orders.csv):\n{standing}"
    )


def make_client() -> anthropic.Anthropic:
    return anthropic.Anthropic(api_key=load_api_key())


def parse_reply(text: str):
    """Return the reply as a Python object, or None if it isn't valid JSON (tolerates a ```json fence)."""
    candidate = text.strip()
    if candidate.startswith("```"):
        candidate = candidate.strip("`").removeprefix("json").strip()
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        return None


def read_order(client: anthropic.Anthropic, sender: str, email: str, model: str, system: str | None = None) -> dict:
    """Send one emailed order to Claude. Raises anthropic.APIError on failure.

    Returns a dict with input, output (reply text), reply (parsed JSON or None),
    input_tokens, output_tokens, seconds and stop_reason.
    """
    if system is None:
        system = build_system_prompt()
    user = f"From: {sender}\n\n{email}"

    start = time.perf_counter()
    response = client.messages.create(
        model=model,
        max_tokens=16000,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    seconds = time.perf_counter() - start

    text = "".join(b.text for b in response.content if b.type == "text").strip()
    return {
        "input": user,
        "output": text,
        "reply": parse_reply(text),
        "input_tokens": response.usage.input_tokens,
        "output_tokens": response.usage.output_tokens,
        "seconds": seconds,
        "stop_reason": response.stop_reason,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Read an emailed order with Claude.")
    parser.add_argument("--from", dest="sender", required=True, help="customer's email address")
    parser.add_argument("--email", required=True, help="text of the customer's email")
    parser.add_argument("--model", default="claude-sonnet-5", help="Claude model ID (default: claude-sonnet-5)")
    args = parser.parse_args()

    client = make_client()
    try:
        result = read_order(client, args.sender, args.email, args.model)
    except anthropic.AuthenticationError:
        sys.exit("Authentication failed: check your API key.")
    except anthropic.NotFoundError:
        sys.exit(f"Model not found: {args.model}")
    except anthropic.RateLimitError:
        sys.exit("Rate limited: wait a moment and try again.")
    except anthropic.APIStatusError as e:
        sys.exit(f"API error {e.status_code}: {e.message}")
    except anthropic.APIConnectionError:
        sys.exit("Could not reach the Claude API: check your connection.")

    if result["stop_reason"] == "refusal":
        print("Claude declined this request.", file=sys.stderr)
    # Pretty-print if the reply is valid JSON; otherwise print it as-is.
    if result["reply"] is not None:
        print(json.dumps(result["reply"], indent=2))
    else:
        print(result["output"])

    print()
    print(f"Input tokens:  {result['input_tokens']}")
    print(f"Output tokens: {result['output_tokens']}")
    print(f"Seconds:       {result['seconds']:.2f}")


if __name__ == "__main__":
    main()
