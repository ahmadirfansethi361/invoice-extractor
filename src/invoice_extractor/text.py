"""Turn an uploaded file into plain text the model can read."""

from __future__ import annotations

import io


class UnsupportedFile(ValueError):
    pass


def to_text(data: bytes, filename: str) -> str:
    name = filename.lower()
    if name.endswith(".pdf") or data[:5] == b"%PDF-":
        return _pdf_text(data)
    if name.endswith((".txt", ".md", ".csv")):
        return data.decode("utf-8", errors="replace")
    raise UnsupportedFile(f"unsupported file type: {filename}")


def _pdf_text(data: bytes) -> str:
    import pdfplumber

    pages: list[str] = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            pages.append(page.extract_text(layout=True) or "")
    text = "\n\n".join(pages).strip()
    if not text:
        raise UnsupportedFile("PDF has no text layer (scanned image); run OCR first")
    return text
