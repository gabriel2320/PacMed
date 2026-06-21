from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import re
import unicodedata


DATE_RE = re.compile(r"(?<!\d)(\d{1,2})[-/](\d{1,2})[-/](\d{2,4})(?!\d)")
ISO_DATE_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})[-/](\d{1,2})[-/](\d{1,2})(?!\d)")
MONTH_DATE_RE = re.compile(
    r"(?i)\b(\d{1,2})\s+(?:de\s+)?"
    r"(enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre)"
    r"\s+(?:de\s+)?(\d{2,4})\b"
)
HEADER_SPLIT_RE = re.compile(r"\s*[:\-]\s*", re.ASCII)
LAB_RE = re.compile(
    r"(?i)\b"
    r"(hb|hemoglobina|leucocitos|plaquetas|creatinina|pcr|sodio|na|potasio|k|glicemia|glucosa)"
    r"\s*[:=]?\s*"
    r"([0-9]+(?:[.,][0-9]+)?)"
    r"\s*([a-zA-Z/%]+(?:/[a-zA-Z]+)?)?"
)
DATE_PRIORITY_RE = re.compile(
    r"\b(fecha|atencion|consulta|ingreso|egreso|alta|evolucion|emision|recepcion|procedimiento|urgencia)\b"
)
BIRTH_DATE_RE = re.compile(r"\b(nacimiento|nac\.?|fecha\s+de\s+nacimiento|fecnac)\b")
NARRATIVE_ASSERTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "diagnosis",
        re.compile(
            r"(?i)^\s*(?:diagn[oó]sticos?(?:\s+de\s+egreso)?|dx|impresi[oó]n\s+diagn[oó]stica)"
            r"\s+(?:principal\s+)?(?P<value>.+)$"
        ),
    ),
    (
        "history",
        re.compile(r"(?i)^\s*(?:antecedentes?(?:\s+m[oó]rbidos?|\s+m[eé]dicos?)?|comorbilidades)\s+(?P<value>.+)$"),
    ),
    (
        "medication",
        re.compile(
            r"(?i)^\s*(?:tratamiento\s+al\s+alta|medicaci[oó]n\s+al\s+alta|medicamentos?\s+al\s+alta|"
            r"f[aá]rmacos?\s+al\s+alta|receta)\s+(?P<value>.+)$"
        ),
    ),
    (
        "procedure",
        re.compile(
            r"(?i)^\s*(?:procedimientos?\s+realizados?|cirug[ií]a\s+realizada|intervenci[oó]n\s+quir[uú]rgica|"
            r"se\s+realiza)\s+(?P<value>.+)$"
        ),
    ),
    (
        "care_plan",
        re.compile(r"(?i)^\s*(?:plan\s+de\s+manejo|plan\s+terap[eé]utico|indicaciones?\s+al\s+alta|se\s+indica)\s+(?P<value>.+)$"),
    ),
    (
        "allergy",
        re.compile(r"(?i)^\s*(?P<value>(?:sin|niega)\s+alergias?(?:\s+\w+)?(?:\s+conocidas?)?)\s*$"),
    ),
)
MONTHS = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "setiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}


@dataclass(frozen=True)
class ClinicalAssertion:
    assertion_type: str
    text_value: str
    source_span: str
    source_start: int | None
    source_end: int | None
    confidence: float
    normalized_code: str | None = None
    coding_system: str | None = None
    negated: bool = False
    temporality: str | None = None


def extract_clinical_fields(text: str) -> dict[str, object]:
    sample = text[:120000]
    fields: dict[str, object] = {
        "diagnosticos": [],
        "antecedentes": [],
        "medicamentos": [],
        "indicaciones": [],
        "plan": [],
        "examenes": [],
        "alergias": [],
        "procedimientos": [],
        "fechas": [],
    }

    for line in sample.splitlines():
        header, value = _split_header_value(line.strip())
        if not header or not value:
            continue
        bucket = _bucket_for_header_field(header)
        if not bucket:
            continue
        values = fields[bucket]
        if isinstance(values, list):
            for item in _split_values(value):
                if item not in values:
                    values.append(item)

    for assertion in extract_clinical_assertions(sample):
        bucket = _bucket_for_assertion(assertion.assertion_type)
        if bucket:
            values = fields[bucket]
            if isinstance(values, list) and assertion.text_value not in values:
                values.append(assertion.text_value)

    dates = []
    for match in DATE_RE.finditer(sample):
        value = match.group(0)
        if value not in dates:
            dates.append(value)
        if len(dates) >= 20:
            break
    fields["fechas"] = dates
    return fields


def extract_document_date(text: str, today: date | None = None, max_chars: int = 120000) -> date | None:
    current_day = today or date.today()
    sample = text[:max_chars]
    prioritized: list[date] = []
    fallback: list[date] = []

    for line in sample.splitlines():
        normalized = _normalize(line)
        if BIRTH_DATE_RE.search(normalized):
            continue
        line_dates = list(_dates_from_text(line, current_day))
        if not line_dates:
            continue
        if DATE_PRIORITY_RE.search(normalized):
            prioritized.extend(line_dates)
        else:
            fallback.extend(line_dates)

    if prioritized:
        return prioritized[0]
    if fallback:
        return fallback[0]
    return None


def extract_clinical_assertions(text: str, max_chars: int = 200000) -> list[ClinicalAssertion]:
    sample = text[:max_chars]
    assertions: list[ClinicalAssertion] = []
    seen: set[tuple[str, str, int | None]] = set()
    offset = 0

    for raw_line in sample.splitlines(keepends=True):
        line = raw_line.strip()
        line_start = offset
        offset += len(raw_line)
        if not line or len(line) < 4:
            continue
        line_end = line_start + len(raw_line.rstrip("\r\n"))

        header, value = _split_header_value(line)
        if header and value:
            assertion_type = _assertion_type_for_header(header)
            if assertion_type:
                for item in _split_values(value):
                    assertion = ClinicalAssertion(
                        assertion_type=assertion_type,
                        text_value=item,
                        source_span=line[:1000],
                        source_start=line_start,
                        source_end=line_end,
                        confidence=_confidence_for_assertion(assertion_type, item),
                        negated=_looks_negated(line),
                        temporality=_temporality(line),
                    )
                    _append_unique(assertions, seen, assertion)
                continue

        lab = _extract_lab_assertion(line, line_start, line_end)
        if lab:
            _append_unique(assertions, seen, lab)
            continue

        for assertion in _extract_narrative_assertions(line, line_start, line_end):
            _append_unique(assertions, seen, assertion)

    return assertions


def _append_unique(
    assertions: list[ClinicalAssertion],
    seen: set[tuple[str, str, int | None]],
    assertion: ClinicalAssertion,
) -> None:
    key = (assertion.assertion_type, assertion.text_value.lower(), assertion.source_start)
    if key in seen:
        return
    seen.add(key)
    assertions.append(assertion)


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _split_header_value(line: str) -> tuple[str | None, str | None]:
    parts = HEADER_SPLIT_RE.split(line, maxsplit=1)
    if len(parts) != 2:
        return None, None
    header = _normalize(parts[0].strip())
    value = _clean_value(parts[1])
    if len(header) > 40 or not value:
        return None, None
    return header, value


def _assertion_type_for_header(header: str) -> str | None:
    if _header_matches(header, {
        "diagnostico",
        "diagnosticos",
        "dx",
        "impresion diagnostica",
        "diagnostico principal",
        "diagnostico de egreso",
        "diagnostico egreso",
        "diagnosticos de egreso",
        "problema principal",
        "problemas",
        "lista de problemas",
    }, ("diagnostico ", "diagnosticos ", "dx ", "impresion diagnostica")):
        return "diagnosis"
    if _header_matches(
        header,
        {"antecedente", "antecedentes", "antecedentes morbidos", "antecedentes medicos", "comorbilidades", "historia morbida"},
        ("antecedentes ", "antecedente "),
    ):
        return "history"
    if _header_matches(
        header,
        {
            "medicamento",
            "medicamentos",
            "tratamiento",
            "tratamiento al alta",
            "farmacos",
            "farmacos al alta",
            "medicacion habitual",
            "medicacion al alta",
            "medicamentos al alta",
            "receta",
        },
        ("medicamentos ", "medicacion ", "farmacos ", "tratamiento farmacologico"),
    ):
        return "medication"
    if _header_matches(
        header,
        {
            "indicacion",
            "indicaciones",
            "plan",
            "plan de manejo",
            "plan terapeutico",
            "conducta",
            "indicaciones al alta",
            "recomendaciones",
            "control",
        },
        ("indicaciones ", "plan "),
    ):
        return "care_plan"
    if _header_matches(
        header,
        {
            "examen",
            "examenes",
            "examenes de laboratorio",
            "laboratorio",
            "laboratorios",
            "examen fisico",
            "signos vitales",
            "imagenologia",
            "radiografia",
            "ecografia",
            "scanner",
        },
        ("laboratorio ", "examenes ", "signos vitales"),
    ):
        return "observation"
    if _header_matches(header, {"alergia", "alergias", "alergias medicamentosas"}, ("alergias ",)):
        return "allergy"
    if _header_matches(
        header,
        {
            "procedimiento",
            "procedimientos",
            "procedimiento realizado",
            "procedimientos realizados",
            "cirugia",
            "intervencion",
            "cirugia realizada",
            "intervencion quirurgica",
            "operacion",
        },
        ("procedimiento ", "procedimientos ", "cirugia ", "intervencion "),
    ):
        return "procedure"
    return None


def _bucket_for_assertion(assertion_type: str) -> str | None:
    if assertion_type == "diagnosis":
        return "diagnosticos"
    if assertion_type == "history":
        return "antecedentes"
    if assertion_type == "medication":
        return "medicamentos"
    if assertion_type == "observation":
        return "examenes"
    if assertion_type == "allergy":
        return "alergias"
    if assertion_type == "procedure":
        return "procedimientos"
    if assertion_type == "care_plan":
        return "plan"
    return None


def _bucket_for_header_field(header: str) -> str | None:
    assertion_type = _assertion_type_for_header(header)
    if assertion_type == "diagnosis":
        return "diagnosticos"
    if assertion_type == "history":
        return "antecedentes"
    if assertion_type == "medication":
        return "medicamentos"
    if header in {"indicacion", "indicaciones", "conducta", "indicaciones al alta", "recomendaciones"} or header.startswith("indicaciones "):
        return "indicaciones"
    if assertion_type == "care_plan":
        return "plan"
    if assertion_type == "observation":
        return "examenes"
    if assertion_type == "allergy":
        return "alergias"
    if assertion_type == "procedure":
        return "procedimientos"
    return None


def _split_values(value: str) -> list[str]:
    parts = re.split(r"\s*(?:;|\u2022|\r?\n)\s*", value)
    values = [_clean_value(part) for part in parts if _clean_value(part)]
    return values[:20]


def _extract_lab_assertion(line: str, start: int, end: int) -> ClinicalAssertion | None:
    match = LAB_RE.search(line)
    if not match:
        return None
    label = _normalize(match.group(1)).upper()
    value = match.group(2).replace(",", ".")
    unit = match.group(3) or ""
    text_value = f"{label} {value} {unit}".strip()
    return ClinicalAssertion(
        assertion_type="observation",
        text_value=text_value,
        source_span=line[:1000],
        source_start=start,
        source_end=end,
        confidence=0.82,
    )


def _extract_narrative_assertions(line: str, start: int, end: int) -> list[ClinicalAssertion]:
    extracted: list[ClinicalAssertion] = []
    for assertion_type, pattern in NARRATIVE_ASSERTION_PATTERNS:
        match = pattern.search(line)
        if not match:
            continue
        value = _clean_value(match.group("value"))
        if not value:
            continue
        values = [value] if assertion_type == "allergy" else _split_values(value)
        for item in values:
            extracted.append(
                ClinicalAssertion(
                    assertion_type=assertion_type,
                    text_value=item,
                    source_span=line[:1000],
                    source_start=start,
                    source_end=end,
                    confidence=_confidence_for_assertion(assertion_type, item) - 0.04,
                    negated=_looks_negated(line),
                    temporality=_temporality(line),
                )
            )
        break
    return extracted


def _header_matches(header: str, exact: set[str], prefixes: tuple[str, ...] = ()) -> bool:
    return header in exact or any(header.startswith(prefix) for prefix in prefixes)


def _confidence_for_assertion(assertion_type: str, value: str) -> float:
    if assertion_type in {"diagnosis", "medication", "allergy"} and len(value) >= 4:
        return 0.84
    if assertion_type in {"observation", "procedure"}:
        return 0.78
    return 0.72


def _looks_negated(line: str) -> bool:
    normalized = _normalize(line)
    return bool(re.search(r"\b(sin|niega|no refiere|negativo para)\b", normalized))


def _temporality(line: str) -> str | None:
    normalized = _normalize(line)
    if re.search(r"\b(antecedente|antecedentes|cronico|cronica|previo|previa)\b", normalized):
        return "history"
    if re.search(r"\b(actual|ingreso|hoy|evolucion)\b", normalized):
        return "current"
    if re.search(r"\b(alta|egreso|control|seguimiento)\b", normalized):
        return "discharge_plan"
    return None


def _clean_value(value: str) -> str:
    return " ".join(value.strip().split())[:1000]


def _dates_from_text(text: str, today: date) -> list[date]:
    dates: list[date] = []
    for match in ISO_DATE_RE.finditer(text):
        parsed = _make_date(int(match.group(1)), int(match.group(2)), int(match.group(3)), today)
        if parsed and parsed not in dates:
            dates.append(parsed)
    for match in DATE_RE.finditer(text):
        parsed = _make_date(_expand_year(match.group(3), today), int(match.group(2)), int(match.group(1)), today)
        if parsed and parsed not in dates:
            dates.append(parsed)
    for match in MONTH_DATE_RE.finditer(text):
        month = MONTHS.get(_normalize(match.group(2)))
        if month is None:
            continue
        parsed = _make_date(_expand_year(match.group(3), today), month, int(match.group(1)), today)
        if parsed and parsed not in dates:
            dates.append(parsed)
    return dates


def _expand_year(value: str, today: date) -> int:
    year = int(value)
    if year >= 100:
        return year
    cutoff = (today.year % 100) + 1
    return 2000 + year if year <= cutoff else 1900 + year


def _make_date(year: int, month: int, day: int, today: date) -> date | None:
    try:
        parsed = date(year, month, day)
    except ValueError:
        return None
    if parsed.year < 1900 or parsed.year > today.year + 1:
        return None
    return parsed
