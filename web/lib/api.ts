export const apiBase = process.env.PACMED_API_URL || "http://127.0.0.1:18000";
export const publicApiBase = process.env.NEXT_PUBLIC_PACMED_API_URL || "http://127.0.0.1:18000";

export type HealthStatus = {
  api: "ok";
  database: boolean;
  ollama: boolean;
  ollama_model: string;
};

export type QualitySummary = {
  total_files: number;
  extracted_files: number;
  clinical_documents: number;
  patients_with_docs: number;
  documents_with_date: number;
  assertions: number;
  timeline_events: number;
  literature_chunks: number;
  failed_real: number;
  unknown_documents: number;
  coverage_patient_pct: number;
  coverage_date_pct: number;
  coverage_assertion_docs_pct: number;
  translated_literature_pct: number;
};

export type CurationQueueSummary = {
  total_problematic: number;
  total_issues: number;
  distinct_problematic_documents: number;
  missing_date: number;
  missing_patient: number;
  unknown_kind: number;
  failed: number;
  no_assertions: number;
  needs_review: number;
};

export type PipelineQueue = {
  key: string;
  label: string;
  detail: string;
  total: number;
  priority: "high" | "medium" | "low";
  job_type: "document_enrich" | "deep_scan" | "ocr_scan" | "repair";
  scope: DocumentScope;
  limit: number;
};

export type PipelineSummary = {
  clinical_convertible: number;
  profile_count: number;
  pending_profiles: number;
  document_profile_facts: number;
  document_sections: number;
  epicrisis_convertible: number;
  epicrisis_pending_profiles: number;
  unreadable_pdf: number;
  queues: PipelineQueue[];
};

export type RegistryHandoverSummary = {
  registry_rows: number;
  registry_linked_patients: number;
  registry_with_rut: number;
  registry_with_diagnosis: number;
  handover_rows: number;
  handover_files: number;
  handover_patients: number;
  handover_with_date: number;
  handover_with_diagnosis: number;
  handover_with_evolution: number;
  handover_with_pending: number;
  latest_handover_export_path: string | null;
};

export type DocumentCurationItem = {
  file_id: number;
  sha256: string;
  path: string;
  status: string;
  status_reason: string | null;
  doc_category: string | null;
  source_doc_kind: string | null;
  document_kind: string | null;
  document_date: string | null;
  patient_id: number | null;
  rut_norm: string | null;
  rut_last4: string | null;
  extracted_chars: number;
  page_count: number | null;
  assertion_count: number;
  min_assertion_confidence: number | null;
  processed_at: string;
  text_preview: string | null;
  issue_flags: string[];
  pending_suggestions: number;
  validated_facts: number;
};

export type PatientListItem = {
  id: number;
  rut_norm: string | null;
  rut_hash: string;
  rut_last4: string | null;
  document_count: number;
  assertion_count: number;
  first_document_date: string | null;
  last_document_date: string | null;
  missing_date_count: number;
};

export type TimelineEvent = {
  assertion_id: number;
  patient_id: number;
  file_id: number;
  document_date: string | null;
  document_kind: string | null;
  assertion_type: string;
  text_value: string;
  negated: boolean;
  temporality: string | null;
  confidence: number;
  needs_review: boolean;
  source_sha256: string;
};

export type DocumentDetail = {
  file_id: number;
  sha256: string;
  path: string;
  mime_type: string | null;
  doc_category: string | null;
  doc_kind: string | null;
  status: string;
  status_reason: string | null;
  extracted_chars: number;
  page_count: number | null;
  processed_at: string;
  text: string | null;
};

export type DocumentSection = {
  id: number | null;
  file_id: number;
  section_type: string;
  title: string;
  char_start: number;
  char_end: number;
  text: string;
};

export type DocumentClinicalProfile = {
  file_id: number;
  patient_id: number | null;
  profile_status: string;
  profile_json: {
    patient?: Record<string, unknown>;
    episode?: Record<string, unknown>;
    domains?: Record<string, Array<Record<string, unknown>>>;
    quality_flags?: string[];
    prompt_version?: string;
  };
  quality_flags: string[];
  model: string | null;
  prompt_version: string;
  updated_at: string | null;
  sections: DocumentSection[];
  facts: Array<Record<string, unknown>>;
};

export type DocumentClinicalProfileListItem = {
  file_id: number;
  patient_id: number | null;
  patient_name: string | null;
  patient_rut_norm: string | null;
  patient_rut_last4: string | null;
  path_tail: string;
  document_kind: string | null;
  document_date: string | null;
  extracted_chars: number;
  profile_status: string;
  quality_flags: string[];
  facts_count: number;
  sections_count: number;
  model: string | null;
  updated_at: string | null;
};

export type DocumentFhirExport = {
  file_id: number;
  bundle: Record<string, unknown>;
};

export type ClinicalAssertion = {
  id: number;
  file_id: number;
  patient_id: number | null;
  document_date: string | null;
  document_kind: string | null;
  assertion_type: string;
  text_value: string;
  negated: boolean;
  temporality: string | null;
  confidence: number;
  needs_review: boolean;
  source_span: string | null;
};

export type DocumentAiInsight = {
  id: number;
  file_id: number;
  model: string;
  prompt_version: string;
  status: string;
  doc_category: string | null;
  document_kind: string | null;
  document_date: string | null;
  confidence: number;
  summary_es: string | null;
  problems: Array<Record<string, unknown>>;
  medications: Array<Record<string, unknown>>;
  exams: Array<Record<string, unknown>>;
  procedures: Array<Record<string, unknown>>;
  care_plan: Array<Record<string, unknown>>;
  warnings: Array<Record<string, unknown>>;
  source_excerpt_chars: number;
  applied_to_document: boolean;
  updated_at: string;
};

export type AiSuggestion = {
  id: number;
  insight_id: number | null;
  file_id: number;
  task_id: number | null;
  suggestion_type: string;
  target_field: string;
  suggested_value: Record<string, unknown>;
  current_value: Record<string, unknown>;
  evidence_text: string | null;
  confidence: number;
  status: string;
  applied_action_id: number | null;
  created_at: string;
  updated_at: string;
  applied_at: string | null;
};

export type ClinicalFact = {
  id: number;
  file_id: number;
  patient_id: number | null;
  assertion_id: number | null;
  insight_id: number | null;
  source_type: string;
  fact_type: string;
  text_value: string;
  normalized_code: string | null;
  coding_system: string | null;
  evidence_text: string | null;
  confidence: number;
  validation_status: string;
  created_at: string;
};

export type PatientEvidenceItem = {
  patient_id: number;
  rut_norm: string | null;
  source_kind: string;
  source_id: number;
  file_id: number | null;
  event_date: string | null;
  domain: string;
  title: string;
  evidence_text: string;
  confidence: number;
  quality_flags: string[];
  source_hash: string;
  path_tail: string | null;
};

export type PatientEpisode = {
  episode_id: string;
  patient_id: number;
  start_date: string | null;
  end_date: string | null;
  title: string;
  summary: string;
  evidence_count: number;
  file_count: number;
  domains: string[];
  quality_flags: string[];
  top_evidence: PatientEvidenceItem[];
};

export type CaseSummaryRun = {
  id: number;
  case_id: number;
  status: string;
  model: string;
  prompt_version: string;
  evidence_hash: string;
  source_count: number;
  summary_text: string | null;
  error_text: string | null;
  sources: Array<Record<string, unknown>>;
  created_at: string;
  finished_at: string | null;
};

export type CaseEvidenceAudit = {
  case_id: number;
  patient_id: number | null;
  rut_norm: string | null;
  total_items: number;
  safe_items: number;
  stale_summary: boolean;
  warnings: string[];
  evidence_hash: string | null;
};

export type HybridSearchResult = {
  source_type: string;
  source_id: number;
  file_id: number | null;
  patient_id: number | null;
  title: string;
  snippet: string;
  score: number;
  reference: string | null;
};

export type DocumentScope = {
  folder_path?: string | null;
  subfolder_path?: string | null;
  file_ids?: number[] | null;
  sha256?: string | null;
  patient_id?: number | null;
  rut_last4?: string | null;
  doc_category?: string | null;
  document_kind?: string | null;
  status?: string | null;
  issue_flags?: string[] | null;
  date_from?: string | null;
  date_to?: string | null;
  extension?: string | null;
  min_chars?: number | null;
  max_chars?: number | null;
  has_assertions?: boolean | null;
  needs_review?: boolean | null;
  limit?: number;
  offset?: number;
};

export type DocumentScopePreviewItem = {
  file_id: number;
  sha256: string;
  path_tail: string;
  status: string;
  doc_category: string | null;
  document_kind: string | null;
  document_date: string | null;
  patient_id: number | null;
  rut_last4: string | null;
  extension: string | null;
  extracted_chars: number;
  assertion_count: number;
  needs_review: boolean;
  issue_flags: string[];
};

export type DocumentScopePreview = {
  total: number;
  limit: number;
  offset: number;
  items: DocumentScopePreviewItem[];
};

export type DocumentBatch = {
  id: number;
  name: string;
  description: string | null;
  scope: DocumentScope;
  created_at: string;
  updated_at: string;
};

export type AgentStep = {
  id: number;
  task_id: number;
  step_index: number;
  tool_name: string;
  status: string;
  message: string | null;
  input_summary: Record<string, unknown>;
  output_summary: Record<string, unknown>;
  created_at: string;
  finished_at: string | null;
};

export type AgentTask = {
  id: number;
  task_type: string;
  title: string;
  instruction: string | null;
  status: string;
  phase: string | null;
  scope: DocumentScope;
  parameters: Record<string, unknown>;
  result: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  finished_at: string | null;
  steps: AgentStep[];
};

export type AgentRecommendation = {
  title: string;
  detail: string;
  task_type: string;
  scope: DocumentScope;
  priority: "high" | "medium" | "low";
};

export type AgentAction = {
  id: number;
  task_id: number | null;
  action_type: string;
  target_type: string;
  target_id: string | null;
  description: string;
  before_payload: Record<string, unknown>;
  after_payload: Record<string, unknown>;
  rollback_payload: Record<string, unknown>;
  confidence: number | null;
  created_at: string;
};

export type JobStatus = {
  id: number;
  job_type: string;
  status: string;
  phase: string | null;
  total: number;
  processed: number;
  saved: number;
  skipped_existing: number;
  failed: number;
  message: string | null;
  parameters: Record<string, unknown>;
  started_at: string;
  finished_at: string | null;
  events: Array<{
    id: number;
    level: string;
    message: string;
    created_at: string;
  }>;
};

export type ClinicalCase = {
  id: number;
  patient_id: number | null;
  patient_rut_norm: string | null;
  patient_rut_last4: string | null;
  patient_rut_hash: string | null;
  title: string;
  status: string;
  case_kind: string;
  reconstruction_status: string;
  reconstruction_scope: Record<string, unknown>;
  reconstruction_stats: Record<string, unknown>;
  last_reconstructed_at: string | null;
  summary_text: string | null;
  summary_model: string | null;
  summary_prompt_version: string | null;
  summary_sources: Array<Record<string, unknown>>;
  created_at: string;
  updated_at: string;
  items: ClinicalCaseItem[];
};

export type ClinicalCaseItem = {
  id: number;
  case_id: number;
  item_type: string;
  file_id: number | null;
  assertion_id: number | null;
  note_text: string | null;
  title: string | null;
  source_payload: Record<string, unknown>;
  created_at: string;
};

export type ClinicalCaseReconstructionCandidate = {
  item_type: "document" | "assertion" | "fact" | "handover_row" | "registry_row";
  file_id: number | null;
  assertion_id: number | null;
  patient_id: number | null;
  rut_norm: string | null;
  rut_last4: string | null;
  path_tail: string | null;
  document_date: string | null;
  document_kind: string | null;
  title: string;
  snippet: string | null;
  match_type: "patient_id" | "rut_text" | "evidence";
  candidate_reason: string;
  auto_eligible: boolean;
  already_in_case: boolean;
  issue_flags: string[];
  extracted_chars: number | null;
  assertion_count: number | null;
  confidence: number | null;
  source_kind: string | null;
  source_id: number | null;
  domain: string | null;
  evidence_hash: string | null;
};

export type WikiEntry = {
  id: number;
  source_type: string;
  file_id: number | null;
  chunk_id: number | null;
  title: string;
  section_title: string | null;
  text_es: string;
  reference: string | null;
  updated_at: string;
};

export async function apiGet<T>(path: string, fallback: T): Promise<T> {
  try {
    const response = await fetch(`${apiBase}${path}`, { cache: "no-store" });
    if (!response.ok) return fallback;
    return (await response.json()) as T;
  } catch {
    return fallback;
  }
}
