from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class HealthStatus(BaseModel):
    api: Literal["ok"] = "ok"
    database: bool
    ollama: bool
    ollama_model: str


class QualitySummary(BaseModel):
    total_files: int
    extracted_files: int
    clinical_documents: int
    patients_with_docs: int
    documents_with_date: int
    assertions: int
    timeline_events: int
    literature_chunks: int
    failed_real: int
    unknown_documents: int
    coverage_patient_pct: float
    coverage_date_pct: float
    coverage_assertion_docs_pct: float
    translated_literature_pct: float


class ScanRequest(BaseModel):
    folder: str = Field(default="/data")
    workers: int = Field(default=8, ge=1, le=32)
    keep_raw_text: bool = True
    translate_literature: bool = False
    max_file_mb: int = Field(default=500, ge=1)
    max_text_mb: int = Field(default=2, ge=1, le=200)
    pdf_min_chars: int = Field(default=200, ge=0)
    pdf_sample_min_chars: int = Field(default=80, ge=0)


class RepairRequest(BaseModel):
    dates: bool = True
    kinds: bool = True
    literature: bool = True
    temporary_files: bool = True
    refresh_assertions: bool = False


class DocumentScope(BaseModel):
    folder_path: str | None = None
    subfolder_path: str | None = None
    file_ids: list[int] | None = None
    sha256: str | None = None
    patient_id: int | None = None
    rut_last4: str | None = None
    doc_category: str | None = None
    document_kind: str | None = None
    status: str | None = None
    issue_flags: list[str] | None = None
    date_from: date | None = None
    date_to: date | None = None
    extension: str | None = None
    min_chars: int | None = Field(default=None, ge=0)
    max_chars: int | None = Field(default=None, ge=0)
    has_assertions: bool | None = None
    needs_review: bool | None = None
    limit: int = Field(default=100, ge=1, le=5000)
    offset: int = Field(default=0, ge=0)


class DeepScanRequest(BaseModel):
    issue: Literal["priority", "missing_date", "missing_patient", "unknown_kind", "no_assertions", "needs_review", "all_clinical"] = "priority"
    limit: int = Field(default=25, ge=1, le=500)
    max_chars: int = Field(default=8000, ge=1000, le=30000)
    apply_suggestions: bool = False
    refresh_existing: bool = False
    scope: DocumentScope | None = None


class OcrScanRequest(BaseModel):
    scope: DocumentScope | None = None
    limit: int = Field(default=25, ge=1, le=500)
    ocr_enabled: bool = False
    engine: str = "external"
    max_pages: int = Field(default=20, ge=1, le=500)


class DocumentScopePreviewItem(BaseModel):
    file_id: int
    sha256: str
    path_tail: str
    status: str
    doc_category: str | None
    document_kind: str | None
    document_date: date | None
    patient_id: int | None
    rut_last4: str | None
    extension: str | None
    extracted_chars: int
    assertion_count: int
    needs_review: bool
    issue_flags: list[str]


class DocumentScopePreview(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[DocumentScopePreviewItem]


class DocumentBatchCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = None
    scope: DocumentScope


class DocumentBatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None
    scope: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class AgentTaskCreate(BaseModel):
    task_type: Literal["audit", "deep_scan", "ocr_scan", "repair", "translate", "reindex", "wiki_rebuild", "catalog"] = "audit"
    title: str | None = None
    instruction: str | None = None
    scope: DocumentScope | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)


class AgentChatRequest(BaseModel):
    message: str
    scope: DocumentScope | None = None
    allow_apply: bool = False


class AgentChatResponse(BaseModel):
    task_id: int
    message: str


class AgentStepOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    task_id: int
    step_index: int
    tool_name: str
    status: str
    message: str | None
    input_summary: dict[str, Any]
    output_summary: dict[str, Any]
    created_at: datetime
    finished_at: datetime | None


class AgentTaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    task_type: str
    title: str
    instruction: str | None
    status: str
    phase: str | None
    scope: dict[str, Any]
    parameters: dict[str, Any]
    result: dict[str, Any]
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None
    steps: list[AgentStepOut] = []


class AgentActionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    task_id: int | None
    action_type: str
    target_type: str
    target_id: str | None
    description: str
    before_payload: dict[str, Any]
    after_payload: dict[str, Any]
    rollback_payload: dict[str, Any]
    confidence: float | None
    created_at: datetime


class AgentRecommendation(BaseModel):
    title: str
    detail: str
    task_type: str
    scope: dict[str, Any]
    priority: Literal["high", "medium", "low"] = "medium"


class JobEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    level: str
    message: str
    created_at: datetime


class JobStatus(BaseModel):
    id: int
    job_type: str
    status: str
    phase: str | None
    total: int
    processed: int
    saved: int
    skipped_existing: int
    failed: int
    message: str | None
    parameters: dict[str, Any]
    started_at: datetime
    finished_at: datetime | None
    events: list[JobEventOut] = []


class PatientListItem(BaseModel):
    id: int
    rut_norm: str | None
    rut_hash: str
    rut_last4: str | None
    document_count: int
    assertion_count: int
    first_document_date: date | None
    last_document_date: date | None
    missing_date_count: int


class TimelineEvent(BaseModel):
    assertion_id: int
    patient_id: int
    file_id: int
    document_date: date | None
    document_kind: str | None
    assertion_type: str
    text_value: str
    negated: bool
    temporality: str | None
    confidence: float
    needs_review: bool
    source_sha256: str


class DocumentDetail(BaseModel):
    file_id: int
    sha256: str
    path: str
    mime_type: str | None
    doc_category: str | None
    doc_kind: str | None
    status: str
    status_reason: str | None
    extracted_chars: int
    page_count: int | None
    processed_at: datetime
    text: str | None


class DocumentSectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int | None = None
    file_id: int
    section_type: str
    title: str
    char_start: int
    char_end: int
    text: str


class DocumentClinicalProfileOut(BaseModel):
    file_id: int
    patient_id: int | None
    profile_status: str
    profile_json: dict[str, Any]
    quality_flags: list[str]
    model: str | None = None
    prompt_version: str
    updated_at: datetime | None = None
    sections: list[DocumentSectionOut] = Field(default_factory=list)
    facts: list[dict[str, Any]] = Field(default_factory=list)


class DocumentClinicalProfileListItem(BaseModel):
    file_id: int
    patient_id: int | None
    patient_name: str | None
    patient_rut_norm: str | None
    patient_rut_last4: str | None
    path_tail: str
    document_kind: str | None
    document_date: date | None
    extracted_chars: int
    profile_status: str
    quality_flags: list[str]
    facts_count: int
    sections_count: int
    model: str | None
    updated_at: datetime | None


class DocumentEnrichRequest(BaseModel):
    use_ai: bool = False
    refresh: bool = True


class DocumentEnrichBatchRequest(BaseModel):
    scope: DocumentScope | None = None
    limit: int = Field(default=50, ge=1, le=500)
    use_ai: bool = False
    refresh: bool = False


class DocumentEnrichBatchResponse(BaseModel):
    processed: int
    enriched: int
    skipped: int
    failed: int


class PipelineQueue(BaseModel):
    key: str
    label: str
    detail: str
    total: int
    priority: Literal["high", "medium", "low"] = "medium"
    job_type: Literal["document_enrich", "deep_scan", "ocr_scan", "repair"] = "document_enrich"
    scope: dict[str, Any] = Field(default_factory=dict)
    limit: int = 250


class PipelineSummary(BaseModel):
    clinical_convertible: int
    profile_count: int
    pending_profiles: int
    document_profile_facts: int
    document_sections: int
    epicrisis_convertible: int
    epicrisis_pending_profiles: int
    unreadable_pdf: int
    queues: list[PipelineQueue]


class SpreadsheetImportRequest(BaseModel):
    path: str
    sheet_name: str | None = None
    max_rows: int = Field(default=5000, ge=1, le=50000)
    refresh: bool = True


class SpreadsheetImportContentRequest(BaseModel):
    source_path: str
    filename: str = "patient-registry.xlsx"
    content_base64: str = Field(min_length=1)
    sheet_name: str | None = None
    max_rows: int = Field(default=5000, ge=1, le=50000)
    refresh: bool = True
    max_file_mb: int = Field(default=50, ge=1, le=500)


class SpreadsheetImportResponse(BaseModel):
    source_path: str
    source_sha256: str
    sheets_scanned: int
    rows_imported: int
    patients_linked: int
    sheet_summaries: list[dict[str, Any]]


class PatientRegistryRowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source_path: str
    source_sha256: str
    sheet_name: str
    row_index: int
    patient_id: int | None
    rut_norm: str | None
    rut_last4: str | None
    patient_name: str | None
    age: int | None
    sex: str | None
    admission_date: date | None
    discharge_date: date | None
    unit: str | None
    bed: str | None
    diagnosis_text: str | None
    origin: str | None
    destination: str | None
    confidence: float
    created_at: datetime


class RegistryHandoverSummary(BaseModel):
    registry_rows: int
    registry_linked_patients: int
    registry_with_rut: int
    registry_with_diagnosis: int
    handover_rows: int
    handover_files: int
    handover_patients: int
    handover_with_date: int
    handover_with_diagnosis: int
    handover_with_evolution: int
    handover_with_pending: int
    latest_handover_export_path: str | None = None


class HandoverConvertRequest(BaseModel):
    file_id: int
    refresh: bool = True


class HandoverBatchConvertRequest(BaseModel):
    scope: DocumentScope | None = None
    limit: int = Field(default=100, ge=1, le=1000)
    refresh: bool = False


class HandoverConvertResponse(BaseModel):
    file_id: int | None = None
    processed_documents: int = 1
    rows_created: int
    patients_linked: int
    skipped_existing: int = 0
    failed: int = 0
    output_path: str | None = None


class HandoverRowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    file_id: int
    row_index: int
    patient_id: int | None
    rut_norm: str | None
    rut_last4: str | None
    document_date: date | None
    unit: str | None
    bed: str | None
    patient_label: str | None
    diagnosis_text: str | None
    evolution_text: str | None
    pending_text: str | None
    treatment_text: str | None
    confidence: float
    created_at: datetime


class ClinicalCaseFromDocumentRequest(BaseModel):
    file_id: int
    case_id: int | None = None
    title: str | None = None
    include_patient_reconstruction: bool = True
    limit: int = Field(default=150, ge=1, le=500)


class DocumentFhirExport(BaseModel):
    file_id: int
    bundle: dict[str, Any]


class CurationQueueSummary(BaseModel):
    total_problematic: int
    total_issues: int
    distinct_problematic_documents: int
    missing_date: int
    missing_patient: int
    unknown_kind: int
    failed: int
    no_assertions: int
    needs_review: int


class CurationFinding(BaseModel):
    file_id: int
    issue: str
    severity: Literal["high", "medium", "low"] = "medium"
    reason: str
    recommended_action: str


class DocumentCurationItem(BaseModel):
    file_id: int
    sha256: str
    path: str
    status: str
    status_reason: str | None
    doc_category: str | None
    source_doc_kind: str | None
    document_kind: str | None
    document_date: date | None
    patient_id: int | None
    rut_norm: str | None
    rut_last4: str | None
    extracted_chars: int
    page_count: int | None
    assertion_count: int
    min_assertion_confidence: float | None
    processed_at: datetime
    text_preview: str | None
    issue_flags: list[str]
    pending_suggestions: int = 0
    validated_facts: int = 0


class DocumentCurationUpdate(BaseModel):
    doc_category: str | None = None
    document_kind: str | None = None
    document_date: date | None = None
    patient_id: int | None = None
    status_reason: str | None = None


class ClinicalAssertionOut(BaseModel):
    id: int
    file_id: int
    patient_id: int | None
    document_date: date | None
    document_kind: str | None
    assertion_type: str
    text_value: str
    negated: bool
    temporality: str | None
    confidence: float
    needs_review: bool
    source_span: str | None = None


class DocumentAiInsightOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    file_id: int
    model: str
    prompt_version: str
    status: str
    doc_category: str | None
    document_kind: str | None
    document_date: date | None
    confidence: float
    summary_es: str | None
    problems: list[dict[str, Any]]
    medications: list[dict[str, Any]]
    exams: list[dict[str, Any]]
    procedures: list[dict[str, Any]]
    care_plan: list[dict[str, Any]]
    warnings: list[dict[str, Any]]
    source_excerpt_chars: int
    applied_to_document: bool
    updated_at: datetime


class AiSuggestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    insight_id: int | None
    file_id: int
    task_id: int | None
    suggestion_type: str
    target_field: str
    suggested_value: dict[str, Any]
    current_value: dict[str, Any]
    evidence_text: str | None
    confidence: float
    status: str
    applied_action_id: int | None
    created_at: datetime
    updated_at: datetime
    applied_at: datetime | None


class AiSuggestionDecision(BaseModel):
    suggestion_ids: list[int] = Field(default_factory=list)
    file_id: int | None = None
    min_confidence: float = Field(default=0.65, ge=0, le=1)
    reason: str | None = None


class AppliedCorrection(BaseModel):
    action: AgentActionOut
    suggestions: list[AiSuggestionOut]


class ClinicalFactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    file_id: int
    patient_id: int | None
    assertion_id: int | None
    insight_id: int | None
    source_type: str
    fact_type: str
    text_value: str
    normalized_code: str | None
    coding_system: str | None
    evidence_text: str | None
    confidence: float
    validation_status: str
    created_at: datetime


class PatientEvidenceItemOut(BaseModel):
    patient_id: int
    rut_norm: str | None = None
    source_kind: str
    source_id: int
    file_id: int | None = None
    event_date: date | None = None
    domain: str
    title: str
    evidence_text: str
    confidence: float
    quality_flags: list[str] = Field(default_factory=list)
    source_hash: str
    path_tail: str | None = None


class PatientEpisodeOut(BaseModel):
    episode_id: str
    patient_id: int
    start_date: date | None = None
    end_date: date | None = None
    title: str
    summary: str
    evidence_count: int
    file_count: int
    domains: list[str] = Field(default_factory=list)
    quality_flags: list[str] = Field(default_factory=list)
    top_evidence: list[PatientEvidenceItemOut] = Field(default_factory=list)


class CaseSummaryRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    case_id: int
    status: str
    model: str
    prompt_version: str
    evidence_hash: str
    source_count: int
    summary_text: str | None = None
    error_text: str | None = None
    sources: list[dict[str, Any]]
    created_at: datetime
    finished_at: datetime | None = None


class CaseEvidenceAuditOut(BaseModel):
    case_id: int
    patient_id: int | None
    rut_norm: str | None = None
    total_items: int
    safe_items: int
    stale_summary: bool
    warnings: list[str] = Field(default_factory=list)
    evidence_hash: str | None = None


class EvidenceRef(BaseModel):
    item_type: Literal["document", "assertion", "timeline", "note", "fact", "handover_row", "registry_row", "episode"]
    file_id: int | None = None
    assertion_id: int | None = None
    fact_id: int | None = None
    note_text: str | None = None
    title: str | None = None
    source_payload: dict[str, Any] = Field(default_factory=dict)


class ClinicalCaseEvidence(BaseModel):
    evidence: list[EvidenceRef]


class HybridSearchResult(BaseModel):
    source_type: str
    source_id: int
    file_id: int | None = None
    patient_id: int | None = None
    title: str
    snippet: str
    score: float
    reference: str | None = None


class DeidentificationReport(BaseModel):
    risk_level: Literal["low", "medium", "high"]
    records_exported: int
    applied_rules: list[str]
    residual_risks: list[str]
    phi_patterns_checked: list[str]


class DeidentifiedExportResponse(BaseModel):
    count: int
    path: str
    report: DeidentificationReport


class ClinicalCaseCreate(BaseModel):
    patient_id: int | None = None
    title: str


class ClinicalCaseReconstructRequest(BaseModel):
    case_id: int | None = None
    patient_id: int | None = None
    rut_norm: str | None = None
    rut_last4: str | None = None
    title: str | None = None
    limit: int = Field(default=200, ge=1, le=1000)
    date_from: date | None = None
    date_to: date | None = None


class ClinicalCaseItemCreate(BaseModel):
    item_type: Literal["document", "assertion", "timeline", "note", "fact", "handover_row", "registry_row", "episode"]
    file_id: int | None = None
    assertion_id: int | None = None
    note_text: str | None = None
    title: str | None = None
    source_payload: dict[str, Any] = Field(default_factory=dict)


class ClinicalCaseItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    case_id: int
    item_type: str
    file_id: int | None
    assertion_id: int | None
    note_text: str | None
    title: str | None
    source_payload: dict[str, Any]
    created_at: datetime


class ClinicalCaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    patient_id: int | None
    patient_rut_norm: str | None = None
    patient_rut_last4: str | None = None
    patient_rut_hash: str | None = None
    title: str
    status: str
    case_kind: str = "manual"
    reconstruction_status: str = "not_started"
    reconstruction_scope: dict[str, Any] = Field(default_factory=dict)
    reconstruction_stats: dict[str, Any] = Field(default_factory=dict)
    last_reconstructed_at: datetime | None = None
    summary_text: str | None
    summary_model: str | None
    summary_prompt_version: str | None
    summary_sources: list[dict[str, Any]]
    created_at: datetime
    updated_at: datetime
    items: list[ClinicalCaseItemOut] = []


class ClinicalCaseReconstructionCandidate(BaseModel):
    item_type: Literal["document", "assertion", "fact", "handover_row", "registry_row"]
    file_id: int | None = None
    assertion_id: int | None = None
    patient_id: int | None = None
    rut_norm: str | None = None
    rut_last4: str | None = None
    path_tail: str | None = None
    document_date: date | None = None
    document_kind: str | None = None
    title: str
    snippet: str | None = None
    match_type: Literal["patient_id", "rut_text", "evidence"]
    candidate_reason: str
    auto_eligible: bool
    already_in_case: bool
    issue_flags: list[str] = Field(default_factory=list)
    extracted_chars: int | None = None
    assertion_count: int | None = None
    confidence: float | None = None
    source_kind: str | None = None
    source_id: int | None = None
    domain: str | None = None
    evidence_hash: str | None = None


class WikiEntryOut(BaseModel):
    id: int
    source_type: str
    file_id: int | None
    chunk_id: int | None
    title: str
    section_title: str | None
    text_es: str
    reference: str | None
    updated_at: datetime


class ExportRequest(BaseModel):
    include_evidence: bool = False
    include_rut: bool = False


class ExportResponse(BaseModel):
    count: int
    path: str
