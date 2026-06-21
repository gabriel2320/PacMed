from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
import hashlib
import hmac
import json
import re
from typing import Iterable

from .classifier import Classification, classify_text
from .clinical import ClinicalAssertion, extract_clinical_assertions, extract_clinical_fields, extract_document_date
from .config import AppConfig, ExtractionConfig
from .extractors import ExtractedDocument, extract_file, iter_supported_files
from .literature import LiteratureChunk, chunk_literature
from .ollama import translate_to_spanish
from .rut import RutMatch, find_ruts, mask_rut


PATIENT_MARKERS = re.compile(
    r"(?i)\b(paciente|rut\s+paciente|run\s+paciente|datos\s+del\s+paciente|nombre\s*:|ficha|edad|sexo)\b"
)
PHYSICIAN_MARKERS = re.compile(
    r"(?i)\b(dr\.?|dra\.?|doctor|doctora|medico|medica|residente|profesional|tratante|prestador|firma)\b"
)
INSTITUTION_MARKERS = re.compile(r"(?i)\b(hospital|clinica|razon\s+social|proveedor|institucion)\b")


@dataclass(frozen=True)
class PersonLink:
    rut_norm: str
    rut_hash: str
    rut_plain: str | None
    rut_last4: str
    role: str
    confidence: float
    evidence_text: str


@dataclass(frozen=True)
class ProcessedFile:
    path: Path
    sha256: str
    size_bytes: int
    mtime: datetime
    extension: str
    extraction: ExtractedDocument
    classification: Classification | None
    document_date: date | None = None
    person_links: list[PersonLink] = field(default_factory=list)
    clinical_json: dict[str, object] | None = None
    clinical_assertions: list[ClinicalAssertion] = field(default_factory=list)
    literature_chunks: list[LiteratureChunk] = field(default_factory=list)


@dataclass
class ScanSummary:
    total: int = 0
    saved: int = 0
    skipped_existing: int = 0
    skipped_unreadable_pdf: int = 0
    skipped_unsupported: int = 0
    failed: int = 0
    clinical: int = 0
    literature: int = 0
    unknown: int = 0


@dataclass(frozen=True)
class PipelineOptions:
    root: Path
    workers: int = 8
    force: bool = False
    keep_raw_text: bool = True
    translate_literature: bool = False
    ollama_model: str | None = None
    ai_max_chunks: int = 20
    ai_max_chars_per_chunk: int = 4000
    extraction: ExtractionConfig = field(default_factory=ExtractionConfig)


def hash_file(path: Path, block_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            block = fh.read(block_size)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def rut_hash(rut_norm: str, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), rut_norm.encode("utf-8"), hashlib.sha256).hexdigest()


def process_file(
    path: Path,
    app_config: AppConfig,
    options: PipelineOptions,
    precomputed_sha256: str | None = None,
) -> ProcessedFile:
    stat = path.stat()
    sha256 = precomputed_sha256 or hash_file(path)
    extraction = extract_file(path, options.extraction)
    classification: Classification | None = None
    person_links: list[PersonLink] = []
    document_date: date | None = None
    clinical_json: dict[str, object] | None = None
    clinical_assertions: list[ClinicalAssertion] = []
    literature_chunks: list[LiteratureChunk] = []

    if extraction.status == "extracted":
        rut_matches = find_ruts(extraction.text)
        classification = classify_text(extraction.text, rut_count=len({m.rut_norm for m in rut_matches}))
        person_links = build_person_links(rut_matches, classification, app_config)
        if classification.category == "clinical":
            clinical_assertions = extract_clinical_assertions(extraction.text)
            clinical_json = extract_clinical_fields(extraction.text)
            document_date = extract_document_date(extraction.text)
        elif classification.category == "literature":
            chunks = chunk_literature(extraction.text)
            if options.translate_literature:
                model = options.ollama_model or app_config.ollama_model
                translated: list[LiteratureChunk] = []
                for chunk in chunks:
                    if chunk.chunk_index >= options.ai_max_chunks:
                        translated.append(chunk)
                        continue
                    text_for_ai = chunk.text_original[: options.ai_max_chars_per_chunk]
                    text_es = translate_to_spanish(text_for_ai, app_config.ollama_url, model)
                    translated.append(
                        LiteratureChunk(
                            chunk_index=chunk.chunk_index,
                            section_title=chunk.section_title,
                            text_original=chunk.text_original,
                            text_es=text_es,
                            token_estimate=chunk.token_estimate,
                            source_page_start=chunk.source_page_start,
                            source_page_end=chunk.source_page_end,
                        )
                    )
                literature_chunks = translated
            else:
                literature_chunks = chunks

    return ProcessedFile(
        path=path,
        sha256=sha256,
        size_bytes=stat.st_size,
        mtime=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc),
        extension=path.suffix.lower(),
        extraction=extraction,
        classification=classification,
        document_date=document_date if extraction.status == "extracted" else None,
        person_links=person_links,
        clinical_json=clinical_json,
        clinical_assertions=clinical_assertions,
        literature_chunks=literature_chunks,
    )


def build_person_links(matches: Iterable[RutMatch], classification: Classification, app_config: AppConfig) -> list[PersonLink]:
    unique: dict[tuple[str, str], PersonLink] = {}
    all_matches = list(matches)
    for match in all_matches:
        role, confidence = infer_role(match.context, classification, single_rut=len({m.rut_norm for m in all_matches}) == 1)
        body = match.rut_norm.split("-", 1)[0]
        link = PersonLink(
            rut_norm=match.rut_norm,
            rut_hash=rut_hash(match.rut_norm, app_config.rut_hash_secret),
            rut_plain=match.rut_norm if app_config.store_plain_rut else None,
            rut_last4=body[-4:],
            role=role,
            confidence=confidence,
            evidence_text=_safe_evidence(match.context, match.rut_norm),
        )
        key = (link.rut_hash, link.role)
        if key not in unique or unique[key].confidence < link.confidence:
            unique[key] = link
    return list(unique.values())


def infer_role(context: str, classification: Classification, single_rut: bool) -> tuple[str, float]:
    if PHYSICIAN_MARKERS.search(context):
        return "physician", 0.88
    if PATIENT_MARKERS.search(context):
        return "patient", 0.9
    if INSTITUTION_MARKERS.search(context):
        return "institution", 0.75
    if classification.category == "clinical" and single_rut:
        return "unknown", 0.55
    return "unknown", 0.5


def _safe_evidence(context: str, rut_norm: str) -> str:
    return context.replace(rut_norm, mask_rut(rut_norm))[:500]


def processed_metadata(processed: ProcessedFile) -> dict[str, object]:
    metadata = dict(processed.extraction.metadata)
    if processed.classification:
        metadata["classification_reasons"] = processed.classification.reasons
    return metadata


def processed_to_json(processed: ProcessedFile) -> str:
    return json.dumps(
        {
            "path": str(processed.path),
            "sha256": processed.sha256,
            "status": processed.extraction.status,
            "category": processed.classification.category if processed.classification else None,
            "kind": processed.classification.kind if processed.classification else None,
            "chars": processed.extraction.extracted_chars,
            "links": [
                {"rut": link.rut_plain or link.rut_hash[:12], "role": link.role, "confidence": link.confidence}
                for link in processed.person_links
            ],
        },
        ensure_ascii=False,
    )


def scan_files(root: Path) -> list[Path]:
    return iter_supported_files(root)
