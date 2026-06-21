from __future__ import annotations

from typing import Any

from .db import Database


def build_quality_report(db: Database) -> str:
    with db.connect() as conn:
        total_files = _scalar(conn, "SELECT count(*) FROM source_files")
        extracted = _scalar(conn, "SELECT count(*) FROM source_files WHERE status = 'extracted'")
        failed = _scalar(conn, "SELECT count(*) FROM source_files WHERE status LIKE 'failed%'")
        skipped_pdf = _scalar(conn, "SELECT count(*) FROM source_files WHERE status = 'skipped_unreadable_pdf'")
        skipped_temp = _scalar(conn, "SELECT count(*) FROM source_files WHERE status = 'skipped_temporary'")
        unknown = _scalar(conn, "SELECT count(*) FROM source_files WHERE status = 'extracted' AND doc_category = 'unknown'")

        clinical_docs, with_patient, with_date = _row(
            conn,
            """
            SELECT count(*), count(patient_id), count(document_date)
            FROM clinical_documents
            """,
        )
        assertions, docs_with_assertions, needs_review = _row(
            conn,
            """
            SELECT count(*), count(DISTINCT file_id), sum(CASE WHEN needs_review THEN 1 ELSE 0 END)
            FROM clinical_assertions
            """,
        )
        lit_files, lit_chunks, translated_chunks = _row(
            conn,
            """
            SELECT count(DISTINCT file_id), count(*), sum(CASE WHEN text_es IS NOT NULL THEN 1 ELSE 0 END)
            FROM literature_chunks
            """,
        )
        raw_rows, total_chars = _row(
            conn,
            """
            SELECT count(*), coalesce(sum(length(text)), 0)
            FROM raw_texts
            """,
        )
        other_docs = _scalar(conn, "SELECT count(*) FROM clinical_documents WHERE document_kind = 'otro'")
        timeline_events = _scalar(conn, "SELECT count(*) FROM clinical_timeline")

    lines = [
        "PacMed - reporte de calidad",
        f"Archivos registrados: {total_files}",
        f"Extraidos: {extracted} ({_pct(extracted, total_files)})",
        f"PDF omitidos sin OCR: {skipped_pdf} ({_pct(skipped_pdf, total_files)})",
        f"Temporales omitidos: {skipped_temp} ({_pct(skipped_temp, total_files)})",
        f"Fallidos reales: {failed} ({_pct(failed, total_files)})",
        f"Textos crudos: {raw_rows} filas, {_int_text(total_chars)} caracteres",
        "",
        "Clinico",
        f"Documentos clinicos: {clinical_docs}",
        f"Con paciente trazado: {with_patient} ({_pct(with_patient, clinical_docs)})",
        f"Con fecha clinica: {with_date} ({_pct(with_date, clinical_docs)})",
        f"Tipo 'otro': {other_docs} ({_pct(other_docs, clinical_docs)})",
        f"Assertions: {assertions}",
        f"Documentos con assertions: {docs_with_assertions} ({_pct(docs_with_assertions, clinical_docs)})",
        f"Assertions que requieren revision: {needs_review or 0} ({_pct(needs_review or 0, assertions)})",
        f"Eventos disponibles en clinical_timeline: {timeline_events}",
        "",
        "Literatura",
        f"Archivos con chunks: {lit_files}",
        f"Chunks: {lit_chunks}",
        f"Chunks traducidos: {translated_chunks or 0} ({_pct(translated_chunks or 0, lit_chunks)})",
        "",
        "Alertas",
    ]
    if unknown:
        lines.append(f"- Hay {unknown} documentos extraidos sin categoria; conviene revisar reglas de clasificacion.")
    if clinical_docs and _ratio(with_date, clinical_docs) < 0.75:
        lines.append("- La cobertura de fecha clinica aun limita la linea de tiempo.")
    if clinical_docs and _ratio(docs_with_assertions, clinical_docs) < 0.50:
        lines.append("- La extraccion estructurada cubre menos de la mitad de los documentos clinicos.")
    if lit_chunks and _ratio(translated_chunks or 0, lit_chunks) < 0.50:
        lines.append("- La literatura aun no esta traducida masivamente al espanol.")
    if lines[-1] == "Alertas":
        lines.append("- Sin alertas principales.")
    return "\n".join(lines)


def _scalar(conn: Any, query: str) -> int:
    with conn.cursor() as cur:
        cur.execute(query)
        row = cur.fetchone()
        return int(row[0] or 0)


def _row(conn: Any, query: str) -> tuple[int, ...]:
    with conn.cursor() as cur:
        cur.execute(query)
        row = cur.fetchone()
        return tuple(int(value or 0) for value in row)


def _ratio(value: int, total: int) -> float:
    if not total:
        return 0.0
    return value / total


def _pct(value: int, total: int) -> str:
    if not total:
        return "0,00%"
    return f"{(100 * value / total):.2f}%".replace(".", ",")


def _int_text(value: int) -> str:
    return f"{value:,}".replace(",", ".")
