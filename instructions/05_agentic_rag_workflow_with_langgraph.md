---
prev_url: "04-hybrid-retrieval.md"
next_url: "06-api-and-deployment.md"
---

# Module 05: Embeddings & Agentic RAG Workflow with LangGraph

With PostgreSQL and `pgvector` running and the schema applied, this module wires up **OpenAI embeddings** (`text-embedding-3-small`) to populate `joradp_chunks` and builds a **LangGraph agent** capable of query routing, metadata-filtered hybrid retrieval, and grounded citation generation.

## 1. Environment Variables (`.env`)

Ensure your `.env` file at the project root includes your OpenAI API key alongside your database credentials:

```env
POSTGRES_USER=raguser
POSTGRES_PASSWORD=change_this_local_password
POSTGRES_DB=dz_gov_rag
POSTGRES_PORT=5432
POSTGRES_HOST=localhost

OPENAI_API_KEY=sk-...
EMBEDDING_MODEL=text-embedding-3-small
CHAT_MODEL=gpt-4o-mini
```

*(Note: All required packages—`openai`, `langgraph`, `psycopg[binary]`, `pgvector`, `pydantic`, and `python-dotenv`—are already configured in your `pyproject.toml`.)*

## 2. OpenAI Embedding Loader (`src/db/load_chunks.py`)

This script reads `data/processed/joradp_chunks.json`, embeds `content` in batches using OpenAI's `text-embedding-3-small` (1536 dimensions), and executes an idempotent upsert keyed on `(doc_id, chunk_index)`.

```python
import json
import os
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI
import psycopg
from pgvector.psycopg import register_vector

load_dotenv()

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")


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
    response = client.embeddings.create(
        model=EMBEDDING_MODEL,
        input=texts,
    )
    return [item.embedding for item in response.data]


def load_joradp_chunks(chunks_file: Path, batch_size: int = 64) -> None:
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

    print(f"Upserted {len(chunks)} chunks into PostgreSQL.")


if __name__ == "__main__":
    load_joradp_chunks(Path("data/processed/joradp_chunks.json"))
```

Run the loader to index your 233 chunks:

```powershell
uv run python src/db/load_chunks.py
```

## 3. Retrieval Tool (`src/tools/search_joradp.py`)

Wrap `hybrid_search` (from Module 04) into a clean retrieval helper that embeds the incoming query and returns structured results with source traceability (`doc_id`, `[Page X]`, `ministry`, `section`, and `issue_date`).

```python
import os
from openai import OpenAI
from src.db.hybrid_search import hybrid_search

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")


def search_joradp(
    query: str,
    ministry: str | None = None,
    section: str | None = None,
    issue_date: str | None = None,
    top_k: int = 5,
) -> list[dict]:
    query_vec = (
        client.embeddings.create(model=EMBEDDING_MODEL, input=[query])
        .data[0]
        .embedding
    )
    return hybrid_search(
        query_text=query,
        query_embedding=query_vec,
        top_k=top_k,
        ministry=ministry,
        section=section,
        issue_date=issue_date,
    )
```

## 4. LangGraph Agentic Workflow (`src/agent/graph.py`)

Instead of blindly running vector search on every user message, a minimal **LangGraph** state machine separates query analysis from retrieval and grounded generation:

1. **`analyze_query` node:** Uses Structured Outputs (`Pydantic`) to extract optional metadata filters (`ministry`, `section`, `issue_date`) and rewrite the search query if needed.
2. **`retrieve` node:** Calls `search_joradp()` with the extracted filters and falls back to unfiltered search if strict filters return zero rows.
3. **`generate` node:** Synthesizes an answer strictly grounded in the retrieved chunks, citing `doc_id`, `issue_date`, and the `[Page X]` marker embedded in the text.

```python
import os
from typing import TypedDict
from dotenv import load_dotenv
from langgraph.graph import StateGraph, END
from openai import OpenAI
from pydantic import BaseModel, Field
from src.tools.search_joradp import search_joradp

load_dotenv()

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
CHAT_MODEL = os.getenv("CHAT_MODEL", "gpt-4o-mini")


class QueryPlan(BaseModel):
    search_query: str = Field(description="Clean French or Arabic search query for JORADP")
    ministry: str | None = Field(default=None, description="Ministry filter if explicitly mentioned")
    section: str | None = Field(
        default=None,
        description="One of: sommaire, decrets, decisions_individuelles, arretes_et_avis, or null",
    )
    issue_date: str | None = Field(default=None, description="YYYY-MM-DD date if specified")


class AgentState(TypedDict):
    question: str
    plan: dict
    documents: list[dict]
    answer: str


def analyze_query(state: AgentState) -> dict:
    completion = client.beta.chat.completions.parse(
        model=CHAT_MODEL,
        messages=[
            {
                "role": "system",
                "content": (
                    "You extract structured search filters for Algerian Journal Officiel (JORADP) queries. "
                    "Only populate ministry, section, or issue_date when clearly implied by the user."
                ),
            },
            {"role": "user", "content": state["question"]},
        ],
        response_format=QueryPlan,
    )
    plan = completion.choices[0].message.parsed
    return {"plan": plan.model_dump()}


def retrieve(state: AgentState) -> dict:
    plan = state["plan"]
    docs = search_joradp(
        query=plan["search_query"],
        ministry=plan.get("ministry"),
        section=plan.get("section"),
        issue_date=plan.get("issue_date"),
        top_k=5,
    )
    # Fallback to unfiltered search if strict metadata filters yielded nothing
    if not docs and any(plan.get(k) for k in ("ministry", "section", "issue_date")):
        docs = search_joradp(query=plan["search_query"], top_k=5)
    return {"documents": docs}


def generate(state: AgentState) -> dict:
    if not state["documents"]:
        return {
            "answer": "Aucun texte correspondant n'a été trouvé dans les numéros du Journal Officiel indexés."
        }

    context_blocks = []
    for doc in state["documents"]:
        header = (
            f"Source: {doc['source_file']} | Date: {doc['issue_date']} | "
            f"Section: {doc['section']} | Ministère: {doc['ministry']}"
        )
        context_blocks.append(f"[{header}]\n{doc['content']}")

    context_str = "\n\n---\n\n".join(context_blocks)

    response = client.chat.completions.create(
        model=CHAT_MODEL,
        messages=[
            {
                "role": "system",
                "content": (
                    "Tu es un assistant juridique spécialisé dans le Journal Officiel de la République "
                    "Algérienne (JORADP). Réponds uniquement à partir des extraits fournis. "
                    "Cite systématiquement le fichier source (ex: F2026084.pdf), la date et le numéro de page ([Page X])."
                ),
            },
            {
                "role": "user",
                "content": f"Contexte :\n{context_str}\n\nQuestion : {state['question']}",
            },
        ],
        temperature=0.0,
    )
    return {"answer": response.choices[0].message.content}


def build_graph():
    workflow = StateGraph(AgentState)
    workflow.add_node("analyze_query", analyze_query)
    workflow.add_node("retrieve", retrieve)
    workflow.add_node("generate", generate)

    workflow.set_entry_point("analyze_query")
    workflow.add_edge("analyze_query", "retrieve")
    workflow.add_edge("retrieve", "generate")
    workflow.add_edge("generate", END)

    return workflow.compile()


if __name__ == "__main__":
    app = build_graph()
    result = app.invoke(
        {"question": "Quels sont les délais d'examen des études de danger pour les projets AAPI ?"}
    )
    print(result["answer"])
```

```bash
uv run python -m src.agent.graph
```

## 5. Verification Checklist

- [ ] `OPENAI_API_KEY` set in `.env`
- [ ] `uv run python src/db/load_chunks.py` upserts all chunks into `joradp_chunks`
- [ ] `src/db/hybrid_search.py` and `src/tools/search_joradp.py` return ranked results
- [ ] `uv run python src/agent/graph.py` answers a JORADP question with exact file and `[Page X]` citations