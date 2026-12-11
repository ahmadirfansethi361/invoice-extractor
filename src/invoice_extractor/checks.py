"""Deterministic business checks run after the model output passes schema validation.

The model is good at reading documents and bad at arithmetic it cannot see.
These checks catch the cases where the JSON is well formed but wrong.
"""

from __future__ import annotations

from decimal import Decimal

from .schema import CheckResult, Invoice

TOLERANCE = Decimal("0.02")


def _close(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) <= TOLERANCE


def line_items_match_subtotal(inv: Invoice) -> CheckResult:
    if not inv.line_items:
        return CheckResult(name="line_items_sum", passed=True, detail="no line items")
    s = sum((li.amount for li in inv.line_items), Decimal("0"))
    ok = _close(s, inv.subtotal)
    return CheckResult(name="line_items_sum", passed=ok, detail=f"sum={s} subtotal={inv.subtotal}")


def line_amounts_consistent(inv: Invoice) -> CheckResult:
    bad = [li.description for li in inv.line_items if not _close(li.quantity * li.unit_price, li.amount)]
    return CheckResult(
        name="line_amounts",
        passed=not bad,
        detail="" if not bad else f"qty*price != amount for: {', '.join(bad[:3])}",
    )


def totals_add_up(inv: Invoice) -> CheckResult:
    ok = _close(inv.subtotal + inv.tax, inv.total)
    return CheckResult(name="subtotal_plus_tax", passed=ok, detail=f"{inv.subtotal}+{inv.tax} vs {inv.total}")


def dates_ordered(inv: Invoice) -> CheckResult:
    if inv.due_date is None:
        return CheckResult(name="due_after_issue", passed=True, detail="no due date")
    ok = inv.due_date >= inv.invoice_date
    return CheckResult(name="due_after_issue", passed=ok, detail=f"{inv.invoice_date} -> {inv.due_date}")


ALL_CHECKS = (line_items_match_subtotal, line_amounts_consistent, totals_add_up, dates_ordered)


def run_checks(inv: Invoice) -> list[CheckResult]:
    return [check(inv) for check in ALL_CHECKS]
