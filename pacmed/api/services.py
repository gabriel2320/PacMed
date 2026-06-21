from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import base64
import binascii
from datetime import date, datetime, timezone
import json
from pathlib import Path
import re
import tempfile
import threading
import time
from typing import Any
import urllib.error
import urllib.request

from sqlalchemy import and_, desc, func, or_, select, text, update
from sqlalchemy.orm import Session, selectinload

from pacmed.config import AppConfig, ExtractionConfig
from pacmed.db import Database
from pacmed.exporters import export_deidentified_dataset, export_fhir_ndjson
from pacmed.document_profile import PROFILE_PROMPT_VERSION, build_document_profile
from pacmed.ollama import generate_text, translate_to_spanish
from pacmed.pipeline import PipelineOptions, hash_file, process_file, rut_hash, scan_files
from pacmed.registry import parse_handover_text, parse_patient_registry_spreadsheet, resolve_import_path
from pacmed.rut import normalize_rut

from .case_engine import (
    PROMPT_VERSION as SAFE_CASE_PROMPT_VERSION,
    case_evidence_audit,
    case_reconstruction_candidates as evidence_case_reconstruction_candidates,
    list_case_summary_runs,
    list_patient_episodes,
    list_patient_evidence,
    rebuild_case_evidence,
    reconstruct_case_with_evidence,
    summarize_case_with_evidence,
)
from .database import SessionLocal
from .models import (
    AgentActionLog,
    AgentStep,
    AgentTask,
    AiSuggestion,
    ClinicalAssertion,
    ClinicalCase,
    ClinicalCaseItem,
    ClinicalDocument,
    ClinicalFact,
    DocumentClinicalProfile,
    ClinicalTimeline,
    DocumentBatch,
    DocumentSection,
    DocumentAiInsight,
    HandoverRow,
    JobEvent,
    JobRun,
    LiteratureChunk,
    Person,
    PatientRegistryRow,
    RawText,
    SemanticChunk,
    SourceFile,
    WikiEntry,
)
from .schemas import (
    AgentActionOut,
    AgentChatRequest,
    AgentChatResponse,
    AgentRecommendation,
    AgentTaskCreate,
    AgentTaskOut,
    AiSuggestionDecision,
    AiSuggestionOut,
    AppliedCorrection,
    ClinicalAssertionOut,
    ClinicalCaseCreate,
    ClinicalCaseEvidence,
    ClinicalCaseReconstructRequest,
    ClinicalCaseReconstructionCandidate,
    ClinicalCaseItemCreate,
    ClinicalFactOut,
    CurationQueueSummary,
    DeidentifiedExportResponse,
    DeidentificationReport,
    DocumentCurationItem,
    DocumentCurationUpdate,
    DeepScanRequest,
    DocumentBatchCreate,
    DocumentBatchOut,
    DocumentAiInsightOut,
    DocumentClinicalProfileOut,
    DocumentClinicalProfileListItem,
    DocumentDetail,
    DocumentEnrichBatchRequest,
    DocumentEnrichBatchResponse,
    DocumentEnrichRequest,
    DocumentFhirExport,
    DocumentScope,
    DocumentSectionOut,
    ClinicalCaseFromDocumentRequest,
    DocumentScopePreview,
    DocumentScopePreviewItem,
    ExportResponse,
    HybridSearchResult,
    HandoverBatchConvertRequest,
    HandoverConvertRequest,
    HandoverConvertResponse,
    HandoverRowOut,
    JobStatus,
    OcrScanRequest,
    PatientListItem,
    PatientRegistryRowOut,
    PipelineQueue,
    PipelineSummary,
    QualitySummary,
    RepairRequest,
    RegistryHandoverSummary,
    ScanRequest,
    SpreadsheetImportContentRequest,
    SpreadsheetImportRequest,
    SpreadsheetImportResponse,
    TimelineEvent,
    WikiEntryOut,
)
from .settings import ApiSettings


PROMPT_VERSION = "pacmed-case-summary-v1"
DEEP_SCAN_PROMPT_VERSION = "pacmed-deep-document-v1"
_JOB_WORKER_LOCK = threading.Lock()
_JOB_WORKER_STARTED = False
_JOB_WORKER_POLL_SECONDS = 1.5
_TERMINAL_JOB_STATUSES = {"completed", "failed", "cancelled"}


def start_job_worker(settings: ApiSettings) -> None:
    """Start one in-process worker that consumes persisted job_runs."""
    global _JOB_WORKER_STARTED
    with _JOB_WORKER_LOCK:
        if _JOB_WORKER_STARTED:
            return
        _JOB_WORKER_STARTED = True
        _recover_interrupted_jobs()
        threading.Thread(target=_job_worker_loop, args=(settings,), daemon=True).start()


def _recover_interrupted_jobs() -> None:
    now = datetime.now(timezone.utc)
    with SessionLocal() as session:
        job_ids = list(session.scalars(select(JobRun.id).where(JobRun.status == "running")))
        if job_ids:
            session.execute(
                update(JobRun)
                .where(JobRun.id.in_(job_ids))
                .values(
                    status="failed",
                    phase="failed",
                    message="Job interrumpido por reinicio de API local.",
                    finished_at=now,
                )
            )
            for job_id in job_ids:
                session.add(JobEvent(job_id=job_id, level="error", message="Job interrumpido por reinicio de API local."))

        task_ids = list(session.scalars(select(AgentTask.id).where(AgentTask.status == "running")))
        if task_ids:
            session.execute(
                update(AgentTask)
                .where(AgentTask.id.in_(task_ids))
                .values(
                    status="failed",
                    phase="failed",
                    result={"error": "Tarea interrumpida por reinicio de API local."},
                    updated_at=now,
                    finished_at=now,
                )
            )
        session.commit()


def _job_worker_loop(settings: ApiSettings) -> None:
    while True:
        job_id = _claim_next_queued_job()
        if job_id is None:
            time.sleep(_JOB_WORKER_POLL_SECONDS)
            continue
        _run_persisted_job(job_id, settings)


def _claim_next_queued_job() -> int | None:
    with SessionLocal() as session:
        stmt = (
            select(JobRun)
            .where(JobRun.status == "queued")
            .order_by(JobRun.started_at.asc(), JobRun.id.asc())
            .with_for_update(skip_locked=True)
        )
        job = session.scalar(stmt)
        if job is None:
            return None
        job.status = "running"
        job.phase = "claimed"
        job.message = "Job tomado por worker local."
        session.commit()
        return job.id


def _run_persisted_job(job_id: int, settings: ApiSettings) -> None:
    try:
        with SessionLocal() as session:
            job = session.get(JobRun, job_id)
            if job is None:
                return
            job_type = job.job_type
            parameters = dict(job.parameters or {})

        public_parameters = _public_job_parameters(parameters)
        if job_type == "scan":
            _run_scan_job(job_id, ScanRequest.model_validate(public_parameters), settings)
        elif job_type == "repair":
            _run_repair_job(job_id, RepairRequest.model_validate(public_parameters), settings)
        elif job_type == "deep_scan":
            _run_deep_scan_job(job_id, DeepScanRequest.model_validate(public_parameters), settings)
        elif job_type == "ocr_scan":
            _run_ocr_scan_job(job_id, OcrScanRequest.model_validate(public_parameters), settings)
        elif job_type == "document_enrich":
            _run_document_enrich_job(job_id, DocumentEnrichBatchRequest.model_validate(public_parameters))
        else:
            _job_fail(job_id, f"Tipo de job no soportado: {job_type}")
    except Exception as exc:
        _job_fail(job_id, f"Job fallido: {type(exc).__name__}")
    finally:
        _sync_agent_task_from_job(job_id)


def _public_job_parameters(parameters: dict[str, object]) -> dict[str, object]:
    return {key: value for key, value in parameters.items() if not key.startswith("_")}


def _agent_task_id_from_job(job: JobRun | None) -> int | None:
    if job is None:
        return None
    raw_value = (job.parameters or {}).get("_agent_task_id")
    try:
        return int(raw_value) if raw_value is not None else None
    except (TypeError, ValueError):
        return None


def _agent_task_id_for_job(job_id: int) -> int | None:
    with SessionLocal() as session:
        return _agent_task_id_from_job(session.get(JobRun, job_id))


def _sync_agent_task_from_job(job_id: int) -> None:
    with SessionLocal() as session:
        job = session.get(JobRun, job_id)
        task_id = _agent_task_id_from_job(job)
        if job is None or task_id is None:
            return
        task = session.get(AgentTask, task_id)
        if task is None:
            return

        result = dict(task.result or {})
        result.update(
            {
                "job_id": job.id,
                "job_type": job.job_type,
                "job_status": job.status,
                "job_phase": job.phase,
                "total": job.total,
                "processed": job.processed,
                "saved": job.saved,
                "skipped_existing": job.skipped_existing,
                "failed": job.failed,
                "message": job.message,
            }
        )
        task.result = _json_safe(result)
        task.phase = job.phase
        task.updated_at = datetime.now(timezone.utc)
        if job.status in _TERMINAL_JOB_STATUSES:
            task.status = "completed" if job.status == "completed" else "failed"
            task.finished_at = datetime.now(timezone.utc)
            _add_agent_step(
                session,
                task,
                "job_finished",
                job.status,
                job.message or "Job finalizado",
                {"job_id": job.id, "job_type": job.job_type},
                result,
            )
        session.commit()


def check_ollama(ollama_url: str, timeout: int = 2) -> bool:
    try:
        with urllib.request.urlopen(f"{ollama_url.rstrip('/')}/api/tags", timeout=timeout) as response:
            return response.status < 500
    except (OSError, urllib.error.URLError):
        return False


def quality_summary(session: Session) -> QualitySummary:
    total_files = _scalar(session, "SELECT count(*) FROM source_files")
    extracted = _scalar(session, "SELECT count(*) FROM source_files WHERE status = 'extracted'")
    failed_real = _scalar(session, "SELECT count(*) FROM source_files WHERE status LIKE 'failed%'")
    unknown = _scalar(session, "SELECT count(*) FROM source_files WHERE status = 'extracted' AND doc_category = 'unknown'")
    clinical_docs = _scalar(session, "SELECT count(*) FROM clinical_documents")
    clinical_docs_with_patient = _scalar(session, "SELECT count(*) FROM clinical_documents WHERE patient_id IS NOT NULL")
    patients = _scalar(
        session,
        "SELECT count(*) FROM (SELECT patient_id FROM clinical_documents WHERE patient_id IS NOT NULL GROUP BY patient_id) p",
    )
    with_date = _scalar(session, "SELECT count(*) FROM clinical_documents WHERE document_date IS NOT NULL")
    assertions = _scalar(session, "SELECT count(*) FROM clinical_assertions")
    timeline_events = _scalar(session, "SELECT count(*) FROM clinical_timeline")
    literature_chunks = _scalar(session, "SELECT count(*) FROM literature_chunks")
    translated_chunks = _scalar(session, "SELECT count(*) FROM literature_chunks WHERE text_es IS NOT NULL")
    docs_with_assertions = _scalar(
        session,
        "SELECT count(*) FROM (SELECT file_id FROM clinical_assertions GROUP BY file_id) a",
    )

    return QualitySummary(
        total_files=total_files,
        extracted_files=extracted,
        clinical_documents=clinical_docs,
        patients_with_docs=patients,
        documents_with_date=with_date,
        assertions=assertions,
        timeline_events=timeline_events,
        literature_chunks=literature_chunks,
        failed_real=failed_real,
        unknown_documents=unknown,
        coverage_patient_pct=_pct(clinical_docs_with_patient, clinical_docs),
        coverage_date_pct=_pct(with_date, clinical_docs),
        coverage_assertion_docs_pct=_pct(docs_with_assertions, clinical_docs),
        translated_literature_pct=_pct(translated_chunks, literature_chunks),
    )


def list_patients(session: Session, q: str | None, limit: int, offset: int) -> list[PatientListItem]:
    filters = ""
    params: dict[str, object] = {"limit": limit, "offset": offset}
    if q:
        params["q"] = f"%{q.strip()}%"
        filters = """
            WHERE p.rut_norm ILIKE :q
               OR p.rut_last4 ILIKE :q
               OR p.rut_hash ILIKE :q
               OR EXISTS (
                    SELECT 1 FROM clinical_assertions ca2
                    WHERE ca2.patient_id = p.id AND ca2.text_value ILIKE :q
               )
        """

    rows = session.execute(
        text(
            f"""
            SELECT
                p.id,
                p.rut_norm,
                p.rut_hash,
                p.rut_last4,
                count(DISTINCT cd.file_id) AS document_count,
                count(DISTINCT ca.id) AS assertion_count,
                min(cd.document_date) AS first_document_date,
                max(cd.document_date) AS last_document_date,
                sum(CASE WHEN cd.file_id IS NOT NULL AND cd.document_date IS NULL THEN 1 ELSE 0 END) AS missing_date_count
            FROM persons p
            LEFT JOIN clinical_documents cd ON cd.patient_id = p.id
            LEFT JOIN clinical_assertions ca ON ca.patient_id = p.id
            {filters}
            GROUP BY p.id, p.rut_norm, p.rut_hash, p.rut_last4
            HAVING count(DISTINCT cd.file_id) > 0 OR count(DISTINCT ca.id) > 0
            ORDER BY max(cd.document_date) DESC NULLS LAST, count(DISTINCT cd.file_id) DESC
            LIMIT :limit OFFSET :offset
            """
        ),
        params,
    )
    return [
        PatientListItem(
            id=row.id,
            rut_norm=row.rut_norm,
            rut_hash=row.rut_hash,
            rut_last4=row.rut_last4,
            document_count=row.document_count,
            assertion_count=row.assertion_count,
            first_document_date=row.first_document_date,
            last_document_date=row.last_document_date,
            missing_date_count=row.missing_date_count or 0,
        )
        for row in rows
    ]


def patient_timeline(
    session: Session,
    patient_id: int,
    assertion_type: str | None,
    limit: int,
    offset: int,
) -> list[TimelineEvent]:
    stmt = select(ClinicalTimeline).where(ClinicalTimeline.patient_id == patient_id)
    if assertion_type:
        stmt = stmt.where(ClinicalTimeline.assertion_type == assertion_type)
    stmt = stmt.order_by(ClinicalTimeline.document_date.desc().nullslast(), ClinicalTimeline.assertion_id.desc()).limit(limit).offset(offset)
    return [
        TimelineEvent(
            assertion_id=item.assertion_id,
            patient_id=item.patient_id,
            file_id=item.file_id,
            document_date=item.document_date,
            document_kind=item.document_kind,
            assertion_type=item.assertion_type,
            text_value=item.text_value,
            negated=item.negated,
            temporality=item.temporality,
            confidence=float(item.confidence),
            needs_review=item.needs_review,
            source_sha256=item.source_sha256,
        )
        for item in session.scalars(stmt)
    ]


def document_detail(session: Session, file_id: int) -> DocumentDetail | None:
    row = session.execute(
        select(SourceFile, RawText.text)
        .outerjoin(RawText, RawText.file_id == SourceFile.id)
        .where(SourceFile.id == file_id)
    ).first()
    if row is None:
        return None
    source, raw_text = row
    return DocumentDetail(
        file_id=source.id,
        sha256=source.sha256,
        path=source.path,
        mime_type=source.mime_type,
        doc_category=source.doc_category,
        doc_kind=source.doc_kind,
        status=source.status,
        status_reason=source.status_reason,
        extracted_chars=source.extracted_chars,
        page_count=source.page_count,
        processed_at=source.processed_at,
        text=raw_text,
    )


def get_document_clinical_profile(session: Session, file_id: int) -> DocumentClinicalProfileOut | None:
    source = session.get(SourceFile, file_id)
    if source is None:
        return None
    clinical_document = session.scalar(select(ClinicalDocument).where(ClinicalDocument.file_id == file_id))
    profile = session.get(DocumentClinicalProfile, file_id)
    if profile is None:
        return DocumentClinicalProfileOut(
            file_id=file_id,
            patient_id=clinical_document.patient_id if clinical_document else None,
            profile_status="not_enriched",
            profile_json={},
            quality_flags=["not_enriched"],
            model=None,
            prompt_version=PROFILE_PROMPT_VERSION,
            updated_at=None,
            sections=[],
            facts=[],
        )

    sections = list(
        session.scalars(
            select(DocumentSection)
            .where(DocumentSection.file_id == file_id)
            .order_by(DocumentSection.char_start.asc(), DocumentSection.id.asc())
        )
    )
    db_facts = list(
        session.scalars(
            select(ClinicalFact)
            .where(ClinicalFact.file_id == file_id, ClinicalFact.source_type == "document_profile")
            .order_by(ClinicalFact.id.asc())
        )
    )
    return DocumentClinicalProfileOut(
        file_id=file_id,
        patient_id=profile.patient_id,
        profile_status=profile.profile_status,
        profile_json=profile.profile_json or {},
        quality_flags=list(profile.quality_flags or []),
        model=profile.model,
        prompt_version=profile.prompt_version,
        updated_at=profile.updated_at,
        sections=[DocumentSectionOut.model_validate(item) for item in sections],
        facts=_profile_fact_payload(profile.profile_json or {}, db_facts),
    )


def list_document_clinical_profiles(
    session: Session,
    patient_id: int | None = None,
    q: str | None = None,
    patient_only: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> list[DocumentClinicalProfileListItem]:
    clauses = ["1 = 1"]
    params: dict[str, object] = {"limit": limit, "offset": offset}
    if patient_id is not None:
        clauses.append("dcp.patient_id = :patient_id")
        params["patient_id"] = patient_id
    if patient_only:
        clauses.append(
            """
            (
                dcp.patient_id IS NOT NULL
                OR p.rut_norm IS NOT NULL
                OR nullif(dcp.profile_json #>> '{patient,rut_norm}', '') IS NOT NULL
            )
            """
        )
    if q:
        params["q"] = f"%{q.strip()}%"
        clauses.append(
            """
            (
                sf.path ILIKE :q
                OR p.rut_norm ILIKE :q
                OR p.rut_last4 ILIKE :q
                OR dcp.profile_json #>> '{patient,name}' ILIKE :q
                OR dcp.profile_json #>> '{patient,rut_norm}' ILIKE :q
            )
            """
        )
    rows = session.execute(
        text(
            f"""
            SELECT
                dcp.file_id,
                dcp.patient_id,
                coalesce(dcp.profile_json #>> '{{patient,name}}', NULL) AS patient_name,
                coalesce(p.rut_norm, dcp.profile_json #>> '{{patient,rut_norm}}') AS patient_rut_norm,
                p.rut_last4 AS patient_rut_last4,
                sf.path,
                coalesce(dcp.profile_json #>> '{{episode,document_kind}}', cd.document_kind, sf.doc_kind) AS document_kind,
                coalesce(
                    cd.document_date,
                    CASE
                        WHEN nullif(dcp.profile_json #>> '{{episode,document_date}}', '') ~ '^\\d{{4}}-\\d{{2}}-\\d{{2}}$'
                        THEN nullif(dcp.profile_json #>> '{{episode,document_date}}', '')::date
                        ELSE NULL
                    END
                ) AS document_date,
                sf.extracted_chars,
                dcp.profile_status,
                dcp.quality_flags,
                dcp.model,
                dcp.updated_at,
                coalesce(ds.sections_count, 0) AS sections_count,
                coalesce(cf.facts_count, 0) AS facts_count
            FROM document_clinical_profiles dcp
            JOIN source_files sf ON sf.id = dcp.file_id
            LEFT JOIN clinical_documents cd ON cd.file_id = dcp.file_id
            LEFT JOIN persons p ON p.id = dcp.patient_id
            LEFT JOIN (
                SELECT file_id, count(*) AS sections_count
                FROM document_sections
                GROUP BY file_id
            ) ds ON ds.file_id = dcp.file_id
            LEFT JOIN (
                SELECT file_id, count(*) AS facts_count
                FROM clinical_facts
                WHERE source_type = 'document_profile'
                GROUP BY file_id
            ) cf ON cf.file_id = dcp.file_id
            WHERE {" AND ".join(clauses)}
            ORDER BY
                CASE WHEN dcp.patient_id IS NOT NULL OR p.rut_norm IS NOT NULL THEN 0 ELSE 1 END,
                coalesce(cf.facts_count, 0) DESC,
                document_date DESC NULLS LAST,
                dcp.updated_at DESC NULLS LAST,
                dcp.file_id DESC
            LIMIT :limit OFFSET :offset
            """
        ),
        params,
    )
    return [
        DocumentClinicalProfileListItem(
            file_id=row.file_id,
            patient_id=row.patient_id,
            patient_name=row.patient_name,
            patient_rut_norm=row.patient_rut_norm,
            patient_rut_last4=row.patient_rut_last4,
            path_tail=_path_tail(row.path),
            document_kind=row.document_kind,
            document_date=row.document_date,
            extracted_chars=int(row.extracted_chars or 0),
            profile_status=row.profile_status,
            quality_flags=list(row.quality_flags or []),
            facts_count=int(row.facts_count or 0),
            sections_count=int(row.sections_count or 0),
            model=row.model,
            updated_at=row.updated_at,
        )
        for row in rows
    ]


def enrich_document_profile(
    session: Session,
    file_id: int,
    payload: DocumentEnrichRequest | None = None,
) -> DocumentClinicalProfileOut | None:
    request = payload or DocumentEnrichRequest()
    detail = document_detail(session, file_id)
    if detail is None:
        return None
    if not detail.text:
        raise ValueError("Documento sin texto extraido; OCR solo en pasada explicita.")

    clinical_document = session.scalar(select(ClinicalDocument).where(ClinicalDocument.file_id == file_id))
    sections, profile_json, facts = build_document_profile(
        detail.text,
        document_kind=clinical_document.document_kind if clinical_document else detail.doc_kind,
        document_date=clinical_document.document_date if clinical_document else None,
    )
    patient_id = _profile_patient_id(session, clinical_document, profile_json)
    if clinical_document is not None and clinical_document.patient_id is None and patient_id is not None:
        clinical_document.patient_id = patient_id

    session.execute(text("DELETE FROM document_sections WHERE file_id = :file_id"), {"file_id": file_id})
    session.execute(
        text("DELETE FROM clinical_facts WHERE file_id = :file_id AND source_type = 'document_profile'"),
        {"file_id": file_id},
    )
    for section in sections:
        session.add(
            DocumentSection(
                file_id=file_id,
                section_type=section.section_type,
                title=section.title[:500],
                char_start=section.char_start,
                char_end=section.char_end,
                text=section.text,
            )
        )

    for fact in facts:
        session.add(
            ClinicalFact(
                file_id=file_id,
                patient_id=patient_id,
                assertion_id=None,
                insight_id=None,
                source_type="document_profile",
                fact_type=str(fact["fact_type"])[:80],
                text_value=str(fact["text_value"])[:4000],
                normalized_code=None,
                coding_system=None,
                evidence_text=str(fact.get("evidence_text") or "")[:1000] or None,
                confidence=float(fact.get("confidence") or 0.5),
                validation_status="extracted",
            )
        )

    status = "completed_rules"
    quality_flags = list(profile_json.get("quality_flags") or [])
    if request.use_ai:
        status = "completed_rules_ai_pending"
        quality_flags = [*quality_flags, "ai_not_used_in_fast_enrich"]

    stored_profile = session.get(DocumentClinicalProfile, file_id)
    now = datetime.now(timezone.utc)
    if stored_profile is None:
        stored_profile = DocumentClinicalProfile(
            file_id=file_id,
            patient_id=patient_id,
            profile_status=status,
            profile_json=profile_json,
            quality_flags=quality_flags,
            model="rules",
            prompt_version=PROFILE_PROMPT_VERSION,
            updated_at=now,
        )
        session.add(stored_profile)
    else:
        stored_profile.patient_id = patient_id
        stored_profile.profile_status = status
        stored_profile.profile_json = profile_json
        stored_profile.quality_flags = quality_flags
        stored_profile.model = "rules"
        stored_profile.prompt_version = PROFILE_PROMPT_VERSION
        stored_profile.updated_at = now

    session.commit()
    return get_document_clinical_profile(session, file_id)


def enrich_document_batch(session: Session, payload: DocumentEnrichBatchRequest) -> DocumentEnrichBatchResponse:
    scope_data = payload.scope.model_dump(mode="json", exclude_none=True) if payload.scope else {}
    scope = DocumentScope.model_validate(scope_data)
    if payload.scope is None:
        scope.status = "extracted"
        scope.doc_category = "clinical"
        scope.min_chars = 1
    scope.limit = min(payload.limit, scope.limit)
    preview = preview_document_scope(session, scope)
    processed = enriched = skipped = failed = 0
    for item in preview.items:
        processed += 1
        if not payload.refresh and session.get(DocumentClinicalProfile, item.file_id) is not None:
            skipped += 1
            continue
        try:
            profile = enrich_document_profile(
                session,
                item.file_id,
                DocumentEnrichRequest(use_ai=payload.use_ai, refresh=payload.refresh),
            )
        except Exception:
            session.rollback()
            failed += 1
            continue
        if profile is None:
            skipped += 1
        else:
            enriched += 1
    return DocumentEnrichBatchResponse(processed=processed, enriched=enriched, skipped=skipped, failed=failed)


def pipeline_summary(session: Session) -> PipelineSummary:
    clinical_convertible = _scalar(
        session,
        """
        SELECT count(*)
        FROM source_files sf
        JOIN raw_texts rt ON rt.file_id = sf.id
        WHERE sf.status = 'extracted'
          AND sf.doc_category = 'clinical'
          AND sf.extracted_chars > 0
        """,
    )
    profile_count = _scalar(session, "SELECT count(*) FROM document_clinical_profiles")
    document_sections = _scalar(session, "SELECT count(*) FROM document_sections")
    document_profile_facts = _scalar(session, "SELECT count(*) FROM clinical_facts WHERE source_type = 'document_profile'")
    epicrisis_convertible = _scalar(
        session,
        """
        SELECT count(*)
        FROM source_files sf
        JOIN raw_texts rt ON rt.file_id = sf.id
        LEFT JOIN clinical_documents cd ON cd.file_id = sf.id
        WHERE sf.status = 'extracted'
          AND sf.doc_category = 'clinical'
          AND sf.extracted_chars > 0
          AND coalesce(cd.document_kind, sf.doc_kind) = 'epicrisis'
        """,
    )
    unreadable_pdf = _scalar(session, "SELECT count(*) FROM source_files WHERE status = 'skipped_unreadable_pdf'")
    pending_scope = DocumentScope(
        status="extracted",
        doc_category="clinical",
        min_chars=1,
        issue_flags=["missing_profile"],
        limit=250,
    )
    epicrisis_scope = DocumentScope(
        status="extracted",
        doc_category="clinical",
        document_kind="epicrisis",
        min_chars=1,
        issue_flags=["missing_profile"],
        limit=250,
    )
    queues = [
        _pipeline_queue(
            session,
            key="epicrisis_pending_profiles",
            label="Epicrisis listas para ficha",
            detail="Primera cola recomendada: documentos con mayor densidad clinica para reconstruir casos.",
            scope=epicrisis_scope,
            priority="high",
            limit=250,
        ),
        _pipeline_queue(
            session,
            key="pending_profiles",
            label="Clinicos legibles sin ficha",
            detail="Convierte documentos extraidos en secciones, facts y perfil computable.",
            scope=pending_scope,
            priority="high",
            limit=500,
        ),
        _pipeline_queue(
            session,
            key="missing_patient",
            label="Sin paciente",
            detail="Candidatos para deep scan/curacion por RUT y evidencia textual.",
            scope=DocumentScope(doc_category="clinical", issue_flags=["missing_patient"], limit=100),
            priority="high",
            job_type="deep_scan",
            limit=50,
        ),
        _pipeline_queue(
            session,
            key="missing_date",
            label="Sin fecha",
            detail="Documentos clinicos que impiden timeline fiable.",
            scope=DocumentScope(doc_category="clinical", issue_flags=["missing_date"], limit=100),
            priority="medium",
            job_type="deep_scan",
            limit=50,
        ),
        _pipeline_queue(
            session,
            key="no_profile_facts",
            label="Ficha sin facts",
            detail="Perfiles pobres o documentos que requieren profundizacion.",
            scope=DocumentScope(status="extracted", doc_category="clinical", issue_flags=["no_profile_facts"], min_chars=1, limit=100),
            priority="medium",
            limit=100,
        ),
        _pipeline_queue(
            session,
            key="ocr_candidates",
            label="OCR opcional",
            detail="PDF no legibles o texto insuficiente; solo tercera pasada explicitamente autorizada.",
            scope=DocumentScope(issue_flags=["ocr_candidate"], limit=100),
            priority="low",
            job_type="ocr_scan",
            limit=25,
        ),
    ]
    return PipelineSummary(
        clinical_convertible=clinical_convertible,
        profile_count=profile_count,
        pending_profiles=max(clinical_convertible - profile_count, 0),
        document_profile_facts=document_profile_facts,
        document_sections=document_sections,
        epicrisis_convertible=epicrisis_convertible,
        epicrisis_pending_profiles=queues[0].total,
        unreadable_pdf=unreadable_pdf,
        queues=queues,
    )


def import_patient_registry_spreadsheet(session: Session, payload: SpreadsheetImportRequest) -> SpreadsheetImportResponse:
    path = resolve_import_path(payload.path)
    parsed = parse_patient_registry_spreadsheet(path, sheet_name=payload.sheet_name, max_rows=payload.max_rows)
    return _store_patient_registry_spreadsheet(
        session,
        parsed=parsed,
        source_path=payload.path,
        sheet_name=payload.sheet_name,
        refresh=payload.refresh,
    )


def import_patient_registry_spreadsheet_content(
    session: Session,
    payload: SpreadsheetImportContentRequest,
) -> SpreadsheetImportResponse:
    try:
        content = base64.b64decode(payload.content_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("content_base64 no es base64 valido.") from exc
    max_bytes = payload.max_file_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise ValueError(f"Archivo excede limite de {payload.max_file_mb} MB.")

    suffix = Path(payload.filename or "patient-registry.xlsx").suffix.lower() or ".xlsx"
    if suffix not in {".xlsx", ".xlsm"}:
        raise ValueError("Este importador acepta .xlsx/.xlsm.")
    with tempfile.TemporaryDirectory(prefix="pacmed-registry-") as temp_dir:
        temp_path = Path(temp_dir) / f"registry{suffix}"
        temp_path.write_bytes(content)
        parsed = parse_patient_registry_spreadsheet(temp_path, sheet_name=payload.sheet_name, max_rows=payload.max_rows)
    return _store_patient_registry_spreadsheet(
        session,
        parsed=parsed,
        source_path=payload.source_path,
        sheet_name=payload.sheet_name,
        refresh=payload.refresh,
    )


def _store_patient_registry_spreadsheet(
    session: Session,
    *,
    parsed: object,
    source_path: str,
    sheet_name: str | None,
    refresh: bool,
) -> SpreadsheetImportResponse:
    if refresh:
        if sheet_name:
            session.execute(
                text("DELETE FROM patient_registry_rows WHERE source_sha256 = :sha AND sheet_name = :sheet"),
                {"sha": parsed.sha256, "sheet": sheet_name},
            )
        else:
            session.execute(text("DELETE FROM patient_registry_rows WHERE source_sha256 = :sha"), {"sha": parsed.sha256})

    imported = 0
    linked = 0
    for row in parsed.rows:
        existing = session.scalar(
            select(PatientRegistryRow).where(
                PatientRegistryRow.source_sha256 == parsed.sha256,
                PatientRegistryRow.sheet_name == row.sheet_name,
                PatientRegistryRow.row_index == row.row_index,
            )
        )
        if existing is not None and not refresh:
            continue
        patient_id = _upsert_person_from_rut(session, row.rut_norm) if row.rut_norm else None
        if patient_id is not None:
            linked += 1
        item = existing or PatientRegistryRow(source_sha256=parsed.sha256, sheet_name=row.sheet_name, row_index=row.row_index)
        item.source_path = source_path
        item.patient_id = patient_id
        item.rut_norm = row.rut_norm
        item.rut_last4 = _rut_last4(row.rut_norm)
        item.patient_name = row.patient_name
        item.age = row.age
        item.sex = row.sex
        item.admission_date = row.admission_date
        item.discharge_date = row.discharge_date
        item.unit = row.unit
        item.bed = row.bed
        item.diagnosis_text = row.diagnosis_text
        item.origin = row.origin
        item.destination = row.destination
        item.raw_payload = row.raw_payload
        item.confidence = row.confidence
        if existing is None:
            session.add(item)
        imported += 1
    session.commit()
    return SpreadsheetImportResponse(
        source_path=source_path,
        source_sha256=parsed.sha256,
        sheets_scanned=parsed.sheets_scanned,
        rows_imported=imported,
        patients_linked=linked,
        sheet_summaries=parsed.sheet_summaries,
    )


def list_patient_registry_rows(
    session: Session,
    patient_id: int | None,
    rut_norm: str | None,
    limit: int,
    offset: int,
) -> list[PatientRegistryRowOut]:
    stmt = select(PatientRegistryRow).order_by(PatientRegistryRow.created_at.desc(), PatientRegistryRow.id.desc())
    if patient_id is not None:
        stmt = stmt.where(PatientRegistryRow.patient_id == patient_id)
    if rut_norm:
        normalized = normalize_rut(rut_norm)
        stmt = stmt.where(PatientRegistryRow.rut_norm == (normalized or rut_norm))
    stmt = stmt.limit(limit).offset(offset)
    return [PatientRegistryRowOut.model_validate(row) for row in session.scalars(stmt)]


def registry_handover_summary(session: Session) -> RegistryHandoverSummary:
    registry = session.execute(
        text(
            """
            SELECT
                count(*) AS rows,
                count(DISTINCT patient_id) FILTER (WHERE patient_id IS NOT NULL) AS linked_patients,
                count(*) FILTER (WHERE rut_norm IS NOT NULL) AS with_rut,
                count(*) FILTER (WHERE diagnosis_text IS NOT NULL) AS with_diagnosis
            FROM patient_registry_rows
            """
        )
    ).one()
    handovers = session.execute(
        text(
            """
            SELECT
                count(*) AS rows,
                count(DISTINCT file_id) AS files,
                count(DISTINCT patient_id) FILTER (WHERE patient_id IS NOT NULL) AS patients,
                count(*) FILTER (WHERE document_date IS NOT NULL) AS with_date,
                count(*) FILTER (WHERE diagnosis_text IS NOT NULL) AS with_diagnosis,
                count(*) FILTER (WHERE evolution_text IS NOT NULL) AS with_evolution,
                count(*) FILTER (WHERE pending_text IS NOT NULL) AS with_pending
            FROM handover_rows
            """
        )
    ).one()
    return RegistryHandoverSummary(
        registry_rows=int(registry.rows or 0),
        registry_linked_patients=int(registry.linked_patients or 0),
        registry_with_rut=int(registry.with_rut or 0),
        registry_with_diagnosis=int(registry.with_diagnosis or 0),
        handover_rows=int(handovers.rows or 0),
        handover_files=int(handovers.files or 0),
        handover_patients=int(handovers.patients or 0),
        handover_with_date=int(handovers.with_date or 0),
        handover_with_diagnosis=int(handovers.with_diagnosis or 0),
        handover_with_evolution=int(handovers.with_evolution or 0),
        handover_with_pending=int(handovers.with_pending or 0),
        latest_handover_export_path=_latest_export_path("handover-rows-*.xlsx"),
    )


def convert_handover_document(session: Session, payload: HandoverConvertRequest) -> HandoverConvertResponse:
    source = session.get(SourceFile, payload.file_id)
    if source is None:
        raise ValueError("Documento no encontrado.")
    raw_text = session.scalar(select(RawText.text).where(RawText.file_id == payload.file_id))
    if not raw_text:
        raise ValueError("Documento sin texto extraido; OCR debe ejecutarse como tercera pasada.")
    existing_count = session.scalar(select(func.count()).select_from(HandoverRow).where(HandoverRow.file_id == payload.file_id)) or 0
    if existing_count and not payload.refresh:
        return HandoverConvertResponse(file_id=payload.file_id, rows_created=0, patients_linked=0, skipped_existing=int(existing_count))
    if payload.refresh:
        session.execute(text("DELETE FROM handover_rows WHERE file_id = :file_id"), {"file_id": payload.file_id})
    clinical_document = session.scalar(select(ClinicalDocument).where(ClinicalDocument.file_id == payload.file_id))
    parsed_rows = parse_handover_text(
        raw_text,
        document_date=clinical_document.document_date if clinical_document else None,
        path_value=source.path,
    )
    if clinical_document is not None and clinical_document.document_date is None:
        first_date = next((row.document_date for row in parsed_rows if row.document_date), None)
        if first_date:
            clinical_document.document_date = first_date
    created = 0
    linked = 0
    for row in parsed_rows:
        patient_id = _upsert_person_from_rut(session, row.rut_norm) if row.rut_norm else None
        if patient_id is not None:
            linked += 1
        session.add(
            HandoverRow(
                file_id=payload.file_id,
                row_index=row.row_index,
                patient_id=patient_id,
                rut_norm=row.rut_norm,
                rut_last4=_rut_last4(row.rut_norm),
                document_date=row.document_date,
                unit=row.unit,
                bed=row.bed,
                patient_label=row.patient_label,
                diagnosis_text=row.diagnosis_text,
                evolution_text=row.evolution_text,
                pending_text=row.pending_text,
                treatment_text=row.treatment_text,
                source_span=row.source_span,
                confidence=row.confidence,
            )
        )
        created += 1
    session.commit()
    return HandoverConvertResponse(file_id=payload.file_id, rows_created=created, patients_linked=linked)


def convert_handover_batch(session: Session, payload: HandoverBatchConvertRequest) -> HandoverConvertResponse:
    scope = payload.scope or DocumentScope(status="extracted", document_kind="entrega_turno", extension=".pdf", min_chars=1, limit=payload.limit)
    scope.limit = min(scope.limit, payload.limit)
    preview = preview_document_scope(session, scope)
    processed = rows_created = patients_linked = skipped = failed = 0
    for item in preview.items[: payload.limit]:
        processed += 1
        try:
            result = convert_handover_document(session, HandoverConvertRequest(file_id=item.file_id, refresh=payload.refresh))
            rows_created += result.rows_created
            patients_linked += result.patients_linked
            skipped += result.skipped_existing
        except Exception:
            session.rollback()
            failed += 1
    return HandoverConvertResponse(
        file_id=None,
        processed_documents=processed,
        rows_created=rows_created,
        patients_linked=patients_linked,
        skipped_existing=skipped,
        failed=failed,
    )


def list_handover_rows(
    session: Session,
    file_id: int | None,
    patient_id: int | None,
    rut_norm: str | None,
    limit: int,
    offset: int,
) -> list[HandoverRowOut]:
    stmt = select(HandoverRow).order_by(HandoverRow.document_date.desc().nullslast(), HandoverRow.file_id.desc(), HandoverRow.row_index.asc())
    if file_id is not None:
        stmt = stmt.where(HandoverRow.file_id == file_id)
    if patient_id is not None:
        stmt = stmt.where(HandoverRow.patient_id == patient_id)
    if rut_norm:
        normalized = normalize_rut(rut_norm)
        stmt = stmt.where(HandoverRow.rut_norm == (normalized or rut_norm))
    stmt = stmt.limit(limit).offset(offset)
    return [HandoverRowOut.model_validate(row) for row in session.scalars(stmt)]


def export_handover_rows_xlsx(session: Session, file_id: int | None = None, limit: int = 5000) -> ExportResponse:
    try:
        from openpyxl import Workbook
    except ImportError as exc:
        raise RuntimeError("openpyxl no esta instalado en el entorno API.") from exc
    rows = list_handover_rows(session, file_id=file_id, patient_id=None, rut_norm=None, limit=limit, offset=0)
    output = Path("out") / f"handover-rows-{_timestamp()}.xlsx"
    output.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "Handover_Rows"
    headers = [
        "file_id",
        "row_index",
        "patient_id",
        "rut_norm",
        "rut_last4",
        "document_date",
        "unit",
        "bed",
        "patient_label",
        "diagnosis_text",
        "evolution_text",
        "pending_text",
        "treatment_text",
        "confidence",
    ]
    ws.append(headers)
    for row in rows:
        ws.append(
            [
                row.file_id,
                row.row_index,
                row.patient_id,
                _xlsx_cell(row.rut_norm),
                _xlsx_cell(row.rut_last4),
                row.document_date.isoformat() if row.document_date else None,
                _xlsx_cell(row.unit),
                _xlsx_cell(row.bed),
                _xlsx_cell(row.patient_label),
                _xlsx_cell(row.diagnosis_text),
                _xlsx_cell(row.evolution_text),
                _xlsx_cell(row.pending_text),
                _xlsx_cell(row.treatment_text),
                row.confidence,
            ]
        )
    ws.freeze_panes = "A2"
    for column in ws.columns:
        max_len = min(max(len(str(cell.value or "")) for cell in column), 60)
        ws.column_dimensions[column[0].column_letter].width = max(12, max_len + 2)
    wb.save(output)
    return ExportResponse(count=len(rows), path=str(output.resolve()))


def _xlsx_cell(value: object, max_chars: int = 32000) -> object:
    if not isinstance(value, str):
        return value
    cleaned = re.sub(r"[\x00-\x08\x0B-\x0C\x0E-\x1F]", " ", value)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:max_chars] if cleaned else None


def _upsert_person_from_rut(session: Session, rut_norm: str | None) -> int | None:
    normalized = normalize_rut(rut_norm or "")
    if normalized is None:
        return None
    app_config = AppConfig.from_env()
    hashed = rut_hash(normalized, app_config.rut_hash_secret)
    person = session.scalar(select(Person).where(Person.rut_hash == hashed))
    now = datetime.now(timezone.utc)
    if person is None:
        person = Person(
            rut_norm=normalized if app_config.store_plain_rut else None,
            rut_hash=hashed,
            rut_last4=_rut_last4(normalized),
            first_seen_at=now,
            last_seen_at=now,
        )
        session.add(person)
        session.flush()
        return person.id

    if app_config.store_plain_rut and not person.rut_norm:
        person.rut_norm = normalized
    person.rut_last4 = _rut_last4(normalized)
    person.last_seen_at = now
    session.flush()
    return person.id


def _rut_last4(rut_norm: str | None) -> str | None:
    normalized = normalize_rut(rut_norm or "")
    if normalized is None or "-" not in normalized:
        return None
    body = re.sub(r"\D", "", normalized.split("-", 1)[0])
    return body[-4:] if len(body) >= 4 else body or None


def curation_summary(session: Session) -> CurationQueueSummary:
    missing_date = _scalar(session, "SELECT count(*) FROM clinical_documents WHERE document_date IS NULL")
    missing_patient = _scalar(session, "SELECT count(*) FROM clinical_documents WHERE patient_id IS NULL")
    unknown_kind = _scalar(
        session,
        """
        SELECT count(*)
        FROM source_files sf
        LEFT JOIN clinical_documents cd ON cd.file_id = sf.id
        WHERE sf.doc_category IS NULL
           OR sf.doc_category = 'unknown'
           OR cd.document_kind IS NULL
           OR cd.document_kind IN ('otro', 'unknown', '')
        """,
    )
    failed = _scalar(session, "SELECT count(*) FROM source_files WHERE status LIKE 'failed%'")
    no_assertions = _scalar(
        session,
        """
        SELECT count(*)
        FROM clinical_documents cd
        WHERE NOT EXISTS (
            SELECT 1 FROM clinical_assertions ca
            WHERE ca.file_id = cd.file_id
        )
        """,
    )
    needs_review = _scalar(session, "SELECT count(DISTINCT file_id) FROM clinical_assertions WHERE needs_review = true")
    total_issues = missing_date + missing_patient + unknown_kind + failed + no_assertions + needs_review
    distinct_problematic = _scalar(
        session,
        """
        SELECT count(DISTINCT file_id)
        FROM (
            SELECT cd.file_id FROM clinical_documents cd WHERE cd.document_date IS NULL
            UNION
            SELECT cd.file_id FROM clinical_documents cd WHERE cd.patient_id IS NULL
            UNION
            SELECT sf.id
            FROM source_files sf
            LEFT JOIN clinical_documents cd ON cd.file_id = sf.id
            WHERE sf.doc_category IS NULL
               OR sf.doc_category = 'unknown'
               OR cd.document_kind IS NULL
               OR cd.document_kind IN ('otro', 'unknown', '')
            UNION
            SELECT sf.id FROM source_files sf WHERE sf.status LIKE 'failed%'
            UNION
            SELECT cd.file_id
            FROM clinical_documents cd
            WHERE NOT EXISTS (
                SELECT 1 FROM clinical_assertions ca
                WHERE ca.file_id = cd.file_id
            )
            UNION
            SELECT ca.file_id FROM clinical_assertions ca WHERE ca.needs_review = true
        ) issues
        """,
    )
    return CurationQueueSummary(
        total_problematic=total_issues,
        total_issues=total_issues,
        distinct_problematic_documents=distinct_problematic,
        missing_date=missing_date,
        missing_patient=missing_patient,
        unknown_kind=unknown_kind,
        failed=failed,
        no_assertions=no_assertions,
        needs_review=needs_review,
    )


def list_curation_documents(
    session: Session,
    issue: str,
    q: str | None,
    limit: int,
    offset: int,
) -> list[DocumentCurationItem]:
    conditions = [_curation_issue_condition(issue)]
    params: dict[str, object] = {"limit": limit, "offset": offset}
    if q:
        params["q"] = f"%{q.strip()}%"
        conditions.append(
            """
            (
                sf.path ILIKE :q
                OR sf.sha256 ILIKE :q
                OR sf.status_reason ILIKE :q
                OR sf.doc_kind ILIKE :q
                OR cd.document_kind ILIKE :q
                OR p.rut_norm ILIKE :q
                OR p.rut_last4 ILIKE :q
            )
            """
        )
    where_sql = " AND ".join(f"({condition})" for condition in conditions if condition)
    rows = session.execute(
        text(
            f"""
            WITH candidates AS (
                SELECT sf.id
                FROM source_files sf
                LEFT JOIN clinical_documents cd ON cd.file_id = sf.id
                LEFT JOIN persons p ON p.id = cd.patient_id
                WHERE {where_sql}
                ORDER BY
                    CASE WHEN sf.status LIKE 'failed%' THEN 0 ELSE 1 END,
                    CASE WHEN cd.patient_id IS NULL AND cd.id IS NOT NULL THEN 0 ELSE 1 END,
                    CASE WHEN cd.document_date IS NULL AND cd.id IS NOT NULL THEN 0 ELSE 1 END,
                    sf.processed_at DESC,
                    sf.id DESC
                LIMIT :limit OFFSET :offset
            ),
            assertion_counts AS (
                SELECT
                    file_id,
                    count(*) AS assertion_count,
                    bool_or(needs_review) AS has_review,
                    min(confidence) AS min_confidence
                FROM clinical_assertions
                WHERE file_id IN (SELECT id FROM candidates)
                GROUP BY file_id
            ),
            suggestion_counts AS (
                SELECT file_id, count(*) AS pending_suggestions
                FROM ai_suggestions
                WHERE status = 'pending'
                  AND file_id IN (SELECT id FROM candidates)
                GROUP BY file_id
            ),
            fact_counts AS (
                SELECT file_id, count(*) AS validated_facts
                FROM clinical_facts
                WHERE validation_status = 'validated'
                  AND file_id IN (SELECT id FROM candidates)
                GROUP BY file_id
            )
            SELECT
                sf.id AS file_id,
                sf.sha256,
                sf.path,
                sf.status,
                sf.status_reason,
                sf.doc_category,
                sf.doc_kind AS source_doc_kind,
                sf.extracted_chars,
                sf.page_count,
                sf.processed_at,
                cd.id AS clinical_document_id,
                cd.patient_id,
                cd.document_kind,
                cd.document_date,
                p.rut_norm,
                p.rut_last4,
                coalesce(ac.assertion_count, 0) AS assertion_count,
                ac.has_review,
                ac.min_confidence AS min_assertion_confidence,
                coalesce(sc.pending_suggestions, 0) AS pending_suggestions,
                coalesce(fc.validated_facts, 0) AS validated_facts,
                substring(rt.text from 1 for 700) AS text_preview
            FROM candidates c
            JOIN source_files sf ON sf.id = c.id
            LEFT JOIN clinical_documents cd ON cd.file_id = sf.id
            LEFT JOIN persons p ON p.id = cd.patient_id
            LEFT JOIN assertion_counts ac ON ac.file_id = sf.id
            LEFT JOIN suggestion_counts sc ON sc.file_id = sf.id
            LEFT JOIN fact_counts fc ON fc.file_id = sf.id
            LEFT JOIN raw_texts rt ON rt.file_id = sf.id
            ORDER BY
                CASE WHEN sf.status LIKE 'failed%' THEN 0 ELSE 1 END,
                CASE WHEN cd.patient_id IS NULL AND cd.id IS NOT NULL THEN 0 ELSE 1 END,
                CASE WHEN cd.document_date IS NULL AND cd.id IS NOT NULL THEN 0 ELSE 1 END,
                sf.processed_at DESC,
                sf.id DESC
            LIMIT :limit OFFSET :offset
            """
        ),
        params,
    )
    return [_curation_item_from_row(row) for row in rows]


def get_curation_document(session: Session, file_id: int) -> DocumentCurationItem | None:
    row = session.execute(
        text(
            """
            WITH assertion_counts AS (
                SELECT
                    file_id,
                    count(*) AS assertion_count,
                    bool_or(needs_review) AS has_review,
                    min(confidence) AS min_confidence
                FROM clinical_assertions
                GROUP BY file_id
            ),
            suggestion_counts AS (
                SELECT file_id, count(*) AS pending_suggestions
                FROM ai_suggestions
                WHERE status = 'pending'
                GROUP BY file_id
            ),
            fact_counts AS (
                SELECT file_id, count(*) AS validated_facts
                FROM clinical_facts
                WHERE validation_status = 'validated'
                GROUP BY file_id
            )
            SELECT
                sf.id AS file_id,
                sf.sha256,
                sf.path,
                sf.status,
                sf.status_reason,
                sf.doc_category,
                sf.doc_kind AS source_doc_kind,
                sf.extracted_chars,
                sf.page_count,
                sf.processed_at,
                cd.id AS clinical_document_id,
                cd.patient_id,
                cd.document_kind,
                cd.document_date,
                p.rut_norm,
                p.rut_last4,
                coalesce(ac.assertion_count, 0) AS assertion_count,
                ac.has_review,
                ac.min_confidence AS min_assertion_confidence,
                coalesce(sc.pending_suggestions, 0) AS pending_suggestions,
                coalesce(fc.validated_facts, 0) AS validated_facts,
                substring(rt.text from 1 for 700) AS text_preview
            FROM source_files sf
            LEFT JOIN clinical_documents cd ON cd.file_id = sf.id
            LEFT JOIN persons p ON p.id = cd.patient_id
            LEFT JOIN assertion_counts ac ON ac.file_id = sf.id
            LEFT JOIN suggestion_counts sc ON sc.file_id = sf.id
            LEFT JOIN fact_counts fc ON fc.file_id = sf.id
            LEFT JOIN raw_texts rt ON rt.file_id = sf.id
            WHERE sf.id = :file_id
            """
        ),
        {"file_id": file_id},
    ).first()
    if row is None:
        return None
    return _curation_item_from_row(row)


def update_curation_document(session: Session, file_id: int, payload: DocumentCurationUpdate) -> DocumentCurationItem | None:
    source = session.get(SourceFile, file_id)
    if source is None:
        return None
    document = session.scalar(select(ClinicalDocument).where(ClinicalDocument.file_id == file_id))
    has_clinical_fields = bool({"document_kind", "document_date", "patient_id"} & payload.model_fields_set)
    if document is None and has_clinical_fields:
        document = ClinicalDocument(file_id=file_id, extracted_jsonb={}, confidence=0.5)
        session.add(document)

    if "doc_category" in payload.model_fields_set:
        source.doc_category = _clean_optional(payload.doc_category)
    if "document_kind" in payload.model_fields_set:
        kind = _clean_optional(payload.document_kind)
        source.doc_kind = kind
        if document is not None:
            document.document_kind = kind
    if "document_date" in payload.model_fields_set and document is not None:
        document.document_date = payload.document_date
    if "patient_id" in payload.model_fields_set and document is not None:
        if payload.patient_id is not None and session.get(Person, payload.patient_id) is None:
            raise ValueError("Paciente no existe.")
        document.patient_id = payload.patient_id
        session.execute(update(ClinicalAssertion).where(ClinicalAssertion.file_id == file_id).values(patient_id=payload.patient_id))
    if "status_reason" in payload.model_fields_set:
        source.status_reason = _clean_optional(payload.status_reason)

    session.commit()
    return get_curation_document(session, file_id)


def preview_document_scope(session: Session, scope: DocumentScope | None) -> DocumentScopePreview:
    active_scope = scope or DocumentScope()
    where_sql, params = _document_scope_where(active_scope)
    limit = active_scope.limit
    offset = active_scope.offset
    count_params = dict(params)
    total = session.scalar(
        text(
            f"""
            SELECT count(DISTINCT sf.id)
            FROM source_files sf
            LEFT JOIN clinical_documents cd ON cd.file_id = sf.id
            LEFT JOIN persons p ON p.id = cd.patient_id
            LEFT JOIN raw_texts rt ON rt.file_id = sf.id
            LEFT JOIN document_clinical_profiles dcp ON dcp.file_id = sf.id
            WHERE {where_sql}
            """
        ),
        count_params,
    )
    rows = session.execute(
        text(
            f"""
            WITH assertion_counts AS (
                SELECT
                    file_id,
                    count(*) AS assertion_count,
                    bool_or(needs_review) AS has_review
                FROM clinical_assertions
                GROUP BY file_id
            )
            SELECT
                sf.id AS file_id,
                sf.sha256,
                sf.path,
                sf.status,
                sf.doc_category,
                coalesce(cd.document_kind, sf.doc_kind) AS document_kind,
                cd.document_date,
                cd.patient_id,
                p.rut_last4,
                sf.extension,
                sf.extracted_chars,
                coalesce(ac.assertion_count, 0) AS assertion_count,
                coalesce(ac.has_review, false) AS has_review,
                dcp.profile_status
            FROM source_files sf
            LEFT JOIN clinical_documents cd ON cd.file_id = sf.id
            LEFT JOIN persons p ON p.id = cd.patient_id
            LEFT JOIN raw_texts rt ON rt.file_id = sf.id
            LEFT JOIN document_clinical_profiles dcp ON dcp.file_id = sf.id
            LEFT JOIN assertion_counts ac ON ac.file_id = sf.id
            WHERE {where_sql}
            ORDER BY
                CASE WHEN sf.status = 'skipped_unreadable_pdf' THEN 0 ELSE 1 END,
                CASE WHEN cd.patient_id IS NULL AND cd.id IS NOT NULL THEN 0 ELSE 1 END,
                CASE WHEN cd.document_date IS NULL AND cd.id IS NOT NULL THEN 0 ELSE 1 END,
                sf.processed_at DESC,
                sf.id DESC
            LIMIT :limit OFFSET :offset
            """
        ),
        params | {"limit": limit, "offset": offset},
    )
    items = [
        DocumentScopePreviewItem(
            file_id=row.file_id,
            sha256=row.sha256,
            path_tail=_path_tail(row.path),
            status=row.status,
            doc_category=row.doc_category,
            document_kind=row.document_kind,
            document_date=row.document_date,
            patient_id=row.patient_id,
            rut_last4=row.rut_last4,
            extension=row.extension,
            extracted_chars=row.extracted_chars,
            assertion_count=row.assertion_count or 0,
            needs_review=bool(row.has_review),
            issue_flags=_scope_row_flags(row),
        )
        for row in rows
    ]
    return DocumentScopePreview(total=int(total or 0), limit=limit, offset=offset, items=items)


def create_document_batch(session: Session, payload: DocumentBatchCreate) -> DocumentBatchOut:
    batch = DocumentBatch(
        name=payload.name.strip(),
        description=_clean_optional(payload.description),
        scope=payload.scope.model_dump(mode="json", exclude_none=True),
        updated_at=datetime.now(timezone.utc),
    )
    session.add(batch)
    session.commit()
    session.refresh(batch)
    return DocumentBatchOut.model_validate(batch)


def list_document_batches(session: Session, limit: int, offset: int) -> list[DocumentBatchOut]:
    stmt = select(DocumentBatch).order_by(DocumentBatch.updated_at.desc()).limit(limit).offset(offset)
    return [DocumentBatchOut.model_validate(item) for item in session.scalars(stmt)]


def create_agent_task(session: Session, payload: AgentTaskCreate, settings: ApiSettings) -> AgentTaskOut:
    scope_payload = payload.scope.model_dump(mode="json", exclude_none=True) if payload.scope else {}
    task = AgentTask(
        task_type=payload.task_type,
        title=payload.title or _agent_default_title(payload.task_type),
        instruction=_clean_optional(payload.instruction),
        status="queued",
        phase="queued",
        scope=scope_payload,
        parameters=_json_safe(payload.parameters),
        result={},
        updated_at=datetime.now(timezone.utc),
    )
    session.add(task)
    session.commit()
    task_id = task.id
    start_agent_task(task_id, settings)
    refreshed = get_agent_task(session, task_id)
    if refreshed is None:
        raise ValueError("No se pudo crear tarea de agente")
    return refreshed


def start_agent_task(task_id: int, settings: ApiSettings) -> None:
    threading.Thread(target=_run_agent_task, args=(task_id, settings), daemon=True).start()


def get_agent_task(session: Session, task_id: int) -> AgentTaskOut | None:
    task = session.scalar(select(AgentTask).options(selectinload(AgentTask.steps)).where(AgentTask.id == task_id))
    if task is None:
        return None
    task.steps.sort(key=lambda item: item.step_index)
    return AgentTaskOut.model_validate(task)


def list_agent_tasks(session: Session, limit: int, offset: int) -> list[AgentTaskOut]:
    stmt = (
        select(AgentTask)
        .options(selectinload(AgentTask.steps))
        .order_by(AgentTask.created_at.desc(), AgentTask.id.desc())
        .limit(limit)
        .offset(offset)
    )
    tasks: list[AgentTaskOut] = []
    for task in session.scalars(stmt):
        task.steps.sort(key=lambda item: item.step_index)
        tasks.append(AgentTaskOut.model_validate(task))
    return tasks


def agent_chat(session: Session, payload: AgentChatRequest, settings: ApiSettings) -> AgentChatResponse:
    task_type = _infer_agent_task(payload.message)
    parameters = {"chat_message": payload.message, "allow_apply": payload.allow_apply}
    if task_type == "deep_scan":
        parameters |= {"issue": "priority", "limit": 15, "max_chars": 8000, "apply_suggestions": payload.allow_apply}
    if task_type == "ocr_scan":
        parameters |= {"limit": 15, "ocr_enabled": payload.allow_apply}
    task = create_agent_task(
        session,
        AgentTaskCreate(
            task_type=task_type,
            title=_agent_default_title(task_type),
            instruction=payload.message,
            scope=payload.scope,
            parameters=parameters,
        ),
        settings,
    )
    return AgentChatResponse(task_id=task.id, message=f"Tarea {task.task_type} creada con alcance auditable.")


def list_agent_actions(session: Session, limit: int, offset: int) -> list[AgentActionOut]:
    stmt = select(AgentActionLog).order_by(AgentActionLog.created_at.desc(), AgentActionLog.id.desc()).limit(limit).offset(offset)
    return [AgentActionOut.model_validate(item) for item in session.scalars(stmt)]


def rollback_agent_action(session: Session, action_id: int) -> AgentActionOut | None:
    action = session.get(AgentActionLog, action_id)
    if action is None:
        return None
    rollback = action.rollback_payload or {}
    if not rollback:
        raise ValueError("La accion no tiene rollback automatico registrado.")
    if action.target_type == "ai_suggestion" and action.target_id is not None:
        _rollback_ai_suggestion_action(session, action)
        session.add(
            AgentActionLog(
                task_id=action.task_id,
                action_type="rollback",
                target_type=action.target_type,
                target_id=action.target_id,
                description=f"Rollback de accion {action.id}",
                before_payload=action.after_payload,
                after_payload=rollback,
                rollback_payload=action.after_payload,
                confidence=action.confidence,
            )
        )
        session.commit()
        session.refresh(action)
        return AgentActionOut.model_validate(action)

    if action.target_type != "source_file" or action.target_id is None:
        raise ValueError("Rollback automatico no soportado para este tipo de accion.")

    file_id = int(action.target_id)
    source = session.get(SourceFile, file_id)
    document = session.scalar(select(ClinicalDocument).where(ClinicalDocument.file_id == file_id))
    if source is None:
        raise ValueError("Documento fuente no existe.")

    source_data = rollback.get("source") or {}
    document_data = rollback.get("clinical_document") or {}
    if "doc_category" in source_data:
        source.doc_category = source_data.get("doc_category")
    if "doc_kind" in source_data:
        source.doc_kind = source_data.get("doc_kind")
    if document is not None:
        if "document_kind" in document_data:
            document.document_kind = document_data.get("document_kind")
        if "document_date" in document_data:
            document.document_date = _parse_ai_date(document_data.get("document_date"))

    session.add(
        AgentActionLog(
            task_id=action.task_id,
            action_type="rollback",
            target_type=action.target_type,
            target_id=action.target_id,
            description=f"Rollback de accion {action.id}",
            before_payload=action.after_payload,
            after_payload=rollback,
            rollback_payload=action.after_payload,
            confidence=action.confidence,
        )
    )
    session.commit()
    session.refresh(action)
    return AgentActionOut.model_validate(action)


def agent_recommendations(session: Session) -> list[AgentRecommendation]:
    summary = curation_summary(session)
    recommendations: list[AgentRecommendation] = []
    if summary.missing_patient:
        recommendations.append(
            AgentRecommendation(
                title="Profundizar documentos sin paciente",
                detail=f"{summary.missing_patient} documentos clinicos no tienen paciente trazado.",
                task_type="deep_scan",
                scope={"issue_flags": ["missing_patient"], "limit": min(summary.missing_patient, 100)},
                priority="high",
            )
        )
    if summary.missing_date:
        recommendations.append(
            AgentRecommendation(
                title="Auditar fechas clinicas faltantes",
                detail=f"{summary.missing_date} documentos clinicos no tienen fecha estructurada.",
                task_type="deep_scan",
                scope={"issue_flags": ["missing_date"], "limit": min(summary.missing_date, 100)},
                priority="high",
            )
        )
    unreadable = _scalar(session, "SELECT count(*) FROM source_files WHERE status = 'skipped_unreadable_pdf'")
    if unreadable:
        recommendations.append(
            AgentRecommendation(
                title="Preparar tercera pasada OCR",
                detail=f"{unreadable} PDF quedaron ilegibles y solo deben ir a OCR si lo autorizas.",
                task_type="ocr_scan",
                scope={"status": "skipped_unreadable_pdf", "limit": min(unreadable, 100)},
                priority="medium",
            )
        )
    if summary.unknown_kind:
        recommendations.append(
            AgentRecommendation(
                title="Reclasificar tipos dudosos",
                detail=f"{summary.unknown_kind} documentos tienen categoria o tipo dudoso.",
                task_type="deep_scan",
                scope={"issue_flags": ["unknown_kind"], "limit": min(summary.unknown_kind, 100)},
                priority="medium",
            )
        )
    if not recommendations:
        recommendations.append(
            AgentRecommendation(
                title="Auditoria general",
                detail="La base no muestra una cola critica; conviene revisar cobertura y construir catalogos.",
                task_type="audit",
                scope={"limit": 50},
                priority="low",
            )
        )
    return recommendations


def rebuild_semantic_index(session: Session, scope: DocumentScope | None = None) -> dict[str, int]:
    session.execute(text("DELETE FROM semantic_chunks WHERE source_type IN ('wiki', 'literature')"))
    wiki_rows = session.execute(
        text(
            """
            SELECT id, file_id, title, section_title, text_es
            FROM wiki_entries
            WHERE text_es IS NOT NULL AND length(text_es) > 40
            ORDER BY updated_at DESC
            """
        )
    )
    count = 0
    for row in wiki_rows:
        session.add(
            SemanticChunk(
                source_type="wiki",
                file_id=row.file_id,
                source_id=row.id,
                chunk_index=0,
                text_es=row.text_es[:12000],
                metadata_json={"title": row.title, "section_title": row.section_title},
            )
        )
        count += 1
    lit_where, params = _document_scope_where(scope or DocumentScope(doc_category="literature", limit=5000))
    lit_rows = session.execute(
        text(
            f"""
            SELECT lc.id, lc.file_id, lc.chunk_index, lc.section_title, lc.text_es, lc.text_original
            FROM literature_chunks lc
            JOIN source_files sf ON sf.id = lc.file_id
            LEFT JOIN clinical_documents cd ON cd.file_id = sf.id
            LEFT JOIN persons p ON p.id = cd.patient_id
            LEFT JOIN raw_texts rt ON rt.file_id = sf.id
            WHERE {lit_where}
              AND coalesce(lc.text_es, lc.text_original) IS NOT NULL
              AND length(coalesce(lc.text_es, lc.text_original)) > 40
            ORDER BY lc.file_id, lc.chunk_index
            LIMIT :limit
            """
        ),
        params | {"limit": (scope.limit if scope else 5000)},
    )
    for row in lit_rows:
        session.add(
            SemanticChunk(
                source_type="literature",
                file_id=row.file_id,
                source_id=row.id,
                chunk_index=row.chunk_index,
                text_es=(row.text_es or row.text_original)[:12000],
                metadata_json={"section_title": row.section_title},
            )
        )
        count += 1
    session.commit()
    return {"chunks": count}


def list_ai_insights(
    session: Session,
    file_id: int | None,
    limit: int,
    offset: int,
) -> list[DocumentAiInsightOut]:
    stmt = select(DocumentAiInsight).order_by(DocumentAiInsight.updated_at.desc()).limit(limit).offset(offset)
    if file_id is not None:
        stmt = stmt.where(DocumentAiInsight.file_id == file_id)
    return [
        DocumentAiInsightOut(
            id=item.id,
            file_id=item.file_id,
            model=item.model,
            prompt_version=item.prompt_version,
            status=item.status,
            doc_category=item.doc_category,
            document_kind=item.document_kind,
            document_date=item.document_date,
            confidence=float(item.confidence),
            summary_es=item.summary_es,
            problems=item.problems or [],
            medications=item.medications or [],
            exams=item.exams or [],
            procedures=item.procedures or [],
            care_plan=item.care_plan or [],
            warnings=item.warnings or [],
            source_excerpt_chars=item.source_excerpt_chars,
            applied_to_document=item.applied_to_document,
            updated_at=item.updated_at,
        )
        for item in session.scalars(stmt)
    ]


def list_curation_suggestions(
    session: Session,
    file_id: int | None = None,
    status: str | None = "pending",
    limit: int = 100,
    offset: int = 0,
) -> list[AiSuggestionOut]:
    stmt = select(AiSuggestion).order_by(AiSuggestion.created_at.desc(), AiSuggestion.id.desc()).limit(limit).offset(offset)
    if file_id is not None:
        stmt = stmt.where(AiSuggestion.file_id == file_id)
    if status:
        stmt = stmt.where(AiSuggestion.status == status)
    return [_suggestion_to_out(item) for item in session.scalars(stmt)]


def apply_curation_suggestions(session: Session, payload: AiSuggestionDecision) -> AppliedCorrection:
    suggestions = _suggestions_for_decision(session, payload, statuses={"pending"})
    if not suggestions:
        raise ValueError("No hay sugerencias pendientes que cumplan el alcance.")

    applied: list[AiSuggestion] = []
    action: AgentActionLog | None = None
    for suggestion in suggestions:
        if float(suggestion.confidence or 0) < payload.min_confidence:
            continue
        action = _apply_curation_suggestion(session, suggestion, payload.reason)
        applied.append(suggestion)

    if not applied or action is None:
        raise ValueError("Ninguna sugerencia supero el umbral de confianza.")
    session.commit()
    session.refresh(action)
    return AppliedCorrection(action=AgentActionOut.model_validate(action), suggestions=[_suggestion_to_out(item) for item in applied])


def reject_curation_suggestions(session: Session, payload: AiSuggestionDecision) -> list[AiSuggestionOut]:
    suggestions = _suggestions_for_decision(session, payload, statuses={"pending"})
    if not suggestions:
        raise ValueError("No hay sugerencias pendientes que rechazar.")
    now = datetime.now(timezone.utc)
    for suggestion in suggestions:
        suggestion.status = "rejected"
        suggestion.updated_at = now
        suggestion.suggested_value = dict(suggestion.suggested_value or {}) | {"rejection_reason": payload.reason}
    session.commit()
    return [_suggestion_to_out(item) for item in suggestions]


def list_clinical_facts(
    session: Session,
    patient_id: int | None,
    file_id: int | None,
    fact_type: str | None,
    q: str | None,
    limit: int,
    offset: int,
) -> list[ClinicalFactOut]:
    clauses = ["1 = 1"]
    params: dict[str, object] = {"limit": limit, "offset": offset}
    if patient_id is not None:
        clauses.append("patient_id = :patient_id")
        params["patient_id"] = patient_id
    if file_id is not None:
        clauses.append("file_id = :file_id")
        params["file_id"] = file_id
    if fact_type:
        clauses.append("fact_type = :fact_type")
        params["fact_type"] = fact_type
    if q:
        clauses.append("text_value ILIKE :q")
        params["q"] = f"%{q.strip()}%"
    where_sql = " AND ".join(f"({clause})" for clause in clauses)
    rows = session.execute(
        text(
            f"""
            WITH stored AS (
                SELECT
                    id,
                    file_id,
                    patient_id,
                    assertion_id,
                    insight_id,
                    source_type,
                    fact_type,
                    text_value,
                    normalized_code,
                    coding_system,
                    evidence_text,
                    confidence,
                    validation_status,
                    created_at
                FROM clinical_facts
            ),
            assertion_facts AS (
                SELECT
                    -ca.id AS id,
                    ca.file_id,
                    ca.patient_id,
                    ca.id AS assertion_id,
                    NULL::bigint AS insight_id,
                    'assertion' AS source_type,
                    ca.assertion_type AS fact_type,
                    ca.text_value,
                    ca.normalized_code,
                    ca.coding_system,
                    ca.source_span AS evidence_text,
                    ca.confidence,
                    CASE WHEN ca.needs_review THEN 'needs_review' ELSE 'extracted' END AS validation_status,
                    ca.created_at
                FROM clinical_assertions ca
                WHERE NOT EXISTS (
                    SELECT 1 FROM clinical_facts cf
                    WHERE cf.assertion_id = ca.id
                )
            )
            SELECT *
            FROM (
                SELECT * FROM stored
                UNION ALL
                SELECT * FROM assertion_facts
            ) facts
            WHERE {where_sql}
            ORDER BY created_at DESC, id DESC
            LIMIT :limit OFFSET :offset
            """
        ),
        params,
    )
    return [
        ClinicalFactOut(
            id=row.id,
            file_id=row.file_id,
            patient_id=row.patient_id,
            assertion_id=row.assertion_id,
            insight_id=row.insight_id,
            source_type=row.source_type,
            fact_type=row.fact_type,
            text_value=row.text_value,
            normalized_code=row.normalized_code,
            coding_system=row.coding_system,
            evidence_text=row.evidence_text,
            confidence=float(row.confidence),
            validation_status=row.validation_status,
            created_at=row.created_at,
        )
        for row in rows
    ]


def list_assertions(
    session: Session,
    q: str | None,
    assertion_type: str | None,
    patient_id: int | None,
    min_confidence: float | None,
    limit: int,
    offset: int,
) -> list[ClinicalAssertionOut]:
    stmt = (
        select(ClinicalAssertion, ClinicalDocument.document_date, ClinicalDocument.document_kind)
        .outerjoin(ClinicalDocument, ClinicalDocument.file_id == ClinicalAssertion.file_id)
        .order_by(ClinicalAssertion.id.desc())
        .limit(limit)
        .offset(offset)
    )
    conditions = []
    if q:
        conditions.append(ClinicalAssertion.text_value.ilike(f"%{q.strip()}%"))
    if assertion_type:
        conditions.append(ClinicalAssertion.assertion_type == assertion_type)
    if patient_id:
        conditions.append(ClinicalAssertion.patient_id == patient_id)
    if min_confidence is not None:
        conditions.append(ClinicalAssertion.confidence >= min_confidence)
    if conditions:
        stmt = stmt.where(and_(*conditions))

    return [
        ClinicalAssertionOut(
            id=item.id,
            file_id=item.file_id,
            patient_id=item.patient_id,
            document_date=document_date,
            document_kind=document_kind,
            assertion_type=item.assertion_type,
            text_value=item.text_value,
            negated=item.negated,
            temporality=item.temporality,
            confidence=float(item.confidence),
            needs_review=item.needs_review,
            source_span=item.source_span,
        )
        for item, document_date, document_kind in session.execute(stmt)
    ]


def create_case(session: Session, payload: ClinicalCaseCreate) -> ClinicalCase:
    case = ClinicalCase(
        patient_id=payload.patient_id,
        title=payload.title,
        status="draft",
        case_kind="manual",
        reconstruction_status="not_started",
        reconstruction_scope={},
        reconstruction_stats={},
        summary_sources=[],
    )
    session.add(case)
    session.commit()
    session.refresh(case)
    return _hydrate_case_patient(session, case)


def get_case(session: Session, case_id: int) -> ClinicalCase | None:
    case = session.scalar(select(ClinicalCase).options(selectinload(ClinicalCase.items)).where(ClinicalCase.id == case_id))
    return _hydrate_case_patient(session, case) if case is not None else None


def list_cases(session: Session, limit: int, offset: int) -> list[ClinicalCase]:
    cases = list(
        session.scalars(
            select(ClinicalCase)
            .options(selectinload(ClinicalCase.items))
            .order_by(ClinicalCase.updated_at.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return [_hydrate_case_patient(session, item) for item in cases]


def add_case_item(session: Session, case_id: int, payload: ClinicalCaseItemCreate) -> ClinicalCaseItem | None:
    case = session.get(ClinicalCase, case_id)
    if case is None:
        return None
    existing = _existing_case_item(session, case_id, payload.item_type, payload.file_id, payload.assertion_id)
    if existing is not None:
        return existing
    item = ClinicalCaseItem(
        case_id=case_id,
        item_type=payload.item_type,
        file_id=payload.file_id,
        assertion_id=payload.assertion_id,
        note_text=payload.note_text,
        title=payload.title,
        source_payload=payload.source_payload,
    )
    session.add(item)
    if case.summary_text:
        stats = dict(case.reconstruction_stats or {})
        stats["summary_stale"] = True
        case.reconstruction_stats = stats
    case.updated_at = datetime.now(timezone.utc)
    session.commit()
    session.refresh(item)
    return item


def add_case_evidence(session: Session, case_id: int, payload: ClinicalCaseEvidence) -> ClinicalCase | None:
    case = session.get(ClinicalCase, case_id)
    if case is None:
        return None
    for evidence in payload.evidence:
        item_payload = ClinicalCaseItemCreate(
            item_type="assertion" if evidence.item_type == "fact" and evidence.assertion_id else evidence.item_type if evidence.item_type != "fact" else "note",
            file_id=evidence.file_id,
            assertion_id=evidence.assertion_id,
            note_text=evidence.note_text if evidence.item_type != "fact" else evidence.note_text or evidence.title,
            title=evidence.title,
            source_payload=evidence.source_payload | ({"fact_id": evidence.fact_id} if evidence.fact_id is not None else {}),
        )
        if _existing_case_item(session, case_id, item_payload.item_type, item_payload.file_id, item_payload.assertion_id) is not None:
            continue
        session.add(
            ClinicalCaseItem(
                case_id=case_id,
                item_type=item_payload.item_type,
                file_id=item_payload.file_id,
                assertion_id=item_payload.assertion_id,
                note_text=item_payload.note_text,
                title=item_payload.title,
                source_payload=item_payload.source_payload,
            )
        )
    if case.summary_text:
        stats = dict(case.reconstruction_stats or {})
        stats["summary_stale"] = True
        case.reconstruction_stats = stats
    case.updated_at = datetime.now(timezone.utc)
    session.commit()
    return get_case(session, case_id)


def reconstruct_case(session: Session, payload: ClinicalCaseReconstructRequest) -> ClinicalCase:
    case = reconstruct_case_with_evidence(session, payload)
    return _hydrate_case_patient(session, case)


def reconstruction_candidates(
    session: Session,
    case_id: int,
    limit: int,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[ClinicalCaseReconstructionCandidate] | None:
    case = session.get(ClinicalCase, case_id)
    if case is None:
        return None
    if case.patient_id is None:
        return []
    person = session.get(Person, case.patient_id)
    if person is None:
        return []
    return evidence_case_reconstruction_candidates(session, case, person, limit=limit, date_from=date_from, date_to=date_to)


def summarize_case(session: Session, case_id: int, settings: ApiSettings) -> ClinicalCase | None:
    case = summarize_case_with_evidence(session, case_id, settings)
    return _hydrate_case_patient(session, case) if case is not None else None


def create_case_from_document(session: Session, payload: ClinicalCaseFromDocumentRequest) -> ClinicalCase:
    profile = get_document_clinical_profile(session, payload.file_id)
    if profile is None:
        raise ValueError("Documento no encontrado.")
    if profile.profile_status == "not_enriched":
        profile = enrich_document_profile(session, payload.file_id, DocumentEnrichRequest(refresh=False))
    if profile is None:
        raise ValueError("No se pudo enriquecer el documento.")

    case = session.get(ClinicalCase, payload.case_id) if payload.case_id else None
    if payload.case_id and case is None:
        raise ValueError("Caso no encontrado.")
    title = payload.title or _document_seed_case_title(profile)
    if case is None:
        case = ClinicalCase(
            patient_id=profile.patient_id,
            title=title,
            status="draft",
            case_kind="reconstructed",
            reconstruction_status="document_seed",
            reconstruction_scope={"seed_file_id": payload.file_id},
            reconstruction_stats={},
            summary_sources=[],
        )
        session.add(case)
        session.flush()
    else:
        case.title = payload.title or case.title
        case.case_kind = "reconstructed"
        if case.patient_id is None:
            case.patient_id = profile.patient_id
        case.reconstruction_status = "document_seed"
        case.reconstruction_scope = dict(case.reconstruction_scope or {}) | {"seed_file_id": payload.file_id}

    if _existing_case_item(session, case.id, "document", payload.file_id, None) is None:
        session.add(
            ClinicalCaseItem(
                case_id=case.id,
                item_type="document",
                file_id=payload.file_id,
                assertion_id=None,
                title=f"Documento indice #{payload.file_id}",
                note_text=None,
                source_payload={
                    "source": "document_profile",
                    "file_id": payload.file_id,
                    "profile_status": profile.profile_status,
                    "auto_eligible": True,
                },
            )
        )
    case.updated_at = datetime.now(timezone.utc)
    session.commit()

    if payload.include_patient_reconstruction and profile.patient_id is not None:
        return reconstruct_case(
            session,
            ClinicalCaseReconstructRequest(
                case_id=case.id,
                patient_id=profile.patient_id,
                title=case.title,
                limit=payload.limit,
            ),
        )
    return get_case(session, case.id) or case


def export_document_fhir(session: Session, file_id: int) -> DocumentFhirExport | None:
    profile = get_document_clinical_profile(session, file_id)
    if profile is None:
        return None
    if profile.profile_status == "not_enriched":
        profile = enrich_document_profile(session, file_id, DocumentEnrichRequest(refresh=False))
    if profile is None:
        return None
    return DocumentFhirExport(file_id=file_id, bundle=_document_profile_fhir_bundle(profile))


def rebuild_wiki(session: Session) -> int:
    session.execute(text("DELETE FROM wiki_entries WHERE source_type = 'literature'"))
    chunks = session.execute(
        select(LiteratureChunk, SourceFile.sha256)
        .join(SourceFile, SourceFile.id == LiteratureChunk.file_id)
        .order_by(LiteratureChunk.file_id, LiteratureChunk.chunk_index)
    )
    count = 0
    for chunk, sha256 in chunks:
        title = chunk.section_title or f"Literatura {sha256[:12]} #{chunk.chunk_index + 1}"
        text_es = chunk.text_es or chunk.text_original
        entry = WikiEntry(
            source_type="literature",
            file_id=chunk.file_id,
            chunk_id=chunk.id,
            title=title[:500],
            section_title=chunk.section_title,
            text_original=chunk.text_original,
            text_es=text_es,
            reference=f"sha256:{sha256} chunk:{chunk.chunk_index}",
        )
        session.add(entry)
        count += 1
    session.commit()
    session.execute(
        text(
            """
            UPDATE wiki_entries
            SET search_vector = to_tsvector('spanish', coalesce(title, '') || ' ' || coalesce(text_es, ''))
            WHERE source_type = 'literature'
            """
        )
    )
    session.commit()
    return count


def search_wiki(session: Session, q: str | None, limit: int, offset: int) -> list[WikiEntryOut]:
    stmt = select(WikiEntry).order_by(desc(WikiEntry.updated_at)).limit(limit).offset(offset)
    if q:
        needle = f"%{q.strip()}%"
        stmt = stmt.where(or_(WikiEntry.title.ilike(needle), WikiEntry.text_es.ilike(needle), WikiEntry.section_title.ilike(needle)))
    return [
        WikiEntryOut(
            id=item.id,
            source_type=item.source_type,
            file_id=item.file_id,
            chunk_id=item.chunk_id,
            title=item.title,
            section_title=item.section_title,
            text_es=item.text_es[:4000],
            reference=item.reference,
            updated_at=item.updated_at,
        )
        for item in session.scalars(stmt)
    ]


def hybrid_search(session: Session, q: str | None, limit: int, offset: int) -> list[HybridSearchResult]:
    query = (q or "").strip()
    if not query:
        return []
    rows = session.execute(
        text(
            """
            WITH ts AS (
                SELECT plainto_tsquery('spanish', :q) AS query
            ),
            assertion_hits AS (
                SELECT
                    'assertion' AS source_type,
                    ca.id AS source_id,
                    ca.file_id,
                    ca.patient_id,
                    ca.assertion_type AS title,
                    ca.text_value AS snippet,
                    ts_rank(to_tsvector('spanish', ca.text_value), ts.query) + 0.35 AS score,
                    'assertion:' || ca.id::text AS reference
                FROM clinical_assertions ca, ts
                WHERE to_tsvector('spanish', ca.text_value) @@ ts.query
                   OR ca.text_value ILIKE :like_q
            ),
            fact_hits AS (
                SELECT
                    'clinical_fact' AS source_type,
                    cf.id AS source_id,
                    cf.file_id,
                    cf.patient_id,
                    cf.fact_type AS title,
                    cf.text_value AS snippet,
                    ts_rank(to_tsvector('spanish', cf.text_value), ts.query) + 0.45 AS score,
                    'fact:' || cf.id::text AS reference
                FROM clinical_facts cf, ts
                WHERE to_tsvector('spanish', cf.text_value) @@ ts.query
                   OR cf.text_value ILIKE :like_q
            ),
            wiki_hits AS (
                SELECT
                    'wiki' AS source_type,
                    we.id AS source_id,
                    we.file_id,
                    NULL::bigint AS patient_id,
                    we.title,
                    substring(we.text_es from 1 for 900) AS snippet,
                    ts_rank(to_tsvector('spanish', coalesce(we.title, '') || ' ' || coalesce(we.text_es, '')), ts.query) + 0.2 AS score,
                    we.reference
                FROM wiki_entries we, ts
                WHERE to_tsvector('spanish', coalesce(we.title, '') || ' ' || coalesce(we.text_es, '')) @@ ts.query
                   OR we.title ILIKE :like_q
                   OR we.text_es ILIKE :like_q
            ),
            semantic_hits AS (
                SELECT
                    'semantic_chunk' AS source_type,
                    sc.id AS source_id,
                    sc.file_id,
                    NULL::bigint AS patient_id,
                    coalesce(sc.metadata->>'title', sc.metadata->>'section_title', sc.source_type) AS title,
                    substring(sc.text_es from 1 for 900) AS snippet,
                    ts_rank(to_tsvector('spanish', sc.text_es), ts.query) + 0.1 AS score,
                    sc.source_type || ':' || coalesce(sc.source_id::text, sc.id::text) AS reference
                FROM semantic_chunks sc, ts
                WHERE to_tsvector('spanish', sc.text_es) @@ ts.query
                   OR sc.text_es ILIKE :like_q
            ),
            document_hits AS (
                SELECT
                    'document' AS source_type,
                    sf.id AS source_id,
                    sf.id AS file_id,
                    cd.patient_id,
                    coalesce(cd.document_kind, sf.doc_kind, sf.doc_category, 'documento') AS title,
                    substring(coalesce(rt.text, sf.path) from 1 for 900) AS snippet,
                    CASE WHEN sf.path ILIKE :like_q THEN 0.25 ELSE 0.05 END AS score,
                    'sha256:' || sf.sha256 AS reference
                FROM source_files sf
                LEFT JOIN raw_texts rt ON rt.file_id = sf.id
                LEFT JOIN clinical_documents cd ON cd.file_id = sf.id
                WHERE sf.path ILIKE :like_q
                   OR rt.text ILIKE :like_q
            )
            SELECT *
            FROM (
                SELECT * FROM assertion_hits
                UNION ALL SELECT * FROM fact_hits
                UNION ALL SELECT * FROM wiki_hits
                UNION ALL SELECT * FROM semantic_hits
                UNION ALL SELECT * FROM document_hits
            ) hits
            ORDER BY score DESC, source_type, source_id DESC
            LIMIT :limit OFFSET :offset
            """
        ),
        {"q": query, "like_q": f"%{query}%", "limit": limit, "offset": offset},
    )
    return [
        HybridSearchResult(
            source_type=row.source_type,
            source_id=row.source_id,
            file_id=row.file_id,
            patient_id=row.patient_id,
            title=row.title,
            snippet=row.snippet,
            score=float(row.score or 0),
            reference=row.reference,
        )
        for row in rows
    ]


def export_fhir(db: Database, include_rut: bool) -> ExportResponse:
    output = Path("out") / f"fhir-{_timestamp()}.ndjson"
    count = export_fhir_ndjson(db, output, include_rut=include_rut)
    return ExportResponse(count=count, path=str(output.resolve()))


def export_dataset(db: Database, include_evidence: bool) -> ExportResponse:
    output = Path("out") / f"clinical-dataset-{_timestamp()}.jsonl"
    count = export_deidentified_dataset(db, output, include_evidence=include_evidence)
    return ExportResponse(count=count, path=str(output.resolve()))


def export_deidentified_dataset_report(db: Database, include_evidence: bool) -> DeidentifiedExportResponse:
    output = Path("out") / f"clinical-dataset-deidentified-{_timestamp()}.jsonl"
    count = export_deidentified_dataset(db, output, include_evidence=include_evidence)
    report = DeidentificationReport(
        risk_level="medium" if include_evidence else "low",
        records_exported=count,
        applied_rules=[
            "RUT/RUN chileno",
            "correos electronicos",
            "telefonos Chile",
            "ficha/folio",
            "etiquetas frecuentes de paciente/nombre",
            "direcciones explicitas",
        ],
        residual_risks=[
            "Nombres propios no etiquetados pueden persistir en texto narrativo.",
            "Fechas clinicas y combinaciones raras pueden reidentificar si se cruzan con otras fuentes.",
            "Exportar fuera del entorno local requiere revision humana adicional.",
        ],
        phi_patterns_checked=["rut", "email", "telefono", "ficha", "nombre etiquetado", "direccion"],
    )
    return DeidentifiedExportResponse(count=count, path=str(output.resolve()), report=report)


def create_job(session: Session, job_type: str, parameters: dict[str, object]) -> JobRun:
    job = JobRun(job_type=job_type, status="queued", phase="queued", parameters=parameters)
    session.add(job)
    session.commit()
    session.refresh(job)
    return job


def job_status(session: Session, job_id: int) -> JobStatus | None:
    job = session.scalar(select(JobRun).options(selectinload(JobRun.events)).where(JobRun.id == job_id))
    if job is None:
        return None
    return _job_to_status(job)


def list_jobs(session: Session, limit: int, offset: int) -> list[JobStatus]:
    stmt = (
        select(JobRun)
        .options(selectinload(JobRun.events))
        .order_by(JobRun.started_at.desc(), JobRun.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [_job_to_status(job) for job in session.scalars(stmt)]


def _job_to_status(job: JobRun) -> JobStatus:
    return JobStatus(
        id=job.id,
        job_type=job.job_type,
        status=job.status,
        phase=job.phase,
        total=job.total,
        processed=job.processed,
        saved=job.saved,
        skipped_existing=job.skipped_existing,
        failed=job.failed,
        message=job.message,
        parameters=_public_job_parameters(dict(job.parameters or {})),
        started_at=job.started_at,
        finished_at=job.finished_at,
        events=job.events[-100:],
    )


def start_scan_job(job_id: int, payload: ScanRequest, settings: ApiSettings) -> None:
    _ensure_job_queued(job_id)


def start_repair_job(job_id: int, payload: RepairRequest, settings: ApiSettings) -> None:
    _ensure_job_queued(job_id)


def start_deep_scan_job(job_id: int, payload: DeepScanRequest, settings: ApiSettings) -> None:
    _ensure_job_queued(job_id)


def start_ocr_scan_job(job_id: int, payload: OcrScanRequest, settings: ApiSettings) -> None:
    _ensure_job_queued(job_id)


def start_document_enrich_job(job_id: int, payload: DocumentEnrichBatchRequest, settings: ApiSettings) -> None:
    _ensure_job_queued(job_id)


def _ensure_job_queued(job_id: int) -> None:
    with SessionLocal() as session:
        job = session.get(JobRun, job_id)
        if job is None:
            return
        if job.status not in _TERMINAL_JOB_STATUSES and job.status != "running":
            job.status = "queued"
            job.phase = job.phase or "queued"
            session.commit()


def _run_scan_job(job_id: int, payload: ScanRequest, settings: ApiSettings) -> None:
    _job_update(job_id, status="running", phase="discovering", message="Buscando archivos")
    app_config = AppConfig.from_env()
    app_config = AppConfig(
        database_url=settings.database_url,
        rut_hash_secret=app_config.rut_hash_secret,
        store_plain_rut=app_config.store_plain_rut,
        ollama_url=settings.ollama_url,
        ollama_model=settings.ollama_model,
    )
    db = Database(settings.database_url)
    db.init_schema()
    folder = Path(payload.folder).expanduser().resolve()
    if not folder.exists() or not folder.is_dir():
        _job_fail(job_id, f"Carpeta no encontrada: {folder}")
        return

    extraction = ExtractionConfig(
        pdf_min_chars=payload.pdf_min_chars,
        pdf_sample_min_chars=payload.pdf_sample_min_chars,
        max_file_mb=payload.max_file_mb,
        max_text_chars=payload.max_text_mb * 1024 * 1024,
    )
    options = PipelineOptions(
        root=folder,
        workers=payload.workers,
        keep_raw_text=payload.keep_raw_text,
        translate_literature=payload.translate_literature,
        extraction=extraction,
    )
    files = scan_files(folder)
    _job_update(job_id, total=len(files), phase="hashing", message="Calculando hashes")
    existing_hashes = db.existing_hashes()
    futures = {}
    saved = skipped_existing = failed = processed = 0
    with ThreadPoolExecutor(max_workers=payload.workers) as executor:
        for path in files:
            sha256 = hash_file(path)
            if sha256 in existing_hashes:
                skipped_existing += 1
            else:
                futures[executor.submit(process_file, path, app_config, options, sha256)] = path
            processed += 1
            if processed % 50 == 0:
                _job_update(job_id, processed=processed, skipped_existing=skipped_existing)
        _job_update(job_id, processed=0, total=len(futures), skipped_existing=skipped_existing, phase="processing")
        with db.connect() as conn:
            for index, future in enumerate(as_completed(futures), start=1):
                try:
                    processed_file = future.result()
                    db.save_processed_file_in_connection(conn, processed_file, keep_raw_text=payload.keep_raw_text)
                    conn.commit()
                    saved += 1
                except Exception as exc:
                    conn.rollback()
                    failed += 1
                    _job_event(job_id, "error", f"Fallo de extraccion/guardado ({type(exc).__name__})")
                if index % 10 == 0:
                    _job_update(job_id, processed=index, saved=saved, failed=failed)
        _job_update(job_id, processed=len(futures), saved=saved, failed=failed)
    _job_update(job_id, status="completed", phase="completed", message="Escaneo terminado", finished_at=datetime.now(timezone.utc))


def _run_repair_job(job_id: int, payload: RepairRequest, settings: ApiSettings) -> None:
    db = Database(settings.database_url)
    db.init_schema()
    try:
        _job_update(job_id, status="running", phase="repair", message="Optimizando base")
        if payload.temporary_files:
            count = db.mark_temporary_files_skipped()
            _job_event(job_id, "info", f"Temporales omitidos: {count}")
        if payload.dates:
            result = db.backfill_clinical_document_dates()
            _job_event(job_id, "info", f"Fechas clinicas: {result['updated']} actualizadas")
        if payload.kinds:
            result = db.backfill_clinical_kinds()
            _job_event(job_id, "info", f"Tipos clinicos: {result['updated']} actualizados")
        if payload.literature:
            result = db.rebuild_literature_chunks()
            _job_event(job_id, "info", f"Literatura: {result['chunks']} chunks")
        if payload.refresh_assertions:
            result = db.refresh_clinical_structures()
            _job_event(job_id, "info", f"Assertions: {result['assertions']} recalculadas")
        _job_update(job_id, status="completed", phase="completed", message="Reparacion terminada", finished_at=datetime.now(timezone.utc))
    except Exception as exc:
        _job_fail(job_id, f"Reparacion fallida: {type(exc).__name__}")


def _run_document_enrich_job(job_id: int, payload: DocumentEnrichBatchRequest) -> None:
    try:
        scope_data = payload.scope.model_dump(mode="json", exclude_none=True) if payload.scope else {}
        scope = DocumentScope.model_validate(scope_data)
        if payload.scope is None:
            scope.status = "extracted"
            scope.doc_category = "clinical"
            scope.min_chars = 1
            scope.issue_flags = ["missing_profile"]
        scope.limit = min(payload.limit, scope.limit)
        _job_update(job_id, status="running", phase="selecting", message="Seleccionando documentos para ficha clinica")
        with SessionLocal() as session:
            preview = preview_document_scope(session, scope)
        selected = min(preview.total, payload.limit)
        _job_update(job_id, total=selected, processed=0, saved=0, skipped_existing=0, failed=0, phase="profiling")
        if not preview.items:
            _job_update(
                job_id,
                status="completed",
                phase="completed",
                message="No hay documentos pendientes para ficha clinica.",
                finished_at=datetime.now(timezone.utc),
            )
            return

        enriched = skipped = failed = 0
        for index, item in enumerate(preview.items[: payload.limit], start=1):
            try:
                with SessionLocal() as session:
                    if not payload.refresh and session.get(DocumentClinicalProfile, item.file_id) is not None:
                        skipped += 1
                    else:
                        profile = enrich_document_profile(
                            session,
                            item.file_id,
                            DocumentEnrichRequest(use_ai=payload.use_ai, refresh=payload.refresh),
                        )
                        if profile is None:
                            skipped += 1
                        else:
                            enriched += 1
            except Exception as exc:
                failed += 1
                _job_event(job_id, "error", f"Documento {item.file_id}: fallo ficha ({type(exc).__name__})")
            if index % 5 == 0 or index == selected:
                _job_update(job_id, processed=index, saved=enriched, skipped_existing=skipped, failed=failed)
        _job_update(
            job_id,
            status="completed",
            phase="completed",
            processed=len(preview.items[: payload.limit]),
            saved=enriched,
            skipped_existing=skipped,
            failed=failed,
            message=f"Fichas clinicas: {enriched} creadas/actualizadas, {skipped} omitidas, {failed} fallos.",
            finished_at=datetime.now(timezone.utc),
        )
    except Exception as exc:
        _job_fail(job_id, f"Enriquecimiento de documentos fallido: {type(exc).__name__}")


def _run_deep_scan_job(job_id: int, payload: DeepScanRequest, settings: ApiSettings) -> None:
    if not check_ollama(settings.ollama_url, timeout=5):
        _job_fail(job_id, "Ollama no disponible. Levanta Ollama local antes de ejecutar barrido profundo.")
        return

    try:
        agent_task_id = _agent_task_id_for_job(job_id)
        _job_update(job_id, status="running", phase="selecting", message="Seleccionando documentos para IA")
        with SessionLocal() as session:
            candidates = _deep_scan_candidates(session, payload)
        _job_update(job_id, total=len(candidates), processed=0, phase="ai", message="Analizando documentos con Ollama")
        if not candidates:
            _job_update(job_id, status="completed", phase="completed", message="No hay documentos pendientes para barrido profundo", finished_at=datetime.now(timezone.utc))
            return

        saved = 0
        failed = 0
        for index, candidate in enumerate(candidates, start=1):
            try:
                insight = _analyze_document_with_ai(candidate, payload, settings)
                with SessionLocal() as session:
                    applied = _save_ai_insight(session, candidate, insight, payload, settings, agent_task_id=agent_task_id)
                saved += 1
                if applied:
                    _job_event(job_id, "info", f"Documento {candidate['file_id']}: sugerencias aplicadas")
            except Exception as exc:
                failed += 1
                _job_event(job_id, "error", f"Documento {candidate['file_id']}: fallo IA ({type(exc).__name__})")
            _job_update(job_id, processed=index, saved=saved, failed=failed)

        _job_update(
            job_id,
            status="completed",
            phase="completed",
            message=f"Barrido profundo terminado: {saved} insights, {failed} fallos",
            finished_at=datetime.now(timezone.utc),
        )
    except Exception as exc:
        _job_fail(job_id, f"Barrido profundo fallido: {type(exc).__name__}")


def _run_ocr_scan_job(job_id: int, payload: OcrScanRequest, settings: ApiSettings) -> None:
    try:
        scope = payload.scope or DocumentScope(status="skipped_unreadable_pdf", limit=payload.limit)
        if scope.status is None and not scope.issue_flags:
            scope.status = "skipped_unreadable_pdf"
        scope.limit = min(scope.limit, payload.limit)
        _job_update(job_id, status="running", phase="selecting", message="Seleccionando candidatos OCR")
        with SessionLocal() as session:
            preview = preview_document_scope(session, scope)
        selected = min(preview.total, payload.limit)
        _job_update(job_id, total=selected, processed=0, phase="guarded")
        if not payload.ocr_enabled:
            _job_update(
                job_id,
                status="completed",
                phase="completed",
                message="OCR no ejecutado: requiere activacion explicita en tercera pasada.",
                skipped_existing=selected,
                finished_at=datetime.now(timezone.utc),
            )
            return
        _job_update(
            job_id,
            status="completed",
            phase="completed",
            message=(
                "OCR solicitado y alcance registrado. Motor OCR externo no esta configurado en este hito; "
                "no se modificaron textos ni PHI."
            ),
            skipped_existing=selected,
            finished_at=datetime.now(timezone.utc),
        )
    except Exception as exc:
        _job_fail(job_id, f"OCR fallido antes de procesar documentos: {type(exc).__name__}")


def _deep_scan_candidates(session: Session, payload: DeepScanRequest) -> list[dict[str, object]]:
    condition = _deep_scan_condition(payload.issue)
    existing_filter = "" if payload.refresh_existing else "AND dai.id IS NULL"
    scope_where, scope_params = _document_scope_where(payload.scope)
    rows = session.execute(
        text(
            f"""
            SELECT
                sf.id AS file_id,
                sf.path,
                sf.doc_category,
                coalesce(cd.document_kind, sf.doc_kind) AS document_kind,
                cd.document_date,
                cd.patient_id,
                rt.text
            FROM clinical_documents cd
            JOIN source_files sf ON sf.id = cd.file_id
            JOIN raw_texts rt ON rt.file_id = sf.id
            LEFT JOIN persons p ON p.id = cd.patient_id
            LEFT JOIN document_ai_insights dai ON dai.file_id = sf.id
            WHERE ({condition})
              {existing_filter}
              AND ({scope_where})
              AND length(rt.text) >= 80
            ORDER BY
                CASE WHEN cd.patient_id IS NULL THEN 0 ELSE 1 END,
                CASE WHEN cd.document_date IS NULL THEN 0 ELSE 1 END,
                CASE WHEN cd.document_kind IS NULL OR cd.document_kind IN ('otro', 'unknown', '') THEN 0 ELSE 1 END,
                sf.processed_at DESC,
                sf.id DESC
            LIMIT :limit
            """
        ),
        scope_params | {"limit": payload.limit},
    )
    return [
        {
            "file_id": row.file_id,
            "path": row.path,
            "doc_category": row.doc_category,
            "document_kind": row.document_kind,
            "document_date": row.document_date.isoformat() if row.document_date else None,
            "patient_id": row.patient_id,
            "text": row.text,
        }
        for row in rows
    ]


def _deep_scan_condition(issue: str) -> str:
    conditions = {
        "priority": """
            cd.patient_id IS NULL
            OR cd.document_date IS NULL
            OR cd.document_kind IS NULL
            OR cd.document_kind IN ('otro', 'unknown', '')
            OR NOT EXISTS (
                SELECT 1 FROM clinical_assertions ca
                WHERE ca.file_id = cd.file_id
            )
            OR EXISTS (
                SELECT 1 FROM clinical_assertions ca
                WHERE ca.file_id = cd.file_id AND ca.needs_review = true
            )
        """,
        "missing_date": "cd.document_date IS NULL",
        "missing_patient": "cd.patient_id IS NULL",
        "unknown_kind": "cd.document_kind IS NULL OR cd.document_kind IN ('otro', 'unknown', '')",
        "no_assertions": """
            NOT EXISTS (
                SELECT 1 FROM clinical_assertions ca
                WHERE ca.file_id = cd.file_id
            )
        """,
        "needs_review": """
            EXISTS (
                SELECT 1 FROM clinical_assertions ca
                WHERE ca.file_id = cd.file_id AND ca.needs_review = true
            )
        """,
        "all_clinical": "cd.id IS NOT NULL",
    }
    return conditions.get(issue, conditions["priority"])


def _document_scope_where(scope: DocumentScope | None) -> tuple[str, dict[str, object]]:
    if scope is None:
        scope = DocumentScope()
    clauses = ["1 = 1"]
    params: dict[str, object] = {}
    if scope.folder_path:
        folder_prefix = scope.folder_path.rstrip("/\\")
        params["folder_path"] = f"{folder_prefix}%"
        clauses.append("sf.path ILIKE :folder_path")
    if scope.subfolder_path:
        params["subfolder_path"] = f"%{scope.subfolder_path.strip()}%"
        clauses.append("sf.path ILIKE :subfolder_path")
    if scope.file_ids:
        params["file_ids"] = list(scope.file_ids)
        clauses.append("sf.id = ANY(:file_ids)")
    if scope.sha256:
        params["sha256"] = scope.sha256
        clauses.append("sf.sha256 = :sha256")
    if scope.patient_id is not None:
        params["patient_id"] = scope.patient_id
        clauses.append("cd.patient_id = :patient_id")
    if scope.rut_last4:
        params["rut_last4"] = scope.rut_last4
        clauses.append("p.rut_last4 = :rut_last4")
    if scope.doc_category:
        params["doc_category"] = scope.doc_category
        clauses.append("sf.doc_category = :doc_category")
    if scope.document_kind:
        params["document_kind"] = scope.document_kind
        clauses.append("coalesce(cd.document_kind, sf.doc_kind) = :document_kind")
    if scope.status:
        params["status"] = scope.status
        clauses.append("sf.status = :status")
    if scope.date_from:
        params["date_from"] = scope.date_from
        clauses.append("cd.document_date >= :date_from")
    if scope.date_to:
        params["date_to"] = scope.date_to
        clauses.append("cd.document_date <= :date_to")
    if scope.extension:
        extension = scope.extension.lower()
        params["extension"] = extension if extension.startswith(".") else f".{extension}"
        clauses.append("lower(sf.extension) = :extension")
    if scope.min_chars is not None:
        params["min_chars"] = scope.min_chars
        clauses.append("sf.extracted_chars >= :min_chars")
    if scope.max_chars is not None:
        params["max_chars"] = scope.max_chars
        clauses.append("sf.extracted_chars <= :max_chars")
    if scope.has_assertions is not None:
        exists = "EXISTS" if scope.has_assertions else "NOT EXISTS"
        clauses.append(f"{exists} (SELECT 1 FROM clinical_assertions ca_scope WHERE ca_scope.file_id = sf.id)")
    if scope.needs_review is not None:
        exists = "EXISTS" if scope.needs_review else "NOT EXISTS"
        clauses.append(
            f"{exists} (SELECT 1 FROM clinical_assertions ca_review WHERE ca_review.file_id = sf.id AND ca_review.needs_review = true)"
        )
    for flag in scope.issue_flags or []:
        clauses.append(_scope_issue_condition(flag))
    return " AND ".join(f"({clause})" for clause in clauses), params


def _scope_issue_condition(flag: str) -> str:
    normalized = flag.strip().lower().replace(" ", "_").replace("-", "_")
    conditions = {
        "missing_date": "cd.id IS NOT NULL AND cd.document_date IS NULL",
        "sin_fecha": "cd.id IS NOT NULL AND cd.document_date IS NULL",
        "missing_patient": "cd.id IS NOT NULL AND cd.patient_id IS NULL",
        "sin_paciente": "cd.id IS NOT NULL AND cd.patient_id IS NULL",
        "unknown_kind": """
            sf.doc_category IS NULL
            OR sf.doc_category = 'unknown'
            OR cd.document_kind IS NULL
            OR cd.document_kind IN ('otro', 'unknown', '')
        """,
        "tipo_dudoso": """
            sf.doc_category IS NULL
            OR sf.doc_category = 'unknown'
            OR cd.document_kind IS NULL
            OR cd.document_kind IN ('otro', 'unknown', '')
        """,
        "failed": "sf.status LIKE 'failed%'",
        "fallo": "sf.status LIKE 'failed%'",
        "no_assertions": """
            cd.id IS NOT NULL
            AND NOT EXISTS (
                SELECT 1 FROM clinical_assertions ca_scope
                WHERE ca_scope.file_id = sf.id
            )
        """,
        "sin_assertions": """
            cd.id IS NOT NULL
            AND NOT EXISTS (
                SELECT 1 FROM clinical_assertions ca_scope
                WHERE ca_scope.file_id = sf.id
            )
        """,
        "needs_review": """
            EXISTS (
                SELECT 1 FROM clinical_assertions ca_scope
                WHERE ca_scope.file_id = sf.id AND ca_scope.needs_review = true
            )
        """,
        "requiere_revision": """
            EXISTS (
                SELECT 1 FROM clinical_assertions ca_scope
                WHERE ca_scope.file_id = sf.id AND ca_scope.needs_review = true
            )
        """,
        "missing_profile": """
            sf.status = 'extracted'
            AND sf.doc_category = 'clinical'
            AND sf.extracted_chars > 0
            AND rt.file_id IS NOT NULL
            AND NOT EXISTS (
                SELECT 1 FROM document_clinical_profiles dcp_scope
                WHERE dcp_scope.file_id = sf.id
            )
        """,
        "sin_ficha": """
            sf.status = 'extracted'
            AND sf.doc_category = 'clinical'
            AND sf.extracted_chars > 0
            AND rt.file_id IS NOT NULL
            AND NOT EXISTS (
                SELECT 1 FROM document_clinical_profiles dcp_scope
                WHERE dcp_scope.file_id = sf.id
            )
        """,
        "no_profile_facts": """
            sf.status = 'extracted'
            AND sf.doc_category = 'clinical'
            AND sf.extracted_chars > 0
            AND rt.file_id IS NOT NULL
            AND (
                NOT EXISTS (
                    SELECT 1 FROM document_clinical_profiles dcp_scope
                    WHERE dcp_scope.file_id = sf.id
                )
                OR NOT EXISTS (
                    SELECT 1 FROM clinical_facts cf_scope
                    WHERE cf_scope.file_id = sf.id
                      AND cf_scope.source_type = 'document_profile'
                )
            )
        """,
        "ocr_candidate": "sf.status = 'skipped_unreadable_pdf' OR (sf.extension = '.pdf' AND sf.extracted_chars < 80)",
        "unreadable_pdf": "sf.status = 'skipped_unreadable_pdf'",
        "literature_not_indexed": """
            sf.doc_category = 'literature'
            AND NOT EXISTS (
                SELECT 1 FROM wiki_entries we_scope
                WHERE we_scope.file_id = sf.id
            )
        """,
    }
    return conditions.get(normalized, "1 = 1")


def _scope_row_flags(row: object) -> list[str]:
    flags: list[str] = []
    if getattr(row, "status", "") == "skipped_unreadable_pdf":
        flags.append("ocr_candidate")
    if str(getattr(row, "status", "")).startswith("failed"):
        flags.append("failed")
    if getattr(row, "patient_id", None) is None and getattr(row, "document_kind", None) is not None:
        flags.append("missing_patient")
    if getattr(row, "document_date", None) is None and getattr(row, "document_kind", None) is not None:
        flags.append("missing_date")
    if getattr(row, "document_kind", None) in (None, "", "otro", "unknown"):
        flags.append("unknown_kind")
    if (getattr(row, "assertion_count", 0) or 0) == 0 and getattr(row, "document_kind", None) is not None:
        flags.append("no_assertions")
    if getattr(row, "has_review", False):
        flags.append("needs_review")
    if getattr(row, "profile_status", None) is None:
        flags.append("missing_profile")
    return flags


def _path_tail(path_value: str | None) -> str:
    if not path_value:
        return ""
    parts = path_value.replace("\\", "/").split("/")
    return "/".join(part for part in parts[-3:] if part)


def _infer_agent_task(message: str) -> str:
    value = message.lower()
    if "ocr" in value:
        return "ocr_scan"
    if any(word in value for word in ("profund", "deep", "entender", "analiza")):
        return "deep_scan"
    if any(word in value for word in ("wiki", "referencia")):
        return "wiki_rebuild"
    if any(word in value for word in ("indice", "catalog", "reindex")):
        return "reindex"
    if any(word in value for word in ("tradu", "ingles", "english")):
        return "translate"
    if any(word in value for word in ("repara", "corrige", "repair")):
        return "repair"
    return "audit"


def _agent_default_title(task_type: str) -> str:
    labels = {
        "audit": "Auditoria local",
        "deep_scan": "Barrido profundo IA",
        "ocr_scan": "Tercera pasada OCR",
        "repair": "Reparacion de base",
        "translate": "Traduccion de literatura",
        "reindex": "Reconstruccion de indices",
        "wiki_rebuild": "Reconstruccion de wiki",
        "catalog": "Catalogos clinicos",
    }
    return labels.get(task_type, "Tarea PacMed")


def _run_agent_task(task_id: int, settings: ApiSettings) -> None:
    try:
        with SessionLocal() as session:
            task = session.get(AgentTask, task_id)
            if task is None:
                return
            task.status = "running"
            task.phase = "starting"
            task.updated_at = datetime.now(timezone.utc)
            session.commit()

        if task.task_type == "audit":
            _run_agent_audit(task_id)
        elif task.task_type == "deep_scan":
            _run_agent_deep_scan(task_id, settings)
        elif task.task_type == "ocr_scan":
            _run_agent_ocr_scan(task_id, settings)
        elif task.task_type == "repair":
            _run_agent_repair(task_id, settings)
        elif task.task_type == "wiki_rebuild":
            _run_agent_wiki(task_id)
        elif task.task_type in ("reindex", "catalog"):
            _run_agent_reindex(task_id)
        elif task.task_type == "translate":
            _run_agent_translate(task_id, settings)
        else:
            _agent_finish(task_id, status="failed", phase="failed", result={"error": "Tipo de tarea no soportado"})
    except Exception as exc:
        _agent_finish(task_id, status="failed", phase="failed", result={"error": type(exc).__name__})


def _run_agent_audit(task_id: int) -> None:
    with SessionLocal() as session:
        task = session.get(AgentTask, task_id)
        if task is None:
            return
        scope = DocumentScope.model_validate(task.scope or {})
        preview = preview_document_scope(session, scope)
        summary = curation_summary(session)
        recommendations = [item.model_dump(mode="json") for item in agent_recommendations(session)]
        _agent_step(session, task, "scope_preview", "completed", "Alcance evaluado sin cargar texto completo", {"scope": task.scope}, {"total": preview.total})
        _agent_step(
            session,
            task,
            "quality_audit",
            "completed",
            "Colas de curacion calculadas",
            {},
            summary.model_dump(mode="json"),
        )
        task.status = "completed"
        task.phase = "completed"
        task.result = {
            "scope_total": preview.total,
            "sample": [item.model_dump(mode="json") for item in preview.items[:20]],
            "curation": summary.model_dump(mode="json"),
            "recommendations": recommendations,
        }
        task.updated_at = datetime.now(timezone.utc)
        task.finished_at = datetime.now(timezone.utc)
        session.commit()


def _run_agent_deep_scan(task_id: int, settings: ApiSettings) -> None:
    with SessionLocal() as session:
        task = session.get(AgentTask, task_id)
        if task is None:
            return
        params = task.parameters or {}
        request = DeepScanRequest(
            issue=str(params.get("issue") or "priority"),
            limit=int(params.get("limit") or 25),
            max_chars=int(params.get("max_chars") or 8000),
            apply_suggestions=bool(params.get("apply_suggestions") or False),
            refresh_existing=bool(params.get("refresh_existing") or False),
            scope=DocumentScope.model_validate(task.scope or {}),
        )
        job_parameters = request.model_dump(mode="json") | {"_agent_task_id": task.id}
        job = JobRun(job_type="deep_scan", status="queued", phase="queued", parameters=job_parameters)
        session.add(job)
        session.flush()
        _add_agent_step(session, task, "job_start", "completed", "Barrido profundo lanzado", {"job_type": "deep_scan"}, {"job_id": job.id})
        session.add(
            AgentActionLog(
                task_id=task.id,
                action_type="start_job",
                target_type="job_run",
                target_id=str(job.id),
                description="Agente lanzo barrido profundo IA",
                before_payload={},
                after_payload={"job_id": job.id, "scope": task.scope},
                rollback_payload={},
                confidence=1,
            )
        )
        task.status = "running"
        task.phase = "delegated"
        task.result = {"job_id": job.id, "job_type": "deep_scan"}
        task.updated_at = datetime.now(timezone.utc)
        session.commit()


def _run_agent_ocr_scan(task_id: int, settings: ApiSettings) -> None:
    with SessionLocal() as session:
        task = session.get(AgentTask, task_id)
        if task is None:
            return
        params = task.parameters or {}
        request = OcrScanRequest(
            scope=DocumentScope.model_validate(task.scope or {"status": "skipped_unreadable_pdf"}),
            limit=int(params.get("limit") or 25),
            ocr_enabled=bool(params.get("ocr_enabled") or False),
            engine=str(params.get("engine") or "external"),
            max_pages=int(params.get("max_pages") or 20),
        )
        job_parameters = request.model_dump(mode="json") | {"_agent_task_id": task.id}
        job = JobRun(job_type="ocr_scan", status="queued", phase="queued", parameters=job_parameters)
        session.add(job)
        session.flush()
        _add_agent_step(session, task, "job_start", "completed", "Tercera pasada OCR registrada", {"job_type": "ocr_scan"}, {"job_id": job.id})
        session.add(
            AgentActionLog(
                task_id=task.id,
                action_type="start_job",
                target_type="job_run",
                target_id=str(job.id),
                description="Agente registro tercera pasada OCR gobernada por alcance.",
                before_payload={},
                after_payload={"job_id": job.id, "scope": task.scope, "ocr_enabled": request.ocr_enabled},
                rollback_payload={},
                confidence=1,
            )
        )
        task.status = "running"
        task.phase = "delegated"
        task.result = {"job_id": job.id, "job_type": "ocr_scan", "ocr_enabled": request.ocr_enabled}
        task.updated_at = datetime.now(timezone.utc)
        session.commit()


def _run_agent_repair(task_id: int, settings: ApiSettings) -> None:
    with SessionLocal() as session:
        task = session.get(AgentTask, task_id)
        if task is None:
            return
        params = task.parameters or {}
        request = RepairRequest(
            dates=bool(params.get("dates", True)),
            kinds=bool(params.get("kinds", True)),
            literature=bool(params.get("literature", True)),
            temporary_files=bool(params.get("temporary_files", True)),
            refresh_assertions=bool(params.get("refresh_assertions", False)),
        )
        job_parameters = request.model_dump(mode="json") | {"_agent_task_id": task.id}
        job = JobRun(job_type="repair", status="queued", phase="queued", parameters=job_parameters)
        session.add(job)
        session.flush()
        _add_agent_step(session, task, "job_start", "completed", "Reparacion lanzada", {"job_type": "repair"}, {"job_id": job.id})
        session.add(
            AgentActionLog(
                task_id=task.id,
                action_type="start_job",
                target_type="job_run",
                target_id=str(job.id),
                description="Agente lanzo reparacion auditable de base.",
                before_payload={},
                after_payload={"job_id": job.id, "scope": task.scope},
                rollback_payload={},
                confidence=1,
            )
        )
        task.status = "running"
        task.phase = "delegated"
        task.result = {"job_id": job.id, "job_type": "repair"}
        task.updated_at = datetime.now(timezone.utc)
        session.commit()


def _run_agent_wiki(task_id: int) -> None:
    with SessionLocal() as session:
        task = session.get(AgentTask, task_id)
        if task is None:
            return
        entries = rebuild_wiki(session)
        _agent_step(session, task, "wiki_rebuild", "completed", "Wiki reconstruida desde literatura", {}, {"entries": entries})
        task.status = "completed"
        task.phase = "completed"
        task.result = {"entries": entries}
        task.updated_at = datetime.now(timezone.utc)
        task.finished_at = datetime.now(timezone.utc)
        session.commit()


def _run_agent_reindex(task_id: int) -> None:
    with SessionLocal() as session:
        task = session.get(AgentTask, task_id)
        if task is None:
            return
        result = rebuild_semantic_index(session, DocumentScope.model_validate(task.scope or {}))
        _agent_step(session, task, "semantic_index", "completed", "Indice hibrido reconstruido", {"scope": task.scope}, result)
        task.status = "completed"
        task.phase = "completed"
        task.result = result
        task.updated_at = datetime.now(timezone.utc)
        task.finished_at = datetime.now(timezone.utc)
        session.commit()


def _run_agent_translate(task_id: int, settings: ApiSettings) -> None:
    if not check_ollama(settings.ollama_url, timeout=5):
        _agent_finish(task_id, status="failed", phase="failed", result={"error": "Ollama no disponible"})
        return
    translated = 0
    with SessionLocal() as session:
        task = session.get(AgentTask, task_id)
        if task is None:
            return
        scope = DocumentScope.model_validate(task.scope or {"doc_category": "literature", "limit": 5})
        where_sql, params = _document_scope_where(scope)
        rows = session.execute(
            text(
                f"""
                SELECT lc.id, lc.text_original
                FROM literature_chunks lc
                JOIN source_files sf ON sf.id = lc.file_id
                LEFT JOIN clinical_documents cd ON cd.file_id = sf.id
                LEFT JOIN persons p ON p.id = cd.patient_id
                LEFT JOIN raw_texts rt ON rt.file_id = sf.id
                WHERE {where_sql}
                  AND lc.text_es IS NULL
                  AND length(lc.text_original) > 40
                ORDER BY lc.file_id, lc.chunk_index
                LIMIT :limit
                """
            ),
            params | {"limit": min(scope.limit, 20)},
        ).all()
        _agent_step(session, task, "translate_select", "completed", "Chunks de literatura seleccionados", {"scope": task.scope}, {"chunks": len(rows)})
        for row in rows:
            chunk = session.get(LiteratureChunk, row.id)
            if chunk is None:
                continue
            chunk.text_es = translate_to_spanish(row.text_original[:4000], settings.ollama_url, settings.ollama_model, timeout=180)
            translated += 1
        task.status = "completed"
        task.phase = "completed"
        task.result = {"translated_chunks": translated}
        task.updated_at = datetime.now(timezone.utc)
        task.finished_at = datetime.now(timezone.utc)
        session.commit()


def _agent_step(
    session: Session,
    task: AgentTask,
    tool_name: str,
    status: str,
    message: str,
    input_summary: dict[str, object],
    output_summary: dict[str, object],
) -> None:
    _add_agent_step(session, task, tool_name, status, message, input_summary, output_summary)
    session.commit()


def _add_agent_step(
    session: Session,
    task: AgentTask,
    tool_name: str,
    status: str,
    message: str,
    input_summary: dict[str, object],
    output_summary: dict[str, object],
) -> None:
    current = session.scalar(select(func.count()).select_from(AgentStep).where(AgentStep.task_id == task.id)) or 0
    session.add(
        AgentStep(
            task_id=task.id,
            step_index=int(current) + 1,
            tool_name=tool_name,
            status=status,
            message=message,
            input_summary=_json_safe(input_summary),
            output_summary=_json_safe(output_summary),
            finished_at=datetime.now(timezone.utc),
        )
    )
    task.updated_at = datetime.now(timezone.utc)


def _agent_finish(task_id: int, status: str, phase: str, result: dict[str, object]) -> None:
    with SessionLocal() as session:
        task = session.get(AgentTask, task_id)
        if task is None:
            return
        task.status = status
        task.phase = phase
        task.result = _json_safe(result)
        task.updated_at = datetime.now(timezone.utc)
        task.finished_at = datetime.now(timezone.utc)
        session.commit()


def _analyze_document_with_ai(candidate: dict[str, object], payload: DeepScanRequest, settings: ApiSettings) -> dict[str, object]:
    text_excerpt = _ai_excerpt(str(candidate["text"]), payload.max_chars)
    prompt = _deep_scan_prompt(candidate, text_excerpt)
    raw = generate_text(prompt, settings.ollama_url, settings.ollama_model, timeout=240)
    parsed = _parse_ai_json(raw)
    parsed["_raw_text"] = raw[:20000]
    parsed["_source_excerpt_chars"] = len(text_excerpt)
    return parsed


def _deep_scan_prompt(candidate: dict[str, object], text_excerpt: str) -> str:
    return (
        "Eres PacMed, un asistente medico local para estructurar documentos clinicos ya extraidos. "
        "Usa SOLO el texto entregado. No inventes datos. Si un dato no esta claro, usa null o []. "
        "Responde exclusivamente JSON valido, sin markdown. No repitas RUT completo en el resumen. "
        "Cada evidence debe ser una cita textual breve del documento fuente; no uses Si, No, N/A ni inferencias sin cita. "
        "Omite cualquier item clinico si no tienes una cita textual suficiente. "
        "Calibra confidence entre 0.0 y 1.0: 0.85 si el dato esta explicito, 0.65 si se infiere de una linea clara, "
        "0.40 o menos si es dudoso.\n\n"
        "Esquema JSON requerido:\n"
        "{\n"
        '  "doc_category": "clinical|literature|administrative|unknown",\n'
        '  "document_kind": "ingreso|epicrisis|evolucion|entrega_turno|laboratorio|imagen|receta|interconsulta|procedimiento|protocolo|otro",\n'
        '  "document_date": "YYYY-MM-DD o null",\n'
        '  "confidence": 0.75,\n'
        '  "summary_es": "resumen clinico breve en espanol, maximo 900 caracteres",\n'
        '  "problems": [{"text": "...", "evidence": "..."}],\n'
        '  "medications": [{"name": "...", "dose": null, "frequency": null, "evidence": "..."}],\n'
        '  "exams": [{"name": "...", "value": null, "date": null, "evidence": "..."}],\n'
        '  "procedures": [{"text": "...", "evidence": "..."}],\n'
        '  "care_plan": [{"text": "...", "evidence": "..."}],\n'
        '  "warnings": [{"text": "...", "evidence": "..."}]\n'
        "}\n\n"
        f"Contexto actual PacMed: categoria={candidate.get('doc_category')}, tipo={candidate.get('document_kind')}, "
        f"fecha={candidate.get('document_date')}, paciente_id={candidate.get('patient_id')}\n\n"
        f"Texto del documento:\n{text_excerpt}"
    )


def _save_ai_insight(
    session: Session,
    candidate: dict[str, object],
    insight: dict[str, object],
    payload: DeepScanRequest,
    settings: ApiSettings,
    agent_task_id: int | None = None,
) -> bool:
    file_id = int(candidate["file_id"])
    existing = session.scalar(select(DocumentAiInsight).where(DocumentAiInsight.file_id == file_id))
    if existing is None:
        existing = DocumentAiInsight(file_id=file_id, model=settings.ollama_model, prompt_version=DEEP_SCAN_PROMPT_VERSION)
        session.add(existing)

    confidence = _ai_confidence(insight.get("confidence"), fallback=0.5)
    existing.model = settings.ollama_model
    existing.prompt_version = DEEP_SCAN_PROMPT_VERSION
    existing.status = "completed"
    existing.doc_category = _valid_string(insight.get("doc_category"))
    existing.document_kind = _valid_string(insight.get("document_kind"))
    existing.document_date = _parse_ai_date(insight.get("document_date"))
    existing.confidence = confidence
    existing.summary_es = _valid_string(insight.get("summary_es"))
    existing.problems = _as_list_of_dicts(insight.get("problems"))
    existing.medications = _as_list_of_dicts(insight.get("medications"))
    existing.exams = _as_list_of_dicts(insight.get("exams"))
    existing.procedures = _as_list_of_dicts(insight.get("procedures"))
    existing.care_plan = _as_list_of_dicts(insight.get("care_plan"))
    existing.warnings = _as_list_of_dicts(insight.get("warnings"))
    existing.raw_response = {key: value for key, value in insight.items() if key != "_raw_text"} | {"raw_text": insight.get("_raw_text")}
    existing.source_excerpt_chars = int(insight.get("_source_excerpt_chars") or 0)
    existing.updated_at = datetime.now(timezone.utc)
    session.flush()
    _create_ai_suggestions(session, file_id, existing, agent_task_id=agent_task_id)
    applied = False

    if payload.apply_suggestions and confidence >= 0.65:
        applied = _apply_ai_suggestions(session, file_id, existing, agent_task_id=agent_task_id)
        existing.applied_to_document = applied
    else:
        existing.applied_to_document = False

    session.commit()
    return applied


def _apply_ai_suggestions(
    session: Session,
    file_id: int,
    insight: DocumentAiInsight,
    agent_task_id: int | None = None,
) -> bool:
    suggestions = list(
        session.scalars(
            select(AiSuggestion)
            .where(AiSuggestion.file_id == file_id, AiSuggestion.status == "pending", AiSuggestion.confidence >= 0.65)
            .order_by(AiSuggestion.confidence.desc(), AiSuggestion.id.asc())
        )
    )
    applied = False
    for suggestion in suggestions:
        if suggestion.task_id is None:
            suggestion.task_id = agent_task_id
        _apply_curation_suggestion(session, suggestion, "Aplicacion automatica autorizada por deep scan.")
        applied = True
    return applied


def _create_ai_suggestions(
    session: Session,
    file_id: int,
    insight: DocumentAiInsight,
    agent_task_id: int | None = None,
) -> None:
    source = session.get(SourceFile, file_id)
    document = session.scalar(select(ClinicalDocument).where(ClinicalDocument.file_id == file_id))
    if source is None:
        return
    session.execute(
        text("DELETE FROM ai_suggestions WHERE insight_id = :insight_id AND status = 'pending'"),
        {"insight_id": insight.id},
    )
    current_payload = _source_document_payload(source, document)
    rows: list[AiSuggestion] = []
    if insight.doc_category and source.doc_category in (None, "", "unknown"):
        rows.append(
            _new_suggestion(
                insight,
                agent_task_id,
                "metadata",
                "doc_category",
                {"doc_category": insight.doc_category},
                {"doc_category": source.doc_category},
                None,
            )
        )
    current_kind = document.document_kind if document else source.doc_kind
    if insight.document_kind and current_kind in (None, "", "otro", "unknown"):
        rows.append(
            _new_suggestion(
                insight,
                agent_task_id,
                "metadata",
                "document_kind",
                {"document_kind": insight.document_kind},
                {"document_kind": current_kind},
                None,
            )
        )
    if insight.document_date and (document is None or document.document_date is None):
        rows.append(
            _new_suggestion(
                insight,
                agent_task_id,
                "metadata",
                "document_date",
                {"document_date": insight.document_date.isoformat()},
                {"document_date": document.document_date.isoformat() if document and document.document_date else None},
                None,
            )
        )
    for fact in _fact_suggestions_from_insight(insight):
        rows.append(
            _new_suggestion(
                insight,
                agent_task_id,
                "clinical_fact",
                str(fact["fact_type"]),
                fact,
                current_payload,
                _valid_evidence_text(fact.get("evidence")),
                confidence=_ai_confidence(fact.get("confidence"), fallback=float(insight.confidence or 0.5)),
            )
        )
    session.add_all(rows)


def _new_suggestion(
    insight: DocumentAiInsight,
    task_id: int | None,
    suggestion_type: str,
    target_field: str,
    suggested_value: dict[str, object],
    current_value: dict[str, object],
    evidence_text: str | None,
    confidence: float | None = None,
) -> AiSuggestion:
    return AiSuggestion(
        insight_id=insight.id,
        file_id=insight.file_id,
        task_id=task_id,
        suggestion_type=suggestion_type,
        target_field=target_field,
        suggested_value=_json_safe(suggested_value),
        current_value=_json_safe(current_value),
        evidence_text=evidence_text,
        confidence=_bounded_confidence(confidence if confidence is not None else insight.confidence),
        status="pending",
        updated_at=datetime.now(timezone.utc),
    )


def _fact_suggestions_from_insight(insight: DocumentAiInsight) -> list[dict[str, object]]:
    facts: list[dict[str, object]] = []
    for item in insight.problems or []:
        text_value = _valid_string(item.get("text") or item.get("name"))
        evidence = _valid_evidence_text(item.get("evidence"))
        if text_value and evidence:
            facts.append({"fact_type": "diagnosis", "text_value": text_value, "evidence": evidence, "confidence": item.get("confidence")})
    for item in insight.medications or []:
        name = _valid_string(item.get("name") or item.get("text"))
        evidence = _valid_evidence_text(item.get("evidence"))
        if name and evidence:
            dose = _valid_string(item.get("dose"))
            frequency = _valid_string(item.get("frequency"))
            suffix = " ".join(part for part in (dose, frequency) if part)
            facts.append(
                {
                    "fact_type": "medication",
                    "text_value": f"{name} {suffix}".strip(),
                    "evidence": evidence,
                    "confidence": item.get("confidence"),
                }
            )
    for item in insight.exams or []:
        name = _valid_string(item.get("name") or item.get("text"))
        evidence = _valid_evidence_text(item.get("evidence"))
        if name and evidence:
            value = _valid_string(item.get("value"))
            facts.append(
                {
                    "fact_type": "observation",
                    "text_value": f"{name}: {value}".strip(": ") if value else name,
                    "evidence": evidence,
                    "confidence": item.get("confidence"),
                }
            )
    for item in insight.procedures or []:
        text_value = _valid_string(item.get("text") or item.get("name"))
        evidence = _valid_evidence_text(item.get("evidence"))
        if text_value and evidence:
            facts.append({"fact_type": "procedure", "text_value": text_value, "evidence": evidence, "confidence": item.get("confidence")})
    for item in insight.care_plan or []:
        text_value = _valid_string(item.get("text") or item.get("plan"))
        evidence = _valid_evidence_text(item.get("evidence"))
        if text_value and evidence:
            facts.append({"fact_type": "care_plan", "text_value": text_value, "evidence": evidence, "confidence": item.get("confidence")})
    for item in insight.warnings or []:
        text_value = _valid_string(item.get("text") or item.get("warning"))
        evidence = _valid_evidence_text(item.get("evidence"))
        if text_value and evidence:
            facts.append({"fact_type": "warning", "text_value": text_value, "evidence": evidence, "confidence": item.get("confidence")})
    return facts[:60]


def _suggestions_for_decision(session: Session, payload: AiSuggestionDecision, statuses: set[str]) -> list[AiSuggestion]:
    stmt = select(AiSuggestion).order_by(AiSuggestion.confidence.desc(), AiSuggestion.id.asc())
    if payload.suggestion_ids:
        stmt = stmt.where(AiSuggestion.id.in_(payload.suggestion_ids))
    elif payload.file_id is not None:
        stmt = stmt.where(AiSuggestion.file_id == payload.file_id)
    else:
        raise ValueError("Debes indicar suggestion_ids o file_id.")
    if statuses:
        stmt = stmt.where(AiSuggestion.status.in_(statuses))
    return list(session.scalars(stmt))


def _apply_curation_suggestion(session: Session, suggestion: AiSuggestion, reason: str | None = None) -> AgentActionLog:
    if suggestion.status != "pending":
        raise ValueError("La sugerencia no esta pendiente.")
    source = session.get(SourceFile, suggestion.file_id)
    if source is None:
        raise ValueError("Documento fuente no existe.")
    document = session.scalar(select(ClinicalDocument).where(ClinicalDocument.file_id == suggestion.file_id))
    if document is None:
        document = ClinicalDocument(file_id=suggestion.file_id, extracted_jsonb={}, confidence=0.5)
        session.add(document)
        session.flush()

    before_payload = {
        "suggestion_status": suggestion.status,
        "source": _source_document_payload(source, document),
    }
    created_assertion_id: int | None = None
    created_fact_id: int | None = None
    changed = False

    if suggestion.suggestion_type == "metadata":
        changed = _apply_metadata_suggestion(source, document, suggestion)
    elif suggestion.suggestion_type == "clinical_fact":
        evidence = _valid_evidence_text(suggestion.evidence_text)
        if evidence is None:
            raise ValueError("La sugerencia no tiene evidencia textual suficiente.")
        if float(suggestion.confidence or 0.0) < 0.65:
            raise ValueError("La sugerencia no alcanza la confianza minima para aplicar.")
        suggestion.evidence_text = evidence
        assertion = _assertion_from_suggestion(suggestion, document)
        session.add(assertion)
        session.flush()
        created_assertion_id = assertion.id
        fact = ClinicalFact(
            file_id=suggestion.file_id,
            patient_id=document.patient_id,
            assertion_id=assertion.id,
            insight_id=suggestion.insight_id,
            source_type="ai_suggestion",
            fact_type=assertion.assertion_type,
            text_value=assertion.text_value,
            normalized_code=None,
            coding_system=None,
            evidence_text=suggestion.evidence_text,
            confidence=float(suggestion.confidence or 0.5),
            validation_status="validated",
        )
        session.add(fact)
        session.flush()
        created_fact_id = fact.id
        changed = True
    else:
        raise ValueError(f"Tipo de sugerencia no soportado: {suggestion.suggestion_type}")

    if not changed:
        raise ValueError("La sugerencia no produjo cambios aplicables.")
    after_payload = {
        "suggestion_status": "applied",
        "source": _source_document_payload(source, document),
        "created_assertion_id": created_assertion_id,
        "created_fact_id": created_fact_id,
        "reason": reason,
    }
    action = AgentActionLog(
        task_id=suggestion.task_id,
        action_type="apply_ai_suggestion",
        target_type="ai_suggestion",
        target_id=str(suggestion.id),
        description=f"Aplicada sugerencia IA: {suggestion.target_field}",
        before_payload=before_payload,
        after_payload=after_payload,
        rollback_payload=before_payload | {"created_assertion_id": created_assertion_id, "created_fact_id": created_fact_id},
        confidence=float(suggestion.confidence or 0.5),
    )
    session.add(action)
    session.flush()
    suggestion.status = "applied"
    suggestion.applied_action_id = action.id
    suggestion.updated_at = datetime.now(timezone.utc)
    suggestion.applied_at = datetime.now(timezone.utc)
    return action


def _apply_metadata_suggestion(source: SourceFile, document: ClinicalDocument, suggestion: AiSuggestion) -> bool:
    value = suggestion.suggested_value or {}
    if suggestion.target_field == "doc_category":
        doc_category = _valid_string(value.get("doc_category"))
        if doc_category and source.doc_category in (None, "", "unknown"):
            source.doc_category = doc_category
            return True
    if suggestion.target_field == "document_kind":
        kind = _valid_string(value.get("document_kind"))
        if kind and document.document_kind in (None, "", "otro", "unknown"):
            document.document_kind = kind
            source.doc_kind = kind
            return True
    if suggestion.target_field == "document_date":
        parsed_date = _parse_ai_date(value.get("document_date"))
        if parsed_date and document.document_date is None:
            document.document_date = parsed_date
            return True
    return False


def _assertion_from_suggestion(suggestion: AiSuggestion, document: ClinicalDocument) -> ClinicalAssertion:
    value = suggestion.suggested_value or {}
    text_value = _valid_string(value.get("text_value") or value.get("text") or value.get("name"))
    if not text_value:
        raise ValueError("La sugerencia no tiene texto clinico aplicable.")
    return ClinicalAssertion(
        file_id=suggestion.file_id,
        patient_id=document.patient_id,
        assertion_type=_valid_assertion_type(suggestion.target_field),
        text_value=text_value,
        normalized_code=None,
        coding_system=None,
        negated=False,
        temporality=None,
        source_span=suggestion.evidence_text,
        source_start=None,
        source_end=None,
        confidence=float(suggestion.confidence or 0.5),
        needs_review=False,
    )


def _valid_assertion_type(value: str) -> str:
    normalized = value.strip().lower()
    aliases = {
        "problem": "diagnosis",
        "problems": "diagnosis",
        "diagnosis": "diagnosis",
        "medications": "medication",
        "medication": "medication",
        "exam": "observation",
        "exams": "observation",
        "observation": "observation",
        "procedure": "procedure",
        "procedures": "procedure",
        "plan": "care_plan",
        "care_plan": "care_plan",
        "warning": "warning",
    }
    return aliases.get(normalized, normalized[:80] or "clinical_fact")


def _suggestion_to_out(item: AiSuggestion) -> AiSuggestionOut:
    return AiSuggestionOut(
        id=item.id,
        insight_id=item.insight_id,
        file_id=item.file_id,
        task_id=item.task_id,
        suggestion_type=item.suggestion_type,
        target_field=item.target_field,
        suggested_value=item.suggested_value or {},
        current_value=item.current_value or {},
        evidence_text=item.evidence_text,
        confidence=float(item.confidence or 0),
        status=item.status,
        applied_action_id=item.applied_action_id,
        created_at=item.created_at,
        updated_at=item.updated_at,
        applied_at=item.applied_at,
    )


def _rollback_ai_suggestion_action(session: Session, action: AgentActionLog) -> None:
    rollback = action.rollback_payload or {}
    suggestion_id = int(action.target_id or 0)
    suggestion = session.get(AiSuggestion, suggestion_id)
    created_fact_id = rollback.get("created_fact_id")
    created_assertion_id = rollback.get("created_assertion_id")
    if created_fact_id:
        fact = session.get(ClinicalFact, int(created_fact_id))
        if fact is not None:
            session.delete(fact)
    if created_assertion_id:
        assertion = session.get(ClinicalAssertion, int(created_assertion_id))
        if assertion is not None:
            session.delete(assertion)

    source_payload = (rollback.get("source") or {}) if isinstance(rollback.get("source"), dict) else {}
    file_id = suggestion.file_id if suggestion else None
    if file_id is None:
        after_payload = action.after_payload or {}
        created = after_payload.get("source") if isinstance(after_payload.get("source"), dict) else {}
        file_id = created.get("file_id") if isinstance(created, dict) else None
    if suggestion is not None:
        file_id = suggestion.file_id
        suggestion.status = str(rollback.get("suggestion_status") or "pending")
        suggestion.applied_action_id = None
        suggestion.applied_at = None
        suggestion.updated_at = datetime.now(timezone.utc)
    if file_id is None:
        return
    source = session.get(SourceFile, int(file_id))
    document = session.scalar(select(ClinicalDocument).where(ClinicalDocument.file_id == int(file_id)))
    if source is None:
        return
    source_data = source_payload.get("source") or {}
    document_data = source_payload.get("clinical_document") or {}
    if "doc_category" in source_data:
        source.doc_category = source_data.get("doc_category")
    if "doc_kind" in source_data:
        source.doc_kind = source_data.get("doc_kind")
    if document is not None:
        if "document_kind" in document_data:
            document.document_kind = document_data.get("document_kind")
        if "document_date" in document_data:
            document.document_date = _parse_ai_date(document_data.get("document_date"))


def _source_document_payload(source: SourceFile, document: ClinicalDocument | None) -> dict[str, object]:
    return {
        "file_id": source.id,
        "source": {
            "doc_category": source.doc_category,
            "doc_kind": source.doc_kind,
        },
        "clinical_document": {
            "document_kind": document.document_kind if document else None,
            "document_date": document.document_date.isoformat() if document and document.document_date else None,
        },
    }


def _pipeline_queue(
    session: Session,
    *,
    key: str,
    label: str,
    detail: str,
    scope: DocumentScope,
    priority: str = "medium",
    job_type: str = "document_enrich",
    limit: int = 250,
) -> PipelineQueue:
    scope.limit = limit
    preview = preview_document_scope(session, scope)
    return PipelineQueue(
        key=key,
        label=label,
        detail=detail,
        total=preview.total,
        priority=priority,  # type: ignore[arg-type]
        job_type=job_type,  # type: ignore[arg-type]
        scope=scope.model_dump(mode="json", exclude_none=True),
        limit=limit,
    )


def _hydrate_case_patient(session: Session, case: ClinicalCase) -> ClinicalCase:
    setattr(case, "patient_rut_norm", None)
    setattr(case, "patient_rut_last4", None)
    setattr(case, "patient_rut_hash", None)
    if case.case_kind is None:
        case.case_kind = "manual"
    if case.reconstruction_status is None:
        case.reconstruction_status = "not_started"
    if case.reconstruction_scope is None:
        case.reconstruction_scope = {}
    if case.reconstruction_stats is None:
        case.reconstruction_stats = {}
    if case.patient_id is not None:
        person = session.get(Person, case.patient_id)
        if person is not None:
            setattr(case, "patient_rut_norm", person.rut_norm)
            setattr(case, "patient_rut_last4", person.rut_last4)
            setattr(case, "patient_rut_hash", person.rut_hash)
    return case


def _resolve_reconstruction_person(
    session: Session,
    patient_id: int | None,
    rut_norm: str | None,
    rut_last4: str | None,
) -> Person:
    if patient_id is not None:
        person = session.get(Person, patient_id)
        if person is None:
            raise ValueError("Paciente no encontrado.")
        return person

    if rut_norm:
        normalized = normalize_rut(rut_norm)
        if normalized is None:
            raise ValueError("RUT chileno invalido.")
        person = session.scalar(select(Person).where(Person.rut_norm == normalized))
        if person is None:
            raise ValueError("No hay paciente indexado con ese RUT.")
        return person

    if rut_last4:
        last4 = re.sub(r"\D", "", rut_last4)[-4:]
        if len(last4) != 4:
            raise ValueError("rut_last4 debe tener 4 digitos.")
        people = list(session.scalars(select(Person).where(Person.rut_last4 == last4).order_by(Person.id.asc()).limit(20)))
        if not people:
            raise ValueError("No hay paciente indexado con esos ultimos 4 digitos.")
        if len(people) > 1:
            ids = ", ".join(f"#{person.id}" for person in people[:10])
            raise ValueError(f"rut_last4 ambiguo; elige patient_id. Candidatos: {ids}.")
        return people[0]

    raise ValueError("Debes indicar patient_id, rut_norm o rut_last4.")


def _default_reconstructed_case_title(person: Person) -> str:
    if person.rut_norm:
        return f"Caso reconstruido {person.rut_norm}"
    return f"Caso reconstruido paciente #{person.id}"


def _rut_text_patterns(rut_norm: str | None) -> list[str]:
    if not rut_norm or "-" not in rut_norm:
        return []
    body, dv = rut_norm.upper().split("-", 1)
    body_digits = re.sub(r"\D", "", body)
    if not body_digits or not dv:
        return []
    dotted = f"{int(body_digits):,}".replace(",", ".")
    variants = [f"{body_digits}-{dv}", f"{body_digits}{dv}", f"{dotted}-{dv}", f"{dotted} {dv}"]
    return [f"%{variant}%" for variant in dict.fromkeys(variants)]


def _existing_case_item(
    session: Session,
    case_id: int,
    item_type: str,
    file_id: int | None,
    assertion_id: int | None,
) -> ClinicalCaseItem | None:
    if item_type == "assertion" and assertion_id is not None:
        return session.scalar(
            select(ClinicalCaseItem).where(
                ClinicalCaseItem.case_id == case_id,
                ClinicalCaseItem.item_type == "assertion",
                ClinicalCaseItem.assertion_id == assertion_id,
            )
        )
    if item_type == "document" and file_id is not None:
        return session.scalar(
            select(ClinicalCaseItem).where(
                ClinicalCaseItem.case_id == case_id,
                ClinicalCaseItem.item_type == "document",
                ClinicalCaseItem.file_id == file_id,
            )
        )
    return None


def _case_reconstruction_candidates(
    session: Session,
    case: ClinicalCase,
    person: Person,
    limit: int,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[ClinicalCaseReconstructionCandidate]:
    documents = _case_document_candidates(session, case, person, limit, date_from, date_to)
    assertions = _case_assertion_candidates(session, case, person, limit, date_from, date_to)
    return documents + assertions


def _case_document_candidates(
    session: Session,
    case: ClinicalCase,
    person: Person,
    limit: int,
    date_from: date | None,
    date_to: date | None,
) -> list[ClinicalCaseReconstructionCandidate]:
    params: dict[str, object] = {"patient_id": person.id, "limit": limit}
    match_clauses = ["cd.patient_id = :patient_id"]
    for idx, pattern in enumerate(_rut_text_patterns(person.rut_norm)):
        key = f"rut_pattern_{idx}"
        params[key] = pattern
        match_clauses.append(f"rt.text ILIKE :{key}")
    date_clauses: list[str] = []
    if date_from:
        params["date_from"] = date_from
        date_clauses.append("cd.document_date >= :date_from")
    if date_to:
        params["date_to"] = date_to
        date_clauses.append("cd.document_date <= :date_to")
    date_sql = " AND ".join(f"({item})" for item in date_clauses)
    if date_sql:
        date_sql = f"AND {date_sql}"
    rows = session.execute(
        text(
            f"""
            WITH assertion_counts AS (
                SELECT
                    file_id,
                    count(*) AS assertion_count,
                    bool_or(needs_review) AS has_review
                FROM clinical_assertions
                GROUP BY file_id
            )
            SELECT
                sf.id AS file_id,
                sf.path,
                sf.status,
                sf.doc_category,
                coalesce(cd.document_kind, sf.doc_kind) AS document_kind,
                cd.document_date,
                cd.patient_id,
                coalesce(p.rut_norm, :rut_norm) AS rut_norm,
                coalesce(p.rut_last4, :rut_last4) AS rut_last4,
                sf.extracted_chars,
                coalesce(ac.assertion_count, 0) AS assertion_count,
                coalesce(ac.has_review, false) AS has_review,
                CASE WHEN cd.patient_id = :patient_id THEN 'patient_id' ELSE 'rut_text' END AS match_type,
                left(coalesce(rt.text, ''), 300) AS snippet
            FROM source_files sf
            LEFT JOIN clinical_documents cd ON cd.file_id = sf.id
            LEFT JOIN persons p ON p.id = cd.patient_id
            LEFT JOIN raw_texts rt ON rt.file_id = sf.id
            LEFT JOIN assertion_counts ac ON ac.file_id = sf.id
            WHERE ({" OR ".join(f"({item})" for item in match_clauses)})
              {date_sql}
            ORDER BY
                CASE WHEN cd.patient_id = :patient_id THEN 0 ELSE 1 END,
                cd.document_date DESC NULLS LAST,
                sf.id DESC
            LIMIT :limit
            """
        ),
        params | {"rut_norm": person.rut_norm, "rut_last4": person.rut_last4},
    )
    candidates: list[ClinicalCaseReconstructionCandidate] = []
    for row in rows:
        already = _existing_case_item(session, case.id, "document", row.file_id, None) is not None
        auto_eligible = _document_candidate_auto_eligible(row)
        candidates.append(
            ClinicalCaseReconstructionCandidate(
                item_type="document",
                file_id=row.file_id,
                assertion_id=None,
                patient_id=row.patient_id or person.id,
                rut_norm=row.rut_norm,
                rut_last4=row.rut_last4,
                path_tail=_path_tail(row.path),
                document_date=row.document_date,
                document_kind=row.document_kind,
                title=_candidate_document_title(row),
                snippet=_clean_snippet(row.snippet),
                match_type=row.match_type,
                candidate_reason=_document_candidate_reason(row, already, auto_eligible),
                auto_eligible=auto_eligible,
                already_in_case=already,
                issue_flags=_scope_row_flags(row),
                extracted_chars=row.extracted_chars,
                assertion_count=row.assertion_count or 0,
                confidence=None,
            )
        )
    return candidates


def _case_assertion_candidates(
    session: Session,
    case: ClinicalCase,
    person: Person,
    limit: int,
    date_from: date | None,
    date_to: date | None,
) -> list[ClinicalCaseReconstructionCandidate]:
    params: dict[str, object] = {"patient_id": person.id, "limit": limit}
    date_clauses: list[str] = []
    if date_from:
        params["date_from"] = date_from
        date_clauses.append("cd.document_date >= :date_from")
    if date_to:
        params["date_to"] = date_to
        date_clauses.append("cd.document_date <= :date_to")
    date_sql = " AND ".join(f"({item})" for item in date_clauses)
    if date_sql:
        date_sql = f"AND {date_sql}"
    rows = session.execute(
        text(
            f"""
            SELECT
                ca.id AS assertion_id,
                ca.file_id,
                ca.patient_id,
                ca.assertion_type,
                ca.text_value,
                ca.source_span,
                ca.confidence,
                ca.needs_review,
                sf.path,
                sf.status,
                sf.doc_category,
                coalesce(cd.document_kind, sf.doc_kind) AS document_kind,
                cd.document_date,
                sf.extracted_chars,
                p.rut_norm,
                p.rut_last4
            FROM clinical_assertions ca
            JOIN source_files sf ON sf.id = ca.file_id
            LEFT JOIN clinical_documents cd ON cd.file_id = ca.file_id
            LEFT JOIN persons p ON p.id = ca.patient_id
            WHERE ca.patient_id = :patient_id
              {date_sql}
            ORDER BY ca.confidence DESC, cd.document_date DESC NULLS LAST, ca.id DESC
            LIMIT :limit
            """
        ),
        params,
    )
    candidates: list[ClinicalCaseReconstructionCandidate] = []
    for row in rows:
        already = _existing_case_item(session, case.id, "assertion", row.file_id, row.assertion_id) is not None
        confidence = float(row.confidence or 0.0)
        auto_eligible = row.status == "extracted" and row.doc_category == "clinical" and confidence >= 0.65 and not bool(row.needs_review)
        reason = "ya agregado" if already else "assertion de alta confianza" if auto_eligible else "assertion requiere revision"
        candidates.append(
            ClinicalCaseReconstructionCandidate(
                item_type="assertion",
                file_id=row.file_id,
                assertion_id=row.assertion_id,
                patient_id=row.patient_id,
                rut_norm=row.rut_norm,
                rut_last4=row.rut_last4,
                path_tail=_path_tail(row.path),
                document_date=row.document_date,
                document_kind=row.document_kind,
                title=f"{row.assertion_type}: {str(row.text_value)[:120]}",
                snippet=_clean_snippet(row.source_span or row.text_value),
                match_type="patient_id",
                candidate_reason=reason,
                auto_eligible=auto_eligible,
                already_in_case=already,
                issue_flags=["needs_review"] if row.needs_review else [],
                extracted_chars=row.extracted_chars,
                assertion_count=None,
                confidence=confidence,
            )
        )
    return candidates


def _document_candidate_auto_eligible(row: object) -> bool:
    return (
        getattr(row, "status", None) == "extracted"
        and getattr(row, "doc_category", None) == "clinical"
        and (getattr(row, "extracted_chars", 0) or 0) > 0
        and (getattr(row, "document_date", None) is not None or (getattr(row, "assertion_count", 0) or 0) > 0)
    )


def _document_candidate_reason(row: object, already: bool, auto_eligible: bool) -> str:
    if already:
        return "ya agregado"
    if getattr(row, "status", None) != "extracted":
        return "no extraido"
    if getattr(row, "doc_category", None) != "clinical":
        return "no clinico"
    if (getattr(row, "extracted_chars", 0) or 0) <= 0:
        return "sin texto extraido"
    if getattr(row, "document_date", None) is None and (getattr(row, "assertion_count", 0) or 0) == 0:
        return "sin fecha ni assertions"
    if auto_eligible and getattr(row, "match_type", None) == "rut_text":
        return "RUT encontrado en texto fuente"
    if auto_eligible:
        return "documento clinico filtrado"
    return "candidato dudoso"


def _candidate_document_title(row: object) -> str:
    date_label = getattr(row, "document_date", None) or "sin fecha"
    kind = getattr(row, "document_kind", None) or "documento"
    return f"{kind} - {date_label}"


def _clean_snippet(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = " ".join(value.split())
    return cleaned[:300] if cleaned else None


def _case_sources(session: Session, case: ClinicalCase) -> list[dict[str, object]]:
    sources: list[dict[str, object]] = []
    for idx, item in enumerate(case.items, start=1):
        label = f"S{idx}"
        if item.item_type == "assertion" and item.assertion_id:
            assertion = session.get(ClinicalAssertion, item.assertion_id)
            if assertion:
                sources.append({"label": label, "kind": "assertion", "id": assertion.id, "text": assertion.text_value})
        elif item.item_type == "document" and item.file_id:
            detail = document_detail(session, item.file_id)
            if detail and detail.text:
                sources.append({"label": label, "kind": "document", "id": detail.file_id, "text": detail.text[:6000]})
        elif item.note_text:
            sources.append({"label": label, "kind": "note", "id": item.id, "text": item.note_text})
    return sources


def _case_prompt(title: str, sources: list[dict[str, object]]) -> str:
    source_text = "\n\n".join(f"[{item['label']}] {item['text']}" for item in sources)
    return (
        "Eres un asistente medico local. Resume un caso clinico real usando solo las fuentes citadas. "
        "No inventes datos. Incluye secciones: problema actual, antecedentes, evolucion, tratamientos, "
        "examenes, pendientes y fuentes. Cita cada afirmacion con [S#].\n\n"
        f"Titulo del caso: {title}\n\nFuentes:\n{source_text}"
    )


def _profile_patient_id(
    session: Session,
    clinical_document: ClinicalDocument | None,
    profile_json: dict[str, Any],
) -> int | None:
    if clinical_document is not None and clinical_document.patient_id is not None:
        return clinical_document.patient_id
    patient = profile_json.get("patient") if isinstance(profile_json.get("patient"), dict) else {}
    rut_norm = normalize_rut(str(patient.get("rut_norm") or "")) if patient else None
    if not rut_norm:
        return None
    person = session.scalar(select(Person).where(Person.rut_norm == rut_norm))
    return person.id if person else None


def _profile_fact_payload(profile_json: dict[str, Any], db_facts: list[ClinicalFact]) -> list[dict[str, Any]]:
    rows_by_key: dict[tuple[str, str], ClinicalFact] = {}
    for fact in db_facts:
        rows_by_key.setdefault((fact.fact_type, _normalize_fact_key(fact.text_value)), fact)

    payload: list[dict[str, Any]] = []
    domains = profile_json.get("domains") if isinstance(profile_json.get("domains"), dict) else {}
    for domain, facts in domains.items():
        if not isinstance(facts, list):
            continue
        for fact in facts:
            if not isinstance(fact, dict):
                continue
            fact_type = str(fact.get("fact_type") or domain)
            text_value = str(fact.get("text_value") or "")
            row = rows_by_key.get((fact_type, _normalize_fact_key(text_value)))
            payload.append(
                {
                    **fact,
                    "id": row.id if row else None,
                    "file_id": row.file_id if row else None,
                    "patient_id": row.patient_id if row else None,
                    "source_type": row.source_type if row else "document_profile",
                    "validation_status": row.validation_status if row else "extracted",
                }
            )
    if payload:
        return payload

    return [
        {
            "id": fact.id,
            "file_id": fact.file_id,
            "patient_id": fact.patient_id,
            "source_type": fact.source_type,
            "fact_type": fact.fact_type,
            "domain": FACT_TYPE_DOMAIN.get(fact.fact_type, fact.fact_type),
            "text_value": fact.text_value,
            "evidence_text": fact.evidence_text,
            "confidence": float(fact.confidence or 0),
            "validation_status": fact.validation_status,
        }
        for fact in db_facts
    ]


FACT_TYPE_DOMAIN = {
    "diagnosis": "diagnoses",
    "history": "history",
    "medication": "medications",
    "observation": "observations",
    "procedure": "procedures",
    "care_plan": "care_plan",
    "warning": "warnings",
    "follow_up": "follow_up",
}


def _normalize_fact_key(value: object) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip().lower())


def _document_seed_case_title(profile: DocumentClinicalProfileOut) -> str:
    patient = profile.profile_json.get("patient") if isinstance(profile.profile_json.get("patient"), dict) else {}
    episode = profile.profile_json.get("episode") if isinstance(profile.profile_json.get("episode"), dict) else {}
    name = patient.get("name") if isinstance(patient, dict) else None
    rut = patient.get("rut_norm") if isinstance(patient, dict) else None
    kind = episode.get("document_kind") if isinstance(episode, dict) else None
    date_label = episode.get("document_date") or episode.get("discharge_date") if isinstance(episode, dict) else None
    identity = name or rut or f"documento #{profile.file_id}"
    suffix = f" - {date_label}" if date_label else ""
    return f"Caso desde {kind or 'documento clinico'}: {identity}{suffix}"[:500]


def _document_profile_fhir_bundle(profile: DocumentClinicalProfileOut) -> dict[str, Any]:
    profile_json = profile.profile_json or {}
    patient = profile_json.get("patient") if isinstance(profile_json.get("patient"), dict) else {}
    episode = profile_json.get("episode") if isinstance(profile_json.get("episode"), dict) else {}
    patient_ref = f"Patient/patient-{profile.patient_id or profile.file_id}"
    encounter_ref = f"Encounter/encounter-{profile.file_id}"
    entries: list[dict[str, Any]] = [
        {
            "resource": {
                "resourceType": "Patient",
                "id": f"patient-{profile.patient_id or profile.file_id}",
                "identifier": _fhir_identifiers(patient),
                "name": [{"text": patient.get("name")}] if patient.get("name") else [],
                "gender": _fhir_gender(patient.get("gender")),
                "extension": _fhir_age_extension(patient.get("age")),
            }
        },
        {
            "resource": {
                "resourceType": "Encounter",
                "id": f"encounter-{profile.file_id}",
                "status": "finished" if episode.get("discharge_date") else "unknown",
                "class": {"code": "IMP", "display": "inpatient"},
                "subject": {"reference": patient_ref},
                "period": {"start": episode.get("admission_date"), "end": episode.get("discharge_date")},
                "serviceProvider": {"display": episode.get("origin_hospital")},
                "type": [{"text": episode.get("document_kind")}],
            }
        },
    ]
    for index, fact in enumerate(profile.facts, start=1):
        resource = _fact_to_fhir_resource(profile.file_id, index, fact, patient_ref, encounter_ref)
        if resource:
            entries.append({"resource": resource})
    return {
        "resourceType": "Bundle",
        "type": "collection",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "entry": entries,
    }


def _fhir_identifiers(patient: dict[str, Any]) -> list[dict[str, Any]]:
    rut = patient.get("rut_norm")
    if not rut:
        return []
    return [{"system": "urn:oid:2.16.152.1.10.6.2", "value": rut, "type": {"text": "RUT/RUN Chile"}}]


def _fhir_age_extension(age: object) -> list[dict[str, Any]]:
    try:
        age_int = int(age) if age is not None else None
    except (TypeError, ValueError):
        age_int = None
    if age_int is None:
        return []
    return [{"url": "http://hl7.org/fhir/StructureDefinition/patient-age", "valueAge": {"value": age_int, "unit": "a"}}]


def _fhir_gender(value: object) -> str | None:
    normalized = str(value or "").strip().lower()
    if normalized.startswith("masc") or normalized in {"m", "male"}:
        return "male"
    if normalized.startswith("fem") or normalized in {"f", "female"}:
        return "female"
    return None


def _fact_to_fhir_resource(
    file_id: int,
    index: int,
    fact: dict[str, Any],
    patient_ref: str,
    encounter_ref: str,
) -> dict[str, Any] | None:
    fact_type = str(fact.get("fact_type") or "")
    text_value = str(fact.get("text_value") or "").strip()
    if not text_value:
        return None
    note = [{"text": str(fact.get("evidence_text") or text_value)[:1000]}]
    common = {
        "subject": {"reference": patient_ref},
        "encounter": {"reference": encounter_ref},
        "note": note,
        "extension": [
            {"url": "https://pacmed.local/fhir/source-file-id", "valueInteger": file_id},
            {"url": "https://pacmed.local/fhir/confidence", "valueDecimal": float(fact.get("confidence") or 0)},
        ],
    }
    if fact_type == "diagnosis":
        return {
            "resourceType": "Condition",
            "id": f"condition-{file_id}-{index}",
            "clinicalStatus": {"text": "unknown"},
            "code": {"text": text_value},
            **common,
        }
    if fact_type == "medication":
        return {
            "resourceType": "MedicationStatement",
            "id": f"medication-{file_id}-{index}",
            "status": "unknown",
            "medicationCodeableConcept": {"text": text_value},
            **common,
        }
    if fact_type == "observation":
        return {
            "resourceType": "Observation",
            "id": f"observation-{file_id}-{index}",
            "status": "final",
            "code": {"text": text_value[:240]},
            "valueString": text_value,
            **common,
        }
    if fact_type == "procedure":
        return {
            "resourceType": "Procedure",
            "id": f"procedure-{file_id}-{index}",
            "status": "completed",
            "code": {"text": text_value},
            **common,
        }
    if fact_type in {"care_plan", "follow_up", "warning"}:
        return {
            "resourceType": "CarePlan",
            "id": f"careplan-{file_id}-{index}",
            "status": "draft",
            "intent": "plan",
            "title": fact_type,
            "description": text_value,
            **common,
        }
    return None


def _curation_issue_condition(issue: str) -> str:
    issues = {
        "all": """
            cd.id IS NOT NULL
            AND (cd.patient_id IS NULL OR cd.document_date IS NULL)
        """,
        "missing_date": "cd.id IS NOT NULL AND cd.document_date IS NULL",
        "missing_patient": "cd.id IS NOT NULL AND cd.patient_id IS NULL",
        "unknown_kind": """
            sf.doc_category IS NULL
            OR sf.doc_category = 'unknown'
            OR cd.document_kind IS NULL
            OR cd.document_kind IN ('otro', 'unknown', '')
        """,
        "failed": "sf.status LIKE 'failed%'",
        "no_assertions": """
            cd.id IS NOT NULL
            AND NOT EXISTS (
                SELECT 1 FROM clinical_assertions ca_issue
                WHERE ca_issue.file_id = sf.id
            )
        """,
        "needs_review": """
            EXISTS (
                SELECT 1 FROM clinical_assertions ca_issue
                WHERE ca_issue.file_id = sf.id AND ca_issue.needs_review = true
            )
        """,
    }
    return issues.get(issue, issues["missing_patient"])


def _curation_item_from_row(row: object) -> DocumentCurationItem:
    return DocumentCurationItem(
        file_id=row.file_id,
        sha256=row.sha256,
        path=row.path,
        status=row.status,
        status_reason=row.status_reason,
        doc_category=row.doc_category,
        source_doc_kind=row.source_doc_kind,
        document_kind=row.document_kind,
        document_date=row.document_date,
        patient_id=row.patient_id,
        rut_norm=row.rut_norm,
        rut_last4=row.rut_last4,
        extracted_chars=row.extracted_chars,
        page_count=row.page_count,
        assertion_count=row.assertion_count or 0,
        min_assertion_confidence=float(row.min_assertion_confidence) if row.min_assertion_confidence is not None else None,
        processed_at=row.processed_at,
        text_preview=row.text_preview,
        issue_flags=_curation_flags(row),
        pending_suggestions=int(getattr(row, "pending_suggestions", 0) or 0),
        validated_facts=int(getattr(row, "validated_facts", 0) or 0),
    )


def _curation_flags(row: object) -> list[str]:
    flags: list[str] = []
    if str(row.status).startswith("failed"):
        flags.append("fallo")
    if row.doc_category in (None, "unknown") or row.document_kind in (None, "", "otro", "unknown"):
        flags.append("tipo dudoso")
    if getattr(row, "clinical_document_id", None) is not None and row.patient_id is None:
        flags.append("sin paciente")
    if getattr(row, "clinical_document_id", None) is not None and row.document_date is None:
        flags.append("sin fecha")
    if getattr(row, "clinical_document_id", None) is not None and (row.assertion_count or 0) == 0:
        flags.append("sin assertions")
    if getattr(row, "has_review", False):
        flags.append("requiere revision")
    return flags


def _clean_optional(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _ai_excerpt(text_value: str, max_chars: int) -> str:
    cleaned = re.sub(r"\n{3,}", "\n\n", text_value).strip()
    if len(cleaned) <= max_chars:
        return cleaned
    head_chars = int(max_chars * 0.72)
    tail_chars = max_chars - head_chars
    return f"{cleaned[:head_chars]}\n\n[...texto omitido para limite de contexto...]\n\n{cleaned[-tail_chars:]}"


def _parse_ai_json(raw: str) -> dict[str, object]:
    text_value = raw.strip()
    if text_value.startswith("```"):
        text_value = re.sub(r"^```(?:json)?\s*", "", text_value, flags=re.IGNORECASE)
        text_value = re.sub(r"\s*```$", "", text_value)
    try:
        data = json.loads(text_value)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text_value, flags=re.DOTALL)
        if not match:
            raise
        data = json.loads(match.group(0))
    if not isinstance(data, dict):
        raise ValueError("La respuesta IA no es un objeto JSON.")
    return data


def _valid_string(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned or cleaned.lower() in {"null", "none", "n/a", "no aplica"}:
        return None
    return cleaned[:4000]


def _valid_evidence_text(value: object) -> str | None:
    cleaned = _valid_string(value)
    if cleaned is None:
        return None
    normalized = re.sub(r"\s+", " ", cleaned).strip()
    lower = normalized.lower().strip(" .,:;")
    weak_values = {
        "si",
        "sí",
        "no",
        "n/a",
        "na",
        "null",
        "none",
        "true",
        "false",
        "s/d",
        "sd",
        "s.i.",
        "sin informacion",
        "sin información",
        "no aplica",
    }
    if lower in weak_values:
        return None
    if len(normalized) < 8:
        return None
    if " " not in normalized and len(normalized) < 12:
        return None
    return normalized[:1000]


def _parse_ai_date(value: object) -> date | None:
    cleaned = _valid_string(value)
    if cleaned is None:
        return None
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", cleaned):
        return None
    try:
        return date.fromisoformat(cleaned)
    except ValueError:
        return None


def _bounded_confidence(value: object) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.5
    return max(0.0, min(1.0, number))


def _ai_confidence(value: object, fallback: float = 0.5) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = fallback
    if number <= 0.0:
        number = fallback
    return max(0.0, min(1.0, number))


def _as_list_of_dicts(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    normalized: list[dict[str, object]] = []
    for item in value[:50]:
        if isinstance(item, dict):
            normalized.append({str(key)[:80]: _json_safe(val) for key, val in item.items()})
        elif isinstance(item, str) and item.strip():
            normalized.append({"text": item.strip()[:1000]})
    return normalized


def _json_safe(value: object) -> object:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, list):
        return [_json_safe(item) for item in value[:20]]
    if isinstance(value, dict):
        return {str(key)[:80]: _json_safe(val) for key, val in value.items()}
    return str(value)


def _job_update(job_id: int, **values: object) -> None:
    with SessionLocal() as session:
        session.execute(update(JobRun).where(JobRun.id == job_id).values(**values))
        session.commit()


def _job_event(job_id: int, level: str, message: str) -> None:
    with SessionLocal() as session:
        session.add(JobEvent(job_id=job_id, level=level, message=message[:1000]))
        session.commit()


def _job_fail(job_id: int, message: str) -> None:
    _job_event(job_id, "error", message)
    _job_update(job_id, status="failed", phase="failed", message=message[:1000], finished_at=datetime.now(timezone.utc))


def _scalar(session: Session, query: str) -> int:
    return int(session.execute(text(query)).scalar_one() or 0)


def _pct(value: int, total: int) -> float:
    if not total:
        return 0.0
    return round((100.0 * value) / total, 2)


def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def _latest_export_path(pattern: str) -> str | None:
    files = list(Path("out").glob(pattern))
    if not files:
        return None
    latest = max(files, key=lambda item: item.stat().st_mtime)
    return str(latest.resolve())
