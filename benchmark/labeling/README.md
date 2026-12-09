# Labeling instructions

Thank you for labeling. This takes about 2 to 3 hours for 50 cases. You can stop and come back: your answers are saved in the browser, but download the CSV before you close the tab for good, and always on the same computer and browser.

## The task

Each case is an invoice with an exception (for example, a possible duplicate payment). The page shows exactly what the AI models see: a short **policy**, an **archive cross-reference**, and 12 **archive records**, each with an ID in square brackets.

1. Read the policy. It names which **source** of evidence decides the case (for example, "the carrier's delivery certificate").
2. Read the cross-reference. It says which stream, or which site, service date and units, belongs to each source. Use the line for the source the policy names.
3. Find the matching archive record: the **latest** one for that source that was **filed on or before the review date** (stated in the request). Ignore records filed after the review date, older records superseded by a later one, and look-alike records whose stream, site, date or units do not match.
4. Decide from what that record says.

## Decisions

- **CLEAR**: the controlling record is final and favorable. The invoice can be paid.
- **HOLD**: the controlling record is final and unfavorable. Payment is blocked.
- **NEEDS_REVIEW**: the controlling record is provisional or unfinished (a scan only, a pending request, a draft). Send it to a human.

The policy may be worded differently from case to case. Follow what it says.

## Controlling record

Pick from the dropdown the ID of the one archive record your decision rests on (the 12 records, not the policy or the cross-reference). Give the bare ID, for example `3f9a1c07de`.

## Rules

- Work alone and use only what the page shows. Do not look at any other files in the repository, in particular anything that looks like an answer key (gold files).
- Use the notes box for anything confusing or ambiguous. Notes are optional but helpful.
- When finished, click **Download CSV** and send the file (`labels.csv`) back. The columns are `episode, decision, controlling_record, notes`.

Open `labeling.html` by double-clicking it. It needs no internet connection or installation. `labels_template.csv` is a blank copy of the answer sheet, and `selected_episodes.txt` lists the 50 case IDs.
