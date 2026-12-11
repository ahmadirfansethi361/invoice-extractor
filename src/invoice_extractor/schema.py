"""Typed invoice schema shared by the extractor, the API and the evals."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator


class LineItem(BaseModel):
    description: str = Field(min_length=1)
    quantity: Decimal = Field(gt=0)
    unit_price: Decimal = Field(ge=0)
    amount: Decimal = Field(ge=0)


class Invoice(BaseModel):
    supplier_name: str = Field(min_length=1)
    invoice_number: str = Field(min_length=1)
    invoice_date: date
    due_date: date | None = None
    currency: str = Field(min_length=3, max_length=3, description="ISO 4217 code, e.g. GBP")
    line_items: list[LineItem] = Field(default_factory=list)
    subtotal: Decimal = Field(ge=0)
    tax: Decimal = Field(ge=0, default=Decimal("0"))
    total: Decimal = Field(ge=0)

    @field_validator("currency")
    @classmethod
    def upper_currency(cls, v: str) -> str:
        return v.upper()

    @field_validator("supplier_name", "invoice_number")
    @classmethod
    def strip(cls, v: str) -> str:
        return v.strip()


class CheckResult(BaseModel):
    name: str
    passed: bool
    detail: str = ""


class ExtractionResult(BaseModel):
    invoice: Invoice | None
    checks: list[CheckResult] = Field(default_factory=list)
    needs_review: bool
    attempts: int
    errors: list[str] = Field(default_factory=list)
    content_hash: str
    duplicate_of: str | None = None


def invoice_json_schema() -> dict:
    """JSON schema sent to the model for structured output."""
    return Invoice.model_json_schema()
