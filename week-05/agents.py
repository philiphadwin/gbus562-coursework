"""Shared plumbing for the Brookfield agents: API key, Claude calls, the tool-use loop, MCP client,
email parsing, and console output. Several pieces are copied from week-04/agent.py so this folder
runs on its own: load_api_key, parse_email, Tee, show_step, ServerLog, mcp_tool_to_claude and
mcp_result_text.
"""

import json
import os
import sys
import threading
from email.utils import parseaddr
from pathlib import Path

import anthropic
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from orgdata import resolve_org

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
SERVER = HERE / "supply_mcp_server.py"
# The key sits in the folder above the repository, never inside it.
KEY_FILES = [REPO.parent / "API Key.txt", REPO.parent / "API-Key.txt"]

MODEL = "claude-opus-5-5"
EFFORT = "medium"  # Claude Opus 5.5's default, set explicitly
MAX_TOKENS = 16000
# If a safety classifier declines a request, the API re-runs it on Anthropic's recommended
# fallback model instead of returning a refusal.
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Models that accept fallbacks="default". Others (e.g. claude-sonnet-5) run without it.
DEFAULT_FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5",
                           "claude-fable-5-2", "claude-fable-5-1"}
PREVIEW_CHARS = 300


class ClaudeRefused(Exception):
    pass


def load_api_key():
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if key:
        return key
    for path in KEY_FILES:
        if path.is_file():
            key = path.read_text(encoding="utf-8").strip()
            if key:
                return key
    sys.exit("No API key found. Set ANTHROPIC_API_KEY or put the key in "
             f"{KEY_FILES[0].name} in {REPO.parent}.")


# ---------- the company (--org) ----------
# One company per run: its folder holds the CSV files, prompts/ and supplier-emails/.

ORG_DIR = resolve_org(None)  # brookfield-bikes until set_org is called


def set_org(org):
    """Use a company folder (a path, or a folder name under week-05). None = Brookfield."""
    global ORG_DIR
    ORG_DIR = resolve_org(org)
    return ORG_DIR


def drafts_dir():
    """Each company's drafts go in their own folder: week-05/drafts/<company folder name>."""
    return HERE / "drafts" / ORG_DIR.name


def read_prompt(name):
    """Read on every call, so a prompt edit takes effect on the next run."""
    return (ORG_DIR / "prompts" / f"{name}.txt").read_text(encoding="utf-8-sig").strip()


class Usage:
    """Token totals per agent, for the console and summary.md."""

    def __init__(self):
        self.by_agent = {}

    def add(self, agent, usage):
        t = self.by_agent.setdefault(agent, {"calls": 0, "input_tokens": 0, "output_tokens": 0})
        t["calls"] += 1
        t["input_tokens"] += usage.input_tokens
        t["output_tokens"] += usage.output_tokens

    def totals(self):
        return (sum(t["input_tokens"] for t in self.by_agent.values()),
                sum(t["output_tokens"] for t in self.by_agent.values()))

    def table(self):
        lines = ["| Agent | Claude calls | Input tokens | Output tokens |", "|---|---:|---:|---:|"]
        for name, t in self.by_agent.items():
            lines.append(f"| {name} | {t['calls']} | {t['input_tokens']:,} | {t['output_tokens']:,} |")
        i, o = self.totals()
        lines.append(f"| **Total** | {sum(t['calls'] for t in self.by_agent.values())} | "
                     f"**{i:,}** | **{o:,}** |")
        return "\n".join(lines)


class Claude:
    """One client for a run, recording token use by agent name."""

    def __init__(self):
        self.client = anthropic.Anthropic(api_key=load_api_key())
        self.usage = Usage()

    def call(self, agent, system, messages, tools=None, json_schema=None, model=MODEL,
             tool_choice=None):
        output_config = {"effort": EFFORT}
        if json_schema is not None:
            output_config["format"] = {"type": "json_schema", "schema": json_schema}
        kwargs = {"tools": tools} if tools else {}
        if tool_choice is not None:
            kwargs["tool_choice"] = tool_choice
        if model in DEFAULT_FALLBACK_MODELS:
            kwargs.update(betas=[FALLBACK_BETA], fallbacks="default")
        response = self.client.beta.messages.create(
            model=model,
            max_tokens=MAX_TOKENS,
            output_config=output_config,
            system=system,
            messages=messages,
            **kwargs,
        )
        self.usage.add(agent, response.usage)
        if response.stop_reason == "refusal":
            raise ClaudeRefused(f"{agent}: Claude declined the request.")
        if response.stop_reason == "max_tokens":
            raise RuntimeError(f"{agent}: the reply hit the max_tokens limit.")
        return response

    def text(self, agent, system, user_text):
        """One call without tools; returns the reply text."""
        r = self.call(agent, system, [{"role": "user", "content": user_text}])
        return "".join(b.text for b in r.content if b.type == "text").strip()


def response_text(response):
    return "".join(b.text for b in response.content if b.type == "text").strip()


# ---------- console output ----------

class Tee:
    """Write everything to the console and to a log file."""

    def __init__(self, stream, file):
        self._stream, self._file = stream, file

    def write(self, s):
        self._stream.write(s)
        self._file.write(s)
        return len(s)

    def flush(self):
        self._stream.flush()
        self._file.flush()

    def __getattr__(self, name):
        return getattr(self._stream, name)


def show_step(n, agent, name, inputs, result_text, is_error):
    print(f"\n--- [{agent}] step {n}: {name}{'  [ERROR]' if is_error else ''}")
    print(f"Inputs: {json.dumps(inputs, ensure_ascii=False)}")
    preview = result_text[:PREVIEW_CHARS]
    print(f"Result: {preview}{'...' if len(result_text) > PREVIEW_CHARS else ''}")


def banner(text):
    print(f"\n{'=' * 70}\n{text}\n{'=' * 70}")


# ---------- email ----------

def parse_email(msg):
    """Return (sender_address, subject, full_text) for a parsed email. Raises ValueError."""
    _, sender = parseaddr(str(msg.get("From", "")))
    sender = sender.strip()
    if not sender or "@" not in sender:
        raise ValueError("Could not read a sender address from the From header.")
    subject = str(msg.get("Subject", "")).strip()
    body_part = msg.get_body(preferencelist=("plain", "html"))
    body = body_part.get_content().strip() if body_part else ""
    text = f"From: {msg.get('From', '')}\nSubject: {subject}\n\n{body}"
    return sender, subject, text


def reply_subject(subject):
    return subject if subject.lower().startswith("re:") else f"Re: {subject}"


# ---------- MCP client ----------

def mcp_tool_to_claude(tool):
    return {"name": tool.name, "description": tool.description or "",
            "input_schema": tool.input_schema}


def mcp_result_text(result):
    """Flatten an MCP CallToolResult into text for Claude."""
    structured = getattr(result, "structured_content", None)
    if structured is not None and not getattr(result, "is_error", False):
        return json.dumps(structured, ensure_ascii=False)
    parts = [c.text for c in (getattr(result, "content", None) or []) if getattr(c, "text", None)]
    return "\n".join(parts) if parts else "(empty result)"


class ServerLog:
    """A pipe for the MCP server's stderr; a thread copies each line to this program's stderr,
    so the server's log lines also reach the --save file."""

    def __enter__(self):
        read_fd, write_fd = os.pipe()
        self._reader = os.fdopen(read_fd, "r", encoding="utf-8", errors="replace")
        self.writer = os.fdopen(write_fd, "w", encoding="utf-8")
        self._thread = threading.Thread(target=self._pump, daemon=True)
        self._thread.start()
        return self.writer

    def _pump(self):
        for line in self._reader:
            sys.stderr.write(line)
            sys.stderr.flush()

    def __exit__(self, *exc):
        self.writer.close()
        self._thread.join(timeout=5)
        self._reader.close()


def supply_server():
    return StdioServerParameters(command=sys.executable,
                                 args=[str(SERVER), "--org", str(ORG_DIR)], cwd=str(HERE))


async def open_mcp(stack, server_log):
    """Start the supply MCP server inside an AsyncExitStack; return the session."""
    read, write = await stack.enter_async_context(stdio_client(supply_server(), errlog=server_log))
    session = await stack.enter_async_context(ClientSession(read, write))
    await session.initialize()
    return session


def unwrap_group(err):
    """The MCP client runs in task groups, which wrap errors in an ExceptionGroup."""
    while isinstance(err, BaseExceptionGroup) and len(err.exceptions) == 1:
        err = err.exceptions[0]
    return err
