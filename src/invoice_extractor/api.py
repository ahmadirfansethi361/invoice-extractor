"""HTTP API.

uvicorn invoice_extractor.api:app --reload
"""

from __future__ import annotations

import os

from fastapi import FastAPI, File, HTTPException, UploadFile

from .dedup import DedupStore
from .extractor import InvoiceExtractor
from .llm import OpenAICompatibleClient
from .schema import ExtractionResult
from .text import UnsupportedFile

MAX_UPLOAD_BYTES = 10 * 1024 * 1024

app = FastAPI(title="Invoice Extractor", version="0.1.0")
_extractor: InvoiceExtractor | None = None


def get_extractor() -> InvoiceExtractor:
    global _extractor
    if _extractor is None:
        store = DedupStore(os.getenv("DEDUP_DB", "dedup.sqlite3"))
        _extractor = InvoiceExtractor(OpenAICompatibleClient(), store)
    return _extractor


def set_extractor(extractor: InvoiceExtractor) -> None:
    """Used by tests to inject a fake model."""
    global _extractor
    _extractor = extractor


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/extract", response_model=ExtractionResult)
async def extract(file: UploadFile = File(...)) -> ExtractionResult:
    data = await file.read()
    if not data:
        raise HTTPException(400, "empty file")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "file larger than 10 MB")
    try:
        return get_extractor().extract_file(data, file.filename or "upload")
    except UnsupportedFile as exc:
        raise HTTPException(415, str(exc)) from exc
