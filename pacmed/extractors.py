from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import mimetypes
import os

from .config import ExtractionConfig


TEXT_EXTENSIONS = {
    ".txt",
    ".md",
    ".csv",
    ".tsv",
    ".json",
    ".xml",
    ".html",
    ".htm",
    ".log",
}

SUPPORTED_EXTENSIONS = TEXT_EXTENSIONS | {".pdf", ".docx", ".pptx"}
SKIPPED_DIR_NAMES = {".git", ".venv", "__pycache__", "build", "dist", "release"}
TEMP_FILE_PREFIXES = ("~$",)


@dataclass(frozen=True)
class ExtractedDocument:
    status: str
    text: str = ""
    page_count: int | None = None
    mime_type: str | None = None
    metadata: dict[str, object] = field(default_factory=dict)
    reason: str | None = None

    @property
    def extracted_chars(self) -> int:
        return len(self.text)


def extract_file(path: Path, config: ExtractionConfig) -> ExtractedDocument:
    ext = path.suffix.lower()
    mime_type, _ = mimetypes.guess_type(str(path))
    size_bytes = path.stat().st_size
    if size_bytes > config.max_file_mb * 1024 * 1024:
        return ExtractedDocument(
            status="skipped_too_large",
            mime_type=mime_type,
            reason=f"file exceeds {config.max_file_mb} MB",
        )
    if ext in TEXT_EXTENSIONS:
        return _extract_text_file(path, mime_type, config)
    if ext == ".pdf":
        return _extract_pdf(path, config, mime_type)
    if ext == ".docx":
        return _extract_docx(path, mime_type, config)
    if ext == ".pptx":
        return _extract_pptx(path, mime_type, config)
    return ExtractedDocument(status="skipped_unsupported", mime_type=mime_type, reason=f"unsupported extension {ext}")


def _extract_text_file(path: Path, mime_type: str | None, config: ExtractionConfig) -> ExtractedDocument:
    for encoding in ("utf-8", "utf-16", "latin-1"):
        try:
            with path.open("r", encoding=encoding, errors="strict") as fh:
                text = fh.read(config.max_text_chars + 1)
            text, truncated = _cap_text(text, config.max_text_chars)
            return ExtractedDocument(
                status="extracted",
                text=text,
                mime_type=mime_type,
                metadata={"encoding": encoding, "truncated": truncated},
            )
        except UnicodeError:
            continue
    with path.open("r", encoding="utf-8", errors="ignore") as fh:
        text = fh.read(config.max_text_chars + 1)
    text, truncated = _cap_text(text, config.max_text_chars)
    return ExtractedDocument(
        status="extracted",
        text=text,
        mime_type=mime_type,
        metadata={"encoding": "utf-8-ignore", "truncated": truncated},
    )


def _load_pymupdf():
    try:
        import pymupdf  # type: ignore

        return pymupdf
    except ImportError:
        import fitz  # type: ignore

        return fitz


def _sample_indices(page_count: int, sample_pages: int) -> list[int]:
    if page_count <= sample_pages:
        return list(range(page_count))
    indices = set(range(min(sample_pages, page_count)))
    indices.add(page_count - 1)
    indices.add(page_count // 2)
    return sorted(indices)


def _extract_pdf(path: Path, config: ExtractionConfig, mime_type: str | None) -> ExtractedDocument:
    try:
        pymupdf = _load_pymupdf()
    except ImportError as exc:
        return ExtractedDocument(status="failed_dependency", mime_type=mime_type, reason=str(exc))

    try:
        doc = pymupdf.open(str(path))
    except Exception as exc:
        return ExtractedDocument(status="failed_extract", mime_type=mime_type, reason=f"pdf open failed: {exc}")

    try:
        page_count = len(doc)
        sample_text = []
        for index in _sample_indices(page_count, config.pdf_sample_pages):
            sample_text.append(doc[index].get_text("text") or "")
        sample_joined = "\n".join(sample_text).strip()
        if len(sample_joined) < config.pdf_sample_min_chars:
            return ExtractedDocument(
                status="skipped_unreadable_pdf",
                page_count=page_count,
                mime_type=mime_type or "application/pdf",
                reason="sample text below threshold; OCR disabled",
            )

        pages: list[str] = []
        current_chars = 0
        truncated = False
        for page in doc:
            page_text = page.get_text("text") or ""
            if config.max_text_chars and current_chars + len(page_text) > config.max_text_chars:
                pages.append(page_text[: max(0, config.max_text_chars - current_chars)])
                truncated = True
                break
            pages.append(page_text)
            current_chars += len(page_text)
        text = "\n\f\n".join(pages).strip()
        if len(text) < config.pdf_min_chars:
            return ExtractedDocument(
                status="skipped_unreadable_pdf",
                page_count=page_count,
                mime_type=mime_type or "application/pdf",
                reason="full extracted text below threshold; OCR disabled",
            )
        return ExtractedDocument(
            status="extracted",
            text=text,
            page_count=page_count,
            mime_type=mime_type or "application/pdf",
            metadata={"truncated": truncated},
        )
    except Exception as exc:
        return ExtractedDocument(status="failed_extract", page_count=None, mime_type=mime_type, reason=f"pdf extract failed: {exc}")
    finally:
        try:
            doc.close()
        except Exception:
            pass


def _extract_docx(path: Path, mime_type: str | None, config: ExtractionConfig) -> ExtractedDocument:
    try:
        from docx import Document  # type: ignore
    except ImportError as exc:
        return ExtractedDocument(status="failed_dependency", mime_type=mime_type, reason=str(exc))

    try:
        doc = Document(str(path))
        parts: list[str] = [p.text for p in doc.paragraphs if p.text]
        for table in doc.tables:
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if cells:
                    parts.append(" | ".join(cells))
        text, truncated = _cap_text("\n".join(parts), config.max_text_chars)
        return ExtractedDocument(status="extracted", text=text, mime_type=mime_type, metadata={"truncated": truncated})
    except Exception as exc:
        return ExtractedDocument(status="failed_extract", mime_type=mime_type, reason=f"docx extract failed: {exc}")


def _extract_pptx(path: Path, mime_type: str | None, config: ExtractionConfig) -> ExtractedDocument:
    try:
        from pptx import Presentation  # type: ignore
    except ImportError as exc:
        return ExtractedDocument(status="failed_dependency", mime_type=mime_type, reason=str(exc))

    try:
        deck = Presentation(str(path))
        slides: list[str] = []
        for idx, slide in enumerate(deck.slides, start=1):
            slide_parts = [f"[slide {idx}]"]
            for shape in slide.shapes:
                if hasattr(shape, "text") and shape.text:
                    slide_parts.append(shape.text)
            slides.append("\n".join(slide_parts))
        text, truncated = _cap_text("\n\n".join(slides), config.max_text_chars)
        return ExtractedDocument(
            status="extracted",
            text=text,
            page_count=len(deck.slides),
            mime_type=mime_type,
            metadata={"truncated": truncated},
        )
    except Exception as exc:
        return ExtractedDocument(status="failed_extract", mime_type=mime_type, reason=f"pptx extract failed: {exc}")


def iter_supported_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIPPED_DIR_NAMES]
        for filename in filenames:
            path = Path(dirpath) / filename
            if is_supported_document(path):
                files.append(path)
    return files


def is_supported_document(path: Path) -> bool:
    if path.name.startswith(TEMP_FILE_PREFIXES):
        return False
    return path.suffix.lower() in SUPPORTED_EXTENSIONS


def _cap_text(text: str, max_chars: int) -> tuple[str, bool]:
    if max_chars <= 0 or len(text) <= max_chars:
        return text, False
    return text[:max_chars], True
