## What I Built

My capstone tool turns a business analyst's rough requirement notes into draft user stories for SkillsGate, a fictional, simplified CDL skills test scheduling system, and every story covers ten touchpoints, from roles and permissions to notifications and event logging. Each request passes through an input check that refuses personal details, retrieval from the user guide, a writer, a separate reviewer, and an output guardrail, and a BA can run it from a Streamlit page. In Week 6 I added an evaluation and the output guardrail. In Week 7, cost cuts took a hard request on Sonnet 5 from 6 calls and $0.16 to 4 calls and $0.06, and a model comparison moved the tool to claude-haiku-5-5. On Dec 6 I found that retrieval sometimes left out the Business rules section, so the tool now always sends it, and I then changed the reviewer to say REVISE only for real defects, which took most reruns from 4 calls to 2. A known limitation is that on shorthand notes the Haiku reviewer still cites defects and then argues against them, so my next step is to try running only the reviewer on a stronger model.

## Why This Approach

Techniques: Prompt engineering, RAG, Team - prompt engineering because every story must follow a fixed format with Given/When/Then criteria and all ten touchpoints; RAG (a Chroma vector database over the user guide) because stories must use the program's real screen, field and role names and its business rules instead of invented ones; and a team (a writer and a separate reviewer) because a reviewer that didn't write the story catches unflagged conflicts and untestable criteria.

Human oversight: Draft-only - a wrong story becomes wrong code, so a BA reviews and edits every story before it goes into the backlog.

## Business Case

Who uses it: The program's business analysts and product owners, several times a week during backlog refinement and user story creation, turning meeting notes into consistent, complete stories.

Problem: Writing stories from notes takes BAs hours each week, and stories that miss a touchpoint, such as a notification, a report or an event log entry, cause rework for developers and QA.

Model: claude-haiku-5-5

Prices used: $0.10 per million input tokens and $0.50 per million output tokens

Cost per run: $0.0022

Monthly volume: 80

Monthly cost: $0.176

## Example Run

```json
{"timestamp": "2026-12-06T19:31:57+00:00", "model": "claude-haiku-5-5", "input": "Admins need to change the daily test limit for one jurisdiction without affecting the others.", "output": {"status": "stories", "message": "Drafted one story for per-jurisdiction Daily Test Limit changes. Check that the change is limited to the admin's own jurisdiction and whether it needs a SETTING_CHANGED log entry.", "questions": [], "stories": [{"title": "Set Daily Test Limit per jurisdiction", "story": "As an Admin, I want to change the Daily Test Limit for one jurisdiction, so that the limit reflects that jurisdiction's capacity without changing other jurisdictions.", "acceptance_criteria": ["Given I am an Admin, when I open Jurisdiction Settings for a jurisdiction and save a new Daily Test Limit, then the new limit applies only to that jurisdiction.", "Given a jurisdiction's Daily Test Limit is changed, when a scheduler or admin books a test in another jurisdiction, then that jurisdiction's existing Daily Test Limit is unchanged.", "Given I enter a Daily Test Limit that is not a positive whole number, when I save, then the system rejects the value and keeps the previous limit.", "Given I save a changed Daily Test Limit, when the save completes, then a SETTING_CHANGED event is logged with the jurisdiction and the old and new values.", "Given I am a Scheduler, Examiner, or Auditor, when I open Jurisdiction Settings, then I cannot change the Daily Test Limit."], "open_questions": ["Business rule BR-04 is listed as a jurisdiction setting, so confirm the Daily Test Limit is set per jurisdiction and not per organization or examiner.", "Confirm whether a lowered limit applies to tests already scheduled on future days.", "Confirm whether the Daily Test Limit change needs a notification to schedulers; none is defined in the guide."], "impacts": {"roles": {"affected": true, "items": ["Admin"], "reason": "Only Admin manages jurisdiction settings."}, "permissions": {"affected": true, "items": ["Manage Jurisdiction Settings"], "reason": "Required to change the Daily Test Limit."}, "screens": {"affected": true, "items": ["Jurisdiction Settings"], "reason": "Where the limit is changed."}, "fields": {"affected": true, "items": ["Daily Test Limit", "Jurisdiction"], "reason": "The limit is set for one jurisdiction."}, "workflows": {"affected": false, "items": [], "reason": "Limit is checked during scheduling but the workflow is unchanged."}, "reports": {"affected": false, "items": [], "reason": "No report content changes."}, "web services": {"affected": false, "items": [], "reason": "No service changes described."}, "business rules": {"affected": true, "items": ["BR-04"], "reason": "Daily Test Limit is the BR-04 setting."}, "notifications": {"affected": false, "items": [], "reason": "No notification defined for limit changes."}, "event logging": {"affected": true, "items": ["SETTING_CHANGED"], "reason": "Setting changes must be logged."}}}], "review_notes": [], "review": {"rounds": 1, "verdict": "APPROVE"}}, "input_tokens": 9911, "output_tokens": 1045, "seconds": 6.5, "status": "stories", "claude_calls": 2, "review_rounds": 1, "verdict": "APPROVE", "guardrail_tripped": false}
```

## Reflection

Failed run: 2026-12-06T18:48:02+00:00

What went wrong: The writer marked all six business rules (BR-01 to BR-06) as affected with the reason "Rule text not provided", because retrieval sent only the four most similar guide sections, the Business rules section was not among them, and the glossary lists only the rule IDs.

How I fixed it: I changed retrieve() so the Business rules section of the user guide is always sent to the writer and the reviewer, in addition to the four most relevant sections, for about 200 extra tokens per call.

Fixed run: 2026-12-06T19:05:16+00:00
