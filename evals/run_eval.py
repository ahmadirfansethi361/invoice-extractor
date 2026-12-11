"""Field level accuracy on the synthetic set.

python evals/run_eval.py --provider baseline
LLM_API_KEY=... python evals/run_eval.py --provider llm --model gpt-4o-mini
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from invoice_extractor.baseline import RegexBaseline  # noqa: E402
from invoice_extractor.extractor import InvoiceExtractor  # noqa: E402
from invoice_extractor.llm import OpenAICompatibleClient  # noqa: E402

FIELDS = ["supplier_name", "invoice_number", "invoice_date", "due_date", "currency", "subtotal", "tax", "total"]


def norm(field: str, v):
    if v is None:
        return None
    if field in ("subtotal", "tax", "total"):
        return Decimal(str(v)).normalize()
    if field in ("supplier_name", "invoice_number"):
        return "".join(ch for ch in str(v).lower() if ch.isalnum())
    return str(v)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--provider", choices=["baseline", "llm"], default="baseline")
    p.add_argument("--model", default=None)
    p.add_argument("--data", type=Path, default=Path("evals/data"))
    p.add_argument("--limit", type=int, default=0)
    a = p.parse_args()

    llm = RegexBaseline() if a.provider == "baseline" else OpenAICompatibleClient(model=a.model)
    ex = InvoiceExtractor(llm)
    files = sorted(a.data.glob("*.txt"))
    if a.limit:
        files = files[: a.limit]
    if not files:
        sys.exit("no data: run python evals/generate.py first")

    hits: dict[str, int] = defaultdict(int)
    layout_ok: dict[int, list[int]] = defaultdict(lambda: [0, 0])
    perfect = review = 0
    t0 = time.perf_counter()
    for f in files:
        meta = json.loads(f.with_suffix(".json").read_text())
        truth = meta["truth"]
        res = ex.extract_text(f.read_text())
        got = res.invoice.model_dump(mode="json") if res.invoice else {}
        ok_all = True
        for field in FIELDS:
            ok = norm(field, got.get(field)) == norm(field, truth.get(field))
            hits[field] += ok
            ok_all &= ok
        perfect += ok_all
        review += res.needs_review
        layout_ok[meta["layout"]][0] += ok_all
        layout_ok[meta["layout"]][1] += 1
    n = len(files)
    secs = time.perf_counter() - t0

    print(f"\nprovider={a.provider} invoices={n} time={secs:.1f}s\n")
    print("| field | accuracy |\n|---|---|")
    for field in FIELDS:
        print(f"| {field} | {hits[field] / n:.1%} |")
    field_acc = sum(hits.values()) / (n * len(FIELDS))
    print(f"| **all fields** | **{field_acc:.1%}** |")
    print(f"\ninvoices fully correct: {perfect / n:.1%}")
    print(f"flagged needs_review: {review / n:.1%}")
    print("\nfully correct by layout: " + ", ".join(f"L{k}={v[0]}/{v[1]}" for k, v in sorted(layout_ok.items())))
    if isinstance(llm, OpenAICompatibleClient):
        u = llm.usage
        print(f"\nLLM calls={u.calls} prompt_tokens={u.prompt_tokens} completion_tokens={u.completion_tokens}")


if __name__ == "__main__":
    main()
