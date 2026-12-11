"""Extraction pipeline.

file -> hash (dedup, no model call) -> text -> LLM (JSON schema)
     -> Pydantic validation -> business checks
     -> one repair attempt with the exact errors fed back
     -> result + needs_review flag
"""

from __future__ import annotations

import json

from pydantic import ValidationError

from .checks import run_checks
from .dedup import DedupStore, content_hash, fingerprint
from .llm import LLMClient
from .schema import ExtractionResult, Invoice, invoice_json_schema
from .text import to_text

SYSTEM_PROMPT = """You extract structured data from supplier invoices.
Rules:
- Return only JSON that matches the provided schema.
- Copy values exactly as printed. Do not guess or calculate missing values.
- Dates in ISO format (YYYY-MM-DD). Currency as an ISO 4217 code.
- Amounts are plain numbers without currency symbols or thousands separators.
- If the document shows no tax, set tax to 0.
"""

REPAIR_PROMPT = """Your previous answer had problems:
{problems}

Re-read the invoice and return corrected JSON. Fix only what is wrong.

Invoice text:
{text}
"""

MAX_CHARS = 30_000


class InvoiceExtractor:
    def __init__(self, llm: LLMClient, store: DedupStore | None = None, max_attempts: int = 2) -> None:
        self.llm = llm
        self.store = store or DedupStore()
        self.max_attempts = max_attempts
        self._schema = invoice_json_schema()

    def extract_file(self, data: bytes, filename: str) -> ExtractionResult:
        h = content_hash(data)
        cached = self.store.by_hash(h)
        if cached:
            result = ExtractionResult.model_validate_json(cached)
            result.duplicate_of = h
            return result
        text = to_text(data, filename)
        result = self.extract_text(text, h)
        fp = fingerprint(result.invoice) if result.invoice else None
        if fp:
            result.duplicate_of = self.store.by_fingerprint(fp, exclude_hash=h)
        self.store.save(h, fp, result.model_dump_json())
        return result

    def extract_text(self, text: str, h: str | None = None) -> ExtractionResult:
        text = text[:MAX_CHARS]
        h = h or content_hash(text.encode())
        user = f"Invoice text:\n{text}"
        errors: list[str] = []
        invoice: Invoice | None = None
        checks = []

        for attempt in range(1, self.max_attempts + 1):
            raw = self.llm.complete_json(SYSTEM_PROMPT, user, self._schema)
            problems: list[str] = []
            try:
                invoice = Invoice.model_validate(json.loads(raw))
            except (json.JSONDecodeError, ValidationError) as exc:
                invoice = None
                problems.append(_short_error(exc))
            if invoice is not None:
                checks = run_checks(invoice)
                problems += [f"{c.name}: {c.detail}" for c in checks if not c.passed]
            if not problems:
                return ExtractionResult(
                    invoice=invoice,
                    checks=checks,
                    needs_review=False,
                    attempts=attempt,
                    errors=errors,
                    content_hash=h,
                )
            errors.extend(problems)
            user = REPAIR_PROMPT.format(problems="\n".join(f"- {p}" for p in problems), text=text)

        return ExtractionResult(
            invoice=invoice,
            checks=checks,
            needs_review=True,
            attempts=self.max_attempts,
            errors=errors,
            content_hash=h,
        )


def _short_error(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        return "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()[:5])
    return f"invalid JSON: {exc}"
