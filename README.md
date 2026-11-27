# gbus562-coursework

## About

This repository contains materials created for GBUS 562: AI Language Models at the University of Mary Washington (UMW). Content is organized into weekly folders.

## Weekly Work

1. [week-01](week-01/) – [Connect Four](week-01/connect-four.html): a single-page browser game built with HTML, CSS and JavaScript. Play against a computer opponent with three difficulty levels (it searches several moves ahead using minimax with alpha-beta pruning), or switch to two-player mode to take turns on one screen.

2. [week-02](week-02/) – [Prompt Lab](week-02/prompt-lab.html): a web app for testing prompts against Claude, built with Claude Code.

3. [week-03](week-03/) – Week 3: a RAG tool that answers questions from Copperline Manufacturing's finance documents, built with Claude Code.

4. [week-04](week-04/) – Week 4: an AI agent that prepares replies to HR emails using tools from an MCP server, built with Claude Code. It can work on one email file, or (`--inbox`) on every unread email in a Gmail sandbox inbox, creating threaded Gmail reply drafts over IMAP. In `--watch` mode it checks the inbox every 30 seconds, handles only allowlisted senders, and sends replies that don't need human review (at most 5), with those rules enforced in code rather than left to Claude. `load_inbox.py` fills the sandbox inbox with the sample emails. The agent works for any organization: `--org` names a folder holding `hr-docs/`, `employees.csv` and `system_prompt.txt` (Hartwell Foods in `hartwell-hr/` by default, Ridgeline Hotels in `ridgeline-hotels/`). Each organization gets its own Chroma index, and the employee file's email and leave-balance columns are worked out from its header row.

5. [week-05](week-05/) – Week 5: a team of AI agents that prepares a company's response to supplier emails, built with Claude Code. Four specialists share the work: a supply analyst that checks which customer orders are at risk using tools from an MCP server, a supplier-reply writer, a customer-notice writer, and a reviewer. Two coordinators run them: `pipeline.py` in a fixed order, and `orchestrator.py`, where Claude chooses which specialists each email needs. Every draft is reviewed, checked in code for customer or supplier names, and marked for a person when it involves a late penalty or a decision. The team works for any company: `--org` names a folder holding five CSV files, `prompts/` and `supplier-emails/` (Brookfield Bicycle Company in `brookfield-bikes/` by default, Copperline Coffee Machines in `copperline-coffee/`), and each CSV's columns are worked out from its header row. `runs/` holds the Copperline runs and reruns, and [writeup.md](week-05/writeup.md) describes the work.

6. [week-06](week-06/) – Week 6: a service desk assistant for Alder Creek Heating & Cooling, built with Claude Code. `assistant.py --request "..."` sends a customer's service request to Claude with the prompt in `alder-creek/assistant-prompt.txt` followed by the service guide in `alder-creek/service-guide.md`, and prints a JSON reply with a priority (Safety, Emergency, Urgent or Routine), a short reply to the customer, and `needs_person`. Structured outputs make sure the reply always has those three fields. `alder-creek/test-cases.csv` lists eight test requests and the expected result for each.
