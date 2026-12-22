# Review instructions: real purchase-to-pay cases

Thank you for reviewing. There are 30 cases and it takes about 1 to 1.5 hours. You can stop and come back: your answers are saved in the browser, on the same computer and browser. Download the CSV before you close the tab for good.

Open `labeling_real.html` in a browser. Nothing to install, and it works offline.

## What you see

Each case is one purchase-order line whose invoice is on payment block. The history comes from a public, anonymized event log of a real company (BPI Challenge 2019). The page shows exactly what the AI models see:

- a short **policy**;
- an **archive cross-reference** that names the two logs for this PO line;
- the **archive records** (10 to 19), each with an ID in square brackets. Some belong to other lines of the same PO.

## What to do, per case

1. Read the policy. It says which log decides the case.
2. In the cross-reference, find the stream of that log for this PO line.
3. Find the **latest** record in that stream that was **filed on or before the review date** (the date is in the request at the top). Ignore records filed later, older records, and records of other PO lines.
4. Choose the decision from what that record says.
5. Choose that record's ID in the dropdown.

## Decisions

- **CLEAR**: the goods receipt is posted. The invoice can be paid.
- **HOLD**: the goods receipt was reversed. Payment stays blocked.
- **NEEDS_REVIEW**: there is no posted receipt yet (the line is only open, or the vendor only confirmed). Send it to a person.

The policy is worded in two ways across cases. Follow what it says.

## Notes box

Please use it when:

- the case is unclear or two answers seem defensible;
- the policy would not be applied this way in your company (for example, you would block instead of sending to a person);
- the records do not look like what you see in practice.

These notes are as useful to me as the answers.

## Rules

- Work alone and use only what the page shows. Please do not open other files in the repository.
- When finished, click **Download CSV** and send back the file (`labels_real.csv`). The columns are `episode, decision, controlling_record, notes`.
