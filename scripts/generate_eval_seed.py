import argparse
import json
import os
import random
import time
from pathlib import Path

from dotenv import load_dotenv
from openai import APIError, InternalServerError, OpenAI, RateLimitError
from pydantic import BaseModel, Field, ValidationError

load_dotenv()

DEFAULT_IN = Path("data/processed/joradp_chunks.json")
DEFAULT_OUT = Path("tests/eval_joradp.json")
DEFAULT_CHAT_MODEL = os.getenv("CHAT_MODEL", "gpt-4o-mini")


class GeneratedEvalItem(BaseModel):
    question: str = Field(
        description="Realistic, specific French question grounded strictly in the provided JORADP chunk."
    )
    expected_facts: list[str] = Field(
        description=(
            "2 to 4 short, exact facts or terms present in the chunk "
            "(such as deadlines, numbers, article numbers, ministries, or key rules)."
        )
    )


def load_chunks_from_json(json_path: Path) -> list[dict]:
    if not json_path.exists():
        raise FileNotFoundError(f"Chunks file not found: {json_path}")

    raw = json.loads(json_path.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        for key in ("chunks", "items", "data"):
            if isinstance(raw.get(key), list):
                raw = raw[key]
                break

    if not isinstance(raw, list):
        raise ValueError(f"Expected a JSON list of chunks in {json_path}")

    return [c for c in raw if isinstance(c, dict)]


def sample_diverse_chunks(chunks: list[dict], limit: int = 8, seed: int = 42) -> list[dict]:
    rng = random.Random(seed)
    valid = [
        c
        for c in chunks
        if isinstance(c.get("content"), str) and len(c["content"].strip()) > 180
    ]
    rng.shuffle(valid)

    # Round-robin across doc_id first so questions span different texts/articles
    by_doc: dict[str, list[dict]] = {}
    for c in valid:
        doc_key = str(c.get("doc_id") or c.get("source_file") or "unknown")
        by_doc.setdefault(doc_key, []).append(c)

    selected: list[dict] = []
    doc_keys = list(by_doc.keys())
    rng.shuffle(doc_keys)

    while len(selected) < limit and any(by_doc.values()):
        progressed = False
        for k in doc_keys:
            if by_doc[k]:
                selected.append(by_doc[k].pop())
                progressed = True
                if len(selected) == limit:
                    break
        if not progressed:
            break

    return selected


def generate_item_for_chunk(
    client: OpenAI, model: str, chunk: dict, max_retries: int = 3
) -> GeneratedEvalItem | None:
    meta_line = (
        f"Source: {chunk.get('source_file') or 'N/A'} | "
        f"Date: {chunk.get('issue_date') or 'N/A'} | "
        f"Section: {chunk.get('section') or 'N/A'} | "
        f"Ministry: {chunk.get('ministry') or 'N/A'} | "
        f"Ref: {chunk.get('article_ref') or 'N/A'}"
    )
    text_excerpt = str(chunk["content"])[:2200]

    for attempt in range(1, max_retries + 1):
        try:
            resp = client.chat.completions.create(
                model=model,
                temperature=0.2,
                response_format={"type": "json_object"},
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You build an evaluation dataset for Algerian JORADP official gazette chunks. "
                            "Using ONLY the provided text chunk, return a valid JSON object with keys "
                            '"question" (a clear French question) and "expected_facts" '
                            "(a list of 2 to 4 short, exact facts or terms present in the chunk). "
                            "Do not invent facts or reference outside knowledge."
                        ),
                    },
                    {
                        "role": "user",
                        "content": f"{meta_line}\n\nText:\n{text_excerpt}",
                    },
                ],
            )
            raw_content = resp.choices[0].message.content or ""
            data = json.loads(raw_content)
            return GeneratedEvalItem.model_validate(data)
        except (
            InternalServerError,
            RateLimitError,
            APIError,
            json.JSONDecodeError,
            ValidationError,
        ) as exc:
            if attempt == max_retries:
                print(
                    f"[WARN] Skipping chunk {chunk.get('doc_id')}_c{chunk.get('chunk_index')} "
                    f"after {max_retries} retries: {exc}"
                )
                return None
            sleep_s = 2.0 * attempt
            print(
                f"[RETRY] Attempt {attempt}/{max_retries} failed ({exc}); sleeping {sleep_s}s..."
            )
            time.sleep(sleep_s)

    return None


def build_dataset(client: OpenAI, model: str, chunks: list[dict]) -> list[dict]:
    items: list[dict] = []
    for idx, chunk in enumerate(chunks, start=1):
        generated = generate_item_for_chunk(client, model, chunk)
        if generated is None:
            continue
        source_file = chunk.get("source_file")
        article_ref = chunk.get("article_ref")
        items.append(
            {
                "id": f"q{idx:02d}_{chunk.get('doc_id', 'doc')}_c{chunk.get('chunk_index', 0)}",
                "question": generated.question.strip(),
                "expected_sources": [source_file] if source_file else [],
                "expected_article_refs": [article_ref] if article_ref else [],
                "expected_facts": [f.strip() for f in generated.expected_facts if f.strip()],
                "answerable": True,
            }
        )
    return items


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate a ground-truth seed dataset from processed JORADP chunks JSON."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=DEFAULT_IN,
        help="Input chunks JSON path (default: data/processed/joradp_chunks.json).",
    )
    parser.add_argument("--limit", type=int, default=8, help="Number of chunks to sample.")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for sampling.")
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT,
        help="Output JSON path (default: tests/eval_joradp.json).",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=DEFAULT_CHAT_MODEL,
        help="OpenAI chat model for seed generation.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise ValueError("Missing OPENAI_API_KEY in environment.")

    client = OpenAI(api_key=api_key)
    all_chunks = load_chunks_from_json(args.input)
    chunks = sample_diverse_chunks(all_chunks, limit=args.limit, seed=args.seed)
    if not chunks:
        raise RuntimeError("No usable chunks found in input JSON.")

    dataset = build_dataset(client=client, model=args.model, chunks=chunks)
    if not dataset:
        raise RuntimeError("No evaluation items were generated.")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(dataset, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Wrote {len(dataset)} items to {args.out}")
    print(
        "Tip: Review expected_facts for conciseness and add 1-2 out-of-corpus items "
        "with answerable=false before running tests.run_offline_eval."
    )


if __name__ == "__main__":
    main()