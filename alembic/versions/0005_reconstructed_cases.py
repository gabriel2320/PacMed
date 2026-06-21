"""Add reconstructed clinical case metadata."""

from __future__ import annotations

from alembic import op


revision = "0005_reconstructed_cases"
down_revision = "0004_curation_suggestions_facts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE clinical_cases ADD COLUMN IF NOT EXISTS case_kind TEXT NOT NULL DEFAULT 'manual';")
    op.execute("ALTER TABLE clinical_cases ADD COLUMN IF NOT EXISTS reconstruction_status TEXT NOT NULL DEFAULT 'not_started';")
    op.execute("ALTER TABLE clinical_cases ADD COLUMN IF NOT EXISTS reconstruction_scope JSONB NOT NULL DEFAULT '{}'::jsonb;")
    op.execute("ALTER TABLE clinical_cases ADD COLUMN IF NOT EXISTS reconstruction_stats JSONB NOT NULL DEFAULT '{}'::jsonb;")
    op.execute("ALTER TABLE clinical_cases ADD COLUMN IF NOT EXISTS last_reconstructed_at TIMESTAMPTZ;")


def downgrade() -> None:
    op.execute("ALTER TABLE clinical_cases DROP COLUMN IF EXISTS last_reconstructed_at;")
    op.execute("ALTER TABLE clinical_cases DROP COLUMN IF EXISTS reconstruction_stats;")
    op.execute("ALTER TABLE clinical_cases DROP COLUMN IF EXISTS reconstruction_scope;")
    op.execute("ALTER TABLE clinical_cases DROP COLUMN IF EXISTS reconstruction_status;")
    op.execute("ALTER TABLE clinical_cases DROP COLUMN IF EXISTS case_kind;")
