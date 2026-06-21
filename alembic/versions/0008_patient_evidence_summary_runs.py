"""Add patient evidence views and case summary runs."""

from __future__ import annotations

from alembic import op


revision = "0008_patient_evidence"
down_revision = "0007_registry_handover_rows"
branch_labels = None
depends_on = None


EVIDENCE_VIEWS_SQL = """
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
            trim(concat_ws(E'\\n',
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
            trim(concat_ws(E'\\n',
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
"""


def upgrade() -> None:
    op.execute(
        """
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
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS idx_case_summary_runs_case ON case_summary_runs(case_id, created_at DESC);")
    op.execute("CREATE INDEX IF NOT EXISTS idx_case_summary_runs_hash ON case_summary_runs(evidence_hash);")
    op.execute("CREATE INDEX IF NOT EXISTS idx_clinical_assertions_patient_date ON clinical_assertions(patient_id, file_id, confidence DESC);")
    op.execute("CREATE INDEX IF NOT EXISTS idx_clinical_facts_patient_date ON clinical_facts(patient_id, file_id, confidence DESC);")
    op.execute("CREATE INDEX IF NOT EXISTS idx_handover_rows_patient_date ON handover_rows(patient_id, document_date DESC, id);")
    op.execute("CREATE INDEX IF NOT EXISTS idx_patient_registry_rows_patient_date ON patient_registry_rows(patient_id, admission_date DESC, discharge_date DESC);")
    op.execute(EVIDENCE_VIEWS_SQL)


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS patient_timeline_v2;")
    op.execute("DROP VIEW IF EXISTS patient_evidence_items;")
    op.execute("DROP TABLE IF EXISTS case_summary_runs;")
