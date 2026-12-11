# Invoice Extractor

![CI](https://github.com/ahmadirfansethi361/invoice-extractor/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

An LLM pipeline that turns supplier invoices (PDF or text) into **validated, de-duplicated JSON**, and tells you when a result should not be trusted.

Most invoice demos stop at "send the PDF to a model and print the JSON". In production that is where the problems start: totals that do not add up, the same invoice uploaded three times, dates in four formats, and a model that is confidently wrong. This project is built around those failure modes.

## How it works

```mermaid
flowchart LR
    A[Upload] --> B{SHA-256 seen before?}
    B -- yes --> C[Return cached result<br/>no model call]
    B -- no --> D[PDF / text to plain text]
    D --> E[LLM with JSON schema]
    E --> F[Pydantic validation]
    F --> G[Business checks]
    G -- all pass --> H[Result]
    G -- failures --> I[Repair prompt with<br/>the exact errors]
    I --> E
    H --> J{Same supplier + number + total?}
    J -- yes --> K[Flag duplicate_of]
```

| Stage | What it catches |
|---|---|
| **Content hash** | The same file uploaded twice. Answered from SQLite, so duplicates cost zero tokens. |
| **JSON schema output** | Free-text answers, missing keys, wrong types. |
| **Pydantic validation** | Invalid dates, negative amounts, non ISO currency codes. |
| **Business checks** | Line items that do not sum to the subtotal, `qty x price != amount`, `subtotal + tax != total`, due date before issue date. |
| **Targeted repair** | Re-prompts once with the specific failures (e.g. `subtotal_plus_tax: 55.00+11.00 vs 60.00`) instead of a blind retry. |
| **Semantic fingerprint** | The same invoice re-scanned or re-exported as a different file. |
| **`needs_review` flag** | Anything still failing goes to a human instead of silently into the books. |

## Quick start

```bash
git clone https://github.com/ahmadirfansethi361/invoice-extractor.git
cd invoice-extractor
pip install -e ".[dev]"
cp .env.example .env   # add your API key
make run               # http://localhost:8000/docs
```

```bash
curl -F "file=@invoice.pdf" http://localhost:8000/extract
```

```json
{
  "invoice": {
    "supplier_name": "Northwind Foods Ltd",
    "invoice_number": "INV-10007",
    "invoice_date": "2025-03-01",
    "due_date": "2025-03-31",
    "currency": "GBP",
    "line_items": [
      { "description": "Basmati rice 10kg", "quantity": "2", "unit_price": "12.50", "amount": "25.00" }
    ],
    "subtotal": "25.00",
    "tax": "5.00",
    "total": "30.00"
  },
  "checks": [
    { "name": "line_items_sum", "passed": true, "detail": "sum=25.00 subtotal=25.00" },
    { "name": "subtotal_plus_tax", "passed": true, "detail": "25.00+5.00 vs 30.00" }
  ],
  "needs_review": false,
  "attempts": 1,
  "duplicate_of": null
}
```

Or from the command line: `invoice-extract invoice.pdf` (exit code 1 when the result needs review, so it drops into scripts and cron jobs).

Works with any OpenAI-compatible endpoint (OpenAI, Azure OpenAI, Ollama, vLLM) through `LLM_BASE_URL`, so you can run it fully locally.

## Evaluation

Real invoices contain customer data, so the repo ships a **synthetic generator** with ground truth: 140 invoices across 5 layouts (UK table, US long-date, totals-first, pipe-table export, messy OCR-style text), 3 currencies and 0 / 5 / 20% tax.

```bash
make eval       # regex baseline, no API key needed
make eval-llm   # your model, set LLM_API_KEY first
```

Measured field-level accuracy for the **regex baseline**:

| Layout | Invoices fully correct |
|---|---|
| L0 UK table (the layout the regexes were written for) | 28 / 28 |
| L1 US long-date | 0 / 28 |
| L2 totals-first | 0 / 28 |
| L3 pipe-table export | 0 / 28 |
| L4 OCR-style text | 0 / 28 |
| **Overall** | **20.0%** (field accuracy 21.5%) |

This is the point of the baseline: hand-written rules are perfect on the template they were written for and useless on the next supplier. Run `make eval-llm` with your own model to compare. The script prints accuracy per field, the share flagged for review, and token usage so you can judge cost as well as quality.

## Project layout

```
src/invoice_extractor/
  schema.py      Pydantic models (single source of truth for the JSON schema)
  extractor.py   pipeline: validate, check, repair, flag
  checks.py      deterministic arithmetic and date checks
  dedup.py       SHA-256 + semantic fingerprint store (SQLite)
  llm.py         OpenAI-compatible client with retries and token usage
  baseline.py    regex extractor behind the same interface
  text.py        PDF / text loading
  api.py         FastAPI service
  cli.py         command line tool
evals/           synthetic data generator and eval runner
tests/           pipeline, checks, dedup and API tests (fake model, no network)
```

## Design decisions

- **Money is `Decimal`, never `float`.** `0.1 + 0.2` is not an invoice total.
- **The model never does arithmetic we can check ourselves.** It reads, the code verifies.
- **Repair is targeted and bounded.** One retry with the failing checks named. An unbounded loop burns tokens and still fails on unreadable scans.
- **Dedup happens before the model call.** In practice users re-upload the same file far more often than you expect.
- **Low confidence is a first-class output.** `needs_review` lets the pipeline run unattended without writing wrong numbers into accounts.

## Roadmap

- OCR fallback for scanned PDFs with no text layer
- Per-field confidence from log-probabilities
- Supplier-specific few-shot examples retrieved from past corrections
- Export to Xero / QuickBooks bill format

## License

MIT
