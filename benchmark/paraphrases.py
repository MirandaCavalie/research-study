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
            "The haulage firm's closing paperwork for the drop controls. If the driver obtained a countersignature at the dock, let the invoice through; if the recipient turned the load away, hold the invoice back; if all that exists is a gate tally without that closing paperwork, a person must look.",
            "Ignore the transport side; the purchaser's own examination of the shipment when it came in is what counts. A pass lets the invoice through, a fail holds the invoice back, and an examination that nobody has countersigned yet means a person must look.",
        ),
        "authorization": (
            "Whoever is named as the shipping-desk gatekeeper on the file speaks for this one. Their written yes lets the invoice through, their written no holds the invoice back, and a mere petition lacking any verdict from them means a person must look.",
            "Take the outside examiner's concluding verdict on the matter. If that verdict upholds the claim, the invoice goes through; if it dismisses the claim, hold the invoice back; if only a tentative comment from the examiner is on file, a person must look.",
        ),
        "settlement": (
            "Judge the duplicate-pay worry by the financial institution's own report of where that money went. Funds that came back to the sender let the invoice through, funds that reached the receiving party hold the invoice back, and funds still underway mean a person must look.",
            "Go by the company's own books rather than any outside report. If the closing bookkeeping line shows the outlay was cancelled out, let the invoice through; if the outlay still stands on the books, hold the invoice back; if the line is a working copy that has not been matched up, a person must look.",
        ),
        "credit": (
            "What the vendor has put in writing about refunding the sent-back goods decides this. A refund granted in whole lets the invoice through, a refund declined holds the invoice back, and a ballpark figure that the vendor has not firmed up means a person must look.",
            "The finance chief's own approval of forgiving the cost of the sent-back goods is what matters. Written approval lets the invoice through, written rejection holds the invoice back, and an application that nobody has endorsed means a person must look.",
        ),
        "bankchange": (
            "Rely on what the AP staff learned when they rang the supplier. If the supplier acknowledged the switch, the invoice goes through; if the supplier disclaimed any alteration, hold the invoice back; if the staff never got hold of anybody, a person must look.",
            "The lender that holds the new payee's funds is the authority here, via its written statement about whose name the funds sit under. If it names the supplier, the invoice goes through; if it names somebody else, hold the invoice back; if the lender has not yet answered the enquiry, a person must look.",
        ),
        "taxcert": (
            "Defer to the fiscal department's conclusion about the vendor's exemption paperwork. Paperwork found sound lets the invoice through, paperwork found defective holds the invoice back, and paperwork merely logged without a conclusion means a person must look.",
            "The revenue agency's answer to our query about the vendor's registration number settles it. If the agency says the number and the company belong together, the invoice goes through; if it says they conflict, hold the invoice back; if no answer has come back yet, a person must look.",
        ),
    },
}
