---
next_url: "01-intro.md"
---

# 🇩🇿 Algerian JORADP & Administrative Procedures — Agentic RAG Workshop

<p align="center">
  <!-- Replace with your draw.io architecture diagram -->
  <img width="720" alt="Agentic RAG Architecture" src="docs/images/architecture.png" />
</p>

Welcome to the **Algerian Legal & Administrative Agentic RAG Project**! In this hands-on, end-to-end AI Engineering workshop, you will evolve a basic search script into a production-ready, self-correcting **Agentic RAG system** tailored to Algeria.

Instead of a single-pass vector lookup, your agent will understand **Darija, French, and Arabic** queries, route requests between **JORADP legislative decrees** and **administrative procedure checklists**, verify its own citations before answering, and stream live telemetry to **Grafana**.

---

## 🎯 What You Will Build & Learn

By completing the modules below, you will master:
- **Modern Python Tooling:** Manage dependencies and virtual environments cleanly using **`uv`**.
- **Document & Metadata ETL:** Parse official **JORADP** PDFs and administrative guides, extracting structured metadata (`decree_number`, `date`, `ministry`, `sector`).
- **Hybrid Search in PostgreSQL:** Combine **`pgvector`** semantic search with PostgreSQL full-text search (`tsvector`) using **Reciprocal Rank Fusion (RRF)**.
- **Agentic Orchestration (LangGraph):** Build a stateful agent with a **Darija/FR/AR Query Rewriter**, **Dynamic Tool Router**, and **Citation Verification Grader**.
- **Systematic Evaluation:** Benchmark retrieval (**Hit Rate**, **MRR**) and end-to-end citation faithfulness before deployment.
- **Full-Stack & Automated Deployment:** Serve the agent via **FastAPI**, connect a web UI, and orchestrate the entire stack (**API + PostgreSQL + auto-provisioned Grafana**) with a single `docker compose up -d` command.

---

## 📚 Step-by-Step Curriculum

Follow the modules in order—each lesson builds directly on the previous checkpoint:

| Module | Topic | Key Deliverable |
| :--- | :--- | :--- |
| **[01-intro.md](01-intro.md)** | Problem Framing & Agentic Architecture | Understand why standard RAG fails on legal/Darija queries and map the agent state graph. |
| **[02-environment.md](02-environment.md)** | Environment Setup (`uv` & Docker) | Initialize the repo with `uv` and start PostgreSQL with `pgvector`. |
| **[03-ingestion-and-chunking.md](03-ingestion-and-chunking.md)** | JORADP PDF Parsing & Metadata ETL | Chunk legal articles and extract structured JSONB metadata. |
| **[04-hybrid-retrieval.md](04-hybrid-retrieval.md)** | Hybrid Search (`pgvector` + FTS) | Implement RRF hybrid search with year, ministry, and sector filters. |
| **[05-evaluating-retrieval.md](05-evaluating-retrieval.md)** | Retrieval Benchmarking | Measure Hit Rate@K and MRR on a bilingual Algerian test set. |
| **[06-agentic-workflow.md](06-agentic-workflow.md)** | LangGraph Agent & Citation Grader | Build the Query Rewriter, Tool Router, and self-correction loop. |
| **[07-evaluating-rag.md](07-evaluating-rag.md)** | End-to-End RAG & Faithfulness Eval | Audit citation accuracy, latency, and token cost across multi-hop queries. |
| **[08-api-and-interface.md](08-api-and-interface.md)** | FastAPI Backend & Web Interface | Expose `/chat` and `/feedback` endpoints and connect the chat UI. |
| **[09-monitoring-and-deployment.md](09-monitoring-and-deployment.md)** | Grafana Provisioning & Docker Compose | Automate the full stack with `docker compose up -d` and live Grafana dashboards. |

---

## 🚀 Quickstart (Once Built)

```bash
# 1. Clone and configure environment variables
cp .env.example .env

# 2. Launch PostgreSQL (pgvector), FastAPI Agent, and Grafana together
docker compose up -d --build