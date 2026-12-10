# 06 — Offline Evaluation: Simple RAG vs. Agentic RAG

Before adding an API or frontend layer, we need a reproducible way to measure whether our **LangGraph agentic workflow (`agent`)** actually outperforms **single-pass retrieval (`simple`)** on Algerian Official Gazette (**JORADP**) queries—and whether any accuracy gains justify the extra latency and token cost.

---

## 1. Why Offline Evaluation Matters

A RAG system can fail at two distinct stages:

1. **Retrieval failure**: The hybrid retriever fails to surface the right gazette PDF or article.
2. **Generation failure**: The right context is retrieved, but the LLM misses key facts, omits citations, or hallucinates when a question is out-of-corpus.

Evaluating **retrieval** (`Source Hit`, `Ref Hit`) separately from **generation** (`Fact Cov`, `Citations`, `Latency`) prevents us from tuning prompts when the real issue is chunking or search—and gives us an objective baseline before scaling the corpus.

---

## 2. Files Involved in This Step

```text
dz-gov-agentic-rag/
├── data/
│   └── processed/
│       └── joradp_chunks.json      # Processed chunks used to sample seed questions
├── scripts/
│   └── generate_eval_seed.py       # Generates ground-truth Q&A pairs from processed chunks
├── src/
│   ├── agent/
│   │   └── graph.py                # Supports mode="simple" and mode="agent"
│   └── tools/
│       └── search_joradp.py        # Hybrid RRF search with retry backoff & FTS fallback
└── tests/
    ├── eval_joradp.json            # Ground-truth evaluation dataset
    ├── eval_results.json           # Saved per-question scores & summary table
    └── run_offline_eval.py         # Side-by-side evaluation runner
```

---

## 3. Step 1 — Generate the Ground-Truth Seed Dataset

Use `scripts/generate_eval_seed.py` to sample diverse chunks across different `doc_id` entries in `data/processed/joradp_chunks.json` and draft grounded French questions with expected facts:

```powershell
uv run python -m scripts.generate_eval_seed --limit 8 --out tests/eval_joradp.json
```

### Example Entry in `tests/eval_joradp.json`

```json
{
  "id": "q01_F2026085_c72",
  "question": "Quelles sont les conditions de distribution des compléments alimentaires selon l'Art. 53?",
  "expected_sources": ["F2026085.pdf"],
  "expected_article_refs": ["Art. 53"],
  "expected_facts": [
    "réseau de distribution pharmaceutique",
    "établissements pharmaceutiques de distribution",
    "officines de pharmacie"
  ],
  "answerable": true
}
```

### Curating `tests/eval_joradp.json` Before Benchmarking

Always review the generated JSON before trusting the numbers:

1. **Keep `expected_facts` short and atomic**: Replace long sentences with exact phrases, dates, numbers, or legal terms so case-insensitive substring matching does not penalize valid French paraphrasing.
2. **Fix OCR truncations**: Verify that sampled questions do not end mid-sentence due to line breaks in the raw gazette text.
3. **Add out-of-corpus (`answerable: false`) questions**: Include 1–2 questions not present in your JORADP PDFs to test whether the system properly abstains rather than fabricating an answer:

```json
{
  "id": "q09_out_of_corpus",
  "question": "Quel est le taux de la taxe sur les véhicules électriques prévu par la loi de finances 2027?",
  "expected_sources": [],
  "expected_article_refs": [],
  "expected_facts": [],
  "answerable": false
}
```

---

## 4. Step 2 — Run the Comparative Benchmark

Ensure PostgreSQL is running and `.env` is configured (`OPENAI_API_KEY` and `POSTGRES_*` / `DATABASE_URL`), then run:

```powershell
uv run python -m tests.run_offline_eval
```

You can also customize paths or modes via CLI arguments:

```powershell
uv run python -m tests.run_offline_eval --dataset tests/eval_joradp.json --out tests/eval_results.json --modes simple agent
```

---

## 5. Metrics Explained

| Metric | How It Is Computed | What It Tells You |
| :--- | :--- | :--- |
| **Source Hit** | Share of queries where at least one `expected_sources` PDF appears in the top-$k$ retrieved chunks. | Whether hybrid search (dense + French FTS via RRF) finds the right JORADP issue. |
| **Ref Hit** | Share of queries where the expected `article_ref` (e.g., `Art. 53`) is retrieved. | Whether retrieval isolates the exact article inside multi-article documents. |
| **Fact Cov** | Fraction of `expected_facts` present in the generated answer (or abstention marker match when `answerable: false`). | Whether the generated answer captures key regulatory details or properly abstains. |
| **Citations** | Share of answerable queries whose response includes a source filename, article reference, or JORADP citation. | Whether answers remain traceable to official sources. |
| **Avg Latency (s)** | Mean end-to-end execution time per query. | The speed cost of multi-step agent loops compared to single-pass RAG. |

---

## 6. Interpreting Baseline Results

### Sample Output

```text
============================================================================
OFFLINE EVALUATION SUMMARY: SIMPLE vs. AGENT
============================================================================
Mode       N  Source Hit   Ref Hit   Fact Cov  Citations  Avg Latency (s)
----------------------------------------------------------------------------
simple     8      100.0%    100.0%      31.2%     100.0%           12.20s
agent      8      100.0%    100.0%      31.2%     100.0%           13.49s
============================================================================
```

### How to Read These Numbers

* **Strong Retrieval (`100.0%` Source Hit & Ref Hit)**: Hybrid RRF retrieval already locates the right gazette PDF and article on single-hop questions.
* **Why `Fact Cov` Can Look Low (`31.2%`)**: Exact substring matching (`fact.lower() in answer.lower()`) misses valid French paraphrases or inflections when `expected_facts` contains full sentences. Inspect `tests/eval_results.json` to distinguish genuine omissions from paraphrasing.
* **When `agent` Outperforms `simple`**: On direct single-chunk questions, both modes retrieve the same context while `agent` adds ~1.3s of orchestration overhead. To see where the agent loop adds real value, expand `tests/eval_joradp.json` with **multi-hop cross-decree questions**, **ambiguous queries**, and **out-of-corpus traps** (`answerable: false`).

---

## 7. Next Steps

* Inspect low-scoring items in `tests/eval_results.json` before modifying prompts or retrieval parameters.
* Optionally add an **LLM-as-a-judge faithfulness check** (verifying every claim in the answer against retrieved chunks without seeing the gold label) to measure groundedness independently of exact string overlap.