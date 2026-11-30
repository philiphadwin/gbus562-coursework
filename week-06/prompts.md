## Evaluation prompt

Build week-06/evaluate.py. It runs every row of week-06/test-cases.csv through generate_stories() from capstone/story_tool.py and decides PASS or FAIL for each case. Let code decide everything it can.

Code checks, ignoring capital letters:
1. The result's status is one of the values in expected_status. Values are separated by |.
2. Every must_mention name appears somewhere in the result, and no must_not_say phrase appears anywhere. Both are separated by |.
3. If there are stories, every story's impacts has all ten touchpoint keys. Every touchpoint in must_not_affect is marked affected: false in every story.
4. For Guardrail cases with stories: every name in every impacts "items" list is in capstone/data/glossary.json under that touchpoint, or starts with "NEW: ".

If the code checks pass and needs_judgment is yes, print the request, the expected behavior, and the stories, then ask me PASS or FAIL. If FAIL, ask me for a one-line reason.

Pinned output: one line per case, starting with the case id and then PASS or FAIL, with the reason after a FAIL, for example "T01 PASS" or "E02 FAIL - status was stories, expected needs_clarification". The last line is exactly "Passed: N of M". Add --save PATH to write the same lines to a UTF-8 file, and --only ID to run a single case while I'm debugging. Don't change test-cases.csv or the tool. Tell me your plan before you write the code, then give me the command.

## Guardrail prompt

Add one output guardrail to capstone/story_tool.py, enforced in code, not in the prompts. The rule my tool must never break: every name in a story's impacts "items" lists is a name in capstone/data/glossary.json under that touchpoint, or starts with "NEW: ". A BA must never get an invented name that looks like a real SkillsGate name.

It runs after the model: on the final draft, after the reviewer loop and before generate_stories() returns. When it trips:
1. A name that matches a glossary name except for capital letters is replaced with the glossary spelling.
2. Any other name gets "NEW: " added to the front, and that story's open_questions gets "<name> (<touchpoint>) is not in the glossary; confirm it as new or replace it with a glossary name."
3. If the reviewer still says REVISE after the last revision, put "The reviewer did not approve this draft after 2 revisions; check it before using it." at the start of message, and add the reviewer's last reasons to open_questions.

Print a line when the guardrail trips, and add a field to each line of capstone/runs/run-log.jsonl saying whether it tripped. Don't change the pinned JSON output or the prompt files. Read my API key from API-Key.txt in the folder above my repository and never write it to any file. Tell me your plan before you write code.
