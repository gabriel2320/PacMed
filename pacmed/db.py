from __future__ import annotations

from pathlib import Path
import sys
from typing import Any

from .classifier import detect_clinical_kind
from .clinical import extract_clinical_assertions, extract_clinical_fields, extract_document_date
from .literature import chunk_literature
from .pipeline import PersonLink, ProcessedFile, processed_metadata


def resource_path(relative_path: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / relative_path


SCHEMA_PATH = resource_path("sql/schema.sql")


class Database:
    def __init__(self, database_url: str):
        try:
            import psycopg  # type: ignore
        except ImportError as exc:
            raise RuntimeError("psycopg is required. Run: python -m pip install -e .") from exc
        self._psycopg = psycopg
        self.database_url = database_url

    def connect(self):
        return self._psycopg.connect(self.database_url, connect_timeout=10)

    def init_schema(self) -> None:
        schema = SCHEMA_PATH.read_text(encoding="utf-8")
        with self.connect() as conn:
            with conn.cursor() as cur:
                cur.execute(schema)
            conn.commit()

    def file_exists(self, sha256: str) -> bool:
        with self.connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM source_files WHERE sha256 = %s", (sha256,))
                return cur.fetchone() is not None

    def existing_hashes(self) -> set[str]:
        with self.connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT sha256 FROM source_files")
                return {row[0] for row in cur.fetchall()}

    def save_processed_file(self, processed: ProcessedFile, keep_raw_text: bool = True) -> int:
        with self.connect() as conn:
            file_id = self.save_processed_file_in_connection(conn, processed, keep_raw_text=keep_raw_text)
            conn.commit()
            return file_id

    def save_processed_file_in_connection(self, conn: Any, processed: ProcessedFile, keep_raw_text: bool = True) -> int:
        with conn.cursor() as cur:
            file_id = self._insert_source_file(cur, processed)
            if keep_raw_text and processed.extraction.text:
                cur.execute(
                    """
                    INSERT INTO raw_texts (file_id, text)
                    VALUES (%s, %s)
                    ON CONFLICT (file_id) DO UPDATE SET text = EXCLUDED.text
                    """,
                    (file_id, processed.extraction.text),
                )
            person_ids = {}
            for link in processed.person_links:
                person_ids[link.rut_hash] = self._upsert_person(cur, link)
                cur.execute(
                    """
                    INSERT INTO document_person_links
                        (file_id, person_id, role, confidence, evidence_text)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (file_id, person_id, role)
                    DO UPDATE SET confidence = EXCLUDED.confidence,
                                  evidence_text = EXCLUDED.evidence_text
                    """,
                    (file_id, person_ids[link.rut_hash], link.role, link.confidence, link.evidence_text),
                )
            patient_id = self._select_patient_id(processed.person_links, person_ids)
            if processed.clinical_json is not None:
                cur.execute(
                    """
                    INSERT INTO clinical_documents
                        (file_id, patient_id, document_kind, document_date, extracted_jsonb, confidence)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (file_id) DO UPDATE SET
                        patient_id = EXCLUDED.patient_id,
                        document_kind = EXCLUDED.document_kind,
                        document_date = EXCLUDED.document_date,
                        extracted_jsonb = EXCLUDED.extracted_jsonb,
                        confidence = EXCLUDED.confidence
                    """,
                    (
                        file_id,
                        patient_id,
                        processed.classification.kind if processed.classification else None,
                        processed.document_date,
                        self._json(processed.clinical_json),
                        processed.classification.confidence if processed.classification else 0.5,
                    ),
                )
            if processed.clinical_json is not None:
                cur.execute("DELETE FROM clinical_assertions WHERE file_id = %s", (file_id,))
                for assertion in processed.clinical_assertions:
                    cur.execute(
                        """
                        INSERT INTO clinical_assertions
                            (file_id, patient_id, assertion_type, text_value, normalized_code,
                             coding_system, negated, temporality, source_span, source_start,
                             source_end, confidence, needs_review)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            file_id,
                            patient_id,
                            assertion.assertion_type,
                            assertion.text_value,
                            assertion.normalized_code,
                            assertion.coding_system,
                            assertion.negated,
                            assertion.temporality,
                            assertion.source_span,
                            assertion.source_start,
                            assertion.source_end,
                            assertion.confidence,
                            assertion.confidence < 0.75,
                        ),
                    )
            for chunk in processed.literature_chunks:
                cur.execute(
                    """
                    INSERT INTO literature_chunks
                        (file_id, chunk_index, section_title, source_page_start, source_page_end,
                         text_original, text_es, token_estimate, search_vector)
                    VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s,
                        to_tsvector('spanish', coalesce(%s, %s))
                    )
                    ON CONFLICT (file_id, chunk_index) DO UPDATE SET
                        section_title = EXCLUDED.section_title,
                        source_page_start = EXCLUDED.source_page_start,
                        source_page_end = EXCLUDED.source_page_end,
                        text_original = EXCLUDED.text_original,
                        text_es = EXCLUDED.text_es,
                        token_estimate = EXCLUDED.token_estimate,
                        search_vector = EXCLUDED.search_vector
                    """,
                    (
                        file_id,
                        chunk.chunk_index,
                        chunk.section_title,
                        chunk.source_page_start,
                        chunk.source_page_end,
                        chunk.text_original,
                        chunk.text_es,
                        chunk.token_estimate,
                        chunk.text_es,
                        chunk.text_original,
                    ),
                )
        return file_id

    def _insert_source_file(self, cur: Any, processed: ProcessedFile) -> int:
        classification = processed.classification
        cur.execute(
            """
            INSERT INTO source_files
                (path, sha256, size_bytes, mtime, extension, mime_type, status, status_reason,
                 doc_category, doc_kind, extracted_chars, page_count, metadata, search_vector)
            VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                to_tsvector('spanish', %s)
            )
            ON CONFLICT (sha256) DO UPDATE SET
                path = EXCLUDED.path,
                size_bytes = EXCLUDED.size_bytes,
                mtime = EXCLUDED.mtime,
                extension = EXCLUDED.extension,
                mime_type = EXCLUDED.mime_type,
                status = EXCLUDED.status,
                status_reason = EXCLUDED.status_reason,
                doc_category = EXCLUDED.doc_category,
                doc_kind = EXCLUDED.doc_kind,
                extracted_chars = EXCLUDED.extracted_chars,
                page_count = EXCLUDED.page_count,
                metadata = EXCLUDED.metadata,
                processed_at = now(),
                search_vector = EXCLUDED.search_vector
            RETURNING id
            """,
            (
                str(processed.path),
                processed.sha256,
                processed.size_bytes,
                processed.mtime,
                processed.extension,
                processed.extraction.mime_type,
                processed.extraction.status,
                processed.extraction.reason,
                classification.category if classification else None,
                classification.kind if classification else None,
                processed.extraction.extracted_chars,
                processed.extraction.page_count,
                self._json(processed_metadata(processed)),
                processed.extraction.text[:250000],
            ),
        )
        row = cur.fetchone()
        return int(row[0])

    def mark_temporary_files_skipped(self) -> int:
        with self.connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE source_files
                    SET status = 'skipped_temporary',
                        status_reason = 'office temporary lock file ignored',
                        doc_category = NULL,
                        doc_kind = NULL,
                        extracted_chars = 0,
                        processed_at = now(),
                        search_vector = NULL
                    WHERE path ~ '(^|[\\\\/])~\\$'
                      AND status IN ('failed_extract', 'extracted')
                    """
                )
                updated = cur.rowcount
            conn.commit()
            return int(updated)

    def backfill_clinical_document_dates(self, batch_size: int = 1000, limit: int | None = None) -> dict[str, int]:
        scanned = 0
        updated = 0
        params: list[Any] = []
        query = """
            SELECT cd.id, rt.text
            FROM clinical_documents cd
            JOIN raw_texts rt ON rt.file_id = cd.file_id
            WHERE cd.document_date IS NULL
            ORDER BY cd.id
        """
        if limit is not None:
            query += " LIMIT %s"
            params.append(limit)

        with self.connect() as conn:
            with conn.cursor() as read_cur, conn.cursor() as write_cur:
                read_cur.execute(query, params)
                pending: list[tuple[object, int]] = []
                while True:
                    rows = read_cur.fetchmany(batch_size)
                    if not rows:
                        break
                    scanned += len(rows)
                    for clinical_document_id, text in rows:
                        document_date = extract_document_date(text)
                        if document_date:
                            pending.append((document_date, clinical_document_id))
                    if len(pending) >= batch_size:
                        write_cur.executemany(
                            "UPDATE clinical_documents SET document_date = %s WHERE id = %s",
                            pending,
                        )
                        updated += len(pending)
                        pending = []
                if pending:
                    write_cur.executemany(
                        "UPDATE clinical_documents SET document_date = %s WHERE id = %s",
                        pending,
                    )
                    updated += len(pending)
            conn.commit()
        return {"scanned": scanned, "updated": updated}

    def backfill_clinical_kinds(self, batch_size: int = 1000, limit: int | None = None) -> dict[str, int]:
        scanned = 0
        updated = 0
        params: list[Any] = []
        query = """
            SELECT cd.id, cd.file_id, rt.text
            FROM clinical_documents cd
            JOIN raw_texts rt ON rt.file_id = cd.file_id
            WHERE cd.document_kind IS NULL OR cd.document_kind = 'otro'
            ORDER BY cd.id
        """
        if limit is not None:
            query += " LIMIT %s"
            params.append(limit)

        with self.connect() as conn:
            with conn.cursor() as read_cur, conn.cursor() as write_cur:
                read_cur.execute(query, params)
                while True:
                    rows = read_cur.fetchmany(batch_size)
                    if not rows:
                        break
                    scanned += len(rows)
                    clinical_updates: list[tuple[str, int]] = []
                    source_updates: list[tuple[str, int]] = []
                    for clinical_document_id, file_id, text in rows:
                        kind = detect_clinical_kind(text)
                        if kind and kind != "otro":
                            clinical_updates.append((kind, clinical_document_id))
                            source_updates.append((kind, file_id))
                    if clinical_updates:
                        write_cur.executemany(
                            "UPDATE clinical_documents SET document_kind = %s WHERE id = %s",
                            clinical_updates,
                        )
                        write_cur.executemany(
                            "UPDATE source_files SET doc_kind = %s WHERE id = %s",
                            source_updates,
                        )
                        updated += len(clinical_updates)
            conn.commit()
        return {"scanned": scanned, "updated": updated}

    def rebuild_literature_chunks(self, batch_size: int = 100) -> dict[str, int]:
        files = 0
        chunks = 0
        with self.connect() as conn:
            with conn.cursor() as read_cur, conn.cursor() as write_cur:
                read_cur.execute(
                    """
                    SELECT sf.id, rt.text
                    FROM source_files sf
                    JOIN raw_texts rt ON rt.file_id = sf.id
                    WHERE sf.doc_category = 'literature'
                    ORDER BY sf.id
                    """
                )
                while True:
                    rows = read_cur.fetchmany(batch_size)
                    if not rows:
                        break
                    for file_id, text in rows:
                        rebuilt = chunk_literature(text)
                        write_cur.execute("DELETE FROM literature_chunks WHERE file_id = %s", (file_id,))
                        for chunk in rebuilt:
                            write_cur.execute(
                                """
                                INSERT INTO literature_chunks
                                    (file_id, chunk_index, section_title, source_page_start, source_page_end,
                                     text_original, text_es, token_estimate, search_vector)
                                VALUES (
                                    %s, %s, %s, %s, %s, %s, %s, %s,
                                    to_tsvector('spanish', coalesce(%s, %s))
                                )
                                """,
                                (
                                    file_id,
                                    chunk.chunk_index,
                                    chunk.section_title,
                                    chunk.source_page_start,
                                    chunk.source_page_end,
                                    chunk.text_original,
                                    chunk.text_es,
                                    chunk.token_estimate,
                                    chunk.text_es,
                                    chunk.text_original,
                                ),
                            )
                        files += 1
                        chunks += len(rebuilt)
            conn.commit()
        return {"files": files, "chunks": chunks}

    def refresh_clinical_structures(self, batch_size: int = 250, limit: int | None = None) -> dict[str, int]:
        scanned = 0
        assertions = 0
        params: list[Any] = []
        query = """
            SELECT cd.file_id, cd.patient_id, rt.text
            FROM clinical_documents cd
            JOIN raw_texts rt ON rt.file_id = cd.file_id
            ORDER BY cd.id
        """
        if limit is not None:
            query += " LIMIT %s"
            params.append(limit)

        with self.connect() as conn:
            with conn.cursor() as read_cur, conn.cursor() as write_cur:
                read_cur.execute(query, params)
                while True:
                    rows = read_cur.fetchmany(batch_size)
                    if not rows:
                        break
                    for file_id, patient_id, text in rows:
                        clinical_fields = extract_clinical_fields(text)
                        clinical_assertions = extract_clinical_assertions(text)
                        document_date = extract_document_date(text)
                        write_cur.execute(
                            """
                            UPDATE clinical_documents
                            SET extracted_jsonb = %s,
                                document_date = coalesce(document_date, %s)
                            WHERE file_id = %s
                            """,
                            (self._json(clinical_fields), document_date, file_id),
                        )
                        write_cur.execute("DELETE FROM clinical_assertions WHERE file_id = %s", (file_id,))
                        for assertion in clinical_assertions:
                            write_cur.execute(
                                """
                                INSERT INTO clinical_assertions
                                    (file_id, patient_id, assertion_type, text_value, normalized_code,
                                     coding_system, negated, temporality, source_span, source_start,
                                     source_end, confidence, needs_review)
                                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                                """,
                                (
                                    file_id,
                                    patient_id,
                                    assertion.assertion_type,
                                    assertion.text_value,
                                    assertion.normalized_code,
                                    assertion.coding_system,
                                    assertion.negated,
                                    assertion.temporality,
                                    assertion.source_span,
                                    assertion.source_start,
                                    assertion.source_end,
                                    assertion.confidence,
                                    assertion.confidence < 0.75,
                                ),
                            )
                        scanned += 1
                        assertions += len(clinical_assertions)
            conn.commit()
        return {"scanned": scanned, "assertions": assertions}

    def _upsert_person(self, cur: Any, link: PersonLink) -> int:
        cur.execute(
            """
            INSERT INTO persons (rut_norm, rut_hash, rut_last4)
            VALUES (%s, %s, %s)
            ON CONFLICT (rut_hash) DO UPDATE SET
                rut_norm = coalesce(persons.rut_norm, EXCLUDED.rut_norm),
                rut_last4 = EXCLUDED.rut_last4,
                last_seen_at = now()
            RETURNING id
            """,
            (link.rut_plain, link.rut_hash, link.rut_last4),
        )
        row = cur.fetchone()
        return int(row[0])

    @staticmethod
    def _select_patient_id(links: list[PersonLink], person_ids: dict[str, int]) -> int | None:
        patients = [link for link in links if link.role == "patient"]
        if not patients:
            return None
        patients.sort(key=lambda item: item.confidence, reverse=True)
        return person_ids.get(patients[0].rut_hash)

    def _json(self, value: object) -> Any:
        return self._psycopg.types.json.Jsonb(value)
