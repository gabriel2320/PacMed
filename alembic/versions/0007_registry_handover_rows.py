"""Add patient registry and handover rows."""

from __future__ import annotations

from alembic import op


revision = "0007_registry_handover_rows"
down_revision = "0006_document_profiles"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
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
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS idx_patient_registry_rows_patient ON patient_registry_rows(patient_id);")
    op.execute("CREATE INDEX IF NOT EXISTS idx_patient_registry_rows_rut ON patient_registry_rows(rut_norm);")
    op.execute("CREATE INDEX IF NOT EXISTS idx_patient_registry_rows_dates ON patient_registry_rows(admission_date, discharge_date);")
    op.execute("CREATE INDEX IF NOT EXISTS idx_patient_registry_rows_source ON patient_registry_rows(source_sha256, sheet_name);")
    op.execute(
        """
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
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS idx_handover_rows_file ON handover_rows(file_id);")
    op.execute("CREATE INDEX IF NOT EXISTS idx_handover_rows_patient ON handover_rows(patient_id);")
    op.execute("CREATE INDEX IF NOT EXISTS idx_handover_rows_rut ON handover_rows(rut_norm);")
    op.execute("CREATE INDEX IF NOT EXISTS idx_handover_rows_date ON handover_rows(document_date);")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS handover_rows;")
    op.execute("DROP TABLE IF EXISTS patient_registry_rows;")
