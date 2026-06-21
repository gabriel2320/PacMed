from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
import os
from pathlib import Path
import re
import unicodedata
from typing import Any

from .pipeline import hash_file
from .rut import find_ruts, normalize_rut


HEADER_ALIASES: dict[str, set[str]] = {
    "rut": {"rut", "run", "cedula", "cedula identidad", "ci", "c.i.", "cedula nacional", "cedula"},
    "name": {"nombre", "paciente", "nombres"},
    "paternal_surname": {"paterno", "apellido paterno", "ap paterno"},
    "maternal_surname": {"materno", "apellido materno", "ap materno"},
    "age": {"edad"},
    "sex": {"sexo", "genero", "genero"},
    "admission_date": {"ing", "ing.", "ingreso", "fecha ingreso", "ing hec", "ing.hec", "fecha ing"},
    "discharge_date": {"egr", "egr.", "egreso", "fecha egreso", "alta", "fecha alta"},
    "unit": {"unidad", "servicio", "uci", "uti", "upc"},
    "bed": {"cama", "cama.", "box", "sala"},
    "diagnosis_text": {"diagnostico", "diagnostico ingreso", "dg", "dx", "diagnosis"},
    "origin": {"ori", "ori.", "origen", "procedencia"},
    "destination": {"destino", "dest", "dest.", "egreso destino"},
}


@dataclass(frozen=True)
class ParsedRegistryRow:
    source_path: str
    source_sha256: str
    sheet_name: str
    row_index: int
    rut_norm: str | None
    patient_name: str | None
    age: int | None
    sex: str | None
    admission_date: date | None
    discharge_date: date | None
    unit: str | None
    bed: str | None
    diagnosis_text: str | None
    origin: str | None
    destination: str | None
    raw_payload: dict[str, Any]
    confidence: float


@dataclass(frozen=True)
class ParsedSpreadsheet:
    path: Path
    sha256: str
    sheets_scanned: int
    rows: list[ParsedRegistryRow]
    sheet_summaries: list[dict[str, Any]]


@dataclass(frozen=True)
class ParsedHandoverRow:
    row_index: int
    rut_norm: str | None
    document_date: date | None
    unit: str | None
    bed: str | None
    patient_label: str | None
    diagnosis_text: str | None
    evolution_text: str | None
    pending_text: str | None
    treatment_text: str | None
    source_span: str
    confidence: float


def resolve_import_path(path_value: str) -> Path:
    raw = path_value.strip().strip('"')
    direct = Path(raw)
    if direct.exists():
        return direct

    windows_root = os.getenv("PACMED_HOST_REPOMED_WINDOWS_ROOT", r"C:\PacMed\data")
    mount_root = os.getenv("PACMED_HOST_REPOMED_MOUNT", "/host/repomed")
    normalized_raw = raw.replace("/", "\\").lower()
    normalized_root = windows_root.replace("/", "\\").lower().rstrip("\\")
    if normalized_raw.startswith(normalized_root):
        rel = raw[len(windows_root) :].lstrip("\\/")
        mapped = Path(mount_root).joinpath(*[part for part in re.split(r"[\\/]+", rel) if part])
        if mapped.exists():
            return mapped

    raise FileNotFoundError(f"No se puede abrir ruta local o montada: {path_value}")


def parse_patient_registry_spreadsheet(path: Path, sheet_name: str | None = None, max_rows: int = 5000) -> ParsedSpreadsheet:
    try:
        import openpyxl
    except ImportError as exc:
        raise RuntimeError("openpyxl no esta instalado en el entorno API.") from exc

    if path.suffix.lower() not in {".xlsx", ".xlsm"}:
        raise ValueError("Este hito procesa .xlsx/.xlsm; .xls/.ods quedan como adaptadores siguientes.")

    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    sha256 = hash_file(path)
    rows: list[ParsedRegistryRow] = []
    summaries: list[dict[str, Any]] = []
    selected_sheets = [workbook[sheet_name]] if sheet_name else workbook.worksheets
    for worksheet in selected_sheets:
        header_row, mapping, safe_headers = _detect_header(worksheet)
        if not mapping:
            summaries.append({"sheet_name": worksheet.title, "header_row": None, "rows_importable": 0, "reason": "sin encabezados clinicos"})
            continue
        imported = 0
        for row_index, values in _iter_sheet_rows(worksheet, header_row + 1, max_rows):
            raw_payload = _payload_for_row(safe_headers, values)
            parsed = _parsed_registry_row(path, sha256, worksheet.title, row_index, mapping, values, raw_payload)
            if parsed is None:
                continue
            rows.append(parsed)
            imported += 1
        summaries.append(
            {
                "sheet_name": worksheet.title,
                "header_row": header_row,
                "mapped_columns": sorted(set(mapping.values())),
                "rows_importable": imported,
            }
        )
    return ParsedSpreadsheet(path=path, sha256=sha256, sheets_scanned=len(selected_sheets), rows=rows, sheet_summaries=summaries)


def parse_handover_text(text: str, document_date: date | None = None, path_value: str | None = None) -> list[ParsedHandoverRow]:
    effective_date = document_date or _date_from_path(path_value or "")
    table_rows = _parse_handover_table_rows(text, effective_date)
    if table_rows:
        return _dedupe_handover_rows(table_rows)

    matches = find_ruts(text, context_chars=180)
    if not matches:
        return []
    rows: list[ParsedHandoverRow] = []
    for index, match in enumerate(matches, start=1):
        block_start = _block_start(text, match.start)
        next_start = matches[index].start if index < len(matches) else min(len(text), match.end + 1800)
        block = text[block_start:next_start].strip()
        block = _compact_block(block, max_chars=2500)
        patient_label = _patient_label_from_block(block, match.rut_norm)
        rows.append(
            ParsedHandoverRow(
                row_index=index,
                rut_norm=match.rut_norm,
                document_date=effective_date,
                unit=_field_from_block(block, ("unidad", "servicio")),
                bed=_bed_from_block(block),
                patient_label=patient_label,
                diagnosis_text=_field_from_block(block, ("diagnostico", "diagnóstico", "dx", "dg")),
                evolution_text=_field_from_block(block, ("evolucion", "evolución")),
                pending_text=_field_from_block(block, ("pendiente", "pendientes", "plan")),
                treatment_text=_field_from_block(block, ("tratamiento", "medicacion", "medicación", "indicaciones")),
                source_span=block,
                confidence=0.78 if effective_date else 0.7,
            )
        )
    return _dedupe_handover_rows(rows)


def _parse_handover_table_rows(text: str, effective_date: date | None) -> list[ParsedHandoverRow]:
    lines = _indexed_lines(text)
    rut_items: list[dict[str, Any]] = []
    for index, (line, start, end) in enumerate(lines):
        matches = find_ruts(line, context_chars=20)
        if not matches:
            continue
        bed_index = _find_bed_line_before(lines, index)
        if bed_index is None:
            continue
        rut_items.append({"line_index": index, "bed_index": bed_index, "rut_norm": matches[0].rut_norm, "start": start, "end": end})
    if not rut_items:
        return []

    rows: list[ParsedHandoverRow] = []
    for row_index, item in enumerate(rut_items, start=1):
        next_bed_index = rut_items[row_index]["bed_index"] if row_index < len(rut_items) else len(lines)
        bed_index = int(item["bed_index"])
        rut_index = int(item["line_index"])
        block_lines = lines[bed_index:next_bed_index]
        block_text = "\n".join(line for line, _, _ in block_lines).strip()
        after_rut = [line for line, _, _ in lines[rut_index + 1 : next_bed_index]]
        parsed_date, unit, clinical_lines = _handover_after_rut_fields(after_rut)
        diagnosis, evolution, pending, treatment = _handover_clinical_fields(clinical_lines)
        patient_label = _handover_patient_label(lines, bed_index, rut_index)
        rows.append(
            ParsedHandoverRow(
                row_index=row_index,
                rut_norm=str(item["rut_norm"]),
                document_date=effective_date or parsed_date,
                unit=unit,
                bed=lines[bed_index][0],
                patient_label=patient_label,
                diagnosis_text=diagnosis,
                evolution_text=evolution,
                pending_text=pending,
                treatment_text=treatment,
                source_span=_compact_block(block_text, max_chars=2500),
                confidence=0.86 if (effective_date or parsed_date) else 0.78,
            )
        )
    return rows


def _indexed_lines(text: str) -> list[tuple[str, int, int]]:
    output: list[tuple[str, int, int]] = []
    offset = 0
    for raw_line in text.splitlines(keepends=True):
        start = offset
        offset += len(raw_line)
        clean = raw_line.strip()
        if clean:
            output.append((clean, start, offset))
    return output


def _find_bed_line_before(lines: list[tuple[str, int, int]], rut_index: int) -> int | None:
    for index in range(rut_index - 1, max(-1, rut_index - 8), -1):
        value = lines[index][0].strip()
        if re.fullmatch(r"\d{1,4}|[A-Za-z]?\d{1,3}[A-Za-z]?", value):
            return index
    return None


def _handover_patient_label(lines: list[tuple[str, int, int]], bed_index: int, rut_index: int) -> str | None:
    parts = [
        line.strip()
        for line, _, _ in lines[bed_index + 1 : rut_index]
        if line.strip() and not _is_template_line(line) and not _is_numeric_lab_line(line)
    ]
    if not parts:
        return None
    return " ".join(parts)[:300]


def _handover_after_rut_fields(lines: list[str]) -> tuple[date | None, str | None, list[str]]:
    cursor = 0
    if cursor < len(lines) and _looks_like_age(lines[cursor]):
        cursor += 1
    parsed_date = _as_date(lines[cursor]) if cursor < len(lines) else None
    if parsed_date:
        cursor += 1
    while cursor < len(lines) and _is_numeric_lab_line(lines[cursor]):
        cursor += 1
    unit = None
    if cursor < len(lines) and _looks_like_unit(lines[cursor]):
        unit = _as_text(lines[cursor])
        cursor += 1
    clinical_lines = [line for line in lines[cursor:] if line and not _is_template_line(line)]
    return parsed_date, unit, clinical_lines


def _handover_clinical_fields(lines: list[str]) -> tuple[str | None, str | None, str | None, str | None]:
    clean = [line.strip() for line in lines if line.strip()]
    if not clean:
        return None, None, None, None
    lab_start = _first_lab_cluster(clean)
    diagnosis_lines = clean[:lab_start] if lab_start is not None else clean[:30]
    tail_lines = clean[lab_start:] if lab_start is not None else clean[30:]
    tail_text_lines = [line for line in tail_lines if not _is_numeric_lab_line(line)]
    diagnosis = _join_limited(diagnosis_lines, 1600)
    pending_candidates = [line for line in tail_text_lines if _is_plan_line(line)]
    treatment_candidates = [line for line in tail_text_lines if _is_treatment_line(line)]
    evolution_candidates = [line for line in tail_text_lines if line not in pending_candidates and line not in treatment_candidates]
    evolution = _join_limited(evolution_candidates[:18], 1200)
    pending = _join_limited(pending_candidates, 1200)
    treatment = _join_limited(treatment_candidates, 1200)
    return diagnosis, evolution, pending, treatment


def _first_lab_cluster(lines: list[str]) -> int | None:
    for index in range(2, len(lines)):
        window = lines[index : index + 6]
        if sum(1 for line in window if _is_numeric_lab_line(line)) >= 3:
            return index
    return None


def _looks_like_age(value: str) -> bool:
    text = value.strip().lower().replace("aÃ±os", "").replace("anos", "").replace("años", "")
    try:
        number = int(float(text))
    except ValueError:
        return False
    return 0 <= number <= 125


def _looks_like_unit(value: str) -> bool:
    normalized = _normalize(value)
    if not normalized or _is_numeric_lab_line(value):
        return False
    return len(value) <= 80


def _is_template_line(value: str) -> bool:
    normalized = _normalize(value)
    template = {
        "datos del paciente",
        "diagnosticos",
        "diagnostico",
        "examenes",
        "plan",
        "cama",
        "nombre",
        "paterno",
        "materno",
        "cedula",
        "edad",
        "ingreso upc",
        "origen",
        "fecha",
        "medico sale",
        "medico entra",
        "entrega de turno medico",
        "unidad de paciente critico adulto",
    }
    return normalized in template


def _is_numeric_lab_line(value: str) -> bool:
    text = value.strip()
    if not text:
        return False
    normalized = _normalize(text)
    lab_tokens = {"na", "hto", "trop", "k", "rto", "alb", "cl", "plaq", "lac", "ph", "pcr", "bun", "po2", "ca", "crea", "pco2", "pafi", "hco3", "ck", "ttpk", "satv", "ckmb", "inr"}
    if normalized in lab_tokens:
        return True
    compact = re.sub(r"\s+", "", text)
    if re.fullmatch(r"[0-9.,/+<>=\-]+[A-Za-z+]*", compact):
        return True
    digits = sum(ch.isdigit() for ch in text)
    letters = sum(ch.isalpha() for ch in text)
    return digits >= 2 and letters <= 2 and len(text) <= 16


def _is_plan_line(value: str) -> bool:
    normalized = _normalize(value)
    return any(token in normalized for token in ("pendiente", "traslado", "control", "plan", "informe", "eventual", "hoy", "manana", "ma ana"))


def _is_treatment_line(value: str) -> bool:
    normalized = _normalize(value)
    return any(token in normalized for token in ("atb", "vmi", "dialisis", "insulina", "noradrenalina", "fentanyl", "sedacion", "antibiotico", "ertapenem", "amika"))


def _join_limited(lines: list[str], max_chars: int) -> str | None:
    cleaned = " ".join(line.strip() for line in lines if line.strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:max_chars] if cleaned else None


def _detect_header(worksheet: Any) -> tuple[int, dict[int, str], list[str]]:
    best_row = 1
    best_mapping: dict[int, str] = {}
    best_values: list[str] = []
    for row_index, row in enumerate(worksheet.iter_rows(min_row=1, max_row=30, values_only=True), start=1):
        values = [_clean_cell(value) for value in row]
        mapping: dict[int, str] = {}
        for col_index, value in enumerate(values):
            field = _field_for_header(value)
            if field and field not in mapping.values():
                mapping[col_index] = field
        score = len(mapping)
        if score > len(best_mapping):
            best_row = row_index
            best_mapping = mapping
            best_values = values
    return best_row, best_mapping, best_values


def _iter_sheet_rows(worksheet: Any, min_row: int, max_rows: int) -> list[tuple[int, list[Any]]]:
    output: list[tuple[int, list[Any]]] = []
    max_row = min((worksheet.max_row or max_rows), min_row + max_rows - 1)
    max_col = min((worksheet.max_column or 80), 120)
    for row_index, row in enumerate(worksheet.iter_rows(min_row=min_row, max_row=max_row, max_col=max_col, values_only=True), start=min_row):
        values = list(row)
        if any(_clean_cell(value) for value in values):
            output.append((row_index, values))
    return output


def _parsed_registry_row(
    path: Path,
    sha256: str,
    sheet_name: str,
    row_index: int,
    mapping: dict[int, str],
    values: list[Any],
    raw_payload: dict[str, Any],
) -> ParsedRegistryRow | None:
    data: dict[str, Any] = {}
    for col_index, field in mapping.items():
        if col_index < len(values):
            data[field] = values[col_index]
    rut_norm = _rut_from_values(data.get("rut"), raw_payload)
    name = _composed_name(data)
    if not rut_norm and not name:
        return None
    diagnosis = _as_text(data.get("diagnosis_text"))
    confidence = 0.88 if rut_norm else 0.62
    return ParsedRegistryRow(
        source_path=str(path),
        source_sha256=sha256,
        sheet_name=sheet_name,
        row_index=row_index,
        rut_norm=rut_norm,
        patient_name=name,
        age=_as_int(data.get("age")),
        sex=_as_text(data.get("sex")),
        admission_date=_as_date(data.get("admission_date")),
        discharge_date=_as_date(data.get("discharge_date")),
        unit=_as_text(data.get("unit")),
        bed=_as_text(data.get("bed")),
        diagnosis_text=diagnosis,
        origin=_as_text(data.get("origin")),
        destination=_as_text(data.get("destination")),
        raw_payload=_json_payload(raw_payload),
        confidence=confidence,
    )


def _field_for_header(value: str) -> str | None:
    normalized = _normalize(value)
    if not normalized:
        return None
    for field, aliases in HEADER_ALIASES.items():
        if normalized in {_normalize(alias) for alias in aliases}:
            return field
    if "diagn" in normalized:
        return "diagnosis_text"
    if normalized.startswith("ing"):
        return "admission_date"
    if normalized.startswith("egr"):
        return "discharge_date"
    return None


def _payload_for_row(headers: list[str], values: list[Any]) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    for idx, header in enumerate(headers[: len(values)]):
        clean_header = header.strip() or f"col_{idx + 1}"
        if not clean_header:
            continue
        payload[clean_header[:80]] = _payload_cell(values[idx])
    return payload


def _rut_from_values(value: Any, payload: dict[str, Any]) -> str | None:
    candidates = [_as_text(value)]
    candidates.extend(_as_text(item) for item in payload.values())
    for candidate in candidates:
        if not candidate:
            continue
        normalized = normalize_rut(candidate)
        if normalized:
            return normalized
    return None


def _composed_name(data: dict[str, Any]) -> str | None:
    parts = [_as_text(data.get("name")), _as_text(data.get("paternal_surname")), _as_text(data.get("maternal_surname"))]
    cleaned = " ".join(part for part in parts if part)
    return cleaned[:300] if cleaned else None


def _as_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).strip()
    if not text or text.lower() in {"none", "nan", "s/d", "sd"}:
        return None
    return re.sub(r"\s+", " ", text)[:1000]


def _as_int(value: Any) -> int | None:
    try:
        number = int(float(str(value).strip()))
    except (TypeError, ValueError):
        return None
    return number if 0 <= number <= 125 else None


def _as_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = _as_text(value)
    if not text:
        return None
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d.%m.%Y", "%d/%m/%y", "%d.%m.%y"):
        try:
            return datetime.strptime(text[:10], fmt).date()
        except ValueError:
            pass
    return None


def _payload_cell(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return str(value)[:1000]


def _json_payload(payload: dict[str, Any]) -> dict[str, Any]:
    return {str(key)[:80]: _payload_cell(value) for key, value in payload.items() if value not in (None, "")}


def _clean_cell(value: Any) -> str:
    return _as_text(value) or ""


def _date_from_path(path_value: str) -> date | None:
    match = re.search(r"(?<!\d)(\d{2})[.](\d{2})[.](\d{2,4})(?!\d)", path_value)
    if not match:
        return None
    day, month, year = match.groups()
    year_int = int(year)
    if year_int < 100:
        year_int += 2000
    try:
        return date(year_int, int(month), int(day))
    except ValueError:
        return None


def _block_start(text: str, offset: int) -> int:
    starts = [text.rfind("\n\n", 0, offset), text.rfind("\f", 0, offset), max(0, offset - 600)]
    return max(starts)


def _compact_block(value: str, max_chars: int) -> str:
    compact = re.sub(r"\n{3,}", "\n\n", value.strip())
    if len(compact) <= max_chars:
        return compact
    return compact[:max_chars]


def _patient_label_from_block(block: str, rut_norm: str) -> str | None:
    for line in block.splitlines():
        if rut_norm.split("-", 1)[0] in re.sub(r"\D", "", line):
            return line.strip()[:300]
    lines = [line.strip() for line in block.splitlines() if line.strip()]
    return lines[0][:300] if lines else None


def _field_from_block(block: str, labels: tuple[str, ...]) -> str | None:
    label_sql = "|".join(re.escape(label) for label in labels)
    match = re.search(rf"(?im)^\s*(?:{label_sql})\s*[:\-]\s*(.+)$", block)
    if match:
        return match.group(1).strip()[:1000]
    for line in block.splitlines():
        normalized = _normalize(line)
        if any(label in normalized for label in labels):
            return line.strip()[:1000]
    return None


def _bed_from_block(block: str) -> str | None:
    match = re.search(r"(?i)\b(?:cama|box|sala)\s*[:#\-]?\s*([A-Za-z0-9 .\-]{1,20})", block)
    if not match:
        return None
    return match.group(1).strip()[:30]


def _dedupe_handover_rows(rows: list[ParsedHandoverRow]) -> list[ParsedHandoverRow]:
    seen: set[tuple[str | None, str | None]] = set()
    output: list[ParsedHandoverRow] = []
    for row in rows:
        key = (row.rut_norm, row.bed)
        if row.rut_norm and key in seen:
            continue
        seen.add(key)
        output.append(row)
    return output


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.lower())
    ascii_value = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    ascii_value = re.sub(r"[^a-z0-9.]+", " ", ascii_value)
    return " ".join(ascii_value.strip().split())
