import json
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from invoice_extractor import api
from invoice_extractor.checks import run_checks
from invoice_extractor.dedup import DedupStore, fingerprint
from invoice_extractor.extractor import InvoiceExtractor
from invoice_extractor.schema import Invoice

GOOD = {
    "supplier_name": "Northwind Foods Ltd",
    "invoice_number": "INV-10007",
    "invoice_date": "2025-03-01",
    "due_date": "2025-03-31",
    "currency": "gbp",
    "line_items": [
        {"description": "Rice 10kg", "quantity": "2", "unit_price": "12.50", "amount": "25.00"},
        {"description": "Olive oil 5L", "quantity": "1", "unit_price": "30.00", "amount": "30.00"},
    ],
    "subtotal": "55.00",
    "tax": "11.00",
    "total": "66.00",
}


class FakeLLM:
    """Returns queued responses and records every prompt it was sent."""

    def __init__(self, *responses: dict | str) -> None:
        self.responses = list(responses)
        self.prompts: list[str] = []

    def complete_json(self, system: str, user: str, schema: dict) -> str:
        self.prompts.append(user)
        r = self.responses.pop(0)
        return r if isinstance(r, str) else json.dumps(r)


def test_happy_path_single_call():
    llm = FakeLLM(GOOD)
    res = InvoiceExtractor(llm).extract_text("Northwind Foods Ltd ...")
    assert res.invoice and res.invoice.currency == "GBP"
    assert not res.needs_review and res.attempts == 1
    assert len(llm.prompts) == 1


def test_bad_total_triggers_repair_with_specific_error():
    wrong = {**GOOD, "total": "60.00"}
    llm = FakeLLM(wrong, GOOD)
    res = InvoiceExtractor(llm).extract_text("text")
    assert res.attempts == 2 and not res.needs_review
    assert "subtotal_plus_tax" in llm.prompts[1]


def test_invalid_json_then_still_wrong_is_flagged():
    llm = FakeLLM("not json", {**GOOD, "subtotal": "50.00"})
    res = InvoiceExtractor(llm, max_attempts=2).extract_text("text")
    assert res.needs_review
    assert any("invalid JSON" in e for e in res.errors)


def test_schema_violation_is_reported():
    llm = FakeLLM({**GOOD, "currency": "POUNDS"}, GOOD)
    res = InvoiceExtractor(llm).extract_text("text")
    assert res.attempts == 2
    assert "currency" in llm.prompts[1]


def test_checks_catch_line_item_math():
    inv = Invoice.model_validate(
        {**GOOD, "line_items": [{**GOOD["line_items"][0], "amount": "26.00"}, GOOD["line_items"][1]]}
    )
    failed = {c.name for c in run_checks(inv) if not c.passed}
    assert failed == {"line_amounts", "line_items_sum"}


def test_due_before_issue_fails():
    inv = Invoice.model_validate({**GOOD, "due_date": "2025-02-01"})
    assert not next(c for c in run_checks(inv) if c.name == "due_after_issue").passed


def test_same_file_twice_skips_model():
    llm = FakeLLM(GOOD)
    ex = InvoiceExtractor(llm, DedupStore())
    first = ex.extract_file(b"Northwind invoice", "a.txt")
    second = ex.extract_file(b"Northwind invoice", "a.txt")
    assert len(llm.prompts) == 1
    assert first.duplicate_of is None and second.duplicate_of == first.content_hash


def test_same_invoice_different_file_is_flagged():
    llm = FakeLLM(GOOD, {**GOOD, "supplier_name": "NORTHWIND FOODS LTD."})
    ex = InvoiceExtractor(llm, DedupStore())
    a = ex.extract_file(b"scan one", "a.txt")
    b = ex.extract_file(b"scan two", "b.txt")
    assert b.duplicate_of == a.content_hash


def test_fingerprint_normalises():
    a = Invoice.model_validate(GOOD)
    b = Invoice.model_validate({**GOOD, "supplier_name": " northwind foods ltd ", "invoice_number": "inv 10007"})
    assert fingerprint(a) == fingerprint(b)
    assert a.total == Decimal("66.00")


@pytest.fixture
def client():
    api.set_extractor(InvoiceExtractor(FakeLLM(GOOD), DedupStore()))
    yield TestClient(api.app)
    api.set_extractor(None)


def test_api_extract(client):
    r = client.post("/extract", files={"file": ("inv.txt", b"Northwind", "text/plain")})
    assert r.status_code == 200
    body = r.json()
    assert body["invoice"]["total"] == "66.00" and body["needs_review"] is False


def test_api_rejects_unsupported(client):
    r = client.post("/extract", files={"file": ("photo.heic", b"\x00\x01", "image/heic")})
    assert r.status_code == 415


def test_api_rejects_empty(client):
    r = client.post("/extract", files={"file": ("a.txt", b"", "text/plain")})
    assert r.status_code == 400
