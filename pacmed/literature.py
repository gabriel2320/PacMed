from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata


@dataclass(frozen=True)
class LiteratureChunk:
    chunk_index: int
    section_title: str | None
    text_original: str
    text_es: str | None = None
    token_estimate: int = 0
    source_page_start: int | None = None
    source_page_end: int | None = None


HEADING_RE = re.compile(
    r"(?im)^\s*((?:chapter|capitulo|section|seccion)\s+\d+[^\n]{0,120}|"
    r"[A-Z][A-Z0-9 ,;:\-]{8,120})\s*$"
)


def chunk_literature(text: str, max_chars: int = 12000, min_chars: int = 2500) -> list[LiteratureChunk]:
    chunks: list[LiteratureChunk] = []
    current_title: str | None = None
    current_parts: list[str] = []
    current_len = 0

    for line in text.splitlines():
        heading = _heading_from_line(line)
        if heading and current_parts and current_len >= min_chars:
            _flush(chunks, current_title, current_parts)
            current_parts = []
            current_len = 0
            current_title = heading
            continue
        if heading and not current_parts:
            current_title = heading
            continue
        if not line.strip():
            continue
        current_parts.append(line)
        current_len += len(line) + 1
        if current_len >= max_chars:
            _flush(chunks, current_title, current_parts)
            current_parts = []
            current_len = 0

    if current_parts:
        _flush(chunks, current_title, current_parts)
    return chunks


def _heading_from_line(line: str) -> str | None:
    stripped = line.strip()
    if len(stripped) < 6 or len(stripped) > 140:
        return None
    match = HEADING_RE.match(_normalize(stripped))
    if not match:
        return None
    return " ".join(stripped.split())


def _flush(chunks: list[LiteratureChunk], title: str | None, parts: list[str]) -> None:
    text = "\n".join(parts).strip()
    if not text:
        return
    chunks.append(
        LiteratureChunk(
            chunk_index=len(chunks),
            section_title=title,
            text_original=text,
            token_estimate=max(1, len(text) // 4),
        )
    )


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))
