CREATE TABLE IF NOT EXISTS source_files (
    id BIGSERIAL PRIMARY KEY,
    path TEXT NOT NULL,
    sha256 TEXT NOT NULL UNIQUE,
    size_bytes BIGINT NOT NULL,
    mtime TIMESTAMPTZ,
    extension TEXT,
    mime_type TEXT,
    status TEXT NOT NULL,
    status_reason TEXT,
    doc_category TEXT,
    doc_kind TEXT,
    extracted_chars INTEGER NOT NULL DEFAULT 0,
    page_count INTEGER,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    processed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    search_vector TSVECTOR
);

CREATE INDEX IF NOT EXISTS idx_source_files_path ON source_files(path);
CREATE INDEX IF NOT EXISTS idx_source_files_status ON source_files(status);
CREATE INDEX IF NOT EXISTS idx_source_files_category ON source_files(doc_category);
CREATE INDEX IF NOT EXISTS idx_source_files_search ON source_files USING GIN(search_vector);
CREATE INDEX IF NOT EXISTS idx_source_files_quality ON source_files(status, doc_category, extension, processed_at DESC);

CREATE TABLE IF NOT EXISTS raw_texts (
    file_id BIGINT PRIMARY KEY REFERENCES source_files(id) ON DELETE CASCADE,
    text TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS document_sections (
    id BIGSERIAL PRIMARY KEY,
    file_id BIGINT NOT NULL REFERENCES source_files(id) ON DELETE CASCADE,
    section_type TEXT NOT NULL,
    title TEXT NOT NULL,
    char_start INTEGER NOT NULL,
    char_end INTEGER NOT NULL,
    text TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_document_sections_file ON document_sections(file_id, char_start);

CREATE TABLE IF NOT EXISTS persons (
    id BIGSERIAL PRIMARY KEY,
    rut_norm TEXT UNIQUE,
    rut_hash TEXT NOT NULL UNIQUE,
    rut_last4 TEXT,
    first_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_persons_rut_norm ON persons(rut_norm);
CREATE INDEX IF NOT EXISTS idx_persons_rut_hash ON persons(rut_hash);

CREATE TABLE IF NOT EXISTS document_clinical_profiles (
    file_id BIGINT PRIMARY KEY REFERENCES source_files(id) ON DELETE CASCADE,
    patient_id BIGINT REFERENCES persons(id) ON DELETE SET NULL,
    profile_status TEXT NOT NULL DEFAULT 'completed',
    profile_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    quality_flags JSONB NOT NULL DEFAULT '[]'::jsonb,
    model TEXT,
    prompt_version TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_document_profiles_patient ON document_clinical_profiles(patient_id);

CREATE TABLE IF NOT EXISTS document_person_links (
    id BIGSERIAL PRIMARY KEY,
    file_id BIGINT NOT NULL REFERENCES source_files(id) ON DELETE CASCADE,
    person_id BIGINT NOT NULL REFERENCES persons(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    confidence NUMERIC(4,3) NOT NULL DEFAULT 0.5,
    evidence_text TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (file_id, person_id, role)
);

CREATE INDEX IF NOT EXISTS idx_document_person_links_person ON document_person_links(person_id);
CREATE INDEX IF NOT EXISTS idx_document_person_links_role ON document_person_links(role);

CREATE TABLE IF NOT EXISTS clinical_documents (
    id BIGSERIAL PRIMARY KEY,
    file_id BIGINT NOT NULL UNIQUE REFERENCES source_files(id) ON DELETE CASCADE,
    patient_id BIGINT REFERENCES persons(id) ON DELETE SET NULL,
    document_kind TEXT,
    document_date DATE,
    extracted_jsonb JSONB NOT NULL DEFAULT '{}'::jsonb,
    confidence NUMERIC(4,3) NOT NULL DEFAULT 0.5,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_clinical_documents_patient ON clinical_documents(patient_id);
CREATE INDEX IF NOT EXISTS idx_clinical_documents_kind ON clinical_documents(document_kind);
CREATE INDEX IF NOT EXISTS idx_clinical_documents_date ON clinical_documents(document_date);
CREATE INDEX IF NOT EXISTS idx_clinical_documents_data ON clinical_documents USING GIN(extracted_jsonb);
CREATE INDEX IF NOT EXISTS idx_clinical_documents_quality ON clinical_documents(patient_id, document_date, document_kind, file_id);

CREATE TABLE IF NOT EXISTS clinical_assertions (
    id BIGSERIAL PRIMARY KEY,
    file_id BIGINT NOT NULL REFERENCES source_files(id) ON DELETE CASCADE,
    patient_id BIGINT REFERENCES persons(id) ON DELETE SET NULL,
    assertion_type TEXT NOT NULL,
    text_value TEXT NOT NULL,
    normalized_code TEXT,
    coding_system TEXT,
    negated BOOLEAN NOT NULL DEFAULT false,
    temporality TEXT,
    source_span TEXT,
    source_start INTEGER,
    source_end INTEGER,
    confidence NUMERIC(4,3) NOT NULL DEFAULT 0.5,
    needs_review BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_clinical_assertions_file ON clinical_assertions(file_id);
CREATE INDEX IF NOT EXISTS idx_clinical_assertions_patient ON clinical_assertions(patient_id);
CREATE INDEX IF NOT EXISTS idx_clinical_assertions_type ON clinical_assertions(assertion_type);
CREATE INDEX IF NOT EXISTS idx_clinical_assertions_text ON clinical_assertions USING GIN(to_tsvector('spanish', text_value));

CREATE TABLE IF NOT EXISTS literature_chunks (
    id BIGSERIAL PRIMARY KEY,
    file_id BIGINT NOT NULL REFERENCES source_files(id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL,
    section_title TEXT,
    source_page_start INTEGER,
    source_page_end INTEGER,
    text_original TEXT NOT NULL,
    text_es TEXT,
    token_estimate INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    search_vector TSVECTOR,
    UNIQUE (file_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS idx_literature_chunks_file ON literature_chunks(file_id);
CREATE INDEX IF NOT EXISTS idx_literature_chunks_search ON literature_chunks USING GIN(search_vector);

CREATE TABLE IF NOT EXISTS job_runs (
    id BIGSERIAL PRIMARY KEY,
    job_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    phase TEXT,
    total INTEGER NOT NULL DEFAULT 0,
    processed INTEGER NOT NULL DEFAULT 0,
    saved INTEGER NOT NULL DEFAULT 0,
    skipped_existing INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0,
    message TEXT,
    parameters JSONB NOT NULL DEFAULT '{}'::jsonb,
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_job_runs_status ON job_runs(status);
CREATE INDEX IF NOT EXISTS idx_job_runs_started ON job_runs(started_at DESC);

CREATE TABLE IF NOT EXISTS job_events (
    id BIGSERIAL PRIMARY KEY,
    job_id BIGINT NOT NULL REFERENCES job_runs(id) ON DELETE CASCADE,
    level TEXT NOT NULL DEFAULT 'info',
    message TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_job_events_job ON job_events(job_id, created_at);

CREATE TABLE IF NOT EXISTS clinical_cases (
    id BIGSERIAL PRIMARY KEY,
    patient_id BIGINT REFERENCES persons(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft',
    case_kind TEXT NOT NULL DEFAULT 'manual',
    reconstruction_status TEXT NOT NULL DEFAULT 'not_started',
    reconstruction_scope JSONB NOT NULL DEFAULT '{}'::jsonb,
    reconstruction_stats JSONB NOT NULL DEFAULT '{}'::jsonb,
    last_reconstructed_at TIMESTAMPTZ,
    summary_text TEXT,
    summary_model TEXT,
    summary_prompt_version TEXT,
    summary_sources JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_clinical_cases_patient ON clinical_cases(patient_id);
CREATE INDEX IF NOT EXISTS idx_clinical_cases_updated ON clinical_cases(updated_at DESC);

CREATE TABLE IF NOT EXISTS clinical_case_items (
    id BIGSERIAL PRIMARY KEY,
    case_id BIGINT NOT NULL REFERENCES clinical_cases(id) ON DELETE CASCADE,
    item_type TEXT NOT NULL,
    file_id BIGINT REFERENCES source_files(id) ON DELETE SET NULL,
    assertion_id BIGINT REFERENCES clinical_assertions(id) ON DELETE SET NULL,
    note_text TEXT,
    title TEXT,
    source_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_clinical_case_items_case ON clinical_case_items(case_id, created_at);

CREATE TABLE IF NOT EXISTS wiki_entries (
    id BIGSERIAL PRIMARY KEY,
    source_type TEXT NOT NULL,
    file_id BIGINT REFERENCES source_files(id) ON DELETE SET NULL,
    chunk_id BIGINT REFERENCES literature_chunks(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    section_title TEXT,
    text_original TEXT,
    text_es TEXT NOT NULL,
    reference TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    search_vector TSVECTOR
);

CREATE INDEX IF NOT EXISTS idx_wiki_entries_source ON wiki_entries(source_type);
CREATE INDEX IF NOT EXISTS idx_wiki_entries_search ON wiki_entries USING GIN(search_vector);

CREATE TABLE IF NOT EXISTS document_ai_insights (
    id BIGSERIAL PRIMARY KEY,
    file_id BIGINT NOT NULL UNIQUE REFERENCES source_files(id) ON DELETE CASCADE,
    model TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'completed',
    doc_category TEXT,
    document_kind TEXT,
    document_date DATE,
    confidence NUMERIC(4,3) NOT NULL DEFAULT 0.5,
    summary_es TEXT,
    problems JSONB NOT NULL DEFAULT '[]'::jsonb,
    medications JSONB NOT NULL DEFAULT '[]'::jsonb,
    exams JSONB NOT NULL DEFAULT '[]'::jsonb,
    procedures JSONB NOT NULL DEFAULT '[]'::jsonb,
    care_plan JSONB NOT NULL DEFAULT '[]'::jsonb,
    warnings JSONB NOT NULL DEFAULT '[]'::jsonb,
    raw_response JSONB NOT NULL DEFAULT '{}'::jsonb,
    source_excerpt_chars INTEGER NOT NULL DEFAULT 0,
    applied_to_document BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_document_ai_insights_file ON document_ai_insights(file_id);
CREATE INDEX IF NOT EXISTS idx_document_ai_insights_kind ON document_ai_insights(document_kind);
CREATE INDEX IF NOT EXISTS idx_document_ai_insights_updated ON document_ai_insights(updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_document_ai_insights_raw ON document_ai_insights USING GIN(raw_response);

CREATE TABLE IF NOT EXISTS ai_suggestions (
    id BIGSERIAL PRIMARY KEY,
    insight_id BIGINT REFERENCES document_ai_insights(id) ON DELETE CASCADE,
    file_id BIGINT NOT NULL REFERENCES source_files(id) ON DELETE CASCADE,
    task_id BIGINT,
    suggestion_type TEXT NOT NULL,
    target_field TEXT NOT NULL,
    suggested_value JSONB NOT NULL DEFAULT '{}'::jsonb,
    current_value JSONB NOT NULL DEFAULT '{}'::jsonb,
    evidence_text TEXT,
    confidence NUMERIC(4,3) NOT NULL DEFAULT 0.5,
    status TEXT NOT NULL DEFAULT 'pending',
    applied_action_id BIGINT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    applied_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_ai_suggestions_file ON ai_suggestions(file_id, status, confidence DESC);
CREATE INDEX IF NOT EXISTS idx_ai_suggestions_insight ON ai_suggestions(insight_id);
CREATE INDEX IF NOT EXISTS idx_ai_suggestions_task ON ai_suggestions(task_id);
CREATE INDEX IF NOT EXISTS idx_ai_suggestions_type ON ai_suggestions(suggestion_type, target_field);

CREATE TABLE IF NOT EXISTS document_batches (
    id BIGSERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT,
    scope JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_document_batches_updated ON document_batches(updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_document_batches_scope ON document_batches USING GIN(scope);

CREATE TABLE IF NOT EXISTS agent_tasks (
    id BIGSERIAL PRIMARY KEY,
    task_type TEXT NOT NULL,
    title TEXT NOT NULL,
    instruction TEXT,
    status TEXT NOT NULL DEFAULT 'queued',
    phase TEXT,
    scope JSONB NOT NULL DEFAULT '{}'::jsonb,
    parameters JSONB NOT NULL DEFAULT '{}'::jsonb,
    result JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_agent_tasks_status ON agent_tasks(status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_agent_tasks_type ON agent_tasks(task_type, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_agent_tasks_scope ON agent_tasks USING GIN(scope);

CREATE TABLE IF NOT EXISTS agent_steps (
    id BIGSERIAL PRIMARY KEY,
    task_id BIGINT NOT NULL REFERENCES agent_tasks(id) ON DELETE CASCADE,
    step_index INTEGER NOT NULL,
    tool_name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'completed',
    message TEXT,
    input_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    output_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_agent_steps_task ON agent_steps(task_id, step_index);

CREATE TABLE IF NOT EXISTS agent_action_log (
    id BIGSERIAL PRIMARY KEY,
    task_id BIGINT REFERENCES agent_tasks(id) ON DELETE SET NULL,
    action_type TEXT NOT NULL,
    target_type TEXT NOT NULL,
    target_id TEXT,
    description TEXT NOT NULL,
    before_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    after_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    rollback_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    confidence NUMERIC(4,3),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_agent_action_log_task ON agent_action_log(task_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_agent_action_log_target ON agent_action_log(target_type, target_id);

CREATE TABLE IF NOT EXISTS agent_memory (
    id BIGSERIAL PRIMARY KEY,
    key TEXT NOT NULL UNIQUE,
    value JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS semantic_chunks (
    id BIGSERIAL PRIMARY KEY,
    source_type TEXT NOT NULL,
    file_id BIGINT REFERENCES source_files(id) ON DELETE SET NULL,
    source_id BIGINT,
    chunk_index INTEGER NOT NULL DEFAULT 0,
    text_es TEXT NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    embedding_model TEXT,
    embedding JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_semantic_chunks_source ON semantic_chunks(source_type, source_id);
CREATE INDEX IF NOT EXISTS idx_semantic_chunks_file ON semantic_chunks(file_id);
CREATE INDEX IF NOT EXISTS idx_semantic_chunks_text ON semantic_chunks USING GIN(to_tsvector('spanish', text_es));

CREATE TABLE IF NOT EXISTS clinical_facts (
    id BIGSERIAL PRIMARY KEY,
    file_id BIGINT NOT NULL REFERENCES source_files(id) ON DELETE CASCADE,
    patient_id BIGINT REFERENCES persons(id) ON DELETE SET NULL,
    assertion_id BIGINT REFERENCES clinical_assertions(id) ON DELETE SET NULL,
    insight_id BIGINT REFERENCES document_ai_insights(id) ON DELETE SET NULL,
    source_type TEXT NOT NULL,
    fact_type TEXT NOT NULL,
    text_value TEXT NOT NULL,
    normalized_code TEXT,
    coding_system TEXT,
    evidence_text TEXT,
    confidence NUMERIC(4,3) NOT NULL DEFAULT 0.5,
    validation_status TEXT NOT NULL DEFAULT 'validated',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_clinical_facts_file ON clinical_facts(file_id);
CREATE INDEX IF NOT EXISTS idx_clinical_facts_patient ON clinical_facts(patient_id, fact_type);
CREATE INDEX IF NOT EXISTS idx_clinical_facts_assertion ON clinical_facts(assertion_id);
CREATE INDEX IF NOT EXISTS idx_clinical_facts_insight ON clinical_facts(insight_id);
CREATE INDEX IF NOT EXISTS idx_clinical_facts_text ON clinical_facts USING GIN(to_tsvector('spanish', text_value));

CREATE TABLE IF NOT EXISTS patient_registry_rows (
    id BIGSERIAL PRIMARY KEY,
    source_path TEXT NOT NULL,
    source_sha256 TEXT NOT NULL,
    sheet_name TEXT NOT NULL,
    row_index INTEGER NOT NULL,
    patient_id BIGINT REFERENCES persons(id) ON DELETE SET NULL,
    rut_norm TEXT,
    rut_last4 TEXT,
    patient_name TEXT,
    age INTEGER,
    sex TEXT,
    admission_date DATE,
    discharge_date DATE,
    unit TEXT,
    bed TEXT,
    diagnosis_text TEXT,
    origin TEXT,
    destination TEXT,
    raw_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    confidence NUMERIC(4,3) NOT NULL DEFAULT 0.75,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (source_sha256, sheet_name, row_index)
);

CREATE INDEX IF NOT EXISTS idx_patient_registry_rows_patient ON patient_registry_rows(patient_id);
CREATE INDEX IF NOT EXISTS idx_patient_registry_rows_rut ON patient_registry_rows(rut_norm);
CREATE INDEX IF NOT EXISTS idx_patient_registry_rows_dates ON patient_registry_rows(admission_date, discharge_date);
CREATE INDEX IF NOT EXISTS idx_patient_registry_rows_source ON patient_registry_rows(source_sha256, sheet_name);

CREATE TABLE IF NOT EXISTS handover_rows (
    id BIGSERIAL PRIMARY KEY,
    file_id BIGINT NOT NULL REFERENCES source_files(id) ON DELETE CASCADE,
    row_index INTEGER NOT NULL,
    patient_id BIGINT REFERENCES persons(id) ON DELETE SET NULL,
    rut_norm TEXT,
    rut_last4 TEXT,
    document_date DATE,
    unit TEXT,
    bed TEXT,
    patient_label TEXT,
    diagnosis_text TEXT,
    evolution_text TEXT,
    pending_text TEXT,
    treatment_text TEXT,
    source_span TEXT,
    confidence NUMERIC(4,3) NOT NULL DEFAULT 0.65,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (file_id, row_index)
);

CREATE INDEX IF NOT EXISTS idx_handover_rows_file ON handover_rows(file_id);
CREATE INDEX IF NOT EXISTS idx_handover_rows_patient ON handover_rows(patient_id);
CREATE INDEX IF NOT EXISTS idx_handover_rows_rut ON handover_rows(rut_norm);
CREATE INDEX IF NOT EXISTS idx_handover_rows_date ON handover_rows(document_date);

CREATE TABLE IF NOT EXISTS case_summary_runs (
    id BIGSERIAL PRIMARY KEY,
    case_id BIGINT NOT NULL REFERENCES clinical_cases(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'running',
    model TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    evidence_hash TEXT NOT NULL,
    source_count INTEGER NOT NULL DEFAULT 0,
    prompt_text TEXT,
    summary_text TEXT,
    error_text TEXT,
    sources JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_case_summary_runs_case ON case_summary_runs(case_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_case_summary_runs_hash ON case_summary_runs(evidence_hash);

CREATE OR REPLACE VIEW patient_evidence_items AS
SELECT
    ca.patient_id,
    p.rut_norm,
    'assertion'::text AS source_kind,
    ca.id AS source_id,
    ca.file_id,
    sf.path AS source_path,
    cd.document_date AS event_date,
    ca.assertion_type AS domain,
    ca.assertion_type || ': ' || left(ca.text_value, 140) AS title,
    left(coalesce(nullif(ca.source_span, ''), ca.text_value), 3000) AS evidence_text,
    ca.confidence AS confidence,
    to_jsonb(array_remove(ARRAY[
        CASE WHEN ca.needs_review THEN 'needs_review' END,
        CASE WHEN cd.document_date IS NULL THEN 'missing_date' END
    ], NULL)) AS quality_flags,
    md5(concat_ws('|', 'assertion', ca.id::text, ca.patient_id::text, ca.text_value)) AS source_hash
FROM clinical_assertions ca
JOIN persons p ON p.id = ca.patient_id
JOIN source_files sf ON sf.id = ca.file_id
LEFT JOIN clinical_documents cd ON cd.file_id = ca.file_id
WHERE ca.patient_id IS NOT NULL

UNION ALL

SELECT
    cf.patient_id,
    p.rut_norm,
    'fact'::text AS source_kind,
    cf.id AS source_id,
    cf.file_id,
    sf.path AS source_path,
    cd.document_date AS event_date,
    cf.fact_type AS domain,
    cf.fact_type || ': ' || left(cf.text_value, 140) AS title,
    left(coalesce(nullif(cf.evidence_text, ''), cf.text_value), 3000) AS evidence_text,
    cf.confidence AS confidence,
    to_jsonb(array_remove(ARRAY[
        CASE WHEN cf.validation_status <> 'validated' THEN cf.validation_status END,
        CASE WHEN cd.document_date IS NULL THEN 'missing_date' END
    ], NULL)) AS quality_flags,
    md5(concat_ws('|', 'fact', cf.id::text, cf.patient_id::text, cf.text_value)) AS source_hash
FROM clinical_facts cf
JOIN persons p ON p.id = cf.patient_id
JOIN source_files sf ON sf.id = cf.file_id
LEFT JOIN clinical_documents cd ON cd.file_id = cf.file_id
WHERE cf.patient_id IS NOT NULL

UNION ALL

SELECT
    hr.patient_id,
    coalesce(p.rut_norm, hr.rut_norm) AS rut_norm,
    'handover_row'::text AS source_kind,
    hr.id AS source_id,
    hr.file_id,
    sf.path AS source_path,
    hr.document_date AS event_date,
    'handover'::text AS domain,
    concat_ws(' - ', 'Entrega de turno', hr.document_date::text, nullif(hr.unit, ''), nullif(hr.bed, '')) AS title,
    left(
        nullif(
            trim(concat_ws(E'\n',
                CASE WHEN hr.patient_label IS NOT NULL THEN 'Paciente: ' || hr.patient_label END,
                CASE WHEN hr.diagnosis_text IS NOT NULL THEN 'Diagnostico: ' || hr.diagnosis_text END,
                CASE WHEN hr.evolution_text IS NOT NULL THEN 'Evolucion: ' || hr.evolution_text END,
                CASE WHEN hr.treatment_text IS NOT NULL THEN 'Tratamiento: ' || hr.treatment_text END,
                CASE WHEN hr.pending_text IS NOT NULL THEN 'Pendientes: ' || hr.pending_text END,
                hr.source_span
            )),
            ''
        ),
        3000
    ) AS evidence_text,
    hr.confidence AS confidence,
    to_jsonb(array_remove(ARRAY[
        CASE WHEN hr.document_date IS NULL THEN 'missing_date' END,
        CASE WHEN hr.source_span IS NULL THEN 'structured_only' END
    ], NULL)) AS quality_flags,
    md5(concat_ws('|', 'handover_row', hr.id::text, hr.patient_id::text, coalesce(hr.source_span, hr.diagnosis_text, ''))) AS source_hash
FROM handover_rows hr
JOIN source_files sf ON sf.id = hr.file_id
LEFT JOIN persons p ON p.id = hr.patient_id
WHERE hr.patient_id IS NOT NULL
  AND nullif(trim(concat_ws(' ', hr.source_span, hr.diagnosis_text, hr.evolution_text, hr.pending_text, hr.treatment_text)), '') IS NOT NULL

UNION ALL

SELECT
    pr.patient_id,
    coalesce(p.rut_norm, pr.rut_norm) AS rut_norm,
    'registry_row'::text AS source_kind,
    pr.id AS source_id,
    NULL::bigint AS file_id,
    pr.source_path AS source_path,
    coalesce(pr.admission_date, pr.discharge_date) AS event_date,
    'registry'::text AS domain,
    concat_ws(' - ', 'Registro paciente', pr.admission_date::text, nullif(pr.unit, ''), nullif(pr.bed, '')) AS title,
    left(
        nullif(
            trim(concat_ws(E'\n',
                CASE WHEN pr.patient_name IS NOT NULL THEN 'Paciente: ' || pr.patient_name END,
                CASE WHEN pr.diagnosis_text IS NOT NULL THEN 'Diagnostico: ' || pr.diagnosis_text END,
                CASE WHEN pr.origin IS NOT NULL THEN 'Origen: ' || pr.origin END,
                CASE WHEN pr.destination IS NOT NULL THEN 'Destino: ' || pr.destination END
            )),
            ''
        ),
        2000
    ) AS evidence_text,
    pr.confidence AS confidence,
    to_jsonb(array_remove(ARRAY[
        CASE WHEN pr.admission_date IS NULL AND pr.discharge_date IS NULL THEN 'missing_date' END
    ], NULL)) AS quality_flags,
    md5(concat_ws('|', 'registry_row', pr.id::text, pr.patient_id::text, coalesce(pr.diagnosis_text, pr.patient_name, ''))) AS source_hash
FROM patient_registry_rows pr
LEFT JOIN persons p ON p.id = pr.patient_id
WHERE pr.patient_id IS NOT NULL
  AND nullif(trim(concat_ws(' ', pr.patient_name, pr.diagnosis_text, pr.origin, pr.destination)), '') IS NOT NULL

UNION ALL

SELECT
    dcp.patient_id,
    coalesce(p.rut_norm, dcp.profile_json #>> '{patient,rut_norm}') AS rut_norm,
    'document_profile'::text AS source_kind,
    dcp.file_id AS source_id,
    dcp.file_id,
    sf.path AS source_path,
    cd.document_date AS event_date,
    coalesce(cd.document_kind, sf.doc_kind, 'document_profile') AS domain,
    'Ficha documental: ' || coalesce(cd.document_kind, sf.doc_kind, dcp.file_id::text) AS title,
    left(dcp.profile_json::text, 2500) AS evidence_text,
    coalesce(cd.confidence, 0.70)::numeric(4,3) AS confidence,
    coalesce(dcp.quality_flags, '[]'::jsonb) AS quality_flags,
    md5(concat_ws('|', 'document_profile', dcp.file_id::text, dcp.patient_id::text, dcp.updated_at::text)) AS source_hash
FROM document_clinical_profiles dcp
JOIN source_files sf ON sf.id = dcp.file_id
LEFT JOIN clinical_documents cd ON cd.file_id = dcp.file_id
LEFT JOIN persons p ON p.id = dcp.patient_id
WHERE dcp.patient_id IS NOT NULL

UNION ALL

SELECT
    cd.patient_id,
    p.rut_norm,
    'document'::text AS source_kind,
    sf.id AS source_id,
    sf.id AS file_id,
    sf.path AS source_path,
    cd.document_date AS event_date,
    coalesce(cd.document_kind, sf.doc_kind, 'document') AS domain,
    coalesce(cd.document_kind, sf.doc_kind, 'Documento') || ' #' || sf.id::text AS title,
    left(coalesce(rt.text, sf.path), 1200) AS evidence_text,
    cd.confidence AS confidence,
    to_jsonb(array_remove(ARRAY[
        'document_full_text_candidate',
        CASE WHEN cd.document_date IS NULL THEN 'missing_date' END
    ], NULL)) AS quality_flags,
    md5(concat_ws('|', 'document', sf.id::text, cd.patient_id::text, sf.sha256)) AS source_hash
FROM clinical_documents cd
JOIN source_files sf ON sf.id = cd.file_id
LEFT JOIN raw_texts rt ON rt.file_id = sf.id
JOIN persons p ON p.id = cd.patient_id
WHERE cd.patient_id IS NOT NULL;

CREATE OR REPLACE VIEW patient_timeline_v2 AS
SELECT
    row_number() OVER (ORDER BY patient_id, event_date NULLS LAST, source_kind, source_id) AS event_id,
    patient_id,
    rut_norm,
    source_kind,
    source_id,
    file_id,
    event_date,
    domain,
    title,
    evidence_text,
    confidence,
    quality_flags,
    source_hash
FROM patient_evidence_items;

CREATE OR REPLACE VIEW clinical_timeline AS
SELECT
    ca.id AS assertion_id,
    ca.patient_id,
    ca.file_id,
    cd.document_date,
    cd.document_kind,
    ca.assertion_type,
    ca.text_value,
    ca.negated,
    ca.temporality,
    ca.confidence,
    ca.needs_review,
    ca.created_at,
    sf.sha256 AS source_sha256
FROM clinical_assertions ca
JOIN clinical_documents cd ON cd.file_id = ca.file_id
JOIN source_files sf ON sf.id = ca.file_id
WHERE ca.patient_id IS NOT NULL;
