---
prev_url: "02-environment.md"
next_url: "04-hybrid-retrieval.md"
---

# 03 — Ingestion & Chunking: JORADP PDFs & Administrative Procedures

``` mermaid
flowchart LR
    subgraph S1["1. Raw Inputs"]
        PDF["JORADP PDFs<br/>(gazettes, decrees)"]
        GUIDE["Admin Procedures<br/>(guides, checklists)"]
    end

    subgraph S2["2. Text Extraction"]
        EXT["Layout & Text Parser<br/>(pages, tables, OCR fallback)"]
        CLEAN["Normalization<br/>(headers, page numbers,<br/>French accents)"]
        EXT --> CLEAN
    end

    subgraph S3["3. Structure-Aware Chunking"]
        DET["Boundary Detection<br/>(Articles, Sections, Steps)"]
        CHK["Chunks + Overlap<br/>(keep context intact)"]
        DET --> CHK
    end

    subgraph S4["4. Metadata JSON"]
        META["Structured Payload<br/>• doc_id / issue_date<br/>• article_ref / section<br/>• source_type / chunk_idx"]
    end

    PDF --> EXT
    GUIDE --> EXT
    CLEAN --> DET
    CHK --> META




```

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

Run it with 

```bash
uv run python -m src.ingestion.parse_joradp
```
