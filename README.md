# JORADP Agentic RAG — Algerian Official Gazette Explorer & Telemetry Stack

<div align="left">

![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)
![uv](https://img.shields.io/badge/uv-DE5FE9?style=for-the-badge&logo=uv&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C?style=for-the-badge&logo=langchain&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL_16-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)
![pgvector](https://img.shields.io/badge/pgvector-336791?style=for-the-badge&logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white)
![Grafana](https://img.shields.io/badge/Grafana-F46800?style=for-the-badge&logo=grafana&logoColor=white)
![HTML5](https://img.shields.io/badge/HTML5-E34F26?style=for-the-badge&logo=html5&logoColor=white)

</div>

## Demo Video

[![Watch the JORADP Agentic RAG Demo](https://img.youtube.com/vi/0KIaAQnpK7Y/hqdefault.jpg)](https://www.youtube.com/watch?v=0KIaAQnpK7Y)


An end-to-end educational **Agentic Retrieval-Augmented Generation (RAG)** project built around the **Official Journal of the Algerian Republic (JORADP)**. It compares a direct **`simple` RAG** baseline against a **`LangGraph` `agent` workflow**, combines **hybrid retrieval** (`pgvector` semantic similarity + French full-text search), and includes a **human-as-judge explorer UI** backed by live **PostgreSQL + Grafana** telemetry.

---

## Architecture Overview

```mermaid
flowchart TB
    subgraph Offline["1. Offline Ingestion & Evaluation"]
        DOCS["JORADP Documents<br/>(data/)"] --> ING["Ingestion & Chunking<br/>(src/ingestion/)"]
        ING --> LOAD["DB Loader<br/>(src/db/)"]
        EVAL["Offline Eval<br/>(scripts/)"] -.-> HS
    end

    subgraph Runtime["2. Serving & Agentic RAG (uv / Host)"]
        UI["Explorer UI<br/>(frontend/index.html :5500)"] -->|"POST /query<br/>POST /feedback"| API["FastAPI Backend<br/>(src/api/main.py :8000)"]
        API --> GRAPH["LangGraph Workflow<br/>(src/agent/graph.py)"]
        GRAPH -->|"simple mode"| HS["Hybrid Search<br/>(pgvector + French FTS)"]
        GRAPH -->|"agent mode"| TOOLS["Agent Routing & Tools<br/>(src/tools/)"]
        TOOLS --> HS
        HS --> LLM["LLM Generation"]
        LLM --> API
    end

    subgraph Docker["3. Docker Compose Stack"]
        DB[("PostgreSQL 16 + pgvector<br/>(dz_gov_pgvector :5432)<br/>• document_chunks<br/>• query_logs")]
        GRAF["Grafana<br/>(dz_gov_grafana :3000)<br/>• Provisioned Datasource<br/>• Live Judge Dashboard"]
        DB -->|"SQL Queries (5s refresh)"| GRAF
    end

    LOAD --> DB
    HS <-->|"Vector + Full-Text Query"| DB
    API -->|"INSERT query_logs (RETURNING id)<br/>UPDATE feedback (up / down)"| DB
```

### Key Capabilities
* **Hybrid Retrieval (`pgvector` + French FTS):** Combines dense vector embeddings with PostgreSQL full-text search for French legal and administrative texts.
* **Dual Execution Modes (`simple` vs. `agent`):** Compare single-pass RAG against multi-step LangGraph routing and tool usage on the same query.
* **Human-as-Judge Telemetry:** FastAPI logs every query (`mode`, `question`, `latency_s`, `doc_count`, `status`) into `query_logs` (`RETURNING id`) and records user ratings (`up` / `down`) via `/feedback`.
* **Reproducible Live Monitoring:** Docker Compose launches PostgreSQL and Grafana with auto-provisioned datasources and dashboard JSON.

---

## Repository Structure

```text
dz-gov-agentic-rag/
├── data/                         # Raw and processed JORADP source files
├── frontend/
│   └── index.html                # Static UI to compare simple vs. agent & submit ratings
├── grafana/
│   ├── dashboards/               # Exported Grafana dashboard JSON for reproducibility
│   └── provisioning/             # Auto-provisioned PostgreSQL datasource & dashboard config
├── instructions/                 # Step-by-step student workshop guides (01 to 08)
├── scripts/                      # Ingestion, indexing, and offline evaluation runners
├── src/
│   ├── agent/
│   │   └── graph.py              # LangGraph state machine (simple & agent modes)
│   ├── api/
│   │   └── main.py               # FastAPI server (/health, /query, /feedback)
│   ├── db/                       # Database schema, chunk loaders, and hybrid search
│   ├── ingestion/                # JORADP parsing and chunking logic
│   └── tools/                    # Retrieval and query tools used by the agent
├── tests/                        # Automated unit and integration tests
├── docker-compose.yml            # PostgreSQL (pgvector) + Grafana services
├── pyproject.toml                # Python dependencies managed with uv
└── .env.example                  # Environment variable template
```

---

## Quickstart

### Prerequisites
* **Python 3.11+** and **[`uv`](https://docs.astral.sh/uv/)**
* **Docker** and **Docker Compose**
* An LLM / embedding API key configured in `.env`

### 1. Configure Environment Variables
```bash
cp .env.example .env
# Edit .env with your API keys and PostgreSQL / Grafana credentials
```

### 2. Start PostgreSQL (`pgvector`) & Grafana
```bash
docker compose up -d
```
* **PostgreSQL:** `localhost:5432` (`dz_gov_rag`)
* **Grafana:** `http://127.0.0.1:3000` (default login: `admin` / `admin`)

### 3. Install Python Dependencies & Ingest Data
```bash
uv sync
# Run the database initialization and JORADP ingestion scripts (see instructions/01–04)
```

### 4. Start the FastAPI Backend & Frontend Explorer
Open two terminals in the project root:

**Terminal 1 — FastAPI API (`:8000`):**
```bash
uv run uvicorn src.api.main:app --host 127.0.0.1 --port 8000 --reload
```

**Terminal 2 — Static Frontend (`:5500`):**
```bash
uv run python -m http.server 5500 --directory frontend
```

### 5. Test Live Queries & Human-as-Judge Monitoring
1. Open **`http://127.0.0.1:5500`** in your browser.
2. Ask a question in **`simple`** or **`agent`** mode and inspect the answer, retrieved sources, and latency.
3. Click **👍 Utile** or **👎 À revoir** to submit human-as-judge feedback.
4. Open **`http://127.0.0.1:3000`** in Grafana to watch latency and `up`/`down` ratings update live.

<img width="1820" height="891" alt="grafana_dashboard_journ_raag" src="https://github.com/user-attachments/assets/bab7aeb8-9047-46b7-b6ce-f916fe674def" />

---

## Workshop Modules (`instructions/`)

Follow the numbered guides in `instructions/` to build and understand each layer step by step:

1. **`01`–`04` — Setup, Ingestion & Hybrid Search:** Environment configuration, JORADP parsing, `pgvector` schema, and French hybrid search.
2. **`05`–`06` — LangGraph Agent & Offline Evaluation:** Building `src/agent/graph.py` and benchmarking `simple` vs. `agent` retrieval quality.
3. **`07-api-and-feedback.md` — FastAPI Backend & Explorer UI:** Serving `/query` and `/feedback`, logging `query_logs`, and running the frontend.
4. **`08-monitoring-and-grafana.md` — Live Judge Monitoring:** Connecting Grafana to PostgreSQL, versioning dashboards, and tracking live ratings.
