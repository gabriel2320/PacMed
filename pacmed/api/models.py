from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class SourceFile(Base):
    __tablename__ = "source_files"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    path: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    mtime: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    extension: Mapped[str | None] = mapped_column(Text)
    mime_type: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    status_reason: Mapped[str | None] = mapped_column(Text)
    doc_category: Mapped[str | None] = mapped_column(Text)
    doc_kind: Mapped[str | None] = mapped_column(Text)
    extracted_chars: Mapped[int] = mapped_column(Integer)
    page_count: Mapped[int | None] = mapped_column(Integer)
    metadata_json: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB)
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RawText(Base):
    __tablename__ = "raw_texts"

    file_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("source_files.id"), primary_key=True)
    text: Mapped[str] = mapped_column(Text)


class DocumentSection(Base):
    __tablename__ = "document_sections"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    file_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("source_files.id", ondelete="CASCADE"))
    section_type: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    char_start: Mapped[int] = mapped_column(Integer)
    char_end: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DocumentClinicalProfile(Base):
    __tablename__ = "document_clinical_profiles"

    file_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("source_files.id", ondelete="CASCADE"), primary_key=True)
    patient_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("persons.id", ondelete="SET NULL"))
    profile_status: Mapped[str] = mapped_column(Text, default="completed")
    profile_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    quality_flags: Mapped[list[str]] = mapped_column(JSONB, default=list)
    model: Mapped[str | None] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Person(Base):
    __tablename__ = "persons"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    rut_norm: Mapped[str | None] = mapped_column(Text)
    rut_hash: Mapped[str] = mapped_column(Text)
    rut_last4: Mapped[str | None] = mapped_column(Text)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ClinicalDocument(Base):
    __tablename__ = "clinical_documents"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    file_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("source_files.id"))
    patient_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("persons.id"))
    document_kind: Mapped[str | None] = mapped_column(Text)
    document_date: Mapped[date | None] = mapped_column(Date)
    extracted_jsonb: Mapped[dict[str, Any]] = mapped_column(JSONB)
    confidence: Mapped[float] = mapped_column(Numeric(4, 3))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ClinicalAssertion(Base):
    __tablename__ = "clinical_assertions"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    file_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("source_files.id"))
    patient_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("persons.id"))
    assertion_type: Mapped[str] = mapped_column(Text)
    text_value: Mapped[str] = mapped_column(Text)
    normalized_code: Mapped[str | None] = mapped_column(Text)
    coding_system: Mapped[str | None] = mapped_column(Text)
    negated: Mapped[bool] = mapped_column(Boolean)
    temporality: Mapped[str | None] = mapped_column(Text)
    source_span: Mapped[str | None] = mapped_column(Text)
    source_start: Mapped[int | None] = mapped_column(Integer)
    source_end: Mapped[int | None] = mapped_column(Integer)
    confidence: Mapped[float] = mapped_column(Numeric(4, 3))
    needs_review: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LiteratureChunk(Base):
    __tablename__ = "literature_chunks"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    file_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("source_files.id"))
    chunk_index: Mapped[int] = mapped_column(Integer)
    section_title: Mapped[str | None] = mapped_column(Text)
    source_page_start: Mapped[int | None] = mapped_column(Integer)
    source_page_end: Mapped[int | None] = mapped_column(Integer)
    text_original: Mapped[str] = mapped_column(Text)
    text_es: Mapped[str | None] = mapped_column(Text)
    token_estimate: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ClinicalTimeline(Base):
    __tablename__ = "clinical_timeline"

    assertion_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    patient_id: Mapped[int] = mapped_column(BigInteger)
    file_id: Mapped[int] = mapped_column(BigInteger)
    document_date: Mapped[date | None] = mapped_column(Date)
    document_kind: Mapped[str | None] = mapped_column(Text)
    assertion_type: Mapped[str] = mapped_column(Text)
    text_value: Mapped[str] = mapped_column(Text)
    negated: Mapped[bool] = mapped_column(Boolean)
    temporality: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Numeric(4, 3))
    needs_review: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source_sha256: Mapped[str] = mapped_column(Text)


class JobRun(Base):
    __tablename__ = "job_runs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    job_type: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="queued")
    phase: Mapped[str | None] = mapped_column(Text)
    total: Mapped[int] = mapped_column(Integer, default=0)
    processed: Mapped[int] = mapped_column(Integer, default=0)
    saved: Mapped[int] = mapped_column(Integer, default=0)
    skipped_existing: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str | None] = mapped_column(Text)
    parameters: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    events: Mapped[list["JobEvent"]] = relationship(back_populates="job", cascade="all, delete-orphan")


class JobEvent(Base):
    __tablename__ = "job_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    job_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("job_runs.id"))
    level: Mapped[str] = mapped_column(Text, default="info")
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    job: Mapped[JobRun] = relationship(back_populates="events")


class ClinicalCase(Base):
    __tablename__ = "clinical_cases"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    patient_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("persons.id"))
    title: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="draft")
    case_kind: Mapped[str] = mapped_column(Text, default="manual")
    reconstruction_status: Mapped[str] = mapped_column(Text, default="not_started")
    reconstruction_scope: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    reconstruction_stats: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    last_reconstructed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    summary_text: Mapped[str | None] = mapped_column(Text)
    summary_model: Mapped[str | None] = mapped_column(Text)
    summary_prompt_version: Mapped[str | None] = mapped_column(Text)
    summary_sources: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    items: Mapped[list["ClinicalCaseItem"]] = relationship(back_populates="case", cascade="all, delete-orphan")


class ClinicalCaseItem(Base):
    __tablename__ = "clinical_case_items"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    case_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("clinical_cases.id"))
    item_type: Mapped[str] = mapped_column(Text)
    file_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("source_files.id"))
    assertion_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("clinical_assertions.id"))
    note_text: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    source_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    case: Mapped[ClinicalCase] = relationship(back_populates="items")


class CaseSummaryRun(Base):
    __tablename__ = "case_summary_runs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    case_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("clinical_cases.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(Text, default="running")
    model: Mapped[str] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text)
    evidence_hash: Mapped[str] = mapped_column(Text)
    source_count: Mapped[int] = mapped_column(Integer, default=0)
    prompt_text: Mapped[str | None] = mapped_column(Text)
    summary_text: Mapped[str | None] = mapped_column(Text)
    error_text: Mapped[str | None] = mapped_column(Text)
    sources: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WikiEntry(Base):
    __tablename__ = "wiki_entries"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    source_type: Mapped[str] = mapped_column(Text)
    file_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("source_files.id"))
    chunk_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("literature_chunks.id"))
    title: Mapped[str] = mapped_column(Text)
    section_title: Mapped[str | None] = mapped_column(Text)
    text_original: Mapped[str | None] = mapped_column(Text)
    text_es: Mapped[str] = mapped_column(Text)
    reference: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DocumentAiInsight(Base):
    __tablename__ = "document_ai_insights"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    file_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("source_files.id"))
    model: Mapped[str] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="completed")
    doc_category: Mapped[str | None] = mapped_column(Text)
    document_kind: Mapped[str | None] = mapped_column(Text)
    document_date: Mapped[date | None] = mapped_column(Date)
    confidence: Mapped[float] = mapped_column(Numeric(4, 3))
    summary_es: Mapped[str | None] = mapped_column(Text)
    problems: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    medications: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    exams: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    procedures: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    care_plan: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    warnings: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    raw_response: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    source_excerpt_chars: Mapped[int] = mapped_column(Integer, default=0)
    applied_to_document: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AiSuggestion(Base):
    __tablename__ = "ai_suggestions"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    insight_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("document_ai_insights.id", ondelete="CASCADE"))
    file_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("source_files.id", ondelete="CASCADE"))
    task_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("agent_tasks.id", ondelete="SET NULL"))
    suggestion_type: Mapped[str] = mapped_column(Text)
    target_field: Mapped[str] = mapped_column(Text)
    suggested_value: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    current_value: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    evidence_text: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Numeric(4, 3), default=0.5)
    status: Mapped[str] = mapped_column(Text, default="pending")
    applied_action_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("agent_action_log.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ClinicalFact(Base):
    __tablename__ = "clinical_facts"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    file_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("source_files.id", ondelete="CASCADE"))
    patient_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("persons.id", ondelete="SET NULL"))
    assertion_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("clinical_assertions.id", ondelete="SET NULL"))
    insight_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("document_ai_insights.id", ondelete="SET NULL"))
    source_type: Mapped[str] = mapped_column(Text)
    fact_type: Mapped[str] = mapped_column(Text)
    text_value: Mapped[str] = mapped_column(Text)
    normalized_code: Mapped[str | None] = mapped_column(Text)
    coding_system: Mapped[str | None] = mapped_column(Text)
    evidence_text: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Numeric(4, 3), default=0.5)
    validation_status: Mapped[str] = mapped_column(Text, default="validated")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PatientRegistryRow(Base):
    __tablename__ = "patient_registry_rows"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    source_path: Mapped[str] = mapped_column(Text)
    source_sha256: Mapped[str] = mapped_column(Text)
    sheet_name: Mapped[str] = mapped_column(Text)
    row_index: Mapped[int] = mapped_column(Integer)
    patient_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("persons.id", ondelete="SET NULL"))
    rut_norm: Mapped[str | None] = mapped_column(Text)
    rut_last4: Mapped[str | None] = mapped_column(Text)
    patient_name: Mapped[str | None] = mapped_column(Text)
    age: Mapped[int | None] = mapped_column(Integer)
    sex: Mapped[str | None] = mapped_column(Text)
    admission_date: Mapped[date | None] = mapped_column(Date)
    discharge_date: Mapped[date | None] = mapped_column(Date)
    unit: Mapped[str | None] = mapped_column(Text)
    bed: Mapped[str | None] = mapped_column(Text)
    diagnosis_text: Mapped[str | None] = mapped_column(Text)
    origin: Mapped[str | None] = mapped_column(Text)
    destination: Mapped[str | None] = mapped_column(Text)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    confidence: Mapped[float] = mapped_column(Numeric(4, 3), default=0.75)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class HandoverRow(Base):
    __tablename__ = "handover_rows"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    file_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("source_files.id", ondelete="CASCADE"))
    row_index: Mapped[int] = mapped_column(Integer)
    patient_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("persons.id", ondelete="SET NULL"))
    rut_norm: Mapped[str | None] = mapped_column(Text)
    rut_last4: Mapped[str | None] = mapped_column(Text)
    document_date: Mapped[date | None] = mapped_column(Date)
    unit: Mapped[str | None] = mapped_column(Text)
    bed: Mapped[str | None] = mapped_column(Text)
    patient_label: Mapped[str | None] = mapped_column(Text)
    diagnosis_text: Mapped[str | None] = mapped_column(Text)
    evolution_text: Mapped[str | None] = mapped_column(Text)
    pending_text: Mapped[str | None] = mapped_column(Text)
    treatment_text: Mapped[str | None] = mapped_column(Text)
    source_span: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Numeric(4, 3), default=0.65)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DocumentBatch(Base):
    __tablename__ = "document_batches"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    scope: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AgentTask(Base):
    __tablename__ = "agent_tasks"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    task_type: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    instruction: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="queued")
    phase: Mapped[str | None] = mapped_column(Text)
    scope: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    parameters: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    result: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    steps: Mapped[list["AgentStep"]] = relationship(back_populates="task", cascade="all, delete-orphan")


class AgentStep(Base):
    __tablename__ = "agent_steps"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    task_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("agent_tasks.id"))
    step_index: Mapped[int] = mapped_column(Integer)
    tool_name: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="completed")
    message: Mapped[str | None] = mapped_column(Text)
    input_summary: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    output_summary: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    task: Mapped[AgentTask] = relationship(back_populates="steps")


class AgentActionLog(Base):
    __tablename__ = "agent_action_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    task_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("agent_tasks.id"))
    action_type: Mapped[str] = mapped_column(Text)
    target_type: Mapped[str] = mapped_column(Text)
    target_id: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    before_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    after_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    rollback_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    confidence: Mapped[float | None] = mapped_column(Numeric(4, 3))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AgentMemory(Base):
    __tablename__ = "agent_memory"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    key: Mapped[str] = mapped_column(Text, unique=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SemanticChunk(Base):
    __tablename__ = "semantic_chunks"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    source_type: Mapped[str] = mapped_column(Text)
    file_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("source_files.id"))
    source_id: Mapped[int | None] = mapped_column(BigInteger)
    chunk_index: Mapped[int] = mapped_column(Integer)
    text_es: Mapped[str] = mapped_column(Text)
    metadata_json: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, default=dict)
    embedding_model: Mapped[str | None] = mapped_column(Text)
    embedding: Mapped[list[float] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
