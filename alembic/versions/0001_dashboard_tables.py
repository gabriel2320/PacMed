from __future__ import annotations

from alembic import op


revision = "0001_dashboard_tables"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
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
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE IF EXISTS wiki_entries;
        DROP TABLE IF EXISTS clinical_case_items;
        DROP TABLE IF EXISTS clinical_cases;
        DROP TABLE IF EXISTS job_events;
        DROP TABLE IF EXISTS job_runs;
        """
    )

