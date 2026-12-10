---
prev_url: "01-intro.md"
next_url: "03-ingestion-and-chunking.md"
---

# 02 — Environment Setup with `uv` & Docker (`pgvector`)

<p align="center">
  <!-- Optional diagram showing local uv environment + Docker Compose (pgvector + Grafana) -->
  <img width="720" alt="Environment and Database Setup" src="docs/images/02-environment.png" />
</p>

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