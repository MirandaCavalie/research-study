"""Replay two equal-budget escalation policies on harder development cases."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from getpass import getpass
from hashlib import sha256
from itertools import combinations
import json
from math import comb
import os

from openrouter_dev import MODELS, compare


QWEN = "qwen/qwen3.5-9b"
CLAUDE = "anthropic/claude-sonnet-4.6"
PROVIDERS = {QWEN: "DeepInfra", CLAUDE: "Anthropic"}
BUDGET = 5
PROTOCOL = "cross-field-order-router-dev-v1"


def cents(amount):
    """Round a nonnegative dollar amount to cents, with half cents rounded up."""
    return (amount * 100 + Fraction(1, 2)) // 1


def money(value):
    return f"${value // 100}.{value % 100:02d}"


def billed_amount(correct, distractor):
    if correct == distractor:
        raise ValueError("The synthetic invoices must have different billed amounts")
    return f"Net amount due: {money(correct)}.", f"Net amount due: {money(distractor)}."


def credit_and_tax(units, unit_price, discount, freight, tax, credit):
    goods = Fraction(units * unit_price * (100 - discount), 100)
    total = goods + freight + goods * tax / 100 - credit
    wrong = total - Fraction(credit * tax, 100)
    request = (
        f"{units} units at ${unit_price} each, with a {discount}% discount on goods. "
        f"Freight is ${freight} and exempt from tax. Apply {tax}% tax to discounted goods. "
        f"Subtract a ${credit} account credit from the grand total after tax. Round only the final total to cents."
    )
    return request, *billed_amount(cents(total), cents(wrong))


def milestone_balance(initial, change, billed, retain, materials, tax):
    revised = initial + change
    earned = Fraction(revised * billed, 100)
    due = earned * (100 - retain) / 100 - materials
    total = due * (100 + tax) / 100
    wrong = (earned - materials) * (100 - retain) * (100 + tax) / 10000
    request = (
        f"The approved contract was ${initial} before a signed adjustment of {'-' if change < 0 else '+'}${abs(change)}. "
        f"The milestone earns {billed}% of the revised contract. Withhold {retain}% of that earned amount, "
        f"then subtract the ${materials} already paid for materials. Add {tax}% tax to the remaining balance. "
        "The existing materials payment must not be included in the tax base. Round only the final total."
    )
    return request, *billed_amount(cents(total), cents(wrong))


def tiered_charge(count, limit, first_rate, later_rate, surcharge, discount, cap):
    subtotal = limit * first_rate + (count - limit) * later_rate
    reduced = subtotal - min(Fraction(subtotal * discount, 100), cap)
    correct = reduced + surcharge
    wrong = subtotal + surcharge - min(Fraction((subtotal + surcharge) * discount, 100), cap)
    request = (
        f"Bill {count} cartons at ${first_rate} each for the first {limit}, then ${later_rate} each. "
        f"Discount the carton subtotal by {discount}% up to a ${cap} cap. "
        f"Add a ${surcharge} handling charge after the discount. The charge is ineligible for the discount."
    )
    return request, *billed_amount(cents(correct), cents(wrong))


def fx_credit(quantity, price, fee, rebate, rate_basis, earlier_rate_basis):
    usd = Fraction((quantity * price + fee - rebate) * rate_basis, 10000)
    wrong = Fraction((quantity * price + fee - rebate) * earlier_rate_basis, 10000)
    request = (
        f"The EUR invoice covers {quantity} items at EUR {price}, plus a EUR {fee} fee and minus a EUR {rebate} rebate. "
        f"The quote uses {earlier_rate_basis / 10000:.4f} USD per EUR and the settlement ledger uses "
        f"{rate_basis / 10000:.4f}. Use the settlement rate on the net EUR balance. Round the final USD amount to cents."
    )
    return request, *billed_amount(cents(usd), cents(wrong))


def staged_allocation(total, ratio, cap, prepaid, vat, excluded):
    eligible = total - excluded
    share = min(Fraction(eligible * ratio, 100), cap)
    tax_factor = Fraction(100 + vat, 100)
    due = (share - prepaid) * tax_factor
    wrong = (min(Fraction(total * ratio, 100), cap) - prepaid) * tax_factor
    request = (
        f"The joint supplier balance is ${total}, including an ineligible ${excluded} line. "
        f"The department owes {ratio}% of eligible spend, capped at ${cap} before tax. "
        f"Subtract its ${prepaid} advance, then add {vat}% tax to the remaining amount. Round only the final total."
    )
    return request, *billed_amount(cents(due), cents(wrong))


GROUPS = {
    credit_and_tax: [(37, 19, 12, 34, 9, 61), (14, 43, 7, 26, 8, 75), (61, 13, 17, 63, 11, 108), (23, 31, 9, 58, 7, 69)],
    milestone_balance: [(1440, 275, 46, 7, 201, 9), (1885, -143, 63, 8, 229, 11), (1230, 182, 52, 13, 174, 8), (2780, -184, 39, 11, 215, 7)],
    tiered_charge: [(97, 31, 6, 3, 57, 12, 85), (74, 26, 8, 5, 68, 9, 75), (113, 39, 7, 4, 63, 13, 110), (81, 44, 9, 3, 51, 7, 81)],
    fx_credit: [(27, 31, 19, 58, 10817, 10871), (43, 17, 37, 63, 10613, 10631), (38, 24, 62, 89, 11257, 11275), (71, 19, 43, 174, 11083, 11038)],
    staged_allocation: [(1700, 36, 600, 90, 8, 154), (2430, 29, 700, 187, 9, 143), (1945, 31, 600, 216, 13, 245), (1360, 42, 565, 85, 8, 184)],
}


def order_key(text):
    return sha256(f"{PROTOCOL}:{text}".encode()).hexdigest()


def build_cases():
    cases = []
    for template, values in GROUPS.items():
        for index, arguments in enumerate(values, 1):
            case_id = f"{template.__name__}-{index}"
            rule, correct, distractor = template(*arguments)
            canonical_is_a = int(order_key(case_id), 16) % 2 == 0
            for condition, target_first in [("canonical", canonical_is_a), ("swapped", not canonical_is_a)]:
                a, b = (correct, distractor) if target_first else (distractor, correct)
                prompt = (
                    "Choose the single invoice that follows the synthetic settlement instructions. "
                    "Both invoices have the same supplier and currency. "
                    "Return only the JSON invoice choice A or B.\n"
                    f"Instructions: {rule}\nInvoice A: {a}\nInvoice B: {b}\n"
                )
                cases.append((case_id, template.__name__, condition, "A" if target_first else "B", prompt))
    return cases


def score(rows, case_ids):
    answers = {(r["model_requested"], r["case"], r["condition"]): r for r in rows}
    if any(r["status"] not in {"scored", "invalid_output"} for r in rows):
        return {"state": "incomplete", "statuses": dict(Counter(r["status"] for r in rows))}

    ranked = []
    gains = {}
    qwen_errors = claude_errors = 0
    for case_id in case_ids:
        a = answers[QWEN, case_id, "canonical"]
        b = answers[QWEN, case_id, "swapped"]
        frontier = answers[CLAUDE, case_id, "canonical"]
        a_valid = a["status"] == "scored"
        b_valid = b["status"] == "scored"
        a_correct = a_valid and a["selected"] == a["expected"]
        claude_correct = frontier["status"] == "scored" and frontier["selected"] == frontier["expected"]
        # An unchanged letter after swapping records points to a different invoice.
        flagged = not (a_valid and b_valid) or a["selected"] == b["selected"]
        qwen_errors += not a_correct
        claude_errors += not claude_correct
        ranked.append((not flagged, order_key(case_id), case_id))
        gains[case_id] = (int(not a_correct and claude_correct), int(a_correct and not claude_correct))

    chosen = [case_id for _, _, case_id in sorted(ranked)[:BUDGET]]
    recovered = sum(gains[c][0] for c in chosen)
    introduced = sum(gains[c][1] for c in chosen)
    random_outcomes = Counter()
    for draw in combinations(case_ids, BUDGET):
        random_outcomes[(sum(gains[c][0] for c in draw), sum(gains[c][1] for c in draw))] += 1
    n = comb(len(case_ids), BUDGET)
    return {
        "state": "complete",
        "canonical_qwen_errors": qwen_errors,
        "canonical_claude_errors": claude_errors,
        "invalid_or_disagreement_cases": sum(not stable for stable, _, _ in ranked),
        "budget": BUDGET,
        "routed_cases": chosen,
        "targeted_recovered": recovered,
        "targeted_introduced": introduced,
        "targeted_remaining_errors": qwen_errors - recovered + introduced,
        "random_expected_recovered": sum(r * count for (r, _), count in random_outcomes.items()) / n,
        "random_expected_introduced": sum(i * count for (_, i), count in random_outcomes.items()) / n,
        "random_draws": n,
        "random_draws_at_least_targeted_recovery": sum(count for (r, _), count in random_outcomes.items() if r >= recovered),
        "random_draws_at_least_targeted_net_gain": sum(count for (r, i), count in random_outcomes.items() if r - i >= recovered - introduced),
    }


def run(api_key):
    cases = build_cases()
    requests = [(QWEN, case) for case in cases]
    requests += [(CLAUDE, case) for case in cases if case[2] == "canonical"]
    if len(cases) != 40 or len(requests) != 60 or any(len(case[-1].encode()) > 1000 for _, case in requests):
        raise RuntimeError("Development request cap or fixture changed")
    ordered = sorted(requests, key=lambda x: order_key(f"{x[0]}:{x[1][0]}:{x[1][2]}"))
    rows = []
    with ThreadPoolExecutor(max_workers=5) as pool:
        for offset in range(0, len(ordered), 5):
            pending = [pool.submit(compare, api_key, model, MODELS[model], case) for model, case in ordered[offset:offset + 5]]
            for item in pending:
                row = item.result()
                if row["status"] == "scored" and row.get("provider") != PROVIDERS[row["model_requested"]]:
                    row["status"] = "unexpected_provider"
                rows.append(row)
            if any(r["status"] in {"http_401", "http_402", "http_403"} for r in rows[-5:]):
                break
    case_ids = [case[0] for case in cases if case[2] == "canonical"]
    result = score(rows, case_ids) if len(rows) == 60 else {"state": "incomplete"}
    return {"protocol": PROTOCOL, "analysis": result, "results": rows}


if __name__ == "__main__":
    key = os.environ.get("OPENROUTER_API_KEY") or getpass("OpenRouter API key: ")
    if not key:
        raise SystemExit("An OpenRouter API key is required")
    print(json.dumps(run(key), indent=2))
