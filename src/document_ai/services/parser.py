"""Document parsing and provenance-preserving text chunking."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from docx import Document as DocxDocument
from pypdf import PdfReader


@dataclass
class ParsedDocument:
    """Result of parsing an uploaded file into indexed chunks."""

    page_count: int
    chunks: list[dict[str, Any]]


def parse_document(
    file_path: str | Path,
    file_type: str,
    chunk_words: int = 350,
    overlap_words: int = 50,
) -> ParsedDocument:
    """Extract text with provenance from PDF, DOCX, TXT, MD, or CSV files."""
    path = Path(file_path)
    ext = file_type.lower().lstrip(".")

    if ext == "pdf":
        segments, page_count = _extract_pdf(path)
    elif ext == "docx":
        segments, page_count = _extract_docx(path)
    elif ext in {"txt", "md", "markdown", "csv"}:
        segments, page_count = _extract_text(path, ext)
    else:
        raise ValueError(f"Unsupported file type: .{ext}")

    chunks: list[dict[str, Any]] = []
    chunk_index = 0
    for seg in segments:
        text = _normalize_whitespace(seg["text"])
        if not text:
            continue
        for piece in _split_words(text, chunk_words=chunk_words, overlap=overlap_words):
            chunks.append(
                {
                    "chunk_index": chunk_index,
                    "page_number": seg["page_number"],
                    "section_label": seg["section_label"],
                    "content": piece,
                }
            )
            chunk_index += 1

    if not chunks:
        raise ValueError("No readable text could be extracted from the uploaded file.")

    return ParsedDocument(page_count=page_count, chunks=chunks)


def _extract_pdf(path: Path) -> tuple[list[dict[str, Any]], int]:
    reader = PdfReader(str(path))
    segments: list[dict[str, Any]] = []
    for idx, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        if text.strip():
            segments.append(
                {
                    "page_number": idx,
                    "section_label": f"Page {idx}",
                    "text": text,
                }
            )
    return segments, max(1, len(reader.pages))


def _extract_docx(path: Path) -> tuple[list[dict[str, Any]], int]:
    doc = DocxDocument(str(path))
    segments: list[dict[str, Any]] = []
    current_heading = "Document"
    buffer: list[str] = []

    for para in doc.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        style_name = (para.style.name or "").lower() if para.style else ""
        if "heading" in style_name:
            if buffer:
                segments.append(
                    {
                        "page_number": len(segments) + 1,
                        "section_label": current_heading,
                        "text": "\n".join(buffer),
                    }
                )
                buffer = []
            current_heading = text[:100]
        else:
            buffer.append(text)

    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                buffer.append(" | ".join(cells))

    if buffer:
        segments.append(
            {
                "page_number": len(segments) + 1,
                "section_label": current_heading,
                "text": "\n".join(buffer),
            }
        )

    return segments, max(1, len(segments))


def _extract_text(path: Path, ext: str) -> tuple[list[dict[str, Any]], int]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    if ext in {"md", "markdown"}:
        segments = _split_markdown_sections(raw)
        return segments, max(1, len(segments))

    lines = raw.splitlines()
    segments: list[dict[str, Any]] = []
    lines_per_page = 60
    for start in range(0, len(lines), lines_per_page):
        end = min(len(lines), start + lines_per_page)
        block = "\n".join(lines[start:end]).strip()
        if block:
            segments.append(
                {
                    "page_number": (start // lines_per_page) + 1,
                    "section_label": f"Lines {start + 1}-{end}",
                    "text": block,
                }
            )
    return segments, max(1, len(segments))


def _split_markdown_sections(raw: str) -> list[dict[str, Any]]:
    segments: list[dict[str, Any]] = []
    current_heading = "Introduction"
    buffer: list[str] = []

    for line in raw.splitlines():
        heading_match = re.match(r"^(#{1,6})\s+(.+)$", line.strip())
        if heading_match:
            if buffer:
                text = "\n".join(buffer).strip()
                if text:
                    segments.append(
                        {
                            "page_number": len(segments) + 1,
                            "section_label": current_heading,
                            "text": text,
                        }
                    )
                buffer = []
            current_heading = heading_match.group(2).strip()[:100]
        else:
            buffer.append(line)

    if buffer:
        text = "\n".join(buffer).strip()
        if text:
            segments.append(
                {
                    "page_number": len(segments) + 1,
                    "section_label": current_heading,
                    "text": text,
                }
            )

    return segments


def _normalize_whitespace(text: str) -> str:
    return re.sub(r"[ \t]+", " ", re.sub(r"\n{3,}", "\n\n", text)).strip()


def _split_words(text: str, chunk_words: int, overlap: int) -> list[str]:
    words = text.split()
    if len(words) <= chunk_words:
        return [text]

    step = max(1, chunk_words - overlap)
    pieces: list[str] = []
    for start in range(0, len(words), step):
        end = min(len(words), start + chunk_words)
        pieces.append(" ".join(words[start:end]))
        if end >= len(words):
            break
    return pieces
