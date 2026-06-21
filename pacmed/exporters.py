from __future__ import annotations

from pathlib import Path
import json
import re
from typing import Any, Iterable

from .db import Database


RUT_LIKE_RE = re.compile(r"\b\d{1,2}\.?\d{3}\.?\d{3}\s*-?\s*[0-9Kk]\b")
EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
PHONE_RE = re.compile(r"(?<!\d)(?:\+?56\s*)?(?:9\s*)?\d{4}\s*\d{4}(?!\d)")
FICHA_RE = re.compile(r"(?i)\b(ficha|ficha\s+clinica|folio|n[ro]\.?)\s*[:#]?\s*[A-Z0-9._/-]{4,}\b")
NAME_LABEL_RE = re.compile(
    r"(?i)\b(nombre|paciente|apoderado|madre|padre|medico|m[eé]dico|dra?\.?|dr\.?)\s*[:#]?\s+[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñ'´`-]+(?:\s+[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñ'´`-]+){1,4}"
)
ADDRESS_RE = re.compile(
    r"(?i)\b(domicilio|direccion|direcci[oó]n)\s*[:#]?\s+.{6,120}?"
    r"(?=\s+(?:fecha\s+de\s+nacimiento|f\.?\s*nac|rut|tel[eé]fono|telefono|correo|email|\[FECHA_NACIMIENTO\])\b|[.,;\n]|$)"
)
DATE_OF_BIRTH_RE = re.compile(r"(?i)\b(fecha\s+de\s+nacimiento|f\.?\s*nac(?:imiento)?\.?)\s*[:#]?\s*\d{1,2}[/-]\d{1,2}[/-]\d{2,4}")


def export_fhir_ndjson(db: Database, output_path: Path, include_rut: bool = False) -> int:
    count = 0
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with db.connect() as conn, output_path.open("w", encoding="utf-8", newline="\n") as fh:
        for patient in _iter_patients(conn):
            fh.write(_json_line(_patient_resource(patient, include_rut=include_rut)))
            count += 1
        for document in _iter_documents(conn):
            fh.write(_json_line(_document_reference_resource(document)))
            count += 1
        for assertion in _iter_assertions(conn):
            resource = _assertion_resource(assertion)
            if resource:
                fh.write(_json_line(resource))
                count += 1
    return count


def export_deidentified_dataset(db: Database, output_path: Path, include_evidence: bool = False) -> int:
    count = 0
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with db.connect() as conn, output_path.open("w", encoding="utf-8", newline="\n") as fh:
        for row in _iter_assertions(conn):
            record = {
                "patient_anon_id": _patient_ref(row["rut_hash"]),
                "source_file_sha256": row["sha256"],
                "document_kind": row["doc_kind"],
                "document_date": _date_text(row.get("document_date")),
                "assertion_type": row["assertion_type"],
                "text_value": _deidentify_text(row["text_value"]),
                "negated": row["negated"],
                "temporality": row["temporality"],
                "confidence": float(row["confidence"]),
            }
            if include_evidence:
                record["source_span"] = _deidentify_text(row["source_span"] or "")
                record["source_start"] = row["source_start"]
                record["source_end"] = row["source_end"]
            fh.write(_json_line(record))
            count += 1
    return count


def _iter_patients(conn: Any) -> Iterable[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT DISTINCT p.id, p.rut_hash, p.rut_norm
            FROM persons p
            JOIN clinical_assertions ca ON ca.patient_id = p.id
            ORDER BY p.id
            """
        )
        for row in cur:
            yield {"id": row[0], "rut_hash": row[1], "rut_norm": row[2]}


def _iter_documents(conn: Any) -> Iterable[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT DISTINCT
                sf.id, sf.sha256, sf.mime_type, sf.doc_kind, sf.doc_category,
                p.rut_hash, cd.document_date
            FROM source_files sf
            JOIN clinical_assertions ca ON ca.file_id = sf.id
            LEFT JOIN clinical_documents cd ON cd.file_id = sf.id
            LEFT JOIN persons p ON p.id = ca.patient_id
            ORDER BY sf.id
            """
        )
        for row in cur:
            yield {
                "file_id": row[0],
                "sha256": row[1],
                "mime_type": row[2],
                "doc_kind": row[3],
                "doc_category": row[4],
                "rut_hash": row[5],
                "document_date": row[6],
            }


def _iter_assertions(conn: Any) -> Iterable[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                ca.id, ca.assertion_type, ca.text_value, ca.normalized_code,
                ca.coding_system, ca.negated, ca.temporality, ca.source_span,
                ca.source_start, ca.source_end, ca.confidence, sf.sha256,
                coalesce(cd.document_kind, sf.doc_kind), p.rut_hash, cd.document_date
            FROM clinical_assertions ca
            JOIN source_files sf ON sf.id = ca.file_id
            LEFT JOIN clinical_documents cd ON cd.file_id = ca.file_id
            LEFT JOIN persons p ON p.id = ca.patient_id
            ORDER BY ca.id
            """
        )
        for row in cur:
            yield {
                "id": row[0],
                "assertion_type": row[1],
                "text_value": row[2],
                "normalized_code": row[3],
                "coding_system": row[4],
                "negated": row[5],
                "temporality": row[6],
                "source_span": row[7],
                "source_start": row[8],
                "source_end": row[9],
                "confidence": row[10],
                "sha256": row[11],
                "doc_kind": row[12],
                "rut_hash": row[13],
                "document_date": row[14],
            }


def _patient_resource(row: dict[str, Any], include_rut: bool = False) -> dict[str, Any]:
    identifiers = [{"system": "urn:pacmed:rut-hash", "value": row["rut_hash"]}]
    if include_rut and row.get("rut_norm"):
        identifiers.append({"system": "urn:pacmed:rut", "value": row["rut_norm"]})
    return {
        "resourceType": "Patient",
        "id": _patient_ref(row["rut_hash"]),
        "identifier": identifiers,
    }


def _document_reference_resource(row: dict[str, Any]) -> dict[str, Any]:
    resource = {
        "resourceType": "DocumentReference",
        "id": f"doc-{row['sha256'][:16]}",
        "status": "current",
        "type": {"text": row["doc_kind"] or row["doc_category"] or "clinical-document"},
        "content": [
            {
                "attachment": {
                    "contentType": row["mime_type"] or "text/plain",
                    "hash": row["sha256"],
                }
            }
        ],
    }
    if row.get("rut_hash"):
        resource["subject"] = {"reference": f"Patient/{_patient_ref(row['rut_hash'])}"}
    if row.get("document_date"):
        resource["date"] = f"{row['document_date']}T00:00:00Z"
    return resource


def _assertion_resource(row: dict[str, Any]) -> dict[str, Any] | None:
    assertion_type = row["assertion_type"]
    base = {
        "id": f"assertion-{row['id']}",
        "meta": {"source": f"urn:sha256:{row['sha256']}"},
    }
    if row.get("rut_hash"):
        base["subject"] = {"reference": f"Patient/{_patient_ref(row['rut_hash'])}"}

    text_value = row["text_value"]
    event_date = _date_text(row.get("document_date"))
    if assertion_type == "diagnosis":
        resource = {
            **base,
            "resourceType": "Condition",
            "clinicalStatus": {"text": "active"},
            "verificationStatus": {"text": "refuted" if row["negated"] else "unconfirmed"},
            "code": {"text": text_value},
        }
        if event_date:
            resource["recordedDate"] = event_date
        return resource
    if assertion_type == "medication":
        resource = {
            **base,
            "resourceType": "MedicationStatement",
            "status": "active",
            "medicationCodeableConcept": {"text": text_value},
        }
        if event_date:
            resource["effectiveDateTime"] = event_date
        return resource
    if assertion_type == "observation":
        resource = {
            **base,
            "resourceType": "Observation",
            "status": "final",
            "code": {"text": text_value},
            "valueString": text_value,
        }
        if event_date:
            resource["effectiveDateTime"] = event_date
        return resource
    if assertion_type == "procedure":
        resource = {
            **base,
            "resourceType": "Procedure",
            "status": "completed",
            "code": {"text": text_value},
        }
        if event_date:
            resource["performedDateTime"] = event_date
        return resource
    if assertion_type == "allergy":
        resource = {
            **base,
            "resourceType": "AllergyIntolerance",
            "clinicalStatus": {"text": "active"},
            "code": {"text": text_value},
        }
        if event_date:
            resource["recordedDate"] = event_date
        return resource
    if assertion_type == "care_plan":
        resource = {
            **base,
            "resourceType": "CarePlan",
            "status": "active",
            "intent": "plan",
            "description": text_value,
        }
        if event_date:
            resource["created"] = event_date
        return resource
    if assertion_type == "history":
        resource = {
            **base,
            "resourceType": "Observation",
            "status": "final",
            "category": [{"text": "history"}],
            "code": {"text": "medical history"},
            "valueString": text_value,
        }
        if event_date:
            resource["effectiveDateTime"] = event_date
        return resource
    return None

def _patient_ref(rut_hash: str | None) -> str:
    if not rut_hash:
        return "patient-unknown"
    return f"patient-{rut_hash[:16]}"


def _deidentify_text(value: str) -> str:
    value = RUT_LIKE_RE.sub("[RUT]", value)
    value = EMAIL_RE.sub("[EMAIL]", value)
    value = PHONE_RE.sub("[TELEFONO]", value)
    value = FICHA_RE.sub(lambda match: f"{match.group(1)} [ID]", value)
    value = DATE_OF_BIRTH_RE.sub(lambda match: f"{match.group(1)} [FECHA_NACIMIENTO]", value)
    value = ADDRESS_RE.sub(lambda match: f"{match.group(1)} [DIRECCION]", value)
    value = NAME_LABEL_RE.sub(lambda match: f"{match.group(1)} [NOMBRE]", value)
    return value


def _date_text(value: Any) -> str | None:
    if value is None:
        return None
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def _json_line(value: dict[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n"
