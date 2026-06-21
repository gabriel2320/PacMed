from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

from pacmed.db import Database

from .database import get_session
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
    CaseEvidenceAuditOut,
    CaseSummaryRunOut,
    ClinicalAssertionOut,
    ClinicalCaseCreate,
    ClinicalCaseEvidence,
    ClinicalCaseFromDocumentRequest,
    ClinicalCaseItemCreate,
    ClinicalCaseItemOut,
    ClinicalCaseOut,
    ClinicalCaseReconstructRequest,
    ClinicalCaseReconstructionCandidate,
    ClinicalFactOut,
    CurationQueueSummary,
    DeidentifiedExportResponse,
    DeepScanRequest,
    DocumentBatchCreate,
    DocumentBatchOut,
    DocumentAiInsightOut,
    DocumentClinicalProfileListItem,
    DocumentClinicalProfileOut,
    DocumentCurationItem,
    DocumentCurationUpdate,
    DocumentDetail,
    DocumentEnrichBatchRequest,
    DocumentEnrichBatchResponse,
    DocumentEnrichRequest,
    DocumentFhirExport,
    DocumentScope,
    DocumentScopePreview,
    ExportRequest,
    ExportResponse,
    HandoverBatchConvertRequest,
    HandoverConvertRequest,
    HandoverConvertResponse,
    HandoverRowOut,
    HealthStatus,
    HybridSearchResult,
    JobStatus,
    OcrScanRequest,
    PatientEpisodeOut,
    PatientEvidenceItemOut,
    PatientListItem,
    PatientRegistryRowOut,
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
from .services import (
    add_case_item,
    add_case_evidence,
    agent_chat,
    agent_recommendations,
    apply_curation_suggestions,
    case_evidence_audit,
    check_ollama,
    create_case,
    create_case_from_document,
    create_agent_task,
    create_document_batch,
    create_job,
    curation_summary,
    document_detail,
    convert_handover_batch,
    convert_handover_document,
    export_dataset,
    export_deidentified_dataset_report,
    export_document_fhir,
    export_fhir,
    export_handover_rows_xlsx,
    enrich_document_batch,
    enrich_document_profile,
    get_agent_task,
    get_case,
    get_curation_document,
    get_document_clinical_profile,
    job_status,
    list_jobs,
    list_ai_insights,
    list_agent_actions,
    list_agent_tasks,
    list_cases,
    list_assertions,
    list_curation_documents,
    list_clinical_facts,
    list_curation_suggestions,
    list_document_batches,
    list_document_clinical_profiles,
    list_handover_rows,
    list_case_summary_runs,
    list_patients,
    list_patient_episodes,
    list_patient_evidence,
    list_patient_registry_rows,
    patient_timeline,
    pipeline_summary,
    preview_document_scope,
    quality_summary,
    rebuild_wiki,
    rebuild_case_evidence,
    rebuild_semantic_index,
    reject_curation_suggestions,
    reconstruct_case,
    reconstruction_candidates,
    registry_handover_summary,
    rollback_agent_action,
    search_wiki,
    hybrid_search,
    import_patient_registry_spreadsheet,
    import_patient_registry_spreadsheet_content,
    start_repair_job,
    start_deep_scan_job,
    start_document_enrich_job,
    start_job_worker,
    start_ocr_scan_job,
    start_scan_job,
    summarize_case,
    update_curation_document,
)
from .settings import ApiSettings


settings = ApiSettings.from_env()
app = FastAPI(
    title="PacMed Clinical Dashboard API",
    version="0.3.0",
    description="API local para ingesta, mineria clinica, casos y wiki PacMed.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:13000",
        "http://localhost:13000",
        "http://127.0.0.1:3000",
        "http://localhost:3000",
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup() -> None:
    Database(settings.database_url).init_schema()
    start_job_worker(settings)


@app.get("/", tags=["system"])
def root() -> dict[str, str]:
    return {"name": "PacMed API", "docs": "/docs", "openapi": "/openapi.json"}


@app.get("/health", response_model=HealthStatus, tags=["system"])
def health(session: Annotated[Session, Depends(get_session)]) -> HealthStatus:
    database_ok = False
    try:
        session.execute(text("SELECT 1"))
        database_ok = True
    except Exception:
        database_ok = False
    return HealthStatus(database=database_ok, ollama=check_ollama(settings.ollama_url), ollama_model=settings.ollama_model)


@app.get("/quality", response_model=QualitySummary, tags=["quality"])
def quality(session: Annotated[Session, Depends(get_session)]) -> QualitySummary:
    return quality_summary(session)


@app.get("/pipeline/summary", response_model=PipelineSummary, tags=["pipeline"])
def pipeline(session: Annotated[Session, Depends(get_session)]) -> PipelineSummary:
    return pipeline_summary(session)


@app.post("/registry/import-spreadsheet", response_model=SpreadsheetImportResponse, tags=["registry"])
def import_registry_spreadsheet(
    payload: SpreadsheetImportRequest,
    session: Annotated[Session, Depends(get_session)],
) -> SpreadsheetImportResponse:
    try:
        return import_patient_registry_spreadsheet(session, payload)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/registry/import-spreadsheet-content", response_model=SpreadsheetImportResponse, tags=["registry"])
def import_registry_spreadsheet_content_endpoint(
    payload: SpreadsheetImportContentRequest,
    session: Annotated[Session, Depends(get_session)],
) -> SpreadsheetImportResponse:
    try:
        return import_patient_registry_spreadsheet_content(session, payload)
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/registry/rows", response_model=list[PatientRegistryRowOut], tags=["registry"])
def registry_rows(
    session: Annotated[Session, Depends(get_session)],
    patient_id: int | None = None,
    rut_norm: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[PatientRegistryRowOut]:
    return list_patient_registry_rows(session, patient_id=patient_id, rut_norm=rut_norm, limit=limit, offset=offset)


@app.get("/registry/summary", response_model=RegistryHandoverSummary, tags=["registry"])
def registry_summary(session: Annotated[Session, Depends(get_session)]) -> RegistryHandoverSummary:
    return registry_handover_summary(session)


@app.post("/handovers/convert-document", response_model=HandoverConvertResponse, tags=["handovers"])
def handover_convert_document(
    payload: HandoverConvertRequest,
    session: Annotated[Session, Depends(get_session)],
) -> HandoverConvertResponse:
    try:
        return convert_handover_document(session, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/handovers/convert-batch", response_model=HandoverConvertResponse, tags=["handovers"])
def handover_convert_batch(
    payload: HandoverBatchConvertRequest,
    session: Annotated[Session, Depends(get_session)],
) -> HandoverConvertResponse:
    return convert_handover_batch(session, payload)


@app.get("/handovers/rows", response_model=list[HandoverRowOut], tags=["handovers"])
def handover_rows(
    session: Annotated[Session, Depends(get_session)],
    file_id: int | None = None,
    patient_id: int | None = None,
    rut_norm: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[HandoverRowOut]:
    return list_handover_rows(session, file_id=file_id, patient_id=patient_id, rut_norm=rut_norm, limit=limit, offset=offset)


@app.get("/curation/summary", response_model=CurationQueueSummary, tags=["curation"])
def curation_queue_summary(session: Annotated[Session, Depends(get_session)]) -> CurationQueueSummary:
    return curation_summary(session)


@app.get("/curation/queues", response_model=CurationQueueSummary, tags=["curation"])
def curation_queues(session: Annotated[Session, Depends(get_session)]) -> CurationQueueSummary:
    return curation_summary(session)


@app.get("/curation/documents", response_model=list[DocumentCurationItem], tags=["curation"])
def curation_documents(
    session: Annotated[Session, Depends(get_session)],
    issue: str = Query(default="all"),
    q: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[DocumentCurationItem]:
    return list_curation_documents(session, issue=issue, q=q, limit=limit, offset=offset)


@app.patch("/curation/documents/{file_id}", response_model=DocumentCurationItem, tags=["curation"])
def patch_curation_document(
    file_id: int,
    payload: DocumentCurationUpdate,
    session: Annotated[Session, Depends(get_session)],
) -> DocumentCurationItem:
    try:
        item = update_curation_document(session, file_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if item is None:
        raise HTTPException(status_code=404, detail="Documento no encontrado")
    return item


@app.get("/curation/suggestions", response_model=list[AiSuggestionOut], tags=["curation"])
def curation_suggestions(
    session: Annotated[Session, Depends(get_session)],
    file_id: int | None = None,
    status: str | None = "pending",
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[AiSuggestionOut]:
    return list_curation_suggestions(session, file_id=file_id, status=status, limit=limit, offset=offset)


@app.post("/curation/suggestions/apply", response_model=AppliedCorrection, tags=["curation"])
def apply_suggestions(
    payload: AiSuggestionDecision,
    session: Annotated[Session, Depends(get_session)],
) -> AppliedCorrection:
    try:
        return apply_curation_suggestions(session, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/curation/suggestions/reject", response_model=list[AiSuggestionOut], tags=["curation"])
def reject_suggestions(
    payload: AiSuggestionDecision,
    session: Annotated[Session, Depends(get_session)],
) -> list[AiSuggestionOut]:
    try:
        return reject_curation_suggestions(session, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/jobs/scan", response_model=JobStatus, tags=["jobs"])
def scan_job(payload: ScanRequest, session: Annotated[Session, Depends(get_session)]) -> JobStatus:
    job = create_job(session, "scan", payload.model_dump())
    start_scan_job(job.id, payload, settings)
    status = job_status(session, job.id)
    if status is None:
        raise HTTPException(status_code=500, detail="No se pudo crear job")
    return status


@app.post("/jobs/repair", response_model=JobStatus, tags=["jobs"])
def repair_job(payload: RepairRequest, session: Annotated[Session, Depends(get_session)]) -> JobStatus:
    job = create_job(session, "repair", payload.model_dump())
    start_repair_job(job.id, payload, settings)
    status = job_status(session, job.id)
    if status is None:
        raise HTTPException(status_code=500, detail="No se pudo crear job")
    return status


@app.post("/jobs/deep-scan", response_model=JobStatus, tags=["jobs"])
def deep_scan_job(payload: DeepScanRequest, session: Annotated[Session, Depends(get_session)]) -> JobStatus:
    job = create_job(session, "deep_scan", payload.model_dump(mode="json"))
    start_deep_scan_job(job.id, payload, settings)
    status = job_status(session, job.id)
    if status is None:
        raise HTTPException(status_code=500, detail="No se pudo crear job")
    return status


@app.post("/jobs/ocr-scan", response_model=JobStatus, tags=["jobs"])
def ocr_scan_job(payload: OcrScanRequest, session: Annotated[Session, Depends(get_session)]) -> JobStatus:
    job = create_job(session, "ocr_scan", payload.model_dump(mode="json"))
    start_ocr_scan_job(job.id, payload, settings)
    status = job_status(session, job.id)
    if status is None:
        raise HTTPException(status_code=500, detail="No se pudo crear job")
    return status


@app.post("/jobs/document-enrich", response_model=JobStatus, tags=["jobs"])
def document_enrich_job(payload: DocumentEnrichBatchRequest, session: Annotated[Session, Depends(get_session)]) -> JobStatus:
    job = create_job(session, "document_enrich", payload.model_dump(mode="json"))
    start_document_enrich_job(job.id, payload, settings)
    status = job_status(session, job.id)
    if status is None:
        raise HTTPException(status_code=500, detail="No se pudo crear job")
    return status


@app.get("/jobs", response_model=list[JobStatus], tags=["jobs"])
def jobs(
    session: Annotated[Session, Depends(get_session)],
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[JobStatus]:
    return list_jobs(session, limit=limit, offset=offset)


@app.get("/jobs/{job_id}", response_model=JobStatus, tags=["jobs"])
def get_job(job_id: int, session: Annotated[Session, Depends(get_session)]) -> JobStatus:
    status = job_status(session, job_id)
    if status is None:
        raise HTTPException(status_code=404, detail="Job no encontrado")
    return status


@app.get("/patients", response_model=list[PatientListItem], tags=["patients"])
def patients(
    session: Annotated[Session, Depends(get_session)],
    q: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[PatientListItem]:
    return list_patients(session, q=q, limit=limit, offset=offset)


@app.get("/patients/{patient_id}/timeline", response_model=list[TimelineEvent], tags=["patients"])
def timeline(
    patient_id: int,
    session: Annotated[Session, Depends(get_session)],
    assertion_type: str | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
) -> list[TimelineEvent]:
    return patient_timeline(session, patient_id, assertion_type=assertion_type, limit=limit, offset=offset)


@app.get("/patients/{patient_id}/evidence", response_model=list[PatientEvidenceItemOut], tags=["patients"])
def patient_evidence(
    patient_id: int,
    session: Annotated[Session, Depends(get_session)],
    source_kind: str | None = None,
    domain: str | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
) -> list[PatientEvidenceItemOut]:
    return list_patient_evidence(session, patient_id, source_kind=source_kind, domain=domain, limit=limit, offset=offset)


@app.get("/patients/{patient_id}/episodes", response_model=list[PatientEpisodeOut], tags=["patients"])
def patient_episodes(
    patient_id: int,
    session: Annotated[Session, Depends(get_session)],
    limit: int = Query(default=40, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[PatientEpisodeOut]:
    return list_patient_episodes(session, patient_id, limit=limit, offset=offset)


@app.get("/documents/scope/preview", response_model=DocumentScopePreview, tags=["documents"])
def document_scope_preview_get(
    session: Annotated[Session, Depends(get_session)],
    folder_path: str | None = None,
    subfolder_path: str | None = None,
    file_ids: list[int] | None = Query(default=None),
    sha256: str | None = None,
    patient_id: int | None = None,
    rut_last4: str | None = None,
    doc_category: str | None = None,
    document_kind: str | None = None,
    status: str | None = None,
    issue_flags: list[str] | None = Query(default=None),
    date_from: date | None = None,
    date_to: date | None = None,
    extension: str | None = None,
    min_chars: int | None = Query(default=None, ge=0),
    max_chars: int | None = Query(default=None, ge=0),
    has_assertions: bool | None = None,
    needs_review: bool | None = None,
    limit: int = Query(default=100, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
) -> DocumentScopePreview:
    scope = DocumentScope(
        folder_path=folder_path,
        subfolder_path=subfolder_path,
        file_ids=file_ids,
        sha256=sha256,
        patient_id=patient_id,
        rut_last4=rut_last4,
        doc_category=doc_category,
        document_kind=document_kind,
        status=status,
        issue_flags=issue_flags,
        date_from=date_from,
        date_to=date_to,
        extension=extension,
        min_chars=min_chars,
        max_chars=max_chars,
        has_assertions=has_assertions,
        needs_review=needs_review,
        limit=limit,
        offset=offset,
    )
    return preview_document_scope(session, scope)


@app.post("/documents/scope/preview", response_model=DocumentScopePreview, tags=["documents"])
def document_scope_preview_post(payload: DocumentScope, session: Annotated[Session, Depends(get_session)]) -> DocumentScopePreview:
    return preview_document_scope(session, payload)


@app.post("/document-batches", response_model=DocumentBatchOut, tags=["documents"])
def create_batch(payload: DocumentBatchCreate, session: Annotated[Session, Depends(get_session)]) -> DocumentBatchOut:
    return create_document_batch(session, payload)


@app.get("/document-batches", response_model=list[DocumentBatchOut], tags=["documents"])
def batches(
    session: Annotated[Session, Depends(get_session)],
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[DocumentBatchOut]:
    return list_document_batches(session, limit, offset)


@app.post("/documents/enrich-batch", response_model=DocumentEnrichBatchResponse, tags=["documents"])
def enrich_documents_batch(payload: DocumentEnrichBatchRequest, session: Annotated[Session, Depends(get_session)]) -> DocumentEnrichBatchResponse:
    return enrich_document_batch(session, payload)


@app.get("/documents/clinical-profiles", response_model=list[DocumentClinicalProfileListItem], tags=["documents"])
def document_clinical_profiles(
    session: Annotated[Session, Depends(get_session)],
    patient_id: int | None = None,
    q: str | None = None,
    patient_only: bool = False,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[DocumentClinicalProfileListItem]:
    return list_document_clinical_profiles(session, patient_id=patient_id, q=q, patient_only=patient_only, limit=limit, offset=offset)


@app.get("/documents/{file_id}", response_model=DocumentDetail, tags=["documents"])
def document(file_id: int, session: Annotated[Session, Depends(get_session)]) -> DocumentDetail:
    detail = document_detail(session, file_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Documento no encontrado")
    return detail


@app.get("/documents/{file_id}/clinical-profile", response_model=DocumentClinicalProfileOut, tags=["documents"])
def document_clinical_profile(file_id: int, session: Annotated[Session, Depends(get_session)]) -> DocumentClinicalProfileOut:
    profile = get_document_clinical_profile(session, file_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="Documento no encontrado")
    return profile


@app.post("/documents/{file_id}/enrich", response_model=DocumentClinicalProfileOut, tags=["documents"])
def enrich_document(file_id: int, payload: DocumentEnrichRequest, session: Annotated[Session, Depends(get_session)]) -> DocumentClinicalProfileOut:
    try:
        profile = enrich_document_profile(session, file_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if profile is None:
        raise HTTPException(status_code=404, detail="Documento no encontrado")
    return profile


@app.get("/assertions", response_model=list[ClinicalAssertionOut], tags=["clinical"])
def assertions(
    session: Annotated[Session, Depends(get_session)],
    q: str | None = None,
    assertion_type: str | None = None,
    patient_id: int | None = None,
    min_confidence: float | None = Query(default=None, ge=0, le=1),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[ClinicalAssertionOut]:
    return list_assertions(session, q, assertion_type, patient_id, min_confidence, limit, offset)


@app.get("/clinical-facts", response_model=list[ClinicalFactOut], tags=["clinical"])
def clinical_facts(
    session: Annotated[Session, Depends(get_session)],
    patient_id: int | None = None,
    file_id: int | None = None,
    fact_type: str | None = None,
    q: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[ClinicalFactOut]:
    return list_clinical_facts(session, patient_id, file_id, fact_type, q, limit, offset)


@app.get("/ai-insights", response_model=list[DocumentAiInsightOut], tags=["ai"])
def ai_insights(
    session: Annotated[Session, Depends(get_session)],
    file_id: int | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[DocumentAiInsightOut]:
    return list_ai_insights(session, file_id=file_id, limit=limit, offset=offset)


@app.post("/agent/tasks", response_model=AgentTaskOut, tags=["agent"])
def create_local_agent_task(payload: AgentTaskCreate, session: Annotated[Session, Depends(get_session)]) -> AgentTaskOut:
    try:
        return create_agent_task(session, payload, settings)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/agent/tasks", response_model=list[AgentTaskOut], tags=["agent"])
def local_agent_tasks(
    session: Annotated[Session, Depends(get_session)],
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[AgentTaskOut]:
    return list_agent_tasks(session, limit, offset)


@app.get("/agent/tasks/{task_id}", response_model=AgentTaskOut, tags=["agent"])
def local_agent_task(task_id: int, session: Annotated[Session, Depends(get_session)]) -> AgentTaskOut:
    task = get_agent_task(session, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Tarea no encontrada")
    return task


@app.post("/agent/chat", response_model=AgentChatResponse, tags=["agent"])
def local_agent_chat(payload: AgentChatRequest, session: Annotated[Session, Depends(get_session)]) -> AgentChatResponse:
    return agent_chat(session, payload, settings)


@app.get("/agent/actions", response_model=list[AgentActionOut], tags=["agent"])
def local_agent_actions(
    session: Annotated[Session, Depends(get_session)],
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[AgentActionOut]:
    return list_agent_actions(session, limit, offset)


@app.post("/agent/rollback/{action_id}", response_model=AgentActionOut, tags=["agent"])
def local_agent_rollback(action_id: int, session: Annotated[Session, Depends(get_session)]) -> AgentActionOut:
    try:
        action = rollback_agent_action(session, action_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if action is None:
        raise HTTPException(status_code=404, detail="Accion no encontrada")
    return action


@app.post("/agent/reindex", tags=["agent"])
def local_agent_reindex(session: Annotated[Session, Depends(get_session)], payload: DocumentScope | None = None) -> dict[str, int]:
    return rebuild_semantic_index(session, payload)


@app.get("/agent/recommendations", response_model=list[AgentRecommendation], tags=["agent"])
def local_agent_recommendations(session: Annotated[Session, Depends(get_session)]) -> list[AgentRecommendation]:
    return agent_recommendations(session)


@app.post("/clinical-cases", response_model=ClinicalCaseOut, tags=["cases"])
def create_clinical_case(payload: ClinicalCaseCreate, session: Annotated[Session, Depends(get_session)]) -> ClinicalCaseOut:
    return create_case(session, payload)


@app.get("/clinical-cases", response_model=list[ClinicalCaseOut], tags=["cases"])
def list_clinical_cases(
    session: Annotated[Session, Depends(get_session)],
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[ClinicalCaseOut]:
    return list_cases(session, limit, offset)


@app.post("/clinical-cases/reconstruct", response_model=ClinicalCaseOut, tags=["cases"])
def reconstruct_clinical_case(
    payload: ClinicalCaseReconstructRequest,
    session: Annotated[Session, Depends(get_session)],
) -> ClinicalCaseOut:
    try:
        return reconstruct_case(session, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/clinical-cases/from-document", response_model=ClinicalCaseOut, tags=["cases"])
def clinical_case_from_document(
    payload: ClinicalCaseFromDocumentRequest,
    session: Annotated[Session, Depends(get_session)],
) -> ClinicalCaseOut:
    try:
        return create_case_from_document(session, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/clinical-cases/{case_id}", response_model=ClinicalCaseOut, tags=["cases"])
def read_clinical_case(case_id: int, session: Annotated[Session, Depends(get_session)]) -> ClinicalCaseOut:
    case = get_case(session, case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Caso no encontrado")
    return case


@app.get("/clinical-cases/{case_id}/reconstruction-candidates", response_model=list[ClinicalCaseReconstructionCandidate], tags=["cases"])
def clinical_case_reconstruction_candidates(
    case_id: int,
    session: Annotated[Session, Depends(get_session)],
    limit: int = Query(default=100, ge=1, le=500),
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[ClinicalCaseReconstructionCandidate]:
    candidates = reconstruction_candidates(session, case_id, limit=limit, date_from=date_from, date_to=date_to)
    if candidates is None:
        raise HTTPException(status_code=404, detail="Caso no encontrado")
    return candidates


@app.post("/clinical-cases/{case_id}/rebuild-evidence", response_model=ClinicalCaseOut, tags=["cases"])
def rebuild_clinical_case_evidence(
    case_id: int,
    session: Annotated[Session, Depends(get_session)],
    limit: int = Query(default=500, ge=1, le=2000),
) -> ClinicalCaseOut:
    try:
        case = rebuild_case_evidence(session, case_id, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if case is None:
        raise HTTPException(status_code=404, detail="Caso no encontrado")
    return case


@app.post("/clinical-cases/{case_id}/summaries", response_model=ClinicalCaseOut, tags=["cases"])
def create_clinical_case_summary(case_id: int, session: Annotated[Session, Depends(get_session)]) -> ClinicalCaseOut:
    try:
        case = summarize_case(session, case_id, settings)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Fallo de resumen seguro: {type(exc).__name__}") from exc
    if case is None:
        raise HTTPException(status_code=404, detail="Caso no encontrado")
    return case


@app.get("/clinical-cases/{case_id}/summary-runs", response_model=list[CaseSummaryRunOut], tags=["cases"])
def clinical_case_summary_runs(
    case_id: int,
    session: Annotated[Session, Depends(get_session)],
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[CaseSummaryRunOut]:
    return list_case_summary_runs(session, case_id, limit=limit, offset=offset)


@app.get("/clinical-cases/{case_id}/evidence-audit", response_model=CaseEvidenceAuditOut, tags=["cases"])
def clinical_case_evidence_audit(case_id: int, session: Annotated[Session, Depends(get_session)]) -> CaseEvidenceAuditOut:
    audit = case_evidence_audit(session, case_id)
    if audit is None:
        raise HTTPException(status_code=404, detail="Caso no encontrado")
    return audit


@app.post("/clinical-cases/{case_id}/items", response_model=ClinicalCaseItemOut, tags=["cases"])
def create_case_item(
    case_id: int,
    payload: ClinicalCaseItemCreate,
    session: Annotated[Session, Depends(get_session)],
) -> ClinicalCaseItemOut:
    item = add_case_item(session, case_id, payload)
    if item is None:
        raise HTTPException(status_code=404, detail="Caso no encontrado")
    return item


@app.post("/clinical-cases/{case_id}/evidence", response_model=ClinicalCaseOut, tags=["cases"])
def add_clinical_case_evidence(
    case_id: int,
    payload: ClinicalCaseEvidence,
    session: Annotated[Session, Depends(get_session)],
) -> ClinicalCaseOut:
    case = add_case_evidence(session, case_id, payload)
    if case is None:
        raise HTTPException(status_code=404, detail="Caso no encontrado")
    return case


@app.post("/clinical-cases/{case_id}/summarize", response_model=ClinicalCaseOut, tags=["cases"])
def summarize_clinical_case(case_id: int, session: Annotated[Session, Depends(get_session)]) -> ClinicalCaseOut:
    try:
        case = summarize_case(session, case_id, settings)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Fallo de resumen seguro: {type(exc).__name__}") from exc
    if case is None:
        raise HTTPException(status_code=404, detail="Caso no encontrado")
    return case


@app.get("/search/hybrid", response_model=list[HybridSearchResult], tags=["search"])
def search_hybrid(
    session: Annotated[Session, Depends(get_session)],
    q: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[HybridSearchResult]:
    return hybrid_search(session, q, limit, offset)


@app.get("/wiki/search", response_model=list[WikiEntryOut], tags=["wiki"])
def wiki_search(
    session: Annotated[Session, Depends(get_session)],
    q: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[WikiEntryOut]:
    return search_wiki(session, q, limit, offset)


@app.post("/wiki/rebuild", tags=["wiki"])
def wiki_rebuild(session: Annotated[Session, Depends(get_session)]) -> dict[str, int]:
    return {"entries": rebuild_wiki(session)}


@app.post("/exports/fhir", response_model=ExportResponse, tags=["exports"])
def export_fhir_endpoint(payload: ExportRequest) -> ExportResponse:
    return export_fhir(Database(settings.database_url), include_rut=payload.include_rut)


@app.post("/exports/fhir/document/{file_id}", response_model=DocumentFhirExport, tags=["exports"])
def export_document_fhir_endpoint(file_id: int, session: Annotated[Session, Depends(get_session)]) -> DocumentFhirExport:
    try:
        exported = export_document_fhir(session, file_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if exported is None:
        raise HTTPException(status_code=404, detail="Documento no encontrado")
    return exported


@app.post("/exports/handover-rows", response_model=ExportResponse, tags=["exports"])
def export_handover_rows_endpoint(
    session: Annotated[Session, Depends(get_session)],
    file_id: int | None = None,
    limit: int = Query(default=5000, ge=1, le=50000),
) -> ExportResponse:
    return export_handover_rows_xlsx(session, file_id=file_id, limit=limit)


@app.post("/exports/dataset", response_model=ExportResponse, tags=["exports"])
def export_dataset_endpoint(payload: ExportRequest) -> ExportResponse:
    return export_dataset(Database(settings.database_url), include_evidence=payload.include_evidence)


@app.post("/exports/deidentified-dataset", response_model=DeidentifiedExportResponse, tags=["exports"])
def export_deidentified_dataset_endpoint(payload: ExportRequest) -> DeidentifiedExportResponse:
    return export_deidentified_dataset_report(Database(settings.database_url), include_evidence=payload.include_evidence)
