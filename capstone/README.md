## What It Does

Business analysts on a CDL (commercial driver's license) skills-testing program spend hours
each week turning rough notes from stakeholder meetings into user stories by hand. A story
that misses a touchpoint, such as a permission, a notification, or an event that must be
logged, causes rework for developers and QA when the gap is found later.

This tool is for those business analysts and product owners. A BA pastes rough requirement
notes, and the tool:

1. Checks the input in code: notes that contain personal details, such as a Social Security
   number or a license number, are refused without calling the AI.
2. Retrieves the most relevant sections of the SkillsGate user guide, plus the business
   rules, so the stories use the system's real screen, field, and role names.
3. Has a writer (Claude) draft user stories, each with acceptance criteria, open questions,
   and all ten touchpoints: roles, permissions, screens, fields, workflows, reports, web
   services, business rules, notifications, and event logging.
4. Has a separate reviewer (Claude) check the draft for real defects and send it back for at
   most one revision.
5. Runs an output guardrail in code: every name must come from the glossary or be marked
   "NEW: ", and a draft the reviewer never approved carries a warning and the reviewer's
   reasons.

If the notes are too vague, the tool asks clarifying questions instead of guessing. Every
story is a draft for a BA to review and edit before it goes into the backlog. Each request
is logged to `runs/log.jsonl` with its tokens, time, and output.

**SkillsGate is fictional.** The system, its user guide, glossary, roles, business rules, and
all test data in this folder are made up for a course project (GBUS 562, University of Mary
Washington). They do not describe any real system or person.

## Demo

Demo video: [Watch the demo video (Google Drive)](https://drive.google.com/file/d/15vqmzdOL36Mnn_ACAzMeMO__ykbi_TpD/view?usp=sharing)

![How a request flows through the SkillsGate user story generator](images/how-it-works.png)

*How a request flows: the BA's notes pass an input check, retrieval, a writer and a reviewer
(Claude), and an output guardrail before a BA reviews the draft stories.*

### The app

![The Streamlit app drafting a story for a daily test limit change](images/app-typical-1.png)

*A typical request: the tool drafts a story with acceptance criteria and all ten touchpoints, and the reviewer approves it.*

![Notes with personal details refused in code, with no Claude call](images/app-refused.png)

*Notes containing an SSN and a license number are refused in code before any Claude call, at $0.0000.*

## How to Run

You need Python 3.13 and an Anthropic API key. These commands are for Windows (PowerShell or
Command Prompt), run from the repository root (`gbus562-coursework`).

1. Get the code and create the virtual environment:

   ```
   git clone https://github.com/philiphadwin/gbus562-coursework.git
   cd gbus562-coursework
   python -m venv .venv
   ```

2. Install the requirements:

   ```
   .venv\Scripts\python.exe -m pip install -r capstone\requirements.txt
   ```

3. Add your API key. Create a plain-text file named `API-Key.txt` in the folder **above** the
   repository, containing only the key. It sits outside the repository on purpose, so it is
   never committed:

   ```
   your-folder\
   ├── API-Key.txt            <- your Anthropic API key, nothing else
   └── gbus562-coursework\
   ```

   Alternatively, set the `ANTHROPIC_API_KEY` environment variable, which takes priority.
   Never put the key in any file inside the repository.

4. Run the tool from the command line:

   ```
   .venv\Scripts\python.exe capstone\story_tool.py --notes "Schedulers need to cancel a test and email the examiner the reason."
   ```

   The JSON result is printed, and progress and token use are shown as it runs. The first
   run builds the search index of the user guide and downloads a small embedding model, so
   it takes longer. Add `--model claude-sonnet-5` to use a different Claude model (the
   default is `claude-haiku-5-5`).

5. Or start the web app:

   ```
   .venv\Scripts\python.exe -m streamlit run capstone\app.py --server.address localhost --browser.gatherUsageStats false
   ```

   Then open http://localhost:8501, paste the notes, and click **Generate**. The app runs
   only on your computer, and the API key stays there; it is never sent to the page. Press
   Ctrl+C in the terminal to stop it.
