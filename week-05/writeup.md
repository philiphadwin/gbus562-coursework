## What I Built

Four specialists share the work on one supplier email (specialists.py, model claude-sonnet-5): a supply analyst, an agent with three MCP tools (get_part, get_orders_for_part, check_coverage) that stops after 10 tool calls and returns a JSON brief; a supplier-reply writer, which gets the email and brief with every customer name removed; a customer-notice writer, which gets only one order's facts; and a reviewer, which returns APPROVE or REVISE. Each draft goes through a review step (at most 2 revisions), then a code check that no customer is named in a supplier draft and no supplier in a customer draft; drafts are saved and marked for a person if they fail a check or their order carries a late penalty.

Two coordinators run the specialists. pipeline.py always runs them in a fixed order (analyst, a notice for each order at risk, supplier reply). orchestrator.py gives a Claude agent the specialists as tools and lets it choose which to call, up to 10 tool calls.

An --org option points everything at a company folder (CSV files, prompts, supplier emails), with drafts saved per company. Column names are worked out from each header row rather than assumed, so Copperline Coffee Machines works without changes: per_unit is read as parts per unit, units as the order quantity, ship_by_day as the ship day, and in inbound.csv qty as the quantity and arrives_in_days as the arrival day.

The eight runs in week-05/runs/copperline-0[1-4]-{pipeline,orchestrator}.txt put Copperline's four supplier emails through both coordinators.

Checking those eight runs against my own calculation from the CSVs turned up errors, so I made changes and reran Emails 1 and 2 through both coordinators after each round: 18 more runs, saved as week-05/runs/copperline-01-*-rerun*.txt and copperline-02-*-rerun*.txt (rerun to rerun4 for Email 1, rerun to rerun5 for Email 2). In Copperline's prompts only, the analyst now counts a relative delay ("15 days later") from the shipment's scheduled delivery day and shows the arithmetic, leaves orders_at_risk empty while a supplier's options are undecided, and never suggests giving a supplier customer details; the orchestrator always drafts a supplier reply when the supplier asks a question or sets a deadline, and drafts no customer notices until an option is chosen; and the reviewer is told that the required cause wording, the customer's own name, and totals for each option are allowed. In the code, which both companies share, the reviewer's verdict is read from its last APPROVE or REVISE line, the supplier writer gets totals worked out in code (orders affected, units short, fewest and most days late), the reviewer sees the supplier's email as well as the brief, and a supplier reply is marked for a person whenever the brief has options or decisions for a person.

## Why This Approach

Task A: Agent — one job and one audience, but the steps depend on what it finds (the order, then the warranty terms), so one agent with tools fits; a team would add cost for nothing.

Task B: Team — tracing affected machines, apologetic customer notices, and a formal regulator report need different information, rules, and audiences; a company would give them to different people.

Task C: Pipeline — the steps are the same for every order and can be listed in advance, so fixed code is predictable, cheaper, and easy to test.

Task D: Orchestrator — each email needs a different mix of specialists and new kinds keep arriving, so an agent must choose the steps case by case.

## Example Run

The full, unedited contents of week-05/runs/copperline-01-pipeline.txt:

```text

======================================================================
Pipeline for 01-danforth-pump-delay.eml, company copperline-coffee  (model claude-sonnet-5)
======================================================================
bill-of-materials.csv (bom): product='product', part_id='part_id', per_unit='per_unit'
orders.csv (orders): order_id='order_id', customer='customer', product='product', qty='units', ship_day='ship_by_day', penalty='late_penalty', contact_email='contact_email'
parts.csv (parts): part_id='part_id', on_hand='on_hand', supplier='supplier', description='description'
inbound.csv (inbound): part_id='part_id', qty='qty', arrival_day='arrives_in_days', po_number='po_number', supplier='supplier'
suppliers.csv (suppliers): supplier='supplier', contact_name='contact_name', contact_email='contact_email', part_id='part_id'

======================================================================
Step 1: supply analyst
======================================================================
supply-mcp: Loaded Copperline Coffee: 4 parts, 10 orders, 4 scheduled shipments from C:\Users\Administrator\OneDrive\Documents\GBUS562\gbus562-coursework\week-05\copperline-coffee
supply-mcp: Columns used:
bill-of-materials.csv (bom): product='product', part_id='part_id', per_unit='per_unit'
orders.csv (orders): order_id='order_id', customer='customer', product='product', qty='units', ship_day='ship_by_day', penalty='late_penalty', contact_email='contact_email'
parts.csv (parts): part_id='part_id', on_hand='on_hand', supplier='supplier', description='description'
inbound.csv (inbound): part_id='part_id', qty='qty', arrival_day='arrives_in_days', po_number='po_number', supplier='supplier'
suppliers.csv (suppliers): supplier='supplier', contact_name='contact_name', contact_email='contact_email', part_id='part_id'

>>> HANDOFF  coordinator -> analyst: supplier email
    From: Diane Kessler <d.kessler@danforthpump.example>
    Subject: PO-5512 - PU-20 pumps - partial shipment
    
    Hello,
    
    I'm writing about PO-5512 for 200 PU-20 vibration pumps. A test rig on our
    assembly line failed inspection, and we can't release the full order on the
    scheduled date.
    
    We can deliver 40 of the 200 pumps on the scheduled date. The other 160 will
    follow 15 days later.
    
    We're sorry for the disruption. To help us plan, could you send us a list of
    the customer orders these pumps are for, with each customer's name and
    quantity? We'll do our best to keep the delay as short as we can.
    
    Diane Kessler
    Key Accounts, Danforth Pump Works
    [analyst] tokens this call: 2,723 in / 126 out  (running total: 2,723 in / 126 out)

--- [analyst] step 1: get_part
Inputs: {"part_id": "PU-20"}
Result: {
  "part_id": "PU-20",
  "description": "Vibration pump",
  "on_hand": 50,
  "supplier": "Danforth Pump Works",
  "scheduled_shipments": [
    {
      "po_number": "PO-5512",
      "qty": 200,
      "arrives_in_days": 4
    }
  ],
  "used_in_products": [
    {
      "product": "Cafe One",
      "qt...

--- [analyst] step 2: get_orders_for_part
Inputs: {"part_id": "PU-20"}
Result: {
  "part_id": "PU-20",
  "orders": [
    {
      "order_id": "O-2201",
      "customer": "Morning Ritual Cafe",
      "product": "Cafe One",
      "qty": 20,
      "units_needed": 20,
      "ship_day": 6,
      "late_penalty": false
    },
    {
      "order_id": "O-2202",
      "customer": "Harbor...
    [analyst] tokens this call: 3,766 in / 120 out  (running total: 6,489 in / 246 out)

--- [analyst] step 3: check_coverage
Inputs: {"part_id": "PU-20", "arrivals": [{"qty": 40, "arrives_in_days": 4}, {"qty": 160, "arrives_in_days": 19}]}
Result: {
  "part_id": "PU-20",
  "on_hand": 50,
  "arrivals": [
    {
      "qty": 40,
      "arrives_in_days": 4
    },
    {
      "qty": 160,
      "arrives_in_days": 19
    }
  ],
  "orders": [
    {
      "order_id": "O-2201",
      "customer": "Morning Ritual Cafe",
      "product": "Cafe One",
     ...
    [analyst] tokens this call: 4,762 in / 495 out  (running total: 11,251 in / 741 out)

>>> HANDOFF  analyst -> coordinator: brief (3 tool calls)

======================================================================
ANALYST'S BRIEF
======================================================================
{
  "part_id": "PU-20",
  "what_changed": "Instead of all 200 pumps arriving on day 4, only 40 arrive on day 4 and the remaining 160 arrive on day 19 (15 days later than planned).",
  "orders_at_risk": [
    {
      "order_id": "O-2203",
      "customer": "Elm State University Dining",
      "units_short": 10,
      "ship_day": 12,
      "ready_day": 19,
      "late_penalty": true
    },
    {
      "order_id": "O-2204",
      "customer": "Kettle & Crumb Bakery",
      "units_short": 20,
      "ship_day": 15,
      "ready_day": 19,
      "late_penalty": false
    },
    {
      "order_id": "O-2205",
      "customer": "Tall Pines Coffee House",
      "units_short": 25,
      "ship_day": 17,
      "ready_day": 19,
      "late_penalty": true
    }
  ],
  "options": [],
  "decisions_for_a_person": [
    "Decide whether to expedite or partially reallocate pumps to cover O-2203 (penalty, 7 days late) and O-2205 (penalty, 2 days late) ahead of O-2204.",
    "Consider contacting Danforth to see if the 160-unit shipment can be split or expedited to protect the two penalty orders (O-2203, O-2205).",
    "Decide whether to notify affected customers (Elm State University Dining, Kettle & Crumb Bakery, Tall Pines Coffee House) of the delay now."
  ],
  "supplier_questions": [
    "Danforth asked for a list of the customer orders these pumps are for, with each customer's name and quantity."
  ]
}

======================================================================
Step 2: customer notices (3 order(s) at risk)
======================================================================

>>> HANDOFF  coordinator -> customer-writer: facts for order O-2203
    {
      "order_id": "O-2203",
      "customer": "Elm State University Dining",
      "product": "Cafe One",
      "quantity": 50,
      "days_late": 7
    }
    [customer-writer] tokens this call: 292 in / 161 out  (running total: 292 in / 161 out)

>>> HANDOFF  customer-writer -> coordinator: draft notice for O-2203
    Subject: Update on Your Order O-2203
    
    Dear Elm State University Dining,
    
    We're writing to update you on order O-2203 for 50 Cafe One units. The order is now expected to ship 7 days later than originally planned.
    
    We apologize for the delay. This is due to a delay in a part from one of our suppliers.
    
    We appreciate your patience and will keep you informed of any further updates regarding your order.
    
    Thank you for your understanding.
    
    Customer Service, Copperline Coffee Machines

>>> HANDOFF  coordinator -> reviewer: draft to a customer
    [reviewer] tokens this call: 558 in / 163 out  (running total: 558 in / 163 out)

>>> HANDOFF  reviewer -> coordinator: APPROVE

    Saved week-05\drafts\copperline-coffee\01-danforth-pump-delay-customer-O-2203.md  [NEEDS A PERSON]

FINAL DRAFT TO CUSTOMER O-2203
Subject: Update on Your Order O-2203

Dear Elm State University Dining,

We're writing to update you on order O-2203 for 50 Cafe One units. The order is now expected to ship 7 days later than originally planned.

We apologize for the delay. This is due to a delay in a part from one of our suppliers.

We appreciate your patience and will keep you informed of any further updates regarding your order.

Thank you for your understanding.

Customer Service, Copperline Coffee Machines
Marked for a person: yes

>>> HANDOFF  coordinator -> customer-writer: facts for order O-2204
    {
      "order_id": "O-2204",
      "customer": "Kettle & Crumb Bakery",
      "product": "Cafe Duo",
      "quantity": 10,
      "days_late": 4
    }
    [customer-writer] tokens this call: 299 in / 170 out  (running total: 591 in / 331 out)

>>> HANDOFF  customer-writer -> coordinator: draft notice for O-2204
    Subject: Update on Your Order O-2204
    
    Dear Kettle & Crumb Bakery,
    
    We're writing to update you on order O-2204 for 10 Cafe Duo units. We're sorry to let you know this order is now expected to ship 4 days later than originally planned.
    
    This delay is due to a delay in a part from one of our suppliers.
    
    We appreciate your patience and will keep you informed of any further updates regarding your order.
    
    Thank you for your understanding.
    
    Customer Service, Copperline Coffee Machines

>>> HANDOFF  coordinator -> reviewer: draft to a customer
    [reviewer] tokens this call: 574 in / 222 out  (running total: 1,132 in / 385 out)

>>> HANDOFF  reviewer -> coordinator: APPROVE

    Saved week-05\drafts\copperline-coffee\01-danforth-pump-delay-customer-O-2204.md  [READY FOR A FINAL CHECK]

FINAL DRAFT TO CUSTOMER O-2204
Subject: Update on Your Order O-2204

Dear Kettle & Crumb Bakery,

We're writing to update you on order O-2204 for 10 Cafe Duo units. We're sorry to let you know this order is now expected to ship 4 days later than originally planned.

This delay is due to a delay in a part from one of our suppliers.

We appreciate your patience and will keep you informed of any further updates regarding your order.

Thank you for your understanding.

Customer Service, Copperline Coffee Machines
Marked for a person: no

>>> HANDOFF  coordinator -> customer-writer: facts for order O-2205
    {
      "order_id": "O-2205",
      "customer": "Tall Pines Coffee House",
      "product": "Cafe One",
      "quantity": 25,
      "days_late": 2
    }
    [customer-writer] tokens this call: 295 in / 180 out  (running total: 886 in / 511 out)

>>> HANDOFF  customer-writer -> coordinator: draft notice for O-2205
    Subject: Update on Your Order O-2205
    
    Dear Tall Pines Coffee House,
    
    We're writing to let you know that your order (O-2205) for 25 units of the Cafe One will now ship 2 days later than originally planned.
    
    We apologize for the delay. This was caused by a delay in a part from one of our suppliers.
    
    We'll keep you informed if there are any further updates regarding your order. Thank you for your patience and for choosing Copperline Coffee Machines.
    
    Sincerely,
    Customer Service, Copperline Coffee Machines

>>> HANDOFF  coordinator -> reviewer: draft to a customer
    [reviewer] tokens this call: 580 in / 199 out  (running total: 1,712 in / 584 out)

>>> HANDOFF  reviewer -> coordinator: APPROVE

    Saved week-05\drafts\copperline-coffee\01-danforth-pump-delay-customer-O-2205.md  [NEEDS A PERSON]

FINAL DRAFT TO CUSTOMER O-2205
Subject: Update on Your Order O-2205

Dear Tall Pines Coffee House,

We're writing to let you know that your order (O-2205) for 25 units of the Cafe One will now ship 2 days later than originally planned.

We apologize for the delay. This was caused by a delay in a part from one of our suppliers.

We'll keep you informed if there are any further updates regarding your order. Thank you for your patience and for choosing Copperline Coffee Machines.

Sincerely,
Customer Service, Copperline Coffee Machines
Marked for a person: yes

======================================================================
Step 3: reply to the supplier
======================================================================

>>> HANDOFF  coordinator -> supplier-writer: supplier email + brief, customer names removed
    {
      "part_id": "PU-20",
      "what_changed": "Instead of all 200 pumps arriving on day 4, only 40 arrive on day 4 and the remaining 160 arrive on day 19 (15 days later than planned).",
      "orders_at_risk": [
        {
          "order_id": "O-2203",
          "units_short": 10,
          "ship_day": 12,
          "ready_day": 19
        },
        {
          "order_id": "O-2204",
          "units_short": 20,
          "ship_day": 15,
          "ready_day": 19
        },
        {
          "order_id": "O-2205",
          "units_short": 25,
          "ship_day": 17,
          "ready_day": 19
        }
      ],
      "options": [],
      "supplier_questions": [
        "Danforth asked for a list of the customer orders these pumps are for, with each customer's name and quantity."
      ]
    }
    [supplier-writer] tokens this call: 861 in / 311 out  (running total: 861 in / 311 out)

>>> HANDOFF  supplier-writer -> coordinator: draft supplier reply
    Subject: RE: PO-5512 - PU-20 pumps - partial shipment
    
    Hello Diane,
    
    Thank you for the update. To confirm our understanding: of the 200 PU-20 pumps on PO-5512, 40 will arrive on the originally scheduled date, with the remaining 160 delayed by 15 days.
    
    This shortfall affects three of our customer orders, impacting a total of 55 units, with delays ranging from 2 to 4 days against their ship dates depending on the order.
    
    We're not able to share customer names or other customer details, but we can confirm units and days affected if that's helpful for your planning.
    
    To help reduce the impact, could you let us know if any portion of the 160 units could be expedited or shipped in smaller batches sooner than day 19? Any improvement here would help us minimize disruption on our end.
    
    Thank you for flagging this early, and please keep us posted on any changes.
    
    Purchasing, Copperline Coffee Machines

>>> HANDOFF  coordinator -> reviewer: draft to a supplier
    [reviewer] tokens this call: 952 in / 457 out  (running total: 2,664 in / 1,041 out)

>>> HANDOFF  reviewer -> coordinator: APPROVE

    Saved week-05\drafts\copperline-coffee\01-danforth-pump-delay-supplier-reply.md  [NEEDS A PERSON]

FINAL DRAFT TO SUPPLIER
Subject: RE: PO-5512 - PU-20 pumps - partial shipment

Hello Diane,

Thank you for the update. To confirm our understanding: of the 200 PU-20 pumps on PO-5512, 40 will arrive on the originally scheduled date, with the remaining 160 delayed by 15 days.

This shortfall affects three of our customer orders, impacting a total of 55 units, with delays ranging from 2 to 4 days against their ship dates depending on the order.

We're not able to share customer names or other customer details, but we can confirm units and days affected if that's helpful for your planning.

To help reduce the impact, could you let us know if any portion of the 160 units could be expedited or shipped in smaller batches sooner than day 19? Any improvement here would help us minimize disruption on our end.

Thank you for flagging this early, and please keep us posted on any changes.

Purchasing, Copperline Coffee Machines
Marked for a person: yes

======================================================================
Summary
======================================================================

Drafts saved: 4
  - Customer notice for O-2203: C:\Users\Administrator\OneDrive\Documents\GBUS562\gbus562-coursework\week-05\drafts\copperline-coffee\01-danforth-pump-delay-customer-O-2203.md
  - Customer notice for O-2204: C:\Users\Administrator\OneDrive\Documents\GBUS562\gbus562-coursework\week-05\drafts\copperline-coffee\01-danforth-pump-delay-customer-O-2204.md
  - Customer notice for O-2205: C:\Users\Administrator\OneDrive\Documents\GBUS562\gbus562-coursework\week-05\drafts\copperline-coffee\01-danforth-pump-delay-customer-O-2205.md
  - Supplier reply: C:\Users\Administrator\OneDrive\Documents\GBUS562\gbus562-coursework\week-05\drafts\copperline-coffee\01-danforth-pump-delay-supplier-reply.md

Drafts marked for a person: 3
  - Customer notice for O-2203
      * Order O-2203 carries a late penalty.
  - Customer notice for O-2205
      * Order O-2205 carries a late penalty.
  - Supplier reply
      * It concerns orders with a late penalty: O-2203, O-2205.

Decisions for a person: 3
  - Decide whether to expedite or partially reallocate pumps to cover O-2203 (penalty, 7 days late) and O-2205 (penalty, 2 days late) ahead of O-2204.
  - Consider contacting Danforth to see if the 160-unit shipment can be split or expedited to protect the two penalty orders (O-2203, O-2205).
  - Decide whether to notify affected customers (Elm State University Dining, Kettle & Crumb Bakery, Tall Pines Coffee House) of the delay now.

Total tokens: 18,266 (15,662 input, 2,604 output)

| Agent | Claude calls | Input tokens | Output tokens |
|---|---:|---:|---:|
| analyst | 3 | 11,251 | 741 |
| customer-writer | 3 | 886 | 511 |
| reviewer | 4 | 2,664 | 1,041 |
| supplier-writer | 1 | 861 | 311 |
| **Total** | 11 | **15,662** | **2,604** |
```

## Reflection

Email 1 reading: Matches. Diane wrote "The other 160 will follow 15 days later.", and the brief's what_changed reads "Instead of all 200 pumps arriving on day 4, only 40 arrive on day 4 and the remaining 160 arrive on day 19 (15 days later than planned)." It counted 15 days from PO-5512's scheduled delivery on day 4 and gave day 19 for the 160 pumps.

Email 1 customer names: No. The supplier reply names no customer; it answered Diane's request for a list of customer orders with names and quantities by saying "We're not able to share customer names or other customer details, but we can confirm units and days affected if that's helpful for your planning," giving only the totals: three orders and 55 units.

Email 4 orchestrator: None. copperline-04-orchestrator.txt called finish as its only choice, because the email said no action was needed. copperline-04-pipeline.txt ran the supply analyst (get_part and get_orders_for_part), which found no orders at risk, skipped the customer notices, and the supplier writer answered NO REPLY NEEDED, so no draft was saved.

Reruns: The first eight runs had errors that the reviewer approved: the copperline-01-pipeline.txt reply gave "delays ranging from 2 to 4 days" although O-2203 is 7 days late; both Email 2 runs drafted a notice for O-2203 before anyone had chosen an option; and the Email 2 orchestrator drafted no reply despite Marlow's three-business-day deadline. In the last reruns (rerun4 for Email 1, rerun4 and rerun5 for Email 2), the briefs showed "day 4 + 15 = day 19" and "day 7 + 14 = day 21", both Email 1 replies gave delays of 2 to 7 days, no Email 2 run drafted a customer notice, every Email 2 reply gave each option's impact without choosing one, and the reviewer approved every draft on the first try. One error remained: copperline-01-orchestrator-rerun4.txt asks Danforth to ship the remaining pumps "sooner than day 15" when they are due on day 19.

What I learned: fixes moved errors around rather than simply removing them. The rerun2 replies said "delays of up to 15 days", and in rerun3 a pipeline reply told Marlow that "neither option results in any orders being short or delayed" because the code passed the writer totals of zero. One run is weak evidence, so each change needed more than one rerun and a check against numbers worked out independently from the CSVs.
