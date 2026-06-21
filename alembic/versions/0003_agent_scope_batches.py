"""Agent tasks, document scopes and semantic chunks.

Revision ID: 0003_agent_scope_batches
Revises: 0002_document_ai_insights
Create Date: 2026-06-21
"""

from __future__ import annotations

from alembic import op


revision = "0003_agent_scope_batches"
down_revision = "0002_document_ai_insights"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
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
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS semantic_chunks;")
    op.execute("DROP TABLE IF EXISTS agent_memory;")
    op.execute("DROP TABLE IF EXISTS agent_action_log;")
    op.execute("DROP TABLE IF EXISTS agent_steps;")
    op.execute("DROP TABLE IF EXISTS agent_tasks;")
    op.execute("DROP TABLE IF EXISTS document_batches;")
