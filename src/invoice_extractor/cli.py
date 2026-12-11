"""Command line entry point.

invoice-extract path/to/invoice.pdf
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .extractor import InvoiceExtractor
from .llm import OpenAICompatibleClient


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Extract structured JSON from an invoice")
    p.add_argument("file", type=Path)
    p.add_argument("--model", default=None, help="overrides LLM_MODEL")
    args = p.parse_args(argv)

    extractor = InvoiceExtractor(OpenAICompatibleClient(model=args.model))
    result = extractor.extract_file(args.file.read_bytes(), args.file.name)
    print(result.model_dump_json(indent=2))
    return 1 if result.needs_review else 0


if __name__ == "__main__":
    sys.exit(main())
