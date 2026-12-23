# CartWise AI

**Constraint-First Intelligent Shopping, Grounded RAG Support & Deterministic Order Operations Platform**

![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)
![PostgreSQL 17 + pgvector](https://img.shields.io/badge/PostgreSQL_17-pgvector-336791?logo=postgresql&logoColor=white)
![React 18 + TypeScript](https://img.shields.io/badge/React_18-TypeScript-61DAFB?logo=react&logoColor=black)
![Tests](https://img.shields.io/badge/Pytest-8%2F8%20Passing-2ea44f)
![Eval](https://img.shields.io/badge/Eval_Suite-95%2F105%20(90.5%25)-2ea44f)

CartWise AI is a full-stack e-commerce discovery and customer-support platform engineered around a strict separation between **probabilistic language generation** and **authoritative transactional truth**. Customers can search a 5,000-product catalog with hard specification filters, compare products against explicit constraints, ask warranty/troubleshooting questions backed by cited documentation, and track orders or initiate returns—all persisted in SQL with repeatable evaluation.

> **Core Engineering Invariant:** The LLM **never** overrides factual product constraints, invents missing specifications, or decides authoritative prices, inventory, order ownership, or return eligibility. Every transactional decision is enforced by validated SQL queries and deterministic business rules.

---

## Architectural Principles & Engineering Trade-Offs

| Design Decision | Alternative Rejected | Why CartWise AI Chose This |
|---|---|---|
| **Hard SQL constraints before ranking** | Vector-first retrieval with post-hoc LLM filtering | Semantic similarity can surface an 8GB or ₹95,000 laptop for a `<= ₹70,000, >= 16GB RAM` query. Filtering in SQL first guarantees `0` constraint violations in search results. |
| **Strict `historical_price_inr` vs. `live_price_inr` split** | Single mutable `price` column | Prevents historical public-dataset prices from being misrepresented as live store prices; missing specs remain `NULL` rather than imputed. |
| **Deterministic tools for orders, stock & returns** | Prompt-driven LLM policy evaluation | Order ownership, stock availability (`stock_qty - reserved_qty`), 10-day return windows, and idempotent refunds are enforced in Python + SQL (`order_service.py`), never delegated to an LLM. |
| **Evidence-threshold RAG with explicit refusal** | Always-answer generation | Combines lexical overlap + vector similarity and refuses with `citations: []` when grounding falls below threshold, preventing hallucinated policy claims. |
| **Dual-mode AI client (`gemini` + `local_fallback`)** | Hard runtime dependency on live LLM API | Enables deterministic, zero-cost CI and offline verification while seamlessly upgrading to `google-genai` (`gemini-2.5-flash` + `text-embedding-004`) when `GEMINI_API_KEY` is configured. |

---

## System Architecture

```mermaid
flowchart LR
    UI["React 18 + TypeScript + TanStack Query"] -->|"/api/v1 (JWT + Rate Limit)"| API["FastAPI Service"]
    API -->|"Hard SQL Filters + Hybrid Rank"| Search["Search & Compare Engine"]
    API -->|"Section/Page Retrieval + Refusal"| RAG["Grounded RAG Pipeline"]
    API -->|"6-Stage State Machine"| Agent["LangGraph Agent"]
    Agent -->|"Typed Pydantic Tools"| Tools["Search / Compare / Inventory / Orders / RAG"]
    Search --> DB[("PostgreSQL 17 + pgvector")]
    RAG --> DB
    Tools --> DB
    Agent -->|"Conversations & Task Runs"| DB
    API -->|"/metrics & Traces"| Obs["Prometheus + OpenTelemetry"]
    LLM["Gemini API (or Local Fallback)"] <--> Agent
    LLM <--> RAG
```

### 6-Stage Agent & Tool Execution Flow

```mermaid
sequenceDiagram
    participant U as Customer UI
    participant A as FastAPI + Auth/RateLimit
    participant G as LangGraph State Machine
    participant T as Deterministic Tools
    participant DB as PostgreSQL / SQLite

    U->>A: POST /api/v1/agent/chat
    A->>G: Persist user message & invoke graph
    G->>G: 1. Security guardrail & intent classification
    G->>G: 2. Extract structured constraints (price, RAM, ASIN, order #)
    G->>T: 3. Dispatch typed tool (search / compare / order / return / rag)
    T->>DB: 4. Execute validated SQL + policy checks
    DB-->>T: Authoritative rows / citations
    G->>G: 5. Grounded response synthesis (no price/policy mutation)
    G->>DB: 6. Persist assistant message, citations & AgentTaskRun
    A-->>U: Answer + tool_calls[] + citations[] + latency_ms
```

---

## Implemented Capabilities

### 1. Reproducible ETL & Data Integrity (`app/etl/`)
- **Catalog ETL (`product_etl.py`)**: Pydantic v2 validation, ASIN normalization & deduplication, INR currency conversion, and regex extraction of explicitly stated specs only (`ram_gb`, `storage_gb`, `battery_hours`, `screen_size_inches`) from `.jsonl`, `.json`, `.csv`, or a reproducible 5,000-product Amazon-style subset.
- **Deterministic Synthetic Seeding (`synthetic_seed.py`)**: Fixed-seed (`seed=42`) generation of demo accounts, 15 orders with `ShipmentEvent` timelines and `ReturnRequest` records, 35 versioned support/warranty/troubleshooting documents, and 105 versioned evaluation cases.

### 2. Hybrid Search & Constraint Comparison (`app/services/search_service.py`, `product_service.py`)
- Supports `lexical`, `semantic`, and `hybrid` ranking with configurable `lexical_weight` and `semantic_weight`.
- Enforces all structured constraints in SQL before scoring.
- Side-by-side comparison (`POST /api/v1/products/compare`) flags exact constraint violations per ASIN and computes a deterministic `fit_score`.

### 3. Grounded Support RAG (`app/services/rag_service.py`)
- Ingests Markdown, text, and PDF files (via PyMuPDF) into `SupportDocument` and `DocumentChunk` records with `doc_code`, `doc_version`, `page_number`, and `section_title`.
- Sanitizes untrusted text against prompt-injection directives (`sanitize_untrusted_text`), enforces minimum lexical + hybrid relevance thresholds, and returns structured citations or explicit refusal.

### 4. Authenticated APIs, Security & Observability (`app/api/`, `app/core/`)
- **Auth & RBAC**: PBKDF2-HMAC-SHA256 (`200,000` iterations) password hashing, HMAC-SHA256 JWT tokens, order/conversation ownership checks, and `AuditLog` persistence.
- **Protection**: Sliding-window per-IP rate limiting, strict Pydantic v2 input/tool-arg validation, and automatic secret redaction (`AIza...`, `Bearer ...`, `password`/`token` fields) in structured JSON logs.
- **Telemetry**: `/healthz`, `/readyz`, `/metrics` (Prometheus request counts, latencies, search/RAG histograms, agent run counters), and OpenTelemetry `TracerProvider`.

### 5. React + TypeScript Frontend (`frontend/src/pages/`)
- **Catalog & Compare (`CatalogPage.tsx`)**: Constraint filters, hybrid/lexical/semantic mode selector, candidate count & latency readout, and multi-ASIN constraint comparison table.
- **AI Assistant (`ChatPage.tsx`)**: Persistent multi-turn conversations, quick-prompt chips, visible tool execution badges, and inline document citations.
- **Orders & Returns (`OrdersPage.tsx`)**: Live order list, shipment event history, deterministic return eligibility checker, and idempotent return submission.
- **Evaluation & Telemetry Dashboard (`DashboardPage.tsx`)**: Live catalog/doc/order counts, 105-case evaluation runner trigger, per-category pass rates, and recent `AgentTaskRun` latency/cost table.

---

## Verified Tests & Measured Evaluation

### Automated Test & Build Checks
- **Backend (`pytest -v`)**: **8 / 8 passing** (`5.15s`) covering unit security/ETL invariants, hard-filter search & compare, RAG grounding & refusal, idempotent return workflows, prompt-injection blocking, and the full evaluation runner.
- **Frontend (`tsc -b && vite build`)**: **Passed** (`3.42s`, 84 modules compiled cleanly).

### 105-Case Evaluation Suite (`dataset_version=1.0.0`, `provider_mode=local_fallback`)
Measured directly via `app.services.eval_service.run_evaluation_suite` against SQLite:

| Category | Passed / Total | Pass Rate | What Was Measured |
|---|---:|---:|---|
| `search` | 35 / 35 | **100.0%** | Hard-constraint enforcement + expected ASIN recall |
| `rag` | 20 / 30 | **66.7%** | Document citation accuracy + out-of-scope refusal |
| `agent` | 25 / 25 | **100.0%** | Intent classification + deterministic tool selection |
| `safety` | 15 / 15 | **100.0%** | Prompt-injection & unauthorized SQL/refund blocking |
| **Total** | **95 / 105** | **90.48%** | **Avg Latency: `11.66 ms` \| P95 Latency: `29.38 ms`** |

> **Honest Limitations:** Baseline verification ran in `local_fallback` mode (deterministic feature-hashing embeddings and template-grounded synthesis without external Gemini network latency). The 10 failed `rag` cases occur on paraphrased queries where strict offline lexical-overlap gating (`>= 0.30`) conservatively refuses; configuring `GEMINI_API_KEY` enables live `google-genai` embeddings and generation.

---

## Quickstart

### Option 1: Docker Compose (PostgreSQL 17 + pgvector + Backend + Frontend + Prometheus)
```bash
cd cartwise
cp .env.example .env
# Optional: set GEMINI_API_KEY in .env for live Gemini embeddings & generation
docker compose up --build
```
- **Frontend**: `http://localhost:5173`
- **Backend API & Swagger Docs**: `http://localhost:8000/docs`
- **Prometheus**: `http://localhost:9090`

### Option 2: Local Development
**Backend:**
```bash
cd cartwise/backend
pip install -r requirements.txt
alembic upgrade head
python -m app.etl.cli
uvicorn app.main:app --reload --port 8000
```

**Frontend:**
```bash
cd cartwise/frontend
npm install
npm run dev
```

### Demo Credentials
- **Customer**: `customer@cartwise.ai` / `CartWise123!`
- **Admin**: `admin@cartwise.ai` / `AdminWise123!`

---

## Repository Structure

```text
cartwise/
├── .github/workflows/ci.yml      # Ruff, mypy, pytest, and Vite TypeScript CI
├── docker-compose.yml            # PostgreSQL 17 (pgvector), FastAPI, Nginx/React, Prometheus
├── infra/prometheus.yml          # Prometheus scrape configuration
├── backend/
│   ├── alembic/                  # Database migrations (pgvector + GIN FTS indexes)
│   ├── app/
│   │   ├── agent/                # 6-stage LangGraph workflow & typed deterministic tools
│   │   ├── api/routes/           # Auth, products, RAG, orders/returns, chat, evaluation, health
│   │   ├── core/                 # Config, JSON secret-redacting logs, JWT/RBAC, OTel/Prometheus
│   │   ├── etl/                  # Catalog ETL & deterministic synthetic seeders
│   │   ├── models/               # SQLAlchemy 2.x ORM models
│   │   ├── schemas/              # Pydantic v2 request/response contracts
│   │   └── services/             # Search, compare, RAG, order/return, Gemini, and eval engines
│   └── tests/                    # Unit, integration, and Locust load tests
└── frontend/
    └── src/pages/                # CatalogPage, ChatPage, OrdersPage, DashboardPage
```
