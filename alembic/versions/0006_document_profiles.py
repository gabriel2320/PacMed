"""Add document sections and clinical profiles."""

from __future__ import annotations

from alembic import op


revision = "0006_document_profiles"
down_revision = "0005_reconstructed_cases"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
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
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS idx_document_sections_file ON document_sections(file_id, char_start);")
    op.execute(
        """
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
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS idx_document_profiles_patient ON document_clinical_profiles(patient_id);")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS document_clinical_profiles;")
    op.execute("DROP TABLE IF EXISTS document_sections;")
