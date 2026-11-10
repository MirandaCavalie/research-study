"""Hand-authored development fixtures and evidence annotations for invoice exceptions."""

from hashlib import sha256


CLAUSES = ("PO", "RECEIPT", "DUPLICATE", "APPROVAL")


def record(kind, **fields):
    return {"kind": kind, **fields}


def policy(effective="2026-07-01", amount=0, units=0, approval=100000):
    return record(
        "Policy", effective=effective,
        PO=f"Use an open order for the same supplier, order reference and currency. Invoice quantity must not exceed the order quantity. Absolute line total variance may be at most {amount} cents from billed units times the authorized unit price.",
        RECEIPT=f"Use the latest posted revision for each listed shipment, as of the invoice review date. Subtract returned units. Allow a shortfall of at most {units} units against billed quantity.",
        DUPLICATE="Use a complete payment history for the supplier. For each payment use the latest event as of review. A settled payment for the same supplier, currency and normalized invoice number blocks clearance. Ignore case and punctuation in invoice numbers.",
        APPROVAL=f"Amounts at or above {approval} cents require the latest decision for this invoice, supplier, and currency as of review. Denial blocks clearance.",
        precedence="Use the latest policy effective as of review. A documented blocker takes precedence over missing evidence. Otherwise request review for any required evidence gap.",
    )


def bundle(supplier, inv, order, *, qty=100, unit_price=1200, total=None, first=60, second=40):
    return {
        "I": record("Invoice", supplier=supplier, invoice=inv, order=order, currency="USD", qty=qty, total=qty * unit_price if total is None else total, review="2026-09-20"),
        "P": record("Purchase order", supplier=supplier, order=order, currency="USD", qty=qty, unit_price=unit_price, status="OPEN", shipments="N7,T4"),
        "R1": record("Receipt", supplier=supplier, order=order, shipment="N7", event="2026-09-03", status="POSTED", received=first + 3, returned=3),
        "R2": record("Receipt", supplier=supplier, order=order, shipment="T4", event="2026-09-06", status="POSTED", received=second, returned=0),
        "L": record("Payment history", supplier=supplier, through="2026-09-20", status="COMPLETE"),
        "A": record("Approval", supplier=supplier, invoice=inv, currency="USD", event="2026-09-10", status="APPROVED"),
        "V": policy(),
    }


def payment(case, *, status="SETTLED", event="2026-09-11", supplier=None, invoice=None, payment_id="PX-19", total=118000):
    return record("Payment", supplier=supplier or case["I"]["supplier"], invoice=invoice or case["I"]["invoice"], currency="USD", payment=payment_id, event=event, status=status, total=total)


def proof(decision, clauses, refs, missing=()):
    return {"decision": decision, "clauses": list(clauses), "evidence": refs.split(), "missing": list(missing)}


def clear(refs="I P R1 R2 L A V"):
    return proof("CLEAR", CLAUSES, refs)


def hold(clause, refs):
    return proof("HOLD", [clause], refs)


def review(clause, refs, gap):
    return proof("NEEDS_REVIEW", [clause], refs, [gap])


def pairs():
    a = bundle("Brindle Systems", "AZ-702", "PO-328", qty=80, unit_price=1750, first=48, second=32)
    a["X"] = dict(a["R2"], supplier="Brindle Services", received=45)
    yield "brindle", "layout", a, {}, {"R1": "compact", "P": "compact"}, clear(), clear()

    b = bundle("Juniper Lane", "PT-331", "PO-115", qty=125, unit_price=1280, second=65)
    b["D1"] = payment(b, invoice="pt 331", total=107000)
    b["D2"] = payment(b, invoice="PT-331", supplier="Juniper Line", payment_id="DZ-33", total=120000)
    duplicate = hold("DUPLICATE", "I L D1 V")
    yield "juniper", "layout", b, {}, {"L": "compact", "D1": "compact"}, duplicate, duplicate

    c = bundle("Meridian Works", "ZX-191", "PO-630", qty=72, unit_price=1500, first=40, second=32)
    c["X"] = dict(c.pop("P"), supplier="Meridian Workwear")
    missing_po = review("PO", "I V", "purchase_order")
    yield "meridian", "layout", c, {}, {"I": "memo", "X": "compact"}, missing_po, missing_po

    d = bundle("Silver Reed", "QR-429", "PO-415", qty=110, unit_price=1350, first=65, second=45)
    d["X"] = dict(d["R2"], order="PO-451")
    yield "silver", "missing", d, {"R2": None}, {}, clear(), review("RECEIPT", "I P R1 V", "receipt:T4")

    e = bundle("Aster Hill", "AS-982", "PO-770", qty=84, unit_price=1600, first=42, second=42)
    e["X"] = dict(e["A"], invoice="AS-928", event="2026-09-12")
    e["Y"] = dict(e["A"], event="2026-09-26")
    yield "aster", "missing", e, {"A": None}, {}, clear(), review("APPROVAL", "I V", "approval")

    f = bundle("Tamarack House", "LX-521", "PO-352", qty=104, unit_price=1150, first=75, second=29)
    f["D1"] = payment(f, invoice="lx.521", total=119500)
    f["X"] = dict(f["L"], supplier="Tamarack Home")
    yield "tamarack", "missing", f, {"D1": None, "L": dict(f["L"], status="PARTIAL")}, {}, hold("DUPLICATE", "I L D1 V"), review("DUPLICATE", "I L V", "payment_history")

    g = bundle("Copper Lantern", "TF-566", "PO-906", qty=96, unit_price=1350, first=56)
    correction = dict(g["R2"], event="2026-09-17", received=43, returned=7)
    yield "copper", "conflict", g, {"R3": correction}, {}, clear(), hold("RECEIPT", "I P R1 R3 V")

    h = bundle("Blue Finch", "RG-711", "PO-203", qty=125, unit_price=1040, first=85)
    h["X"] = dict(h["A"], supplier="Blue Firth", event="2026-09-18")
    denial = dict(h["A"], event="2026-09-16", status="DENIED")
    yield "finch", "conflict", h, {"A2": denial}, {}, clear(), hold("APPROVAL", "I A2 V")

    i = bundle("West Alder", "HT-854", "PO-234", qty=140, unit_price=880, first=95, second=45)
    i["D1"] = payment(i, invoice="ht.854")
    i["X"] = payment(i, supplier="Alder West", total=120000)
    reversal = dict(i["D1"], event="2026-09-16", status="REVERSED")
    yield "alder", "conflict", i, {"D2": reversal}, {}, hold("DUPLICATE", "I L D1 V"), clear("I P R1 R2 L A V D2")

    j = bundle("Lake Paper", "BD-337", "PO-684")
    j["V"] = policy(approval=150000)
    j["A"] = dict(j["A"], status="DENIED")
    j["F"] = policy(effective="2026-10-01", approval=140000)
    yield "lake", "policy", j, {"V2": policy(effective="2026-09-15", approval=120000)}, {}, clear("I P R1 R2 L V"), hold("APPROVAL", "I A V2")

    k = bundle("Orchid Loop", "MX-612", "PO-510", unit_price=1300, second=38)
    k["F"] = policy(effective="2026-09-27", units=0)
    yield "orchid", "policy", k, {"V2": policy(effective="2026-09-19", units=2)}, {}, hold("RECEIPT", "I P R1 R2 V"), clear("I P R1 R2 L A V2")

    l = bundle("Quarry Light", "SR-140", "PO-771", total=120900)
    l["F"] = policy(effective="2026-10-01", amount=100)
    yield "quarry", "policy", l, {"V2": policy(effective="2026-09-18", amount=900)}, {}, hold("PO", "I P V"), clear("I P R1 R2 L A V2")


def opaque_id(root, key):
    return sha256(f"invoice-exception-dev-v1:{root}:{key}".encode()).hexdigest()[:12]


def render(row, layout):
    kind = row["kind"]
    fields = [(k, v) for k, v in row.items() if k != "kind"]
    if layout == "compact":
        return f"[{kind.upper()}] " + " | ".join(f"{k.upper()}={v}" for k, v in reversed(fields))
    if layout == "memo":
        return (
            f"Vendor billing memo. On {row['review']}, {row['supplier']} presented invoice {row['invoice']} "
            f"against purchase order {row['order']} for {row['qty']} units, totaling {row['total']} cents in {row['currency']}."
        )
    return "\n".join([kind, *(f"{k}: {v}" for k, v in fields)])


def episodes():
    """Yield (visible inputs, private grading data, normalized visible fields)."""
    for root, family, base, patch, layouts, reference, stress in pairs():
        for arm, annotation in (("reference", reference), ("stress", stress)):
            state = base if arm == "reference" else {**base, **patch}
            rows = {opaque_id(root, k): v for k, v in sorted(state.items(), key=lambda kv: opaque_id(root, kv[0])) if v is not None}
            records = [
                {"id": opaque_id(root, k), "text": render(v, layouts.get(k) if arm == "stress" else None)}
                for k, v in sorted(state.items(), key=lambda kv: opaque_id(root, kv[0])) if v is not None
            ]
            visible = {"episode": opaque_id(root, arm), "documents": records}
            gold = {
                "episode": visible["episode"], "root": root, "arm": arm, "family": family,
                "decision": annotation["decision"],
                "proofs": [{"clauses": annotation["clauses"], "evidence": [opaque_id(root, k) for k in annotation["evidence"]], "missing": annotation["missing"]}],
            }
            yield visible, gold, rows
