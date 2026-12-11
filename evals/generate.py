"""Generate a synthetic invoice set with ground truth.

Real invoices contain customer data, so the public eval set is synthetic.
Five layouts vary labels, date formats, currency style and table shape,
which is the variation that breaks template based extractors.

    python evals/generate.py --n 140 --seed 7 --out evals/data
"""

from __future__ import annotations

import argparse
import json
import random
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

SUPPLIERS = [
    "Northwind Foods Ltd",
    "Brightside Packaging",
    "Kestrel Dairy Co",
    "Atlas Fresh Produce",
    "Harbour Linen Services",
    "Greenleaf Wholesale",
    "Mason & Reid Butchers",
    "Copperpot Kitchens",
    "Bluebell Bakery Supplies",
    "Quayside Fish Market",
    "Orchard Lane Drinks",
    "Summit Cleaning Co",
]
ITEMS = [
    "Chicken breast 5kg",
    "Basmati rice 10kg",
    "Olive oil 5L",
    "Takeaway boxes x500",
    "Napkins x2000",
    "Whole milk 12x1L",
    "Cheddar block 2kg",
    "Tomatoes 6kg",
    "Coffee beans 1kg",
    "Dish soap 5L",
    "Salmon fillet 2kg",
    "Flour 16kg",
]
CCY = [("GBP", "£"), ("EUR", "€"), ("USD", "$")]
TWO = Decimal("0.01")


def money(x: Decimal) -> Decimal:
    return x.quantize(TWO, rounding=ROUND_HALF_UP)


def make_truth(rng: random.Random, i: int) -> dict:
    issued = date(2025, 1, 1) + timedelta(days=rng.randint(0, 540))
    ccy, _ = rng.choice(CCY)
    items = []
    for desc in rng.sample(ITEMS, rng.randint(1, 5)):
        qty = Decimal(rng.randint(1, 12))
        price = money(Decimal(rng.randint(150, 9000)) / 100)
        items.append({"description": desc, "quantity": qty, "unit_price": price, "amount": money(qty * price)})
    subtotal = sum((it["amount"] for it in items), Decimal("0"))
    rate = rng.choice([Decimal("0"), Decimal("0.05"), Decimal("0.2")])
    tax = money(subtotal * rate)
    return {
        "supplier_name": rng.choice(SUPPLIERS),
        "invoice_number": rng.choice(["INV-", "SI", "", "#"]).replace("#", "") + str(10000 + i * 7),
        "invoice_date": issued,
        "due_date": issued + timedelta(days=rng.choice([14, 30, 45])) if rng.random() > 0.2 else None,
        "currency": ccy,
        "line_items": items,
        "subtotal": subtotal,
        "tax": tax,
        "total": subtotal + tax,
    }


def _sym(t: dict) -> str:
    return dict(CCY)[t["currency"]]


def render(t: dict, layout: int) -> str:
    s = _sym(t)
    d, due = t["invoice_date"], t["due_date"]
    lines: list[str] = []
    if layout == 0:  # classic UK layout
        lines += [
            t["supplier_name"],
            "12 Market Street, Leeds LS1 4AB",
            "",
            f"Invoice No: {t['invoice_number']}",
            f"Date: {d:%d/%m/%Y}",
        ]
        if due:
            lines.append(f"Due Date: {due:%d/%m/%Y}")
        lines += ["", f"{'Description':30}{'Qty':>5}{'Price':>12}{'Amount':>12}"]
        lines += [
            f"{it['description']:30}{it['quantity']:>5}{s}{it['unit_price']:>11}{s}{it['amount']:>11}"
            for it in t["line_items"]
        ]
        lines += ["", f"Subtotal: {s}{t['subtotal']:,}", f"VAT: {s}{t['tax']:,}", f"Total: {s}{t['total']:,}"]
    elif layout == 1:  # US style, long dates, currency code
        lines += [
            f"{t['supplier_name'].upper()}",
            "Billing department",
            "",
            f"INVOICE # {t['invoice_number']}",
            f"Issued {d:%B %d, %Y}",
        ]
        if due:
            lines.append(f"Payment due by {due:%B %d, %Y}")
        lines.append("")
        for it in t["line_items"]:
            lines.append(
                f"- {it['description']} ({it['quantity']} @ {it['unit_price']} {t['currency']}) = {it['amount']}"
            )
        lines += [
            "",
            f"Net amount ........ {t['subtotal']} {t['currency']}",
            f"Sales tax ......... {t['tax']} {t['currency']}",
            f"Amount payable .... {t['total']} {t['currency']}",
        ]
    elif layout == 2:  # totals first, then the table
        lines += [
            f"Tax invoice from {t['supplier_name']}",
            f"Reference {t['invoice_number']} | {d:%d %b %Y}",
            f"TOTAL DUE {s}{t['total']:,}  (incl. tax {s}{t['tax']:,})",
            "",
        ]
        lines += [
            f"{it['quantity']} x {it['description']} at {s}{it['unit_price']} -> {s}{it['amount']}"
            for it in t["line_items"]
        ]
        lines += ["", f"Goods total {s}{t['subtotal']:,}"]
        if due:
            lines.append(f"Please pay within {(due - d).days} days (by {due:%Y-%m-%d}).")
    elif layout == 3:  # pipe table export
        lines += [
            f"Supplier | {t['supplier_name']}",
            f"Invoice Number | {t['invoice_number']}",
            f"Invoice Date | {d:%Y-%m-%d}",
            f"Due | {due:%Y-%m-%d}" if due else "Due | on receipt",
            f"Currency | {t['currency']}",
            "",
            "Item | Qty | Unit | Line total",
        ]
        lines += [
            f"{it['description']} | {it['quantity']} | {it['unit_price']} | {it['amount']}" for it in t["line_items"]
        ]
        lines += ["", f"Subtotal | {t['subtotal']}", f"Tax | {t['tax']}", f"Total | {t['total']}"]
    else:  # messy OCR-like text
        lines += [f"{t['supplier_name']}  -  INVOICE", f"no.{t['invoice_number']}   dated {d:%d.%m.%Y}", ""]
        lines += [f"{it['description']}   x{it['quantity']}   {it['amount']}{s}" for it in t["line_items"]]
        lines += ["", f"sub-total {t['subtotal']}{s}", f"tax {t['tax']}{s}", f"TO PAY {t['total']}{s}"]
        if due:
            lines.append(f"due {due:%d.%m.%Y}")
    return "\n".join(lines) + "\n"


def to_json(t: dict) -> dict:
    def conv(v):
        if isinstance(v, (Decimal, date)):
            return str(v)
        if isinstance(v, list):
            return [{k: conv(x) for k, x in it.items()} for it in v]
        return v

    return {k: conv(v) for k, v in t.items()}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--n", type=int, default=140)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--out", type=Path, default=Path("evals/data"))
    a = p.parse_args()
    rng = random.Random(a.seed)
    a.out.mkdir(parents=True, exist_ok=True)
    for i in range(a.n):
        t = make_truth(rng, i)
        layout = i % 5
        (a.out / f"{i:04d}.txt").write_text(render(t, layout))
        (a.out / f"{i:04d}.json").write_text(json.dumps({"layout": layout, "truth": to_json(t)}, indent=2))
    print(f"wrote {a.n} invoices to {a.out}")


if __name__ == "__main__":
    main()
