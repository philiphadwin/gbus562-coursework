## What I Built

My capstone tool turns a business analyst's rough requirement notes into draft user stories for SkillsGate, a fictional CDL skills test scheduling system, using retrieval from a user guide, a writer, and a separate reviewer, with every story covering ten touchpoints. I compared claude-sonnet-5 and claude-haiku-5-5 on my six Week 6 test cases, one of each type plus extras. week-07/compare.py runs every case on each model, reuses my Week 6 PASS/FAIL checks, appends each run to week-07/runs/compare.jsonl, and prints each model's pass count, cost per run, and average seconds from the whole log. With only six cases this is a small sample, and the pass counts don't capture reviewer approval: Sonnet's reviewer withheld approval on 2 of 6 cases, while Haiku's approved all 6.

## Why This Approach

Tool tested: Capstone
Model A: claude-sonnet-5
Model A passed: 6 of 6
Model A cost per run: $0.0386
Model A seconds: 13.5
Model B: claude-haiku-5-5
Model B passed: 6 of 6
Model B cost per run: $0.0019
Model B seconds: 8.6

## Example Run

```
claude-sonnet-5 T01 PASS
claude-sonnet-5 T02 PASS
claude-sonnet-5 E02 PASS
claude-sonnet-5 E03 PASS
claude-sonnet-5 R01 PASS
claude-sonnet-5 G03 PASS

All runs in runs/compare.jsonl:
Model             Passed  Cost per run  Avg seconds
----------------  ------  ------------  -----------
claude-haiku-5-5  6 of 6  $0.0019       8.6        
claude-sonnet-5   6 of 6  $0.0386       13.5       
```

## Reflection

Model chosen: claude-haiku-5-5
Reason: Cost - both models passed 6 of 6, and Haiku's stories were nearly as good as Sonnet's, but Haiku cost $0.0019 per run against $0.0386, about 20 times cheaper, and was faster (8.6 vs 13.5 seconds); because every story is Draft-only and reviewed by a BA, the small quality gap is caught before it reaches the backlog.
Monthly volume: 80
Monthly cost: $0.15
