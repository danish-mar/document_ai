"""Tests for BM25 chunk retrieval and citation numbering."""

from document_ai.services.retriever import retrieve_chunks


def test_retrieve_ranks_relevant_chunk_first() -> None:
    chunks = [
        {
            "id": 1,
            "doc_id": 1,
            "filename": "guide.md",
            "chunk_index": 0,
            "page_number": 1,
            "section_label": "Intro",
            "content": "Welcome to the general overview of the platform.",
        },
        {
            "id": 2,
            "doc_id": 1,
            "filename": "guide.md",
            "chunk_index": 1,
            "page_number": 2,
            "section_label": "Pricing",
            "content": "The enterprise plan costs $49 per seat monthly.",
        },
        {
            "id": 3,
            "doc_id": 1,
            "filename": "guide.md",
            "chunk_index": 2,
            "page_number": 3,
            "section_label": "Support",
            "content": "Support hours are Monday through Friday.",
        },
    ]

    results = retrieve_chunks(chunks, "How much does the enterprise plan cost?", top_k=1)
    assert len(results) == 1
    assert results[0]["citation"] == 1
    assert results[0]["page_number"] == 2
    assert "$49" in results[0]["content"]
