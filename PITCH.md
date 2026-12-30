# Document AI — Company & Enterprise Pitch

## Executive Summary
Teams waste hours searching through PDFs, Word documents, specifications, and internal notes—while standard AI chatbots often hallucinate or give answers with no verifiable source.

**Document AI** solves this by combining **strictly cited document intelligence** with **real-time LLM chat** in a fast, lightweight web application. Every answer in Document Mode is grounded in uploaded files and backed by clickable `[1]`, `[2]` inline citations pointing to the exact document, page number, and source excerpt.

---

## Core Value Proposition

| Challenge | How Document AI Solves It |
| :--- | :--- |
| **AI Hallucinations** | Grounded prompting restricts Document Mode to retrieved source chunks and explicitly flags when a document lacks the answer. |
| **Zero Auditability** | Every factual claim carries clickable `[n]` citation pills linked to a **Sources & Citations** drawer showing filename, page/section, and verbatim excerpt. |
| **Vendor Lock-in** | Powered by the **xKiro** unified AI gateway (`https://api.xkiro.com/v1`), allowing instant switching across 140+ models directly from **Settings**. |
| **Slow UX** | Real-time **Server-Sent Events (SSE)** token streaming (`POST /api/chat/stream`) with full sanitized Markdown rendering. |
| **Heavy Infrastructure Costs** | Runs on a lean **Python 3.12 + Flask + SQLite (WAL)** stack managed with **Astral `uv`**, with local BM25 retrieval (zero external vector DB or embedding API costs). |

---

## Key Capabilities Built Today

1. **Dual-Mode Workspace**
   - **Document Chat (Single or Cross-Document):** Upload `.pdf`, `.docx`, `.txt`, `.md`, or `.csv` files; ask questions against one file or across all uploaded documents simultaneously.
   - **General AI Chat:** Direct LLM conversation with persisted history for drafting, brainstorming, and coding.
2. **Real-Time Streaming & Rich Markdown**
   - Token-by-token SSE streaming with GFM Markdown rendering (`marked` + `DOMPurify` XSS sanitization) for tables, code blocks, lists, and headings.
3. **Built-in Model Governance & Cost Visibility**
   - Live **Model Selector** in Settings (`GET /v1/models`) with search and tier filtering (`free`, `paid`, `premium`).
   - Account usage tracking (`GET /v1/usage`) and configurable `Top-K` retrieval and `Temperature` controls.
4. **Production-Ready Packaging**
   - Application factory (`create_app()`), `/health` liveness endpoint, Gunicorn WSGI entrypoint (`wsgi.py`), and `Dockerfile` + `docker-compose.yml`.

---

## Technical Architecture

- **Backend:** Python 3.12, Flask, Gunicorn, SQLite (WAL mode + foreign-key cascades)
- **Retrieval:** Provenance-preserving chunker (`pypdf`, `python-docx`) + deterministic `BM25Okapi` ranking (`rank-bm25`)
- **AI Gateway:** xKiro API (`GET /v1/models`, `GET /v1/usage`, `POST /v1/chat/completions` via official `openai` SDK)
- **Frontend:** Jinja2 templates, TailwindCSS (CDN), `marked`, `DOMPurify`, Vanilla JS SSE client
- **Dependency & Build Tooling:** Astral `uv` (`pyproject.toml` + `uv.lock`)

---

## Security & Operational Readiness
- **Key Isolation:** `XKIRO_API_KEY` is stored server-side (`.env` or SQLite settings) and masked in all API responses—never exposed in client-side JavaScript.
- **Upload Safety:** Extension allowlisting, `secure_filename` sanitization, UUID-prefixed storage, and configurable upload size limits (`MAX_UPLOAD_MB`).
- **XSS Protection:** All rendered Markdown passes through `DOMPurify` before DOM insertion.

---

## Enterprise Rollout Roadmap

1. **Phase 1 — Internal Pilot (Ready Now)**
   - Deploy via `docker compose up -d` behind internal VPN/reverse proxy for immediate team use on manuals, contracts, and technical docs.
2. **Phase 2 — Multi-Tenant & Auth**
   - Add SSO (OIDC/SAML), user/team workspaces, and role-based access control.
   - Migrate SQLite → PostgreSQL and local uploads → S3-compatible object storage.
3. **Phase 3 — Scale & Compliance**
   - Background worker queue for large/OCR PDF ingestion, optional hybrid semantic + BM25 search, and per-department token metering & audit logs.
