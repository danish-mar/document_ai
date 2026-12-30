"""Flask routes for Document AI pages and REST API."""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from flask import Blueprint, Response, current_app, jsonify, render_template, request, stream_with_context
from werkzeug.utils import secure_filename

from document_ai import db
from document_ai.services import parser, retriever, xkiro_client
from document_ai.services.xkiro_client import XKiroError

bp = Blueprint("main", __name__)


def _load_wal_theme() -> dict[str, str]:
    """Load current wallpaper color palette from pywal cache with warm plum fallback."""
    fallback = {
        "bg": "#291e25",
        "fg": "#ece4e0",
        "muted": "#a59f9c",
        "accent": "#B2B0D8",
        "accent2": "#D6B4CD",
        "gold": "#EBD5AD",
    }
    wal_path = Path.home() / ".cache" / "wal" / "colors.json"
    if not wal_path.exists():
        return fallback
    try:
        data = json.loads(wal_path.read_text(encoding="utf-8"))
        special = data.get("special", {})
        colors = data.get("colors", {})
        return {
            "bg": special.get("background") or fallback["bg"],
            "fg": special.get("foreground") or fallback["fg"],
            "muted": colors.get("color8") or fallback["muted"],
            "accent": colors.get("color5") or fallback["accent"],
            "accent2": colors.get("color6") or fallback["accent2"],
            "gold": colors.get("color4") or fallback["gold"],
        }
    except Exception:
        return fallback


@bp.get("/")
def index() -> str:
    """Render the main Document AI workspace."""
    return render_template("index.html", theme=_load_wal_theme())


@bp.get("/health")
def health() -> tuple[Any, int]:
    """Liveness/readiness endpoint for production deployments."""
    return jsonify({"status": "ok"}), 200


@bp.get("/api/documents")
def list_documents() -> tuple[Any, int]:
    """Return all uploaded documents."""
    return jsonify({"documents": db.list_documents()}), 200


@bp.post("/api/documents/upload")
def upload_document() -> tuple[Any, int]:
    """Upload, validate, parse, and index a document."""
    if "file" not in request.files:
        return jsonify({"error": "No file part in request."}), 400

    file = request.files["file"]
    if not file.filename:
        return jsonify({"error": "No file selected."}), 400

    safe_name = secure_filename(file.filename)
    if "." not in safe_name:
        return jsonify({"error": "File must have an extension."}), 400

    ext = safe_name.rsplit(".", 1)[1].lower()
    allowed = current_app.config["ALLOWED_EXTENSIONS"]
    if ext not in allowed:
        return (
            jsonify(
                {
                    "error": f"Unsupported file type '.{ext}'. Allowed: {', '.join(sorted(allowed))}"
                }
            ),
            400,
        )

    upload_dir = Path(current_app.config["UPLOAD_FOLDER"])
    upload_dir.mkdir(parents=True, exist_ok=True)
    stored_path = upload_dir / f"{uuid.uuid4().hex}_{safe_name}"
    file.save(str(stored_path))

    try:
        parsed = parser.parse_document(stored_path, ext)
        doc = db.create_document(
            filename=safe_name,
            stored_path=str(stored_path),
            file_type=ext,
            file_size_bytes=stored_path.stat().st_size,
            page_count=parsed.page_count,
            chunks=parsed.chunks,
        )
    except ValueError as exc:
        stored_path.unlink(missing_ok=True)
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        stored_path.unlink(missing_ok=True)
        current_app.logger.exception("Failed to parse uploaded document")
        return jsonify({"error": f"Failed to parse document: {exc}"}), 500

    return jsonify({"document": doc}), 201


@bp.delete("/api/documents/<int:doc_id>")
def remove_document(doc_id: int) -> tuple[Any, int]:
    """Delete a document, its chunks, chat history, and stored file."""
    stored_path = db.delete_document(doc_id)
    if stored_path is None:
        return jsonify({"error": "Document not found."}), 404
    Path(stored_path).unlink(missing_ok=True)
    return jsonify({"deleted": doc_id}), 200


@bp.get("/api/documents/<int:doc_id>/messages")
def get_document_messages(doc_id: int) -> tuple[Any, int]:
    """Fetch chat history for a document (doc_id=0 maps to all_docs)."""
    if doc_id == 0:
        return jsonify({"messages": db.list_messages("all_docs", None)}), 200
    if not db.get_document(doc_id):
        return jsonify({"error": "Document not found."}), 404
    return jsonify({"messages": db.list_messages("document", doc_id)}), 200


@bp.delete("/api/documents/<int:doc_id>/messages")
def clear_document_messages(doc_id: int) -> tuple[Any, int]:
    """Clear chat history for a document (doc_id=0 maps to all_docs)."""
    if doc_id == 0:
        db.clear_messages("all_docs", None)
    else:
        db.clear_messages("document", doc_id)
    return jsonify({"cleared": True}), 200


@bp.get("/api/chat/general/messages")
def get_general_messages() -> tuple[Any, int]:
    """Fetch General AI Chat history."""
    return jsonify({"messages": db.list_messages("general", None)}), 200


@bp.delete("/api/chat/general/messages")
def clear_general_messages() -> tuple[Any, int]:
    """Clear General AI Chat history."""
    db.clear_messages("general", None)
    return jsonify({"cleared": True}), 200


@bp.post("/api/chat")
def chat() -> tuple[Any, int]:
    """Handle both Grounded Document Chat (with citations) and General AI Chat."""
    payload = request.get_json(silent=True) or {}
    question = (payload.get("question") or "").strip()
    mode = payload.get("mode") or "document"
    doc_id = payload.get("doc_id")

    if not question:
        return jsonify({"error": "Question cannot be empty."}), 400
    if mode not in {"document", "all_docs", "general"}:
        return jsonify({"error": f"Invalid chat mode: {mode}"}), 400

    settings = db.get_settings()
    api_key = settings["_effective_api_key"]
    model_id = settings["model_id"]
    top_k = settings["top_k"]
    temperature = settings["temperature"]
    base_url = current_app.config["XKIRO_BASE_URL"]

    try:
        if mode == "general":
            history = db.list_messages("general", None)
            answer = xkiro_client.chat_general(
                api_key=api_key,
                model=model_id,
                history=history,
                question=question,
                temperature=max(temperature, 0.4),
                base_url=base_url,
            )
            user_msg = db.add_message("general", None, "user", question)
            assistant_msg = db.add_message(
                "general", None, "assistant", answer, citations=[], model_used=model_id
            )
            return jsonify({"user_message": user_msg, "assistant_message": assistant_msg}), 200

        # Grounded Document / All-Documents Chat
        target_doc_id: int | None = None
        if mode == "document":
            if doc_id is None:
                return jsonify({"error": "doc_id is required for document mode."}), 400
            target_doc_id = int(doc_id)
            if not db.get_document(target_doc_id):
                return jsonify({"error": "Selected document not found."}), 404

        chunks = db.get_chunks(target_doc_id)
        if not chunks:
            return jsonify({"error": "No indexed document chunks found. Upload a document first."}), 400

        retrieved = retriever.retrieve_chunks(chunks, question, top_k=top_k)
        history = db.list_messages(mode, target_doc_id)
        answer, citations = xkiro_client.chat_with_citations(
            api_key=api_key,
            model=model_id,
            chunks=retrieved,
            history=history,
            question=question,
            temperature=temperature,
            base_url=base_url,
        )

        user_msg = db.add_message(mode, target_doc_id, "user", question)
        assistant_msg = db.add_message(
            mode,
            target_doc_id,
            "assistant",
            answer,
            citations=citations,
            model_used=model_id,
        )
        return jsonify({"user_message": user_msg, "assistant_message": assistant_msg}), 200

    except XKiroError as exc:
        return jsonify({"error": exc.message}), exc.status_code


@bp.get("/api/models")
def get_models() -> tuple[Any, int]:
    """Return xKiro models from GET /v1/models with optional tier/search filters."""
    force_refresh = request.args.get("refresh") == "1"
    tier = (request.args.get("tier") or "").strip().lower()
    query = (request.args.get("q") or "").strip().lower()

    try:
        models = xkiro_client.list_models(
            base_url=current_app.config["XKIRO_BASE_URL"],
            force_refresh=force_refresh,
        )
    except XKiroError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    if tier and tier != "all":
        models = [m for m in models if m.get("access_tier", "").lower() == tier]
    if query:
        models = [
            m
            for m in models
            if query in m["id"].lower()
            or query in m["display_name"].lower()
            or query in m["owned_by"].lower()
        ]

    return jsonify({"models": models, "total": len(models)}), 200


@bp.get("/api/settings")
def read_settings() -> tuple[Any, int]:
    """Return current application settings (API key masked)."""
    s = db.get_settings()
    s.pop("_effective_api_key", None)
    return jsonify({"settings": s}), 200


@bp.post("/api/settings")
def save_settings() -> tuple[Any, int]:
    """Update model selection, retrieval parameters, or API key."""
    payload = request.get_json(silent=True) or {}
    updates: dict[str, Any] = {}

    if "model_id" in payload and str(payload["model_id"]).strip():
        updates["model_id"] = str(payload["model_id"]).strip()

    if "top_k" in payload:
        try:
            top_k = int(payload["top_k"])
            updates["top_k"] = max(1, min(20, top_k))
        except (TypeError, ValueError):
            return jsonify({"error": "top_k must be an integer between 1 and 20."}), 400

    if "temperature" in payload:
        try:
            temp = float(payload["temperature"])
            updates["temperature"] = round(max(0.0, min(1.5, temp)), 2)
        except (TypeError, ValueError):
            return jsonify({"error": "temperature must be a number between 0.0 and 1.5."}), 400

    if "api_key" in payload:
        # Allow clearing if explicitly empty string, or updating if non-empty
        updates["api_key"] = str(payload["api_key"]).strip()

    db.update_settings(updates)
    s = db.get_settings()
    s.pop("_effective_api_key", None)
    return jsonify({"settings": s}), 200


@bp.get("/api/usage")
def read_usage() -> tuple[Any, int]:
    """Return xKiro account usage via GET /v1/usage."""
    settings = db.get_settings()
    try:
        usage = xkiro_client.get_usage(
            api_key=settings["_effective_api_key"],
            base_url=current_app.config["XKIRO_BASE_URL"],
        )
        return jsonify({"usage": usage}), 200
    except XKiroError as exc:
        return jsonify({"error": exc.message}), exc.status_code



def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@bp.post("/api/chat/stream")
def chat_stream() -> Any:
    """Stream tokens over Server-Sent Events for both Document and General Chat."""
    payload = request.get_json(silent=True) or {}
    question = (payload.get("question") or "").strip()
    mode = payload.get("mode") or "document"
    doc_id = payload.get("doc_id")

    if not question:
        return jsonify({"error": "Question cannot be empty."}), 400
    if mode not in {"document", "all_docs", "general"}:
        return jsonify({"error": f"Invalid chat mode: {mode}"}), 400

    settings = db.get_settings()
    api_key = settings["_effective_api_key"]
    model_id = settings["model_id"]
    top_k = settings["top_k"]
    temperature = settings["temperature"]
    base_url = current_app.config["XKIRO_BASE_URL"]

    target_doc_id: int | None = None
    citations: list[dict[str, Any]] = []

    if mode == "general":
        history = db.list_messages("general", None)
        messages = xkiro_client.prepare_general_prompt(history, question)
        req_temp = max(temperature, 0.4)
    else:
        if mode == "document":
            if doc_id is None:
                return jsonify({"error": "doc_id is required for document mode."}), 400
            target_doc_id = int(doc_id)
            if not db.get_document(target_doc_id):
                return jsonify({"error": "Selected document not found."}), 404

        chunks = db.get_chunks(target_doc_id)
        if not chunks:
            return jsonify({"error": "No indexed document chunks found. Upload a document first."}), 400

        retrieved = retriever.retrieve_chunks(chunks, question, top_k=top_k)
        history = db.list_messages(mode, target_doc_id)
        messages, citations = xkiro_client.prepare_citation_prompt(retrieved, history, question)
        req_temp = temperature

    def generate() -> Iterator[str]:
        yield _sse("meta", {"model_used": model_id, "citations": citations})
        parts: list[str] = []
        try:
            for delta in xkiro_client.stream_chat_completions(
                api_key=api_key,
                model=model_id,
                messages=messages,
                temperature=req_temp,
                base_url=base_url,
            ):
                parts.append(delta)
                yield _sse("token", {"delta": delta})

            full_answer = "".join(parts).strip()
            if not full_answer:
                yield _sse("error", {"error": "xKiro returned an empty response."})
                return

            final_citations = (
                xkiro_client.mark_cited_sources(full_answer, citations)
                if mode != "general"
                else []
            )
            user_msg = db.add_message(mode, target_doc_id, "user", question)
            assistant_msg = db.add_message(
                mode,
                target_doc_id,
                "assistant",
                full_answer,
                citations=final_citations,
                model_used=model_id,
            )
            yield _sse(
                "done",
                {"user_message": user_msg, "assistant_message": assistant_msg},
            )
        except XKiroError as exc:
            yield _sse("error", {"error": exc.message})

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
