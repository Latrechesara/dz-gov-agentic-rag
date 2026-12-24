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

Create the SQL to `src/db/schema.sql` and apply it once the container is healthy. Adjust `VECTOR(1536)` to match your embedding model's output dimension (for example `384` or `768` for local `sentence-transformers` models).

Apply the schema via `psql` inside the container:

```bash
Get-Content src/db/schema.sql -Raw | docker exec -i dz_gov_pgvector psql -U raguser -d dz_gov_rag

```

## 4. Embed & Load Chunks (`src/db/load_chunks.py`)

Your loader should read `data/processed/joradp_chunks.json`, generate embeddings in batches, and upsert rows keyed on `(doc_id, chunk_index)`. That way, adding future JORADP PDFs (`F2026086.pdf`, etc.) and re-running `parse_joradp.py` + `load_chunks.py` updates existing chunks cleanly without creating duplicates.

run the load_chunks.py with this command:
``` bash 
uv run python src/db/load_chunks.py
```

## 5. Hybrid Search with Reciprocal Rank Fusion (`src/db/hybrid_search.py`)

Hybrid search queries both `embedding` (cosine distance `<=>`) and `content_tsv` (`ts_rank_cd` with `'french'` text search), then merges both ranked lists using RRF:

$$\text{RRF}(d) = \frac{1}{k + \text{rank}_{\text{vec}}(d)} + \frac{1}{k + \text{rank}_{\text{kw}}(d)}$$

where $k = 60$ by default. Optional metadata filters (`ministry`, `section`, `issue_date`) narrow candidates before scoring.


## 6. Verification Checklist

* [ ] `.env` created and ignored by Git
* [ ] `docker compose up -d` reports `healthy`
* [ ] `src/db/schema.sql` executed cleanly in `dz_gov_rag`
* [ ] `embed_texts()` implemented and `load_chunks.py` loaded chunks without errors
* [ ] `hybrid_search()` returns relevant chunks with RRF scores and optional metadata filters
