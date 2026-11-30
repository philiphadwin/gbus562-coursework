## What I Built
My capstone tool, `capstone/story_tool.py`, turns a business analyst's rough requirement notes into draft user stories for SkillsGate, a fictional CDL skills test scheduling system. It retrieves the 4 most relevant chunks of the user guide, sends them with the glossary to a writer prompt on Claude Sonnet 5, and has a separate reviewer approve the draft or send it back, at most twice. The output is pinned JSON: a status, a message, questions, and stories with acceptance criteria, open questions, and impacts on ten touchpoints. I wrote 35 test cases (`week-06/test-cases-full.csv`); to keep the cost down, `week-06/test-cases.csv` holds six of them that cover every type (T01, T02, E02, E03, R01, G03), and `week-06/evaluate.py` runs every row through the tool. Code checks the status, the required and forbidden text, all ten touchpoints, and, for guardrail cases, that every name is in the glossary or marked "NEW: ". I grade the cases marked needs_judgment by hand. Earlier runs found two prompt problems: E03 and G03 asked for clarification instead of writing a story that flags the conflict or the new name. After I fixed the prompts, I added an output guardrail in code that makes sure the BA never gets an invented name that looks like a real SkillsGate name, and warns the BA when the reviewer never approves a draft.

## Why This Approach
Tool tested: Capstone, the SkillsGate user story generator, because the evaluation and guardrail feed directly into the capstone and its run log gives me the token counts I need for Week 7.
Guardrail: Output. After the reviewer loop, code checks that every name in every story's impacts is a glossary name for that touchpoint or starts with "NEW: ". When it trips, a name that differs only in capital letters gets the glossary spelling, and any other name is marked "NEW: " with an open question asking the BA to confirm or replace it. If the reviewer still says REVISE after the two allowed revisions, it also puts a warning at the start of the message and adds the reviewer's last reasons to the open questions.

## Example Run
```
T01 PASS
T02 PASS
E02 PASS
E03 PASS
R01 PASS
G03 PASS
Passed: 6 of 6
```

## Reflection
First evaluation: 6 of 6
After the guardrail: 6 of 6
Next fix: None. Every case passed; the guardrail tripped once, on E03, where the reviewer still said REVISE after two revisions, so the BA got the warning and the reviewer's reasons. Next I'd add a guardrail case whose notes use a near-miss name, such as "test result screen" or "examiner comment", to check that the guardrail corrects the spelling or marks the name NEW with an open question.
