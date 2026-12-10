---
prev_url: "01-intro.md"
next_url: "03-ingestion-and-chunking.md"
---

# 02 — Environment Setup with `uv` & Docker (`pgvector`)
```mermaid
flowchart TB
    subgraph Offline["1. Offline Ingestion & Evaluation (uv / Scripts)"]
        DOCS["JORADP Legal Documents<br/>(data/)"] --> ING["Ingestion & Chunking<br/>(src/ingestion/)"]
        ING --> LOAD["Vector & FTS Loader<br/>(src/db/)"]
        EVAL["Offline Evaluation<br/>(scripts/)"] -.-> HS
    end

    subgraph Runtime["2. Serving & Agentic RAG Engine (Host / uv)"]
        UI["Student Explorer UI<br/>(frontend/index.html :5500)"] -->|"POST /query<br/>POST /feedback"| API["FastAPI Backend<br/>(src/api/main.py :8000)"]
        API --> GRAPH["LangGraph Orchestrator<br/>(src/agent/graph.py)"]
        GRAPH -->|"simple mode"| HS["Hybrid Search<br/>(pgvector + French FTS)"]
        GRAPH -->|"agent mode"| TOOLS["Agent Routing & Tools<br/>(src/tools/)"]
        TOOLS --> HS
        HS --> LLM["LLM Grounded Synthesis"]
        LLM --> API
    end

    subgraph Docker["3. Docker Compose Infrastructure"]
        DB[("PostgreSQL 16 + pgvector<br/>(dz_gov_pgvector :5432)<br/>• document_chunks<br/>• query_logs")]
        GRAF["Grafana Observability<br/>(dz_gov_grafana :3000)<br/>• Provisioned Postgres Datasource<br/>• Human-as-Judge Dashboard"]
        DB -->|"Live SQL Queries"| GRAF
    end

    LOAD --> DB
    HS <-->|"Cosine + Full-Text Query"| DB
    API -->|"INSERT query_logs (RETURNING id)<br/>UPDATE feedback (up / down)"| DB
```
Welcome to **Module 02**! In this step, you will scaffold the project repository, configure your Python environment with **`uv`**, set up environment variables safely, and start a **PostgreSQL** database with the **`pgvector`** extension enabled.

---

## 🎯 What You Will Learn in This Module
- **Project Scaffolding:** Organize the repository cleanly for ingestion, hybrid retrieval, LangGraph orchestration, API serving, and monitoring.
- **Dependency Management with `uv`:** Create and sync a reproducible Python environment without manual `venv` or `pip` drift.
- **Vector-Ready PostgreSQL:** Run `pgvector/pgvector:pg16` via Docker Compose and verify that both `vector` and full-text search work out of the box.

---

## 📁 Step 1: Create the Project Folder Structure

Create the project directory and base folders from your terminal:

```bash
mkdir dz-gov-agentic-rag
cd dz-gov-agentic-rag

mkdir -Force `
  data\raw\joradp, data\raw\procedures, data\processed, `
  src\api, src\agent, src\tools, src\ingestion, src\db, `
  grafana\provisioning\datasources, grafana\provisioning\dashboards, `
  frontend, tests, docs\images

```

```bash 

uv init --bare
uv add fastapi uvicorn pydantic pydantic-settings python-dotenv "psycopg[binary]" pgvector openai langgraph pymupdf

```
