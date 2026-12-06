## Comparison prompt

Build week-07/compare.py to choose a model for my capstone user story generator. It runs every case in week-06/test-cases.csv on each model I name, decides PASS or FAIL with the same checks as week-06/evaluate.py, and records cost and speed.

Models: I name them on the command line with --models, for example --models claude-sonnet-5 claude-haiku-5-5. Each name must be in week-07/prices.csv. Stop with an error if one isn't. Let story_tool.py's generate_stories() take an optional model argument, keeping claude-sonnet-5 as the default. Leave prompt caching off.

PASS or FAIL: import the checks from week-06/evaluate.py. With --grade, where a case's needs_judgment is yes and the code checks passed, show me the request, the expected behavior, and the stories, and ask me PASS or FAIL. Without --grade, use the code checks only.

Pinned run log: for every case on every model, append exactly one line of JSON to week-07/runs/compare.jsonl. It has these nine fields: timestamp, model, case_id, input (the request), output (the tool's full result), input_tokens, output_tokens, seconds, result. Tokens and seconds are totals across every Claude call made for that case, and are whole numbers and a number. result is PASS or FAIL. Only ever append to this file. Never rewrite or delete lines.

Output: print one line per case as it finishes, in the form "claude-sonnet-5 T01 PASS", with the reason after a FAIL. At the end, read the whole of compare.jsonl and print a side-by-side table for each model: passed as N of M over all its logged runs; cost per run, the average over its runs of (input_tokens x input price + output_tokens x output price) / 1,000,000 using week-07/prices.csv, shown to 4 decimal places; and average seconds per run, to 1 decimal place. Add --save PATH to also write everything printed to a UTF-8 file. Add --only ID to run one case.

Read my API key from API-Key.txt in the folder above my repository, and never write it to any file. Tell me your plan before you write code, then give me the command.