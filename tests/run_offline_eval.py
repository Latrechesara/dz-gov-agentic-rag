import argparse
import json
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from src.agent.graph import build_graph  # Adjust if your graph object is named `app` or `graph`

load_dotenv()

DEFAULT_DATASET = Path("tests/eval_joradp.json")
DEFAULT_OUT = Path("tests/eval_results.json")


def _extract_answer(result: dict[str, Any]) -> str:
    for key in ("answer", "generation", "final_answer", "response"):
        val = result.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    messages = result.get("messages")
    if isinstance(messages, list) and messages:
        last = messages[-1]
        if isinstance(last, dict):
            return str(last.get("content", "")).strip()
        return str(getattr(last, "content", "")).strip()
    return ""


def _extract_docs(result: dict[str, Any]) -> list[dict[str, Any]]:
    for key in ("retrieved_docs", "documents", "docs", "context"):
        val = result.get(key)
        if isinstance(val, list):
            return [d for d in val if isinstance(d, dict)]
    return []


def score_item(item: dict[str, Any], result: dict[str, Any], latency_s: float) -> dict[str, Any]:
    answer = _extract_answer(result)
    answer_lower = answer.lower()
    docs = _extract_docs(result)

    retrieved_sources = {
        str(d.get("source_file") or d.get("doc_id") or "").strip()
        for d in docs
        if d.get("source_file") or d.get("doc_id")
    }
    retrieved_refs = {
        str(d.get("article_ref") or "").strip().lower()
        for d in docs
        if d.get("article_ref")
    }

    expected_sources = [s.strip() for s in item.get("expected_sources", []) if s.strip()]
    expected_refs = [r.strip().lower() for r in item.get("expected_article_refs", []) if r.strip()]
    expected_facts = [f.strip() for f in item.get("expected_facts", []) if f.strip()]
    answerable = bool(item.get("answerable", True))

    # 1. Source Hit@k
    if not expected_sources:
        source_hit = 1.0 if not answerable else 0.0
    else:
        source_hit = 1.0 if any(src in retrieved_sources for src in expected_sources) else 0.0

    # 2. Article Ref Hit@k
    if not expected_refs:
        ref_hit = 1.0
    else:
        ref_hit = (
            1.0
            if any(any(exp in ret for ret in retrieved_refs) for exp in expected_refs)
            else 0.0
        )

    # 3. Fact Coverage (substring match in generated answer)
    if answerable:
        if expected_facts:
            matched = sum(1 for fact in expected_facts if fact.lower() in answer_lower)
            fact_coverage = matched / len(expected_facts)
        else:
            fact_coverage = 1.0 if answer else 0.0
    else:
        abstention_markers = (
            "ne figure pas",
            "pas mentionné",
            "aucune information",
            "non disponible",
            "ne dispose pas",
            "hors corpus",
            "ne contient pas",
            "je ne sais pas",
        )
        fact_coverage = 1.0 if any(m in answer_lower for m in abstention_markers) else 0.0

    # 4. Citation Compliance
    if answerable:
        has_citation = (
            "[" in answer
            or "f202" in answer_lower
            or "article" in answer_lower
            or "art." in answer_lower
            or "joradp" in answer_lower
        )
        citation_ok = 1.0 if has_citation else 0.0
    else:
        citation_ok = 1.0

    return {
        "id": item.get("id"),
        "question": item.get("question"),
        "answerable": answerable,
        "source_hit": round(source_hit, 3),
        "ref_hit": round(ref_hit, 3),
        "fact_coverage": round(fact_coverage, 3),
        "citation_ok": round(citation_ok, 3),
        "latency_s": round(latency_s, 3),
        "retrieved_sources": sorted(retrieved_sources),
        "answer": answer,
    }


def evaluate_mode(
    app: Any, dataset: list[dict[str, Any]], mode: str, max_retries: int = 2
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for item in dataset:
        question = item["question"]
        t0 = time.perf_counter()
        result: dict[str, Any] = {}
        error_msg: str | None = None

        for attempt in range(1, max_retries + 1):
            try:
                result = app.invoke({"question": question, "mode": mode})
                error_msg = None
                break
            except Exception as exc:
                error_msg = str(exc)
                if attempt < max_retries:
                    time.sleep(1.5 * attempt)

        latency_s = time.perf_counter() - t0
        scored = score_item(item, result, latency_s)
        scored["mode"] = mode
        if error_msg:
            scored["error"] = error_msg
        records.append(scored)
    return records


def summarize(records: list[dict[str, Any]]) -> dict[str, float]:
    n = max(len(records), 1)
    return {
        "count": len(records),
        "source_hit": round(sum(r["source_hit"] for r in records) / n, 3),
        "ref_hit": round(sum(r["ref_hit"] for r in records) / n, 3),
        "fact_coverage": round(sum(r["fact_coverage"] for r in records) / n, 3),
        "citation_ok": round(sum(r["citation_ok"] for r in records) / n, 3),
        "avg_latency_s": round(sum(r["latency_s"] for r in records) / n, 3),
    }


def print_comparison_table(summary_by_mode: dict[str, dict[str, float]]) -> None:
    headers = ["Mode", "N", "Source Hit", "Ref Hit", "Fact Cov", "Citations", "Avg Latency (s)"]
    row_fmt = "{:<10} {:>3} {:>11} {:>9} {:>10} {:>10} {:>16}"
    print("\n" + "=" * 76)
    print("OFFLINE EVALUATION SUMMARY: SIMPLE vs. AGENT")
    print("=" * 76)
    print(row_fmt.format(*headers))
    print("-" * 76)
    for mode, stats in summary_by_mode.items():
        print(
            row_fmt.format(
                mode,
                stats["count"],
                f"{stats['source_hit']:.1%}",
                f"{stats['ref_hit']:.1%}",
                f"{stats['fact_coverage']:.1%}",
                f"{stats['citation_ok']:.1%}",
                f"{stats['avg_latency_s']:.2f}s",
            )
        )
    print("=" * 76 + "\n")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run offline RAG evaluation (simple vs agent).")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--modes", nargs="+", default=["simple", "agent"])
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if not args.dataset.exists():
        raise FileNotFoundError(f"Evaluation dataset not found: {args.dataset}")

    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    app = build_graph()

    all_records: dict[str, list[dict[str, Any]]] = {}
    summary_by_mode: dict[str, dict[str, float]] = {}

    for mode in args.modes:
        print(f"Running offline evaluation for mode='{mode}' on {len(dataset)} items...")
        records = evaluate_mode(app, dataset, mode=mode)
        all_records[mode] = records
        summary_by_mode[mode] = summarize(records)

    print_comparison_table(summary_by_mode)

    payload = {"summary": summary_by_mode, "results": all_records}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved detailed results to {args.out}")


if __name__ == "__main__":
    main()