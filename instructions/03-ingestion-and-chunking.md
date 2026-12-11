---
prev_url: "02-environment.md"
next_url: "04-hybrid-retrieval.md"
---

# 03 — Ingestion & Chunking: JORADP PDFs & Administrative Procedures

<p align="center">
  <!-- Optional diagram showing Raw PDFs/Guides -> Text Extraction -> Article/Section Chunking -> Metadata JSON -->
  <img width="720" alt="Ingestion and Chunking Pipeline" src="docs/images/03-ingestion-chunking.png" />
</p>

Welcome to **Module 03**! In this step, you will turn raw **JORADP** PDFs and **administrative procedure** documents into clean, structured chunks with rich metadata so your agent can filter by decree number, date, ministry, sector, language, or procedure checklist.

---

## 🎯 What You Will Learn in This Module
- **Structure-Aware Chunking:** Why blind character splitting breaks legal articles (*Article 12...*) and administrative checklists (*Dossier à fournir*).
- **Metadata Extraction:** How to attach structured fields (`decree_number`, `issue_date`, `ministry`, `sector`, `language`) to every chunk for filtered and temporal queries.
- **Reproducible ETL Output:** Save processed JSON records in `data/processed/` so you can inspect and load them into PostgreSQL + `pgvector` in the next module.

---

## 📂 Step 1: Prepare Sample Documents in `data/raw/`

Place a small starter set of documents in your raw folders so you can test the pipeline quickly before scaling up:

* `data/raw/joradp/` — Official JORADP PDFs (French and/or Arabic editions, e.g., decrees on finance, startups, energy, or public procurement).
* `data/raw/procedures/` — Plain text or Markdown/PDF administrative guides (e.g., required documents for a passport, civil status, commerce register, or auto-entrepreneur card).

*(Tip: Start with 3–5 JORADP PDFs and 5–10 administrative procedure files so iteration is fast and cheap.)*

*Verification:* At least one file exists in `data/raw/joradp/` or `data/raw/procedures/`.

---

## 🧩 Step 2: Parse JORADP PDFs & Split by Article (`src/ingestion/parse_joradp.py`)

Legal texts are organized by **articles** (*Article 1er*, *Article 2*, or *المادة الأولى* / *المادة 1*). Splitting along article boundaries—and falling back to overlapping windows only if a single article is very long—keeps legal clauses intact.

Create `src/ingestion/parse_joradp.py`:

```python
import json
import re
from pathlib import Path
import fitz  # PyMuPDF


ARTICLE_PATTERN = re.compile(
    r"(?im)^(?=(?:Article|Art\.?|المادة)\s+(?:\d+|1er|premier|الأولى|الثانية|الثالثة)\b)"
)


def extract_pdf_text(pdf_path: Path) -> str:
    pages: list[str] = []
    with fitz.open(pdf_path) as doc:
        for page_num, page in enumerate(doc, start=1):
            text = page.get_text("text").strip()
            if text:
                pages.append(f"[Page {page_num}]\n{text}")
    return "\n\n".join(pages)


def detect_language(text: str) -> str:
    arabic_chars = sum(1 for ch in text if "\u0600" <= ch <= "\u06FF")
    return "ar" if arabic_chars > 100 else "fr"


def split_into_chunks(text: str, max_chars: int = 1400, overlap: int = 200) -> list[str]:
    parts = [p.strip() for p in ARTICLE_PATTERN.split(text) if p.strip()]
    if len(parts) <= 1:
        parts = [text.strip()]

    chunks: list[str] = []
    for part in parts:
        if len(part) <= max_chars:
            chunks.append(part)
        else:
            start = 0
            while start < len(part):
                end = start + max_chars
                chunks.append(part[start:end].strip())
                start += max_chars - overlap
    return [c for c in chunks if c]


def parse_joradp_folder(raw_dir: Path, out_file: Path) -> list[dict]:
    records: list[dict] = []
    pdf_files = sorted(raw_dir.glob("*.pdf"))

    for pdf_path in pdf_files:
        full_text = extract_pdf_text(pdf_path)
        if not full_text:
            continue

        lang = detect_language(full_text)
        chunks = split_into_chunks(full_text)
        doc_id = pdf_path.stem

        for idx, chunk in enumerate(chunks):
            records.append(
                {
                    "doc_id": doc_id,
                    "source_file": pdf_path.name,
                    "chunk_index": idx,
                    "decree_number": None,   # Enrich via regex or structured LLM extractor
                    "issue_date": None,      # Format: YYYY-MM-DD when extracted
                    "ministry": None,
                    "sector": None,
                    "language": lang,
                    "article_ref": f"chunk_{idx}",
                    "content": chunk,
                }
            )

    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Parsed {len(pdf_files)} JORADP PDFs -> {len(records)} chunks saved to {out_file}")
    return records


if __name__ == "__main__":
    parse_joradp_folder(
        Path("data/raw/joradp"),
        Path("data/processed/joradp_chunks.json"),
    )


```bash
uv run python -m src.ingestion.parse_joradp
```
