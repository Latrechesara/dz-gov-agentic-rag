# Module 04: Hybrid Retrieval with PostgreSQL & `pgvector`

---
prev_url: "03-ingestion-and-chunking.md"
next_url: "05-agentic-workflow.md"
---


In this module, we take the parsed JORADP chunks (`data/processed/joradp_chunks.json`), generate vector embeddings, store them alongside full-text search tokens in PostgreSQL with `pgvector`, and combine semantic similarity with keyword search using **Reciprocal Rank Fusion (RRF)**.

## 1. Environment Configuration (`.env` & `.env.example`)

Keep credentials and configuration in a `.env` file at the project root so nothing sensitive is hardcoded in `docker-compose.yml` or your Python scripts.

```env
POSTGRES_USER=raguser
POSTGRES_PASSWORD=change_this_local_password
POSTGRES_DB=dz_gov_rag
POSTGRES_PORT=5432
POSTGRES_HOST=localhost

# Optional: set if using an API embedding provider
# EMBEDDING_MODEL=text-embedding-3-small
# OPENAI_API_KEY=your_api_key_here
```

Make sure `.env` is listed in `.gitignore`, and keep a `.env.example` with placeholder values in the repository.

## 2. Start PostgreSQL + `pgvector`

With `docker-compose.yml` in the project root, start the database container in detached mode:

```bash
docker compose up -d
```

Check container status and health:

```bash
docker compose ps
docker compose logs -f db
```

## 3. Database Schema (`src/db/schema.sql`)

Save the following SQL to `src/db/schema.sql` and apply it once the container is healthy. Adjust `VECTOR(1536)` to match your embedding model's output dimension (for example `384` or `768` for local `sentence-transformers` models).

```sql
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS joradp_chunks (
    id SERIAL PRIMARY KEY,
    doc_id TEXT NOT NULL,
    source_file TEXT NOT NULL,
    chunk_index INTEGER NOT NULL,
    issue_date TEXT,
    section TEXT,
    ministry TEXT,
    article_ref TEXT,
    content TEXT NOT NULL,
    content_tsv TSVECTOR GENERATED ALWAYS AS (
        to_tsvector('french', coalesce(ministry, '') || ' ' || coalesce(content, ''))
    ) STORED,
    embedding VECTOR(1536),
    UNIQUE (doc_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS idx_joradp_chunks_tsv
    ON joradp_chunks USING GIN (content_tsv);

CREATE INDEX IF NOT EXISTS idx_joradp_chunks_embedding
    ON joradp_chunks USING hnsw (embedding vector_cosine_ops);

CREATE INDEX IF NOT EXISTS idx_joradp_chunks_ministry
    ON joradp_chunks (ministry);

CREATE INDEX IF NOT EXISTS idx_joradp_chunks_section
    ON joradp_chunks (section);

CREATE INDEX IF NOT EXISTS idx_joradp_chunks_issue_date
    ON joradp_chunks (issue_date);
```

Apply the schema via `psql` inside the container:

```bash
Get-Content src/db/schema.sql -Raw | docker exec -i dz_gov_pgvector psql -U raguser -d dz_gov_rag

```

## 4. Embed & Load Chunks (`src/db/load_chunks.py`)

Your loader should read `data/processed/joradp_chunks.json`, generate embeddings in batches, and upsert rows keyed on `(doc_id, chunk_index)`. That way, adding future JORADP PDFs (`F2026086.pdf`, etc.) and re-running `parse_joradp.py` + `load_chunks.py` updates existing chunks cleanly without creating duplicates.

```python
import json
import os
from pathlib import Path
from dotenv import load_dotenv
import psycopg
from pgvector.psycopg import register_vector


load_dotenv()


def get_db_connection():
    conn = psycopg.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        dbname=os.getenv("POSTGRES_DB", "dz_gov_rag"),
        user=os.getenv("POSTGRES_USER", "raguser"),
        password=os.getenv("POSTGRES_PASSWORD", "ragpassword"),
    )
    register_vector(conn)
    return conn


def embed_texts(texts: list[str]) -> list[list[float]]:
    """
    Replace this stub with your chosen embedding provider (e.g., OpenAI API
    or sentence-transformers) and make sure the vector length matches schema.sql.
    """
    raise NotImplementedError("Wire embed_texts() to your embedding model before loading.")


def load_joradp_chunks(chunks_file: Path, batch_size: int = 32) -> None:
    chunks = json.loads(chunks_file.read_text(encoding="utf-8"))
    if not chunks:
        print("No chunks found to load.")
        return

    upsert_sql = """
        INSERT INTO joradp_chunks (
            doc_id,
            source_file,
            chunk_index,
            issue_date,
            section,
            ministry,
            article_ref,
            content,
            embedding
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (doc_id, chunk_index)
        DO UPDATE SET
            source_file = EXCLUDED.source_file,
            issue_date = EXCLUDED.issue_date,
            section = EXCLUDED.section,
            ministry = EXCLUDED.ministry,
            article_ref = EXCLUDED.article_ref,
            content = EXCLUDED.content,
            embedding = EXCLUDED.embedding;
    """

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            for start in range(0, len(chunks), batch_size):
                batch = chunks[start : start + batch_size]
                vectors = embed_texts([row["content"] for row in batch])

                rows = [
                    (
                        row.get("doc_id"),
                        row.get("source_file"),
                        row.get("chunk_index"),
                        row.get("issue_date"),
                        row.get("section"),
                        row.get("ministry"),
                        row.get("article_ref"),
                        row.get("content"),
                        vec,
                    )
                    for row, vec in zip(batch, vectors)
                ]
                cur.executemany(upsert_sql, rows)
        conn.commit()

    print(f"Upserted {len(chunks)} chunks from {chunks_file}")


if __name__ == "__main__":
    load_joradp_chunks(Path("data/processed/joradp_chunks.json"))
```

## 5. Hybrid Search with Reciprocal Rank Fusion (`src/db/hybrid_search.py`)

Hybrid search queries both `embedding` (cosine distance `<=>`) and `content_tsv` (`ts_rank_cd` with `'french'` text search), then merges both ranked lists using RRF:

$$\text{RRF}(d) = \frac{1}{k + \text{rank}_{\text{vec}}(d)} + \frac{1}{k + \text{rank}_{\text{kw}}(d)}$$

where $k = 60$ by default. Optional metadata filters (`ministry`, `section`, `issue_date`) narrow candidates before scoring.

```python
import os
from dotenv import load_dotenv
import psycopg
from pgvector.psycopg import register_vector


load_dotenv()


def get_db_connection():
    conn = psycopg.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        dbname=os.getenv("POSTGRES_DB", "dz_gov_rag"),
        user=os.getenv("POSTGRES_USER", "raguser"),
        password=os.getenv("POSTGRES_PASSWORD", "ragpassword"),
    )
    register_vector(conn)
    return conn


def _build_filter_clause(
    ministry: str | None = None,
    section: str | None = None,
    issue_date: str | None = None,
) -> tuple[str, list]:
    clauses = []
    params: list = []
    if ministry:
        clauses.append("ministry ILIKE %s")
        params.append(f"%{ministry}%")
    if section:
        clauses.append("section = %s")
        params.append(section)
    if issue_date:
        clauses.append("issue_date = %s")
        params.append(issue_date)
    where_sql = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    return where_sql, params


def hybrid_search(
    query_text: str,
    query_embedding: list[float],
    top_k: int = 5,
    candidate_k: int = 20,
    rrf_k: int = 60,
    ministry: str | None = None,
    section: str | None = None,
    issue_date: str | None = None,
) -> list[dict]:
    where_sql, filter_params = _build_filter_clause(ministry, section, issue_date)

    vec_sql = f"""
        SELECT
            id,
            doc_id,
            source_file,
            chunk_index,
            issue_date,
            section,
            ministry,
            article_ref,
            content,
            ROW_NUMBER() OVER (ORDER BY embedding <=> %s::vector) AS vec_rank
        FROM joradp_chunks
        {where_sql}
        ORDER BY embedding <=> %s::vector
        LIMIT %s;
    """

    kw_sql = f"""
        SELECT
            id,
            doc_id,
            source_file,
            chunk_index,
            issue_date,
            section,
            ministry,
            article_ref,
            content,
            ROW_NUMBER() OVER (
                ORDER BY ts_rank_cd(content_tsv, plainto_tsquery('french', %s)) DESC
            ) AS kw_rank
        FROM joradp_chunks
        {"WHERE content_tsv @@ plainto_tsquery('french', %s)" + (" AND " + " AND ".join(where_sql.replace(" WHERE ", "").split(" AND ")) if where_sql else "")}
        ORDER BY ts_rank_cd(content_tsv, plainto_tsquery('french', %s)) DESC
        LIMIT %s;
    """

    scores: dict[int, dict] = {}

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(vec_sql, [query_embedding, *filter_params, query_embedding, candidate_k])
            for row in cur.fetchall():
                (
                    row_id,
                    doc_id,
                    source_file,
                    chunk_index,
                    issue_date_val,
                    section_val,
                    ministry_val,
                    article_ref_val,
                    content_val,
                    vec_rank,
                ) = row
                scores[row_id] = {
                    "id": row_id,
                    "doc_id": doc_id,
                    "source_file": source_file,
                    "chunk_index": chunk_index,
                    "issue_date": issue_date_val,
                    "section": section_val,
                    "ministry": ministry_val,
                    "article_ref": article_ref_val,
                    "content": content_val,
                    "rrf_score": 1.0 / (rrf_k + vec_rank),
                }

            kw_params = [query_text, query_text, *filter_params, query_text, candidate_k]
            cur.execute(kw_sql, kw_params)
            for row in cur.fetchall():
                (
                    row_id,
                    doc_id,
                    source_file,
                    chunk_index,
                    issue_date_val,
                    section_val,
                    ministry_val,
                    article_ref_val,
                    content_val,
                    kw_rank,
                ) = row
                rrf_add = 1.0 / (rrf_k + kw_rank)
                if row_id in scores:
                    scores[row_id]["rrf_score"] += rrf_add
                else:
                    scores[row_id] = {
                        "id": row_id,
                        "doc_id": doc_id,
                        "source_file": source_file,
                        "chunk_index": chunk_index,
                        "issue_date": issue_date_val,
                        "section": section_val,
                        "ministry": ministry_val,
                        "article_ref": article_ref_val,
                        "content": content_val,
                        "rrf_score": rrf_add,
                    }

    ranked = sorted(scores.values(), key=lambda x: x["rrf_score"], reverse=True)
    return ranked[:top_k]
```

## 6. Verification Checklist

* [ ] `.env` created and ignored by Git
* [ ] `docker compose up -d` reports `healthy`
* [ ] `src/db/schema.sql` executed cleanly in `dz_gov_rag`
* [ ] `embed_texts()` implemented and `load_chunks.py` loaded chunks without errors
* [ ] `hybrid_search()` returns relevant chunks with RRF scores and optional metadata filters