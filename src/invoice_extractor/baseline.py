"""Regex baseline that speaks the same interface as the LLM client.

It gives the eval harness a no-API-key reference point and shows why a
template-free model is needed: it works on the layouts it was written for
and falls apart on everything else.
"""

from __future__ import annotations

import json
import re
from datetime import datetime

_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d %B %Y", "%d %b %Y", "%B %d, %Y")
_CCY = {"£": "GBP", "$": "USD", "€": "EUR"}


def _num(s: str) -> str:
    return s.replace(",", "").strip()


def _date(s: str) -> str | None:
    s = s.strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _find(pattern: str, text: str) -> str | None:
    m = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
    return m.group(1).strip() if m else None


class RegexBaseline:
    """Implements LLMClient.complete_json with hand written patterns."""

    def complete_json(self, system: str, user: str, schema: dict) -> str:
        text = user.split("Invoice text:", 1)[-1]
        amount = r"[£$€]?\s?([\d,]+\.\d{2})"
        currency = _find(r"\b(GBP|USD|EUR)\b", text)
        if not currency:
            sym = _find(r"([£$€])\s?[\d,]+\.\d{2}", text)
            currency = _CCY.get(sym or "", "GBP")
        out = {
            "supplier_name": (text.strip().splitlines() or [""])[0].strip(),
            "invoice_number": _find(r"Invoice (?:No\.?|Number|#)\s*:?\s*([A-Z0-9\-/]+)", text),
            "invoice_date": _date(_find(r"(?:Invoice )?Date\s*:?\s*(.+)$", text) or ""),
            "due_date": _date(_find(r"Due(?: Date)?\s*:?\s*(.+)$", text) or ""),
            "currency": currency,
            "line_items": [],
            "subtotal": _num(_find(rf"Subtotal\s*:?\s*{amount}", text) or "0"),
            "tax": _num(_find(rf"(?:VAT|Tax)[^\n\d£$€]*{amount}", text) or "0"),
            "total": _num(_find(rf"^\s*Total(?: Due)?\s*:?\s*{amount}", text) or "0"),
        }
        return json.dumps(out)
