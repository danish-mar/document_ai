# Document AI — Cited Document & Streaming LLM Chat

**Document AI** is a lightweight, production-ready web application built with **Astral `uv`**, **Python 3.12**, **Flask** (REST API + Jinja2 templates), **TailwindCSS (CDN)**, and the **xKiro AI API** (`https://api.xkiro.com/v1`).

It combines two workflows in one clean workspace:
1. **Cited Document Chat (`document` / `all_docs`):** Upload `.pdf`, `.docx`, `.txt`, `.md`, or `.csv` files, ask questions, and receive grounded answers where every factual claim is backed by clickable inline `[1]`, `[2]` citations linked to exact page/section excerpts in the slide-over **Sources & Citations** drawer.
2. **General AI Chat (`general`):** Direct LLM conversation powered by your selected xKiro model with persisted history.

---

## Features

- **Real-Time Token Streaming (SSE):** Live responses via `POST /api/chat/stream` using Server-Sent Events.
- **Rich Markdown Rendering:** GitHub-Flavored Markdown (`marked`) sanitized with `DOMPurify` (tables, headings, lists, blockquotes, fenced code blocks) while keeping `[1]`, `[2]` citation pills clickable.
- **Live Model Selector (Settings):** Browse and filter xKiro's live `GET /v1/models` catalog by search query and access tier (`free`, `paid`, `premium`), check usage (`GET /v1/usage`), and tune `Top-K` chunks and `Temperature`.
- **Automatic Wallpaper Theme Sync:** Reads `~/.cache/wal/colors.json` (pywal) on page load with a warm plum fallback palette so the UI matches your desktop theme automatically.
- **Zero Vector DB Required:** Provenance-preserving chunker (`pypdf`, `python-docx`) paired with deterministic local **BM25 (`rank-bm25`)** ranking.
- **Production Packaging:** Flask app factory (`create_app()`), `/health` endpoint, Gunicorn WSGI entrypoint (`wsgi.py`), `Dockerfile`, and `docker-compose.yml`.

---

## Project Structure

```text
document_ai/
├── pyproject.toml                   # Astral uv project & dependencies
├── uv.lock                          # Reproducible lockfile
├── .env.example                     # Environment variable template
├── .gitignore                       # Ignores .env, .venv, DB, uploads, caches
├── wsgi.py                          # Production Gunicorn WSGI entrypoint
├── run.py                           # Local development runner
├── Dockerfile & docker-compose.yml  # Containerized deployment
├── PITCH.md & PITCH.docx            # Company / enterprise pitch deck docs
├── src/document_ai/
│   ├── __init__.py                  # Flask create_app() factory & CLI main()
│   ├── config.py                    # Env-driven config (.env overrides shell)
│   ├── db.py                        # SQLite (WAL mode, FK cascades) repository
│   ├── routes.py                    # Pages, /health, REST API, SSE /api/chat/stream
│   ├── services/
│   │   ├── parser.py                # PDF, DOCX, TXT, MD, CSV parser + chunker
│   │   ├── retriever.py             # BM25 lexical retriever with [1..K] IDs
│   │   └── xkiro_client.py          # xKiro /v1/models, /v1/usage, chat & stream
│   ├── templates/                   # Jinja2 + TailwindCSS CDN UI
│   └── static/app.js                # SSE client, citation drawer, settings modal
└── tests/                           # Automated pytest suite
```

---

## Setup & Local Development (with Astral `uv`)

### Prerequisites
- Python **3.12+**
- [Astral `uv`](https://docs.astral.sh/uv/) (`curl -LsSf https://astral.sh/uv/install.sh | sh`)
- An **xKiro API key** from [xkiro.com](https://xkiro.com)

### 1. Clone the repository
```bash
git clone https://github.com/danish-mar/document_ai.git
cd document_ai
```

### 2. Configure environment variables
```bash
cp .env.example .env
```
Edit `.env` and add your `XKIRO_API_KEY`:
```env
XKIRO_API_KEY=your-xkiro-api-key-here
XKIRO_BASE_URL=https://api.xkiro.com/v1
XKIRO_DEFAULT_MODEL=cohere/aya-expanse-32b
FLASK_SECRET_KEY=change-me-in-production
FLASK_ENV=development
PORT=5000
```
> **Note:** `config.py` loads `.env` with `override=True`, so values in `.env` take precedence over stale shell variables. You can also enter or update your API key directly in the **Settings** modal inside the app.
> Free-tier accounts work out of the box with `cohere/aya-expanse-32b` (some `:free` models like `minimax/minimax-m3.1-flash-free` require an active xKiro subscription plan).

### 3. Install dependencies & run
```bash
uv sync
uv run python run.py
```
Open **http://127.0.0.1:5000** in your browser.

### 4. Run tests
```bash
uv run pytest -v
```

---

## REST API Reference

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Main workspace UI (themed from pywal if available) |
| `GET` | `/health` | Health check (`{"status": "ok"}`) |
| `GET` | `/api/documents` | List uploaded documents |
| `POST` | `/api/documents/upload` | Upload & index a document (`multipart/form-data` `file`) |
| `DELETE` | `/api/documents/<doc_id>` | Delete document, chunks, messages, and file |
| `GET/DELETE` | `/api/documents/<doc_id>/messages` | Fetch or clear chat history (`doc_id=0` = All Documents) |
| `GET/DELETE` | `/api/chat/general/messages` | Fetch or clear General AI Chat history |
| `POST` | `/api/chat` | Non-streaming chat (`mode`: `general`, `document`, `all_docs`) |
| `POST` | `/api/chat/stream` | SSE token-streaming chat (`meta`, `token`, `done`, `error`) |
| `GET` | `/api/models` | List/filter xKiro models (`?tier=free&q=qwen&refresh=1`) |
| `GET/POST` | `/api/settings` | Read (masked key) or update `model_id`, `top_k`, `temperature`, `api_key` |
| `GET` | `/api/usage` | Query xKiro account usage (`GET /v1/usage`) |

---

## Production Deployment

### Gunicorn
```bash
export FLASK_ENV=production
export FLASK_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
uv run gunicorn --bind 0.0.0.0:5000 --workers 2 --threads 4 --timeout 120 wsgi:app
```

### Docker Compose
```bash
cp .env.example .env
# Edit .env with your XKIRO_API_KEY and FLASK_SECRET_KEY
docker compose up -d --build
```

---

## Security Notes
- `.env`, `instance/`, and `uploads/` are gitignored—never commit API keys or user documents.
- `XKIRO_API_KEY` stays server-side and is masked in `/api/settings` responses.
- All Markdown rendered in the browser is sanitized with `DOMPurify`.
