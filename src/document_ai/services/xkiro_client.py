"""Documented xKiro AI API client (OpenAI-compatible chat, models, and usage)."""

from __future__ import annotations

import re
import time
from collections.abc import Iterator
from typing import Any

import httpx
from openai import APIConnectionError, APIError, AuthenticationError, OpenAI, RateLimitError

DEFAULT_BASE_URL = "https://api.xkiro.com/v1"
MODELS_CACHE_TTL_SECONDS = 300

_models_cache: dict[str, Any] = {"expires_at": 0.0, "models": []}
CITATION_RE = re.compile(r"\[(\d+)\]")


class XKiroError(Exception):
    """Domain error for xKiro API failures."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def list_models(
    base_url: str = DEFAULT_BASE_URL,
    force_refresh: bool = False,
) -> list[dict[str, Any]]:
    """Fetch and normalize models from xKiro's public GET /v1/models endpoint."""
    now = time.monotonic()
    if not force_refresh and _models_cache["models"] and now < _models_cache["expires_at"]:
        return _models_cache["models"]

    url = f"{base_url.rstrip('/')}/models"
    try:
        resp = httpx.get(url, timeout=15.0)
        resp.raise_for_status()
        payload = resp.json()
    except httpx.HTTPError as exc:
        if _models_cache["models"]:
            return _models_cache["models"]
        raise XKiroError(f"Failed to fetch xKiro models: {exc}", status_code=502) from exc

    raw_models = payload.get("data", [])
    normalized = [_normalize_model(m) for m in raw_models if m.get("id")]
    normalized.sort(key=lambda m: (m["access_tier"] != "free", m["owned_by"], m["display_name"]))

    _models_cache["models"] = normalized
    _models_cache["expires_at"] = now + MODELS_CACHE_TTL_SECONDS
    return normalized


def _normalize_model(m: dict[str, Any]) -> dict[str, Any]:
    pricing = m.get("pricing") or {}
    return {
        "id": m["id"],
        "display_name": m.get("display_name") or m["id"],
        "owned_by": m.get("owned_by") or m["id"].split("/")[0],
        "modality": m.get("modality") or "chat",
        "access_tier": m.get("access_tier") or "paid",
        "context_length": m.get("context_length") or 0,
        "max_output_tokens": m.get("max_output_tokens") or 0,
        "pricing": {
            "input": pricing.get("input", 0),
            "output": pricing.get("output", 0),
            "currency": pricing.get("currency", "USD"),
        },
        "capabilities": m.get("capabilities") or {},
    }


def get_usage(api_key: str, base_url: str = DEFAULT_BASE_URL) -> dict[str, Any]:
    """Query GET /v1/usage using the user's Bearer token."""
    if not api_key:
        raise XKiroError("XKIRO_API_KEY is not configured.", status_code=400)

    url = f"{base_url.rstrip('/')}/usage"
    try:
        resp = httpx.get(
            url,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=15.0,
        )
        if resp.status_code == 401:
            raise XKiroError("Invalid xKiro API key.", status_code=401)
        resp.raise_for_status()
        return resp.json()
    except XKiroError:
        raise
    except httpx.HTTPError as exc:
        raise XKiroError(f"Failed to fetch xKiro usage: {exc}", status_code=502) from exc


def chat_with_citations(
    api_key: str,
    model: str,
    chunks: list[dict[str, Any]],
    history: list[dict[str, Any]],
    question: str,
    temperature: float = 0.2,
    base_url: str = DEFAULT_BASE_URL,
) -> tuple[str, list[dict[str, Any]]]:
    """Send a grounded document Q&A request and return (answer, citations)."""
    if not chunks:
        return (
            "No document content is available to answer this question. Please upload a document first.",
            [],
        )

    context_blocks = []
    for c in chunks:
        header = (
            f"[{c['citation']}] File: {c['filename']} | "
            f"Page {c['page_number']} ({c['section_label']})"
        )
        context_blocks.append(f"{header}\n{c['content']}")
    joined_context = "\n\n---\n\n".join(context_blocks)

    system_prompt = (
        "You are Document AI, a precise research assistant. "
        "Answer the user's question using ONLY the numbered source excerpts provided below.\n"
        "STRICT CITATION RULES:\n"
        "1. Every factual claim, number, quote, or conclusion MUST include an inline citation like [1] or [1][2] matching the source number.\n"
        "2. Do NOT use outside knowledge or extrapolate beyond the sources.\n"
        "3. If the provided sources do not contain the answer, clearly state: "
        "\"The uploaded document(s) do not contain enough information to answer this.\"\n"
        "4. Be concise, structured, and accurate.\n\n"
        f"SOURCES:\n{joined_context}"
    )

    messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
    for msg in history[-8:]:
        if msg.get("role") in {"user", "assistant"}:
            messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": question})

    answer = _call_chat_completions(
        api_key=api_key,
        model=model,
        messages=messages,
        temperature=temperature,
        base_url=base_url,
    )

    cited_nums = {int(m) for m in CITATION_RE.findall(answer)}
    citations = []
    for c in chunks:
        citations.append(
            {
                "citation": c["citation"],
                "doc_id": c["doc_id"],
                "filename": c["filename"],
                "page_number": c["page_number"],
                "section_label": c["section_label"],
                "excerpt": c["content"],
                "cited": c["citation"] in cited_nums,
            }
        )
    return answer, citations


def chat_general(
    api_key: str,
    model: str,
    history: list[dict[str, Any]],
    question: str,
    temperature: float = 0.5,
    base_url: str = DEFAULT_BASE_URL,
) -> str:
    """Send a direct LLM chat request in General AI Chat mode."""
    system_prompt = (
        "You are Document AI's general assistant powered by xKiro. "
        "Provide clear, accurate, helpful responses using markdown formatting when useful."
    )
    messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
    for msg in history[-12:]:
        if msg.get("role") in {"user", "assistant"}:
            messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": question})

    return _call_chat_completions(
        api_key=api_key,
        model=model,
        messages=messages,
        temperature=temperature,
        base_url=base_url,
    )


def prepare_citation_prompt(
    chunks: list[dict[str, Any]],
    history: list[dict[str, Any]],
    question: str,
) -> tuple[list[dict[str, str]], list[dict[str, Any]]]:
    """Build grounded prompt messages and initial citation metadata."""
    context_blocks = []
    for c in chunks:
        header = (
            f"[{c['citation']}] File: {c['filename']} | "
            f"Page {c['page_number']} ({c['section_label']})"
        )
        context_blocks.append(f"{header}\n{c['content']}")
    joined_context = "\n\n---\n\n".join(context_blocks)

    system_prompt = (
        "You are Document AI, a precise research assistant. "
        "Answer the user's question using ONLY the numbered source excerpts provided below.\n"
        "STRICT CITATION RULES:\n"
        "1. Every factual claim, number, quote, or conclusion MUST include an inline citation like [1] or [1][2] matching the source number.\n"
        "2. Do NOT use outside knowledge or extrapolate beyond the sources.\n"
        "3. If the provided sources do not contain the answer, clearly state: "
        "\"The uploaded document(s) do not contain enough information to answer this.\"\n"
        "4. Be concise, structured, and accurate.\n\n"
        f"SOURCES:\n{joined_context}"
    )

    messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
    for msg in history[-8:]:
        if msg.get("role") in {"user", "assistant"}:
            messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": question})

    citations = [
        {
            "citation": c["citation"],
            "doc_id": c["doc_id"],
            "filename": c["filename"],
            "page_number": c["page_number"],
            "section_label": c["section_label"],
            "excerpt": c["content"],
            "cited": False,
        }
        for c in chunks
    ]
    return messages, citations


def mark_cited_sources(answer: str, citations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Mark which retrieved sources were explicitly cited in the final answer."""
    cited_nums = {int(m) for m in CITATION_RE.findall(answer)}
    return [{**c, "cited": c["citation"] in cited_nums} for c in citations]


def prepare_general_prompt(
    history: list[dict[str, Any]],
    question: str,
) -> list[dict[str, str]]:
    """Build General AI Chat prompt messages."""
    system_prompt = (
        "You are Document AI's general assistant powered by xKiro. "
        "Provide clear, accurate, helpful responses using markdown formatting when useful."
    )
    messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
    for msg in history[-12:]:
        if msg.get("role") in {"user", "assistant"}:
            messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": question})
    return messages


def stream_chat_completions(
    api_key: str,
    model: str,
    messages: list[dict[str, str]],
    temperature: float,
    base_url: str = DEFAULT_BASE_URL,
) -> Iterator[str]:
    """Stream text deltas from xKiro POST /v1/chat/completions."""
    if not api_key:
        raise XKiroError(
            "XKIRO_API_KEY is not set. Add it in Settings or your .env file.",
            status_code=400,
        )

    client = OpenAI(api_key=api_key, base_url=base_url, timeout=60.0)
    try:
        stream = client.chat.completions.create(
            model=model,
            messages=messages,  # type: ignore[arg-type]
            temperature=temperature,
            stream=True,
        )
        for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta.content
            if delta:
                yield delta
    except AuthenticationError as exc:
        raise XKiroError("xKiro rejected the API key (401 Unauthorized).", status_code=401) from exc
    except RateLimitError as exc:
        raise XKiroError("xKiro rate limit reached (429). Try again shortly.", status_code=429) from exc
    except APIConnectionError as exc:
        raise XKiroError(f"Could not connect to xKiro API: {exc}", status_code=502) from exc
    except APIError as exc:
        raise XKiroError(f"xKiro API error: {exc}", status_code=502) from exc


def _call_chat_completions(
    api_key: str,
    model: str,
    messages: list[dict[str, str]],
    temperature: float,
    base_url: str,
) -> str:
    if not api_key:
        raise XKiroError(
            "XKIRO_API_KEY is not set. Add it in Settings or your .env file.",
            status_code=400,
        )

    client = OpenAI(api_key=api_key, base_url=base_url, timeout=60.0)
    try:
        response = client.chat.completions.create(
            model=model,
            messages=messages,  # type: ignore[arg-type]
            temperature=temperature,
        )
    except AuthenticationError as exc:
        raise XKiroError("xKiro rejected the API key (401 Unauthorized).", status_code=401) from exc
    except RateLimitError as exc:
        raise XKiroError("xKiro rate limit reached (429). Try again shortly.", status_code=429) from exc
    except APIConnectionError as exc:
        raise XKiroError(f"Could not connect to xKiro API: {exc}", status_code=502) from exc
    except APIError as exc:
        raise XKiroError(f"xKiro API error: {exc}", status_code=502) from exc

    content = response.choices[0].message.content if response.choices else ""
    if not content:
        raise XKiroError("xKiro returned an empty response.", status_code=502)
    return content.strip()
