"""Integration tests for Flask API routes."""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from document_ai import create_app


@pytest.fixture()
def client(tmp_path: Path):
    app = create_app(
        {
            "TESTING": True,
            "DATABASE_PATH": str(tmp_path / "test.db"),
            "UPLOAD_FOLDER": str(tmp_path / "uploads"),
            "XKIRO_API_KEY": "test-key-123456",
        }
    )
    with app.test_client() as c:
        yield c


def test_health_and_index(client) -> None:
    assert client.get("/health").get_json() == {"status": "ok"}
    res = client.get("/")
    assert res.status_code == 200
    assert b"Document AI" in res.data


def test_upload_list_chat_and_delete_document(client, monkeypatch) -> None:
    # Mock xKiro completion call
    monkeypatch.setattr(
        "document_ai.services.xkiro_client._call_chat_completions",
        lambda **kwargs: "The server runs on port 5000 [1].",
    )

    upload = client.post(
        "/api/documents/upload",
        data={"file": (io.BytesIO(b"# Server\nThe Flask server runs on port 5000.\n"), "server.md")},
        content_type="multipart/form-data",
    )
    assert upload.status_code == 201
    doc = upload.get_json()["document"]
    doc_id = doc["id"]
    assert doc["filename"] == "server.md"
    assert doc["chunk_count"] == 1

    # Chat in grounded document mode
    chat_res = client.post(
        "/api/chat",
        json={"mode": "document", "doc_id": doc_id, "question": "What port does it use?"},
    )
    assert chat_res.status_code == 200
    assistant_msg = chat_res.get_json()["assistant_message"]
    assert "[1]" in assistant_msg["content"]
    assert len(assistant_msg["citations"]) == 1
    assert assistant_msg["citations"][0]["cited"] is True

    # Delete document
    del_res = client.delete(f"/api/documents/{doc_id}")
    assert del_res.status_code == 200
    assert client.get("/api/documents").get_json()["documents"] == []


def test_general_ai_chat_mode(client, monkeypatch) -> None:
    monkeypatch.setattr(
        "document_ai.services.xkiro_client._call_chat_completions",
        lambda **kwargs: "Hello from xKiro General Chat!",
    )

    res = client.post(
        "/api/chat",
        json={"mode": "general", "question": "Say hello"},
    )
    assert res.status_code == 200
    assert res.get_json()["assistant_message"]["content"] == "Hello from xKiro General Chat!"

    hist = client.get("/api/chat/general/messages").get_json()["messages"]
    assert len(hist) == 2


def test_settings_update_and_masking(client) -> None:
    res = client.post(
        "/api/settings",
        json={"model_id": "qwen/qwen3.8-max:free", "top_k": 5, "temperature": 0.3},
    )
    assert res.status_code == 200
    settings = res.get_json()["settings"]
    assert settings["model_id"] == "qwen/qwen3.8-max:free"
    assert settings["top_k"] == 5
    assert settings["temperature"] == 0.3
    assert settings["has_api_key"] is True
    assert "_effective_api_key" not in settings


def test_live_xkiro_models_endpoint(client) -> None:
    res = client.get("/api/models?tier=free")
    assert res.status_code == 200
    data = res.get_json()
    assert data["total"] > 0
    assert all(m["access_tier"] == "free" for m in data["models"])


def test_streaming_chat_endpoint(client, monkeypatch) -> None:
    monkeypatch.setattr(
        "document_ai.services.xkiro_client.stream_chat_completions",
        lambda **kwargs: iter(["Hello ", "world!"]),
    )

    res = client.post(
        "/api/chat/stream",
        json={"mode": "general", "question": "Say hello"},
    )
    assert res.status_code == 200
    assert res.mimetype == "text/event-stream"
    body = res.data.decode("utf-8")
    assert "event: meta" in body
    assert "event: token" in body
    assert "event: done" in body
    assert "Hello world!" in body
