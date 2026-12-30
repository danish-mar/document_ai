"""BM25 lexical retriever with deterministic citation numbering."""

from __future__ import annotations

import re
from typing import Any

from rank_bm25 import BM25Okapi

TOKEN_RE = re.compile(r"[a-zA-Z0-9]+")


def tokenize(text: str) -> list[str]:
    """Lowercase alphanumeric tokenization for BM25 scoring."""
    return TOKEN_RE.findall(text.lower())


def retrieve_chunks(
    chunks: list[dict[str, Any]],
    query: str,
    top_k: int = 8,
) -> list[dict[str, Any]]:
    """Rank chunks with BM25 and return top-K chunks with 1-based citation IDs."""
    if not chunks:
        return []

    if len(chunks) <= top_k:
        return [_with_citation(chunk, idx) for idx, chunk in enumerate(chunks, start=1)]

    corpus = [tokenize(c["content"]) for c in chunks]
    query_tokens = tokenize(query)

    if not query_tokens or all(len(doc) == 0 for doc in corpus):
        selected = chunks[:top_k]
        return [_with_citation(chunk, idx) for idx, chunk in enumerate(selected, start=1)]

    bm25 = BM25Okapi(corpus)
    scores = bm25.get_scores(query_tokens)

    ranked_indices = sorted(
        range(len(chunks)),
        key=lambda i: (scores[i], -i),
        reverse=True,
    )[:top_k]

    # Preserve document reading order among the selected top-K chunks for coherent reading
    ranked_indices.sort()
    return [
        _with_citation(chunks[i], idx, score=float(scores[i]))
        for idx, i in enumerate(ranked_indices, start=1)
    ]


def _with_citation(
    chunk: dict[str, Any], citation_num: int, score: float = 0.0
) -> dict[str, Any]:
    return {
        "citation": citation_num,
        "chunk_id": chunk["id"],
        "doc_id": chunk["doc_id"],
        "filename": chunk["filename"],
        "chunk_index": chunk["chunk_index"],
        "page_number": chunk["page_number"],
        "section_label": chunk["section_label"],
        "content": chunk["content"],
        "score": round(score, 4),
    }
