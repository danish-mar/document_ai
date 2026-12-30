"""Tests for document parsing and chunking."""

from pathlib import Path

import pytest

from document_ai.services.parser import parse_document


def test_parse_markdown_preserves_sections(tmp_path: Path) -> None:
    md_file = tmp_path / "notes.md"
    md_file.write_text(
        "# Overview\nDocument AI indexes files.\n\n# Security\nAPI keys stay server-side.\n",
        encoding="utf-8",
    )

    parsed = parse_document(md_file, "md")
    assert parsed.page_count == 2
    assert len(parsed.chunks) == 2
    assert parsed.chunks[0]["section_label"] == "Overview"
    assert "Document AI indexes files." in parsed.chunks[0]["content"]
    assert parsed.chunks[1]["section_label"] == "Security"


def test_parse_txt_splits_long_content(tmp_path: Path) -> None:
    txt_file = tmp_path / "long.txt"
    words = " ".join(f"word{i}" for i in range(800))
    txt_file.write_text(words, encoding="utf-8")

    parsed = parse_document(txt_file, "txt", chunk_words=300, overlap_words=50)
    assert len(parsed.chunks) >= 3
    assert parsed.chunks[0]["chunk_index"] == 0
    assert parsed.chunks[1]["chunk_index"] == 1


def test_parse_empty_file_raises(tmp_path: Path) -> None:
    empty_file = tmp_path / "empty.txt"
    empty_file.write_text("   \n\n  ", encoding="utf-8")

    with pytest.raises(ValueError, match="No readable text"):
        parse_document(empty_file, "txt")
