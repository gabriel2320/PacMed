"""Curation suggestions and clinical facts.

Revision ID: 0004_curation_suggestions_facts
Revises: 0003_agent_scope_batches
Create Date: 2026-06-21
"""

from __future__ import annotations

from alembic import op


revision = "0004_curation_suggestions_facts"
down_revision = "0003_agent_scope_batches"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS ai_suggestions (
            id BIGSERIAL PRIMARY KEY,
            insight_id BIGINT REFERENCES document_ai_insights(id) ON DELETE CASCADE,
            file_id BIGINT NOT NULL REFERENCES source_files(id) ON DELETE CASCADE,
            task_id BIGINT REFERENCES agent_tasks(id) ON DELETE SET NULL,
            suggestion_type TEXT NOT NULL,
            target_field TEXT NOT NULL,
            suggested_value JSONB NOT NULL DEFAULT '{}'::jsonb,
            current_value JSONB NOT NULL DEFAULT '{}'::jsonb,
            evidence_text TEXT,
            confidence NUMERIC(4,3) NOT NULL DEFAULT 0.5,
            status TEXT NOT NULL DEFAULT 'pending',
            applied_action_id BIGINT REFERENCES agent_action_log(id) ON DELETE SET NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            applied_at TIMESTAMPTZ
        );
        CREATE INDEX IF NOT EXISTS idx_ai_suggestions_file ON ai_suggestions(file_id, status, confidence DESC);
        CREATE INDEX IF NOT EXISTS idx_ai_suggestions_insight ON ai_suggestions(insight_id);
        CREATE INDEX IF NOT EXISTS idx_ai_suggestions_task ON ai_suggestions(task_id);
        CREATE INDEX IF NOT EXISTS idx_ai_suggestions_type ON ai_suggestions(suggestion_type, target_field);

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

        CREATE INDEX IF NOT EXISTS idx_clinical_documents_quality
            ON clinical_documents(patient_id, document_date, document_kind, file_id);
        CREATE INDEX IF NOT EXISTS idx_source_files_quality
            ON source_files(status, doc_category, extension, processed_at DESC);
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS clinical_facts;")
    op.execute("DROP TABLE IF EXISTS ai_suggestions;")
