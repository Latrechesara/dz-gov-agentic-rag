# 07 — Serving the Model with FastAPI (`src/api/main.py`)

In this step, you build **`src/api/main.py`** to serve your JORADP RAG pipeline (`simple` and `agent` modes) through a **FastAPI** web server, log every request to PostgreSQL (`query_logs`), and support **human-as-judge** ratings (`up` / `down`) via `/feedback`.

## 1. What `src/api/main.py` Does

Your API sits between the frontend / evaluation clients and your LangGraph workflow (`build_graph()` in `src/agent/graph.py`):

* **Loads environment variables and builds the graph once at startup** (`load_dotenv()`, `graph_app = build_graph()`).
* **Exposes `GET /health`** to verify the API is up.
* **Exposes `POST /query`** to run `graph_app.invoke({"question": ..., "mode": ..., "top_k": ...})`, measure latency, extract the answer and retrieved documents/sources/article references, insert a row into `query_logs` (`RETURNING id`), and return `query_id` in the response.
* **Exposes `POST /feedback`** to update `feedback` (`"up"` or `"down"`) on the matching row in `query_logs`.

## 2. Database Schema Requirement (`query_logs`)

Make sure `db/schema.sql` (and your running PostgreSQL database) includes `query_logs` with `id` and `feedback`:

```sql
CREATE TABLE IF NOT EXISTS query_logs (
    id SERIAL PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    question TEXT NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('simple', 'agent')),
    latency_s DOUBLE PRECISION NOT NULL,
    doc_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'ok',
    feedback TEXT CHECK (feedback IN ('up', 'down'))
);

CREATE INDEX IF NOT EXISTS idx_query_logs_created_at
    ON query_logs (created_at DESC);

CREATE INDEX IF NOT EXISTS idx_query_logs_mode
    ON query_logs (mode);
```

If `query_logs` already exists without `feedback`, add the column:

```sql
ALTER TABLE query_logs
ADD COLUMN IF NOT EXISTS feedback TEXT CHECK (feedback IN ('up', 'down'));
```

## 3. Writing `src/api/main.py`

Create or update `src/api/main.py` with the database connection helper, Pydantic request/response models (`QueryRequest`, `QueryResponse`, `FeedbackRequest`), `POST /query`, and `POST /feedback`:

```python
import os
import time
from typing import Any, Literal

import psycopg
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from src.agent.graph import build_graph

load_dotenv()

app = FastAPI(title="JORADP Agentic RAG API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

graph_app = build_graph()


def get_database_url() -> str:
    direct_url = os.getenv("DATABASE_URL")
    if direct_url:
        return direct_url

    user = os.getenv("POSTGRES_USER")
    password = os.getenv("POSTGRES_PASSWORD", "")
    host = os.getenv("POSTGRES_HOST", "localhost")
    port = os.getenv("POSTGRES_PORT", "5432")
    db = os.getenv("POSTGRES_DB")

    if not user or not db:
        raise ValueError(
            "Missing database config: set DATABASE_URL or POSTGRES_USER and POSTGRES_DB."
        )

    return f"postgresql://{user}:{password}@{host}:{port}/{db}"


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=2)
    mode: Literal["simple", "agent"] = "agent"
    top_k: int = Field(default=5, ge=1, le=20)


class QueryResponse(BaseModel):
    query_id: int | None = None
    answer: str
    mode: str
    latency_s: float
    sources: list[str]
    article_refs: list[str]
    docs: list[dict[str, Any]]


class FeedbackRequest(BaseModel):
    query_id: int
    feedback: Literal["up", "down"]


def _ensure_log_table(conn: psycopg.Connection) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS query_logs (
                id SERIAL PRIMARY KEY,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                question TEXT NOT NULL,
                mode TEXT NOT NULL CHECK (mode IN ('simple', 'agent')),
                latency_s DOUBLE PRECISION NOT NULL,
                doc_count INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'ok',
                feedback TEXT CHECK (feedback IN ('up', 'down'))
            );
            """
        )
        cur.execute(
            """
            ALTER TABLE query_logs
            ADD COLUMN IF NOT EXISTS feedback TEXT CHECK (feedback IN ('up', 'down'));
            """
        )


def _log_query(
    mode: str, question: str, latency_s: float, doc_count: int, status: str
) -> int | None:
    try:
        with psycopg.connect(get_database_url()) as conn:
            _ensure_log_table(conn)
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO query_logs (mode, question, latency_s, doc_count, status)
                    VALUES (%s, %s, %s, %s, %s)
                    RETURNING id;
                    """,
                    (mode, question, latency_s, doc_count, status),
                )
                row = cur.fetchone()
                return int(row[0]) if row else None
    except Exception as exc:
        print(f"[WARN] Failed to write query_logs: {exc}")
        return None


def _update_feedback(query_id: int, feedback: str) -> bool:
    with psycopg.connect(get_database_url()) as conn:
        _ensure_log_table(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE query_logs
                SET feedback = %s
                WHERE id = %s
                RETURNING id;
                """,
                (feedback, query_id),
            )
            return cur.fetchone() is not None


def _extract_answer(result: dict[str, Any]) -> str:
    for key in ("answer", "generation", "final_answer", "response"):
        val = result.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _extract_docs(result: dict[str, Any]) -> list[dict[str, Any]]:
    for key in ("retrieved_docs", "documents", "docs", "context"):
        val = result.get(key)
        if isinstance(val, list):
            return [d for d in val if isinstance(d, dict)]
    return []


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/query", response_model=QueryResponse)
def run_query(payload: QueryRequest) -> QueryResponse:
    t0 = time.perf_counter()
    try:
        state = graph_app.invoke(
            {"question": payload.question, "mode": payload.mode, "top_k": payload.top_k}
        )
    except Exception as exc:
        latency_s = round(time.perf_counter() - t0, 3)
        _log_query(payload.mode, payload.question, latency_s, 0, "error")
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    latency_s = round(time.perf_counter() - t0, 3)
    answer = _extract_answer(state)
    docs = _extract_docs(state)
    sources = sorted(
        {
            str(d.get("source_file") or d.get("doc_id"))
            for d in docs
            if d.get("source_file") or d.get("doc_id")
        }
    )
    refs = sorted(
        {str(d.get("article_ref")) for d in docs if d.get("article_ref")}
    )

    query_id = _log_query(payload.mode, payload.question, latency_s, len(docs), "ok")
    return QueryResponse(
        query_id=query_id,
        answer=answer,
        mode=payload.mode,
        latency_s=latency_s,
        sources=sources,
        article_refs=refs,
        docs=docs,
    )


@app.post("/feedback")
def submit_feedback(payload: FeedbackRequest) -> dict[str, int | str]:
    try:
        updated = _update_feedback(payload.query_id, payload.feedback)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    if not updated:
        raise HTTPException(status_code=404, detail="Query log not found")

    return {
        "status": "saved",
        "query_id": payload.query_id,
        "feedback": payload.feedback,
    }
```

## 4. How to Run `src/api/main.py`

1. **Ensure PostgreSQL (`pgvector`) is running** (e.g., via Docker Compose):

   ```powershell
   docker compose up -d
   ```

2. **Start the FastAPI server** from the project root using `uv`:

   ```powershell
   uv run uvicorn src.api.main:app --host 127.0.0.1 --port 8000 --reload
   ```

3. **Open the interactive API docs** in your browser to inspect and test endpoints:

   `http://127.0.0.1:8000/docs`

4. **Serve the frontend explorer** in a second terminal so students can query `simple` vs. `agent` and submit feedback:

   ```powershell
   uv run python -m http.server 5500 --directory frontend
   ```

   Then open `http://127.0.0.1:5500`.

## 5. Verifying Your API & Feedback Loop

1. Send a query through `http://127.0.0.1:8000/docs` or through `frontend/index.html` and click **👍 Utile** or **👎 À revoir**.
2. Check that the row and feedback were saved in PostgreSQL:

   ```powershell
   docker exec -it dz_gov_pgvector psql -U raguser -d dz_gov_rag -c "SELECT id, mode, latency_s, status, feedback FROM query_logs ORDER BY id DESC LIMIT 5;"
   ```