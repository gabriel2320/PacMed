from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata


@dataclass(frozen=True)
class Classification:
    category: str
    kind: str | None
    confidence: float
    reasons: list[str]


CLINICAL_KEYWORDS = {
    "paciente": 2.5,
    "rut": 1.0,
    "run": 1.0,
    "ficha": 1.5,
    "cama": 1.0,
    "ingreso": 2.0,
    "epicrisis": 4.0,
    "evolucion": 3.0,
    "anamnesis": 3.0,
    "diagnostico": 2.0,
    "indicaciones": 2.0,
    "medicamentos": 1.5,
    "alta": 1.0,
    "turno": 2.0,
    "signos vitales": 2.0,
    "urgencia": 2.0,
    "interconsulta": 2.0,
    "protocolo operatorio": 2.5,
    "receta": 1.5,
    "control": 1.0,
    "indicaciones al alta": 2.5,
}

LITERATURE_KEYWORDS = {
    "abstract": 2.5,
    "introduction": 1.5,
    "methods": 1.5,
    "results": 1.5,
    "discussion": 1.5,
    "references": 3.0,
    "bibliografia": 2.0,
    "doi": 2.5,
    "isbn": 3.0,
    "chapter": 2.0,
    "capitulo": 2.0,
    "journal": 1.5,
    "vol.": 1.0,
}

KIND_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("epicrisis", re.compile(r"(?i)\b(epicrisis|resumen\s+de\s+egreso|informe\s+de\s+alta)\b")),
    ("ingreso", re.compile(r"(?i)\b(ingreso\s+hospitalario|nota\s+de\s+ingreso|anamnesis)\b")),
    (
        "urgencia",
        re.compile(
            r"(?i)\b(urgencia|servicio\s+de\s+urgencia|dau|dato\s+de\s+atencion\s+de\s+urgencia|emergencia)\b"
        ),
    ),
    ("interconsulta", re.compile(r"(?i)\b(interconsulta|solicitud\s+de\s+interconsulta|derivacion)\b")),
    (
        "protocolo_operatorio",
        re.compile(r"(?i)\b(protocolo\s+operatorio|acto\s+quirurgico|pabellon|cirugia\s+realizada)\b"),
    ),
    ("entrega_turno", re.compile(r"(?i)\b(entrega\s+de\s+turno|recibo\s+turno|turno)\b")),
    ("evolucion", re.compile(r"(?i)\b(evolucion|nota\s+de\s+evolucion)\b")),
    ("receta", re.compile(r"(?i)\b(receta|prescripcion|indicacion\s+farmacologica)\b")),
    ("indicacion", re.compile(r"(?i)\b(indicaciones\s+al\s+alta|indicaciones\s+medicas|orden\s+medica)\b")),
    ("control", re.compile(r"(?i)\b(control\s+ambulatorio|control\s+medico|policlinico|consulta\s+ambulatoria)\b")),
    ("consentimiento", re.compile(r"(?i)\b(consentimiento\s+informado|autorizacion\s+de\s+procedimiento)\b")),
    (
        "examen",
        re.compile(
            r"(?i)\b(laboratorio|hemograma|creatinina|imagen|radiografia|tac|scanner|resonancia|ecografia)\b"
        ),
    ),
]


def _norm(text: str) -> str:
    lowered = text.lower()
    decomposed = unicodedata.normalize("NFKD", lowered)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _score_keywords(text: str, keywords: dict[str, float]) -> tuple[float, list[str]]:
    normed = _norm(text[:50000])
    score = 0.0
    reasons: list[str] = []
    for keyword, weight in keywords.items():
        key = _norm(keyword)
        count = normed.count(key)
        if count:
            score += min(count, 5) * weight
            reasons.append(keyword)
    return score, reasons


def classify_text(text: str, rut_count: int = 0) -> Classification:
    clinical_score, clinical_reasons = _score_keywords(text, CLINICAL_KEYWORDS)
    literature_score, literature_reasons = _score_keywords(text, LITERATURE_KEYWORDS)

    if rut_count:
        clinical_score += min(rut_count, 3) * 2.0
        clinical_reasons.append("rut_validado")

    if clinical_score >= 6 and clinical_score >= literature_score * 1.2:
        return Classification(
            category="clinical",
            kind=detect_clinical_kind(text),
            confidence=min(0.98, 0.55 + clinical_score / 30),
            reasons=clinical_reasons[:8],
        )

    if literature_score >= 6 and literature_score > clinical_score:
        return Classification(
            category="literature",
            kind="medical_literature",
            confidence=min(0.95, 0.55 + literature_score / 30),
            reasons=literature_reasons[:8],
        )

    if rut_count and clinical_score >= 3:
        return Classification(
            category="clinical",
            kind=detect_clinical_kind(text),
            confidence=0.65,
            reasons=clinical_reasons[:8],
        )

    return Classification(category="unknown", kind=None, confidence=0.35, reasons=[])


def detect_clinical_kind(text: str) -> str | None:
    sample = _norm(text[:30000])
    for kind, pattern in KIND_PATTERNS:
        if pattern.search(sample):
            return kind
    return "otro"
