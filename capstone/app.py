"""SkillsGate user story generator in the browser (GBUS 562 capstone).

A business analyst pastes rough requirement notes and clicks Generate. The page calls
generate_stories() from story_tool.py, so every request is still logged to runs/log.jsonl,
and shows the result: status and message, any clarifying questions, each story with its
acceptance criteria, open questions and ten touchpoints, the reviewer's verdict, and the
tokens, seconds and cost of the run.

The API key is read on this computer by story_tool.load_api_key() (ANTHROPIC_API_KEY, or
"API-Key.txt" / "API Key.txt" in the folder above the repository). It stays in this Python
process: it is never sent to the browser or written to a file.

Start it (from the repo root), reachable only from this computer:
    .venv\\Scripts\\python.exe -m streamlit run capstone\\app.py --server.address localhost --browser.gatherUsageStats false
"""

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))
import story_tool  # noqa: E402

COST_MODEL = "claude-haiku-5-5"  # $0.10 input / $0.50 output per million tokens

STATUS_NOTE = {
    "stories": (st.success, "Stories drafted."),
    "needs_clarification": (st.info, "The notes need clarification before stories can be written."),
    "refused": (st.warning, "Refused: no stories were written."),
    "held": (st.warning, "Held: the request was stopped before it finished."),
}


@st.cache_resource
def get_client():
    """One Anthropic client for the app; the key is read here, on this computer."""
    return story_tool.anthropic.Anthropic(api_key=story_tool.load_api_key())


@st.cache_resource
def get_collection():
    return story_tool.get_collection()


def run(notes):
    usage = story_tool.new_usage()
    try:
        result = story_tool.generate_stories(notes, client=get_client(),
                                             collection=get_collection(),
                                             verbose=False, usage=usage)
        return result, usage, None
    except story_tool.anthropic.AuthenticationError:
        error = "The API key was rejected."
    except story_tool.anthropic.RateLimitError:
        error = "Rate limited by the API. Wait a moment and try again."
    except story_tool.anthropic.APIStatusError as e:
        error = f"API error {e.status_code}: {e.message}"
    except story_tool.anthropic.APIConnectionError:
        error = "Could not reach the API. Check the internet connection."
    except (RuntimeError, ValueError, KeyError) as e:
        error = f"Error: {e}"
    return None, usage, error


def show_result(result):
    status = result.get("status", "")
    show, label = STATUS_NOTE.get(status, (st.info, f"Status: {status}"))
    show(f"**Status: {status}** - {label}")
    if result.get("message"):
        st.write(result["message"])
    if result.get("held_because"):
        st.warning(f"Held because: {result['held_because']}")

    if result.get("questions"):
        st.subheader("Clarifying questions")
        st.markdown("\n".join(f"- {q}" for q in result["questions"]))

    verdict = result.get("review", {}).get("verdict")
    if result.get("review_notes"):
        st.warning("**The reviewer did not approve this draft.** Its last reasons:\n\n"
                   + "\n".join(f"- {r}" for r in result["review_notes"]))
    elif verdict == "APPROVE":
        st.success("Reviewer approved.")
    # No note when the reviewer never ran (refused or held before review).

    for i, story in enumerate(result.get("stories") or [], 1):
        st.divider()
        st.subheader(f"Story {i}: {story['title']}")
        st.write(story["story"])
        st.markdown("**Acceptance criteria**")
        st.markdown("\n".join(f"- {c}" for c in story["acceptance_criteria"]) or "_None_")
        st.markdown("**Open questions**")
        st.markdown("\n".join(f"- {q}" for q in story["open_questions"]) or "_None_")
        st.markdown("**Touchpoints**")
        rows = [{"touchpoint": t,
                 "affected": "yes" if story["impacts"][t]["affected"] else "no",
                 "items": ", ".join(story["impacts"][t]["items"]),
                 "reason": story["impacts"][t]["reason"]}
                for t in story_tool.TOUCHPOINTS]
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


def show_usage(usage):
    total_in = usage["input"] + usage["cache_write"] + usage["cache_read"]
    dollars = story_tool.cost(usage, COST_MODEL)
    st.divider()
    cols = st.columns(4)
    cols[0].metric("Input tokens", f"{total_in:,}")
    cols[1].metric("Output tokens", f"{usage['output']:,}")
    cols[2].metric("Seconds", f"{usage.get('seconds', 0):.1f}")
    cols[3].metric("Cost (Haiku 5.5 prices)", f"${dollars:.4f}")


st.set_page_config(page_title="SkillsGate story generator", layout="wide")
st.title("SkillsGate user story generator")
st.caption("Paste a business analyst's rough requirement notes. Every story is a draft for a "
           "BA to review. Each request is logged to capstone/runs/log.jsonl.")

notes = st.text_area("Requirement notes", height=150,
                     placeholder="Schedulers need to cancel a test and tell the examiner why...")
if st.button("Generate", type="primary"):
    if not notes.strip():
        st.warning("Enter some notes first.")
    else:
        with st.spinner("Retrieving, writing and reviewing..."):
            st.session_state["last"] = run(notes.strip())

if "last" in st.session_state:
    result, usage, error = st.session_state["last"]
    if error:
        st.error(error)
    else:
        show_result(result)
    show_usage(usage)
