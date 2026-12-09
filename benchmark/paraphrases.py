"""Policy paraphrases per (family, active source). dev and test sets are disjoint."""

PARAPHRASES = {
    "dev": {
        "receiving": (
            "The buyer's inspection is secondary here. The hauler's completed handover certificate decides this item. Signed handover permits release; a signed refusal prevents it; an initial scan still needs the carrier's final certificate.",
            "A hauler's signed handover does not settle this item. The purchaser's completed quality check does. Acceptance permits release, rejection prevents it, and a worksheet without final sign-off goes for review.",
        ),
        "authorization": (
            "An outside audit cannot replace the designated dispatcher's answer. Release on that officer's signed permission and block on that officer's signed refusal. If the paperwork only requests permission, seek a completed decision.",
            "The shipping desk's authorization is secondary. Act on the outside examiner's completed ruling: an acceptance permits release, a rejection prevents it, and an interim note requires review.",
        ),
        "settlement": (
            "Set aside the AP system's posting and follow the financial institution's final account of the prior transfer. Money sent back to the payer removes the duplicate concern; a completed credit to the beneficiary stops release. A transfer still in flight needs review.",
            "The bank notice is not dispositive. Resolve the duplicate concern using the final accounts-payable entry. A posted undo permits release; a payment still on the books prevents it; an unreconciled draft needs a final posting.",
        ),
        "credit": (
            "Do not let the controller's write-off settle this item. Use the vendor's completed return credit: full credit permits release, a refusal blocks it, and a quotation still awaiting finalization goes to review.",
            "Supplier paperwork does not govern this exception. Look to the financial controller's completed write-off decision. Signed coverage permits release and signed refusal prevents it. A request with no signature still needs final authorization.",
        ),
        "bankchange": (
            "Go by the outcome of the call placed to the vendor. If the vendor confirmed the new details the item is released; if the vendor denied the change it is blocked; if nobody was reached, escalate it.",
            "Use the bank's own letter about account ownership. A letter naming the vendor as holder permits release, a letter naming someone else prevents it, and no letter yet means review.",
        ),
        "taxcert": (
            "The vendor's withholding certificate, as completed by the tax team's review, decides. Valid permits release, invalid prevents it, and an unreviewed certificate goes for review.",
            "Use the identification-number match returned by the tax authority. Confirmed permits release, mismatched prevents it, and an outstanding request needs review.",
        ),
    },
    "test": {
        "receiving": (
            "Treat the carrier's closing delivery paperwork as controlling. If the carrier signed off on delivery, release the item; if the carrier signed a refusal, hold it; if only an arrival scan exists, the closing paperwork is still owed and a person should look.",
            "Rely on the buyer's completed receiving inspection, not the carrier's paperwork. Acceptance means the item may be released, rejection means it must be held, and an inspection that still lacks sign-off needs a person to look at it.",
        ),
        "authorization": (
            "The dispatch officer named on the file is the one whose decision counts. A signed approval to release lets the item go, a signed denial stops it, and a bare request with no ruling must be escalated.",
            "Defer to the independent auditor's concluding determination. If it accepts the exception the item may go; if it rejects the exception the item stays held; if the auditor has only left an interim comment, escalate.",
        ),
        "settlement": (
            "Resolve the duplicate-payment question by what the bank reports for the earlier transfer. A transfer sent back to the payer lets the item through, one that landed with the beneficiary stops it, and one still moving needs a human decision.",
            "Look at how the earlier payment ended up in the AP ledger's closing entry. A reversed entry lets the item through, an entry still live stops it, and a draft that has not been reconciled needs a reviewer.",
        ),
        "credit": (
            "Base the outcome on the supplier's closing credit memo for the return. A memo granting the full credit lets the item through, a memo refusing credit stops it, and a quote that is still indicative goes to a reviewer.",
            "The controller's signed write-off decision governs this return. A signed allowance releases the item, a signed refusal holds it, and a pending request without a signature needs review.",
        ),
        "bankchange": (
            "Let the callback to the vendor decide. A confirmed callback releases the item, a callback in which the vendor disowns the change holds it, and a callback that never reached anyone needs review.",
            "The receiving bank's statement about who owns the new account controls. Confirmation that the vendor holds the account releases the item, a different named holder stops it, and an unanswered request needs review.",
        ),
        "taxcert": (
            "Decide on the tax team's assessment of the withholding certificate. A certificate found valid releases the item, one found invalid holds it, and one that has only been received needs a reviewer.",
            "The tax authority's reply to the taxpayer-ID check settles this. A confirmed match releases the item, a mismatch holds it, and a check with no reply yet needs review.",
        ),
    },
}
