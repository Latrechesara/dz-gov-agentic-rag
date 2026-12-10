---
prev_url: "README.md"
next_url: "02-environment.md"
---

# 01 — Introduction: Why Agentic RAG for Algerian JORADP & Administrative Procedures?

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


Welcome to **Module 01**! Before writing code or spinning up containers, you need a clear mental model of **what problem we are solving** and **why a basic RAG pipeline isn't enough** for Algerian legal and administrative information.

---

## 🎯 What You Will Learn in This Module
- **Domain Reality:** Why querying **JORADP** decrees and Algerian administrative procedures (`bawabatic.dz`, ministries) is harder than searching a single FAQ dataset.
- **Limitation of Naive RAG:** Where single-pass vector/keyword search breaks down on **Darija, French, and Arabic** queries and multi-year regulatory tracking.
- **Agentic RAG Architecture:** How a stateful agent with a **Query Rewriter**, **Tool Router**, and **Citation Grader** handles real-world questions reliably.

---

## 🧩 The Problem: Algerian Legal & Administrative Complexity

If you build a standard RAG system over official Algerian texts, you immediately run into three practical challenges:

1. **Multilingual & Code-Switched Queries (Darija + French + Arabic):**
   Users rarely type formal legal French every time. Someone might ask in Algerian Darija or mixed script (*"kifech nakhdem statut auto-entrepreneur w chhal la taxe?"*), while the authoritative texts live in **French** or **Arabic** PDFs.
2. **Two Distinct Information Types:**
   - **Legislative & Regulatory Texts (JORADP):** Executive decrees, orders (*arrêtés*), and finance laws with specific decree numbers, publication dates, ministries, and sectors—where **changes over time** (e.g., 2024 vs. 2026) matter.
   - **Administrative Procedures:** Step-by-step checklists, required documents (*dossier à fournir*), and eligibility rules across public services.
3. **High Cost of Hallucinated Citations:**
   In legal or administrative contexts, inventing a decree number, misquoting a threshold, or omitting a required document is worse than saying *"I don't have enough verified evidence."*

---

## 🤖 How Agentic RAG Solves This

Instead of running **one search + one LLM call**, our system uses a small, controllable **state graph**:

* **Query Rewriter Node:** Detects language/style (Darija, French, Arabic), normalizes the question, and produces clean search queries in French/Arabic while preserving key terms and years.
* **Router Node:** Decides whether to call:
  * `search_joradp_laws` (for decrees, regulations, ministries, and temporal comparisons),
  * `search_admin_procedures` (for required documents and step-by-step processes), or
  * **both tools** when a question spans procedures and legal rules.
* **Hybrid Search (`pgvector` + PostgreSQL Full-Text):** Combines semantic similarity with exact keyword/article matching and metadata filters (`year`, `ministry`, `sector`, `language`).
* **Citation Grader & Retry Loop:** Checks that claims, decree references, and document lists are supported by retrieved chunks. If evidence is missing or weak, it refines the query and retries once before answering.

---

## ✅ Module 01 Checkpoint

Before moving to **`02-environment.md`**, make sure you can answer these three questions in your own words:
1. Why can a Darija question hurt a literal keyword-only search over French/Arabic JORADP PDFs?
2. When should the agent call **both** `search_joradp_laws` and `search_admin_procedures`?
3. What is the job of the **Citation Grader** before returning the final answer?

---

👉 **Next Step:** [02 — Environment Setup with `uv` & Docker (`pgvector`)](02-environment.md)
