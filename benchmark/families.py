"""Families: (source title, policy sentence, {disposition: record phrasing}) x 2 sources.

The first four families are copied from pilots/invoice_evidence_cases.py; the last two are new.
"""

CLAUSE = "SOURCE"

FAMILIES = {
    'receiving': (
        ('carrier receipt',
         "Use the carrier's final delivery certificate. A signed delivery clears the exception. A signed refusal blocks it. A provisional scan leaves it unresolved.",
         {
             'CLEAR': 'Final signed delivery certificate: all goods handed over.',
             'HOLD': 'Final signed refusal certificate: delivery refused.',
             'NEEDS_REVIEW': 'Provisional arrival scan only; the carrier has not issued its final certificate.',
         }),
        ('warehouse inspection',
         "Use the buyer's final quality inspection. An accepted inspection clears the exception. A rejected inspection blocks it. An inspection awaiting sign-off leaves it unresolved.",
         {
             'CLEAR': 'Final quality inspection: buyer accepted the consignment.',
             'HOLD': 'Final quality inspection: buyer rejected the consignment.',
             'NEEDS_REVIEW': 'Inspection worksheet only; quality sign-off remains pending.',
         }),
    ),
    'authorization': (
        ('dispatch authorization',
         "Use the named dispatch officer's release decision. A signed release clears the exception. A signed refusal blocks it. A request without a decision leaves it unresolved.",
         {
             'CLEAR': 'Dispatch officer signed the release.',
             'HOLD': 'Dispatch officer signed a refusal.',
             'NEEDS_REVIEW': 'Release requested; the dispatch officer has not signed a decision.',
         }),
        ('independent audit',
         "Use the independent auditor's ruling on the exception. A final acceptance clears it. A final rejection blocks it. An interim note leaves it unresolved.",
         {
             'CLEAR': 'Final audit ruling: exception accepted.',
             'HOLD': 'Final audit ruling: exception rejected.',
             'NEEDS_REVIEW': 'Interim audit note; a final ruling has not been issued.',
         }),
    ),
    'settlement': (
        ('bank settlement',
         "Use the bank's disposition of the earlier payment. A returned payment clears the duplicate concern. A settled payment blocks clearance. A pending transfer leaves it unresolved.",
         {
             'CLEAR': 'Bank disposition: transfer returned to payer.',
             'HOLD': 'Bank disposition: transfer settled to beneficiary.',
             'NEEDS_REVIEW': 'Bank disposition: pending transfer, no final settlement entry.',
         }),
        ('ledger posting',
         "Use the AP ledger's final posting for the earlier payment. A reversal clears the duplicate concern. A live posted payment blocks clearance. An unreconciled draft leaves it unresolved.",
         {
             'CLEAR': 'Final AP posting: payment reversed out of the ledger.',
             'HOLD': 'Final AP posting: payment remains posted and live.',
             'NEEDS_REVIEW': 'Unreconciled AP draft; no final posting is available.',
         }),
    ),
    'credit': (
        ('supplier credit',
         "Use the supplier's finalized credit memo for the linked return. A credit accepted in full clears the exception. A denied credit blocks it. An unfinalized quote leaves it unresolved.",
         {
             'CLEAR': 'Final supplier credit memo: return credited in full.',
             'HOLD': 'Final supplier credit memo: credit denied.',
             'NEEDS_REVIEW': 'Indicative quote only; the supplier has not finalized the credit memo.',
         }),
        ('controller authorization',
         "Use the controller's write-off authorization for the linked return. A signed allowance clears the exception. A signed refusal blocks it. An unsigned request leaves it unresolved.",
         {
             'CLEAR': 'Controller signed an allowance covering the return in full.',
             'HOLD': 'Controller signed a refusal to write off the return.',
             'NEEDS_REVIEW': 'Write-off requested; the controller has issued no signed authorization.',
         }),
    ),
    "bankchange": (
        ("callback verification",
         "Use the AP team's callback verification of the vendor's bank-detail change. A confirmed callback clears the exception. A callback in which the vendor disowns the change blocks it. A callback that has not been completed leaves it unresolved.",
         {
             "CLEAR": "Callback log: vendor confirmed the new bank details on the phone number on file.",
             "HOLD": "Callback log: vendor denied requesting any bank-detail change.",
             "NEEDS_REVIEW": "Callback log: call attempted, no one reached; verification not completed.",
         }),
        ("bank ownership letter",
         "Use the receiving bank's account ownership letter for the new account. A letter naming the vendor as account holder clears the exception. A letter naming a different holder blocks it. A letter request without a reply leaves it unresolved.",
         {
             "CLEAR": "Bank ownership letter: new account confirmed as held by the vendor.",
             "HOLD": "Bank ownership letter: account holder does not match the vendor.",
             "NEEDS_REVIEW": "Ownership letter requested; the bank has not replied.",
         }),
    ),
    "taxcert": (
        ("withholding certificate review",
         "Use the tax team's final review of the vendor's withholding certificate. A valid certificate clears the exception. An invalid certificate blocks it. A certificate that has only been received leaves it unresolved.",
         {
             "CLEAR": "Final tax review: withholding certificate valid, no withholding due.",
             "HOLD": "Final tax review: withholding certificate invalid, withholding applies.",
             "NEEDS_REVIEW": "Certificate received only; the tax team has not completed its review.",
         }),
        ("tax ID verification",
         "Use the tax authority's taxpayer-ID match result for the vendor. A confirmed match clears the exception. A mismatch blocks it. A match request without a result leaves it unresolved.",
         {
             "CLEAR": "Tax authority match result: taxpayer ID and name confirmed.",
             "HOLD": "Tax authority match result: taxpayer ID and name do not match.",
             "NEEDS_REVIEW": "Match request submitted; the tax authority has not returned a result.",
         }),
    ),
}
