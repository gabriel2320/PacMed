from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import re
import unicodedata
from typing import Any

from .clinical import extract_document_date
from .rut import find_ruts


PROFILE_PROMPT_VERSION = "pacmed-document-profile-rules-v1"


@dataclass(frozen=True)
class ProfileSection:
    section_type: str
    title: str
    char_start: int
    char_end: int
    text: str


SECTION_ALIASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("patient_data", ("datos del paciente", "identificacion del paciente", "datos paciente")),
    ("admission_diagnoses", ("diagnosticos de ingreso", "diagnostico de ingreso", "diagnosticos ingreso")),
    ("clinical_history", ("historia clinica", "anamnesis", "motivo de consulta y evolucion previa al ingreso")),
    ("evolution", ("evolucion", "evolucion en clinica", "evolucion hospitalaria", "evolucion en clinica colonial")),
    ("exams", ("examenes", "laboratorio", "imagenologia", "estudios", "examenes complementarios")),
    ("discharge_diagnoses", ("diagnosticos de egreso", "diagnostico de egreso", "diagnosticos al alta")),
    ("discharge_instructions", ("indicaciones al alta", "indicaciones de alta", "tratamiento al alta")),
    ("follow_up", ("controles y seguimiento", "controles", "seguimiento")),
    ("warning_signs", ("signos de alarma", "alarma")),
)

FACT_BUCKETS = {
    "diagnosis": "diagnoses",
    "history": "history",
    "medication": "medications",
    "observation": "observations",
    "procedure": "procedures",
    "care_plan": "care_plan",
    "warning": "warnings",
    "follow_up": "follow_up",
}

MEDICATION_HINT_RE = re.compile(
    r"(?i)\b(aspirina|clopidogrel|enalapril|bisoprolol|empagliflozina|atorvastatina|famotidina|"
    r"insulina|metformina|losartan|nph|lantus|furosemida|amoxicilina|omeprazol|paracetamol)\b"
)
OBSERVATION_HINT_RE = re.compile(
    r"(?i)\b(troponina|electrocardiograma|ecocardiograf|radiograf|fevi|fraccion de eyeccion|"
    r"leucocitos|pcr|creatinina|glicemia|saturacion|diuresis|balance hidrico|cardiomegalia)\b"
)
PROCEDURE_HINT_RE = re.compile(r"(?i)\b(coronariograf|stent|angioplast|procedimiento|cirugia|intervencion|colocacion)\b")
FOLLOW_UP_HINT_RE = re.compile(r"(?i)\b(control|seguimiento|centro de referencia|cardiologia|diabetologia)\b")
WARNING_HINT_RE = re.compile(r"(?i)\b(acudir a urgencias|dolor toracico|disnea|palpitaciones|lipotimias|alarma)\b")


def build_document_profile(text: str, document_kind: str | None = None, document_date: date | None = None) -> tuple[list[ProfileSection], dict[str, Any], list[dict[str, Any]]]:
    sections = split_document_sections(text)
    patient = extract_patient_identity(text, sections)
    episode = extract_episode_metadata(text, sections, document_kind=document_kind, document_date=document_date)
    facts = extract_profile_facts(sections)
    domains: dict[str, list[dict[str, Any]]] = {bucket: [] for bucket in FACT_BUCKETS.values()}
    for fact in facts:
        domains.setdefault(str(fact["domain"]), []).append(fact)
    quality_flags = quality_flags_for_profile(sections, patient, facts)
    profile = {
        "patient": patient,
        "episode": episode,
        "domains": domains,
        "quality_flags": quality_flags,
        "prompt_version": PROFILE_PROMPT_VERSION,
    }
    return sections, profile, facts


def split_document_sections(text: str) -> list[ProfileSection]:
    matches: list[tuple[str, str, int, int]] = []
    offset = 0
    for raw_line in text.splitlines(keepends=True):
        clean = raw_line.strip().strip(":")
        section_type = _section_type_for_title(clean)
        if section_type:
            line_start = offset + raw_line.find(raw_line.lstrip())
            line_end = offset + len(raw_line)
            matches.append((section_type, clean, line_start, line_end))
        offset += len(raw_line)

    if not matches:
        return [ProfileSection(section_type="full_text", title="Texto completo", char_start=0, char_end=len(text), text=text)]

    sections: list[ProfileSection] = []
    for index, (section_type, title, start, line_end) in enumerate(matches):
        end = matches[index + 1][2] if index + 1 < len(matches) else len(text)
        section_text = text[line_end:end].strip()
        sections.append(ProfileSection(section_type=section_type, title=title, char_start=line_end, char_end=end, text=section_text))
    return sections


def extract_patient_identity(text: str, sections: list[ProfileSection]) -> dict[str, Any]:
    patient_section = next((section for section in sections if section.section_type == "patient_data"), None)
    patient_text = patient_section.text if patient_section else text[:2500]
    all_ruts = classify_ruts_by_role(text, sections)
    patient_ruts = [item["rut_norm"] for item in all_ruts if item["role"] == "patient"]
    return {
        "name": _field_after_label(patient_text, ("nombre",)),
        "gender": _field_after_label(patient_text, ("genero", "sexo")),
        "age": _age_from_text(patient_text),
        "rut_norm": patient_ruts[0] if patient_ruts else None,
        "clinician_ruts": [item["rut_norm"] for item in all_ruts if item["role"] == "clinician"],
        "unknown_ruts": [item["rut_norm"] for item in all_ruts if item["role"] == "unknown"],
        "rut_mentions": all_ruts,
    }


def classify_ruts_by_role(text: str, sections: list[ProfileSection]) -> list[dict[str, Any]]:
    mentions: list[dict[str, Any]] = []
    for match in find_ruts(text, context_chars=90):
        section = _section_for_offset(sections, match.start)
        context = _normalize(match.context)
        role = "unknown"
        if section and section.section_type == "patient_data":
            role = "patient"
        if re.search(r"\b(paciente|rut paciente|run paciente|datos del paciente|nombre\s*:|edad|sexo)\b", context):
            role = "patient"
        if re.search(r"\b(dr|dra|doctor|doctora|medico|medica|residente|rut medico|firma|prestador|tratante)\b", context):
            role = "clinician"
        mentions.append(
            {
                "rut_norm": match.rut_norm,
                "role": role,
                "section_type": section.section_type if section else None,
                "context": match.context[:240],
                "char_start": match.start,
                "char_end": match.end,
            }
        )
    return mentions


def extract_episode_metadata(text: str, sections: list[ProfileSection], document_kind: str | None, document_date: date | None) -> dict[str, Any]:
    patient_section = next((section for section in sections if section.section_type == "patient_data"), None)
    patient_text = patient_section.text if patient_section else text[:3000]
    return {
        "document_kind": document_kind,
        "document_date": document_date.isoformat() if document_date else None,
        "admission_date": _date_field(patient_text, ("fecha de ingreso", "ingreso")),
        "discharge_date": _date_field(patient_text, ("fecha de egreso", "egreso", "alta")),
        "origin_hospital": _field_after_label(patient_text, ("hospital de origen", "hospital origen")),
        "treating_service": _field_after_label(patient_text, ("servicio tratante", "servicio")),
    }


def extract_profile_facts(sections: list[ProfileSection]) -> list[dict[str, Any]]:
    facts: list[dict[str, Any]] = []
    for section in sections:
        for line, start, end in _section_lines(section):
            clean = _clean_fact_line(line)
            if not clean:
                continue
            fact_type = _fact_type_for_line(section.section_type, clean)
            if not fact_type:
                continue
            facts.append(
                {
                    "fact_type": fact_type,
                    "domain": FACT_BUCKETS[fact_type],
                    "text_value": clean,
                    "evidence_text": line.strip()[:1000],
                    "section_type": section.section_type,
                    "section_title": section.title,
                    "char_start": start,
                    "char_end": end,
                    "confidence": _fact_confidence(fact_type, section.section_type),
                }
            )
    return _dedupe_facts(facts)


def quality_flags_for_profile(sections: list[ProfileSection], patient: dict[str, Any], facts: list[dict[str, Any]]) -> list[str]:
    flags: list[str] = []
    if not patient.get("rut_norm"):
        flags.append("missing_patient_rut")
    if len(sections) <= 1 and sections[0].section_type == "full_text":
        flags.append("unsegmented_document")
    if patient.get("clinician_ruts"):
        flags.append("clinician_rut_detected")
    if not facts:
        flags.append("no_profile_facts")
    if not any(fact["fact_type"] == "diagnosis" for fact in facts):
        flags.append("no_diagnosis")
    return flags


def _section_type_for_title(title: str) -> str | None:
    normalized = _normalize(title).strip(" :")
    if len(normalized) > 90:
        return None
    for section_type, aliases in SECTION_ALIASES:
        if normalized in aliases:
            return section_type
    return None


def _section_lines(section: ProfileSection) -> list[tuple[str, int, int]]:
    lines: list[tuple[str, int, int]] = []
    cursor = section.char_start
    for raw_line in section.text.splitlines(keepends=True):
        line_start = cursor
        line_end = cursor + len(raw_line.rstrip("\r\n"))
        cursor += len(raw_line)
        if raw_line.strip():
            lines.append((raw_line.strip(), line_start, line_end))
    return lines


def _fact_type_for_line(section_type: str, line: str) -> str | None:
    normalized = _normalize(line)
    if section_type in {"admission_diagnoses", "discharge_diagnoses"}:
        return "diagnosis"
    if section_type == "discharge_instructions":
        if MEDICATION_HINT_RE.search(line):
            return "medication"
        if WARNING_HINT_RE.search(line):
            return "warning"
        if FOLLOW_UP_HINT_RE.search(line):
            return "follow_up"
        return "care_plan"
    if section_type == "follow_up":
        return "follow_up"
    if section_type == "warning_signs":
        return "warning"
    if section_type in {"clinical_history", "evolution", "exams"}:
        if MEDICATION_HINT_RE.search(line):
            return "medication"
        if OBSERVATION_HINT_RE.search(line):
            return "observation"
        if PROCEDURE_HINT_RE.search(line):
            return "procedure"
        if "antecedente" in normalized or "hipertension" in normalized or "diabetes" in normalized or "dislipidemia" in normalized:
            return "history"
    return None


def _fact_confidence(fact_type: str, section_type: str) -> float:
    if section_type in {"admission_diagnoses", "discharge_diagnoses", "discharge_instructions"}:
        return 0.86
    if fact_type in {"observation", "procedure"}:
        return 0.78
    return 0.74


def _clean_fact_line(line: str) -> str | None:
    clean = re.sub(r"^[\-\u2022*]\s*", "", line.strip())
    clean = clean.strip()
    if not clean or len(clean) < 4:
        return None
    if clean.lower().rstrip(":") in {"farmacoterapia", "controles y seguimiento", "enfermedad coronaria critica"}:
        return None
    return clean[:1000]


def _dedupe_facts(facts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str]] = set()
    output: list[dict[str, Any]] = []
    for fact in facts:
        key = (str(fact["fact_type"]), _normalize(str(fact["text_value"])))
        if key in seen:
            continue
        seen.add(key)
        output.append(fact)
    return output[:300]


def _field_after_label(text: str, labels: tuple[str, ...]) -> str | None:
    for raw_line in text.splitlines():
        line = raw_line.strip()
        normalized = _normalize(line)
        for label in labels:
            if normalized.startswith(f"{label}:"):
                return line.split(":", 1)[1].strip()[:200] or None
    return None


def _age_from_text(text: str) -> int | None:
    match = re.search(r"(?i)\bedad\s*:\s*(\d{1,3})", text)
    return int(match.group(1)) if match else None


def _date_field(text: str, labels: tuple[str, ...]) -> str | None:
    for raw_line in text.splitlines():
        normalized = _normalize(raw_line)
        if any(normalized.startswith(f"{label}:") for label in labels):
            parsed = extract_document_date(raw_line)
            return parsed.isoformat() if parsed else None
    return None


def _first_role_rut(mentions: list[dict[str, Any]], role: str) -> str | None:
    for mention in mentions:
        if mention.get("role") == role:
            return str(mention["rut_norm"])
    return None


def _section_for_offset(sections: list[ProfileSection], offset: int) -> ProfileSection | None:
    for section in sections:
        if section.char_start <= offset <= section.char_end:
            return section
    return None


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.lower())
    ascii_value = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(ascii_value.strip().split())
