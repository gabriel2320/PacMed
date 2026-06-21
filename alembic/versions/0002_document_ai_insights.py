"""add document ai insights

Revision ID: 0002_document_ai_insights
Revises: 0001_dashboard_tables
Create Date: 2026-06-20
"""

from __future__ import annotations

from alembic import op


revision = "0002_document_ai_insights"
down_revision = "0001_dashboard_tables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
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
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS document_ai_insights;")
