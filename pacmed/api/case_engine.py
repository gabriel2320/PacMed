from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
import hashlib
import re
import time
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session, selectinload

from pacmed.rut import normalize_rut

from .models import (
    CaseSummaryRun,
    ClinicalAssertion,
    ClinicalCase,
    ClinicalCaseItem,
    ClinicalDocument,
    HandoverRow,
    Person,
    RawText,
    SourceFile,
)
from .schemas import (
    CaseEvidenceAuditOut,
    CaseSummaryRunOut,
    ClinicalCaseReconstructRequest,
    ClinicalCaseReconstructionCandidate,
    PatientEpisodeOut,
    PatientEvidenceItemOut,
)
from .settings import ApiSettings


PROMPT_VERSION = "pacmed-case-summary-v3-extractive-safe"
MAX_CONTEXT_CHARS = 24_000
RUT_RE = re.compile(r"\b\d{1,2}\.?\d{3}\.?\d{3}-?[\dkK]\b")
CLINICIAN_CONTEXT_RE = re.compile(
    r"(?i)\b(dr\.?|dra\.?|doctor|doctora|medico|medica|residente|firma|prestador|profesional|tratante)\b"
)
PATIENT_CONTEXT_RE = re.compile(r"(?i)\b(paciente|rut\s+paciente|run\s+paciente|datos\s+del\s+paciente|edad|sexo|ficha)\b")


@dataclass
class ContextSource:
    label: str
    source_kind: str
    source_id: int
    file_id: int | None
    patient_id: int
    rut_norm: str | None
    event_date: date | None
    title: str
    text: str
    source_hash: str


def path_tail(path: str | None, parts: int = 6) -> str | None:
    if not path:
        return None
    normalized = path.replace("\\", "/")
    pieces = [item for item in normalized.split("/") if item]
    return "/".join(pieces[-parts:]) if pieces else path


def list_patient_evidence(
    session: Session,
    patient_id: int,
    source_kind: str | None = None,
    domain: str | None = None,
    limit: int = 200,
    offset: int = 0,
) -> list[PatientEvidenceItemOut]:
    clauses = ["patient_id = :patient_id"]
    params: dict[str, object] = {"patient_id": patient_id, "limit": limit, "offset": offset}
    if source_kind:
        clauses.append("source_kind = :source_kind")
        params["source_kind"] = source_kind
    if domain:
        clauses.append("domain = :domain")
        params["domain"] = domain
    rows = session.execute(
        text(
            f"""
            SELECT *
            FROM patient_evidence_items
            WHERE {" AND ".join(clauses)}
            ORDER BY
                event_date DESC NULLS LAST,
                CASE source_kind
                    WHEN 'handover_row' THEN 0
                    WHEN 'fact' THEN 1
                    WHEN 'assertion' THEN 2
                    WHEN 'registry_row' THEN 3
                    WHEN 'document_profile' THEN 4
                    ELSE 5
                END,
                confidence DESC,
                source_id DESC
            LIMIT :limit OFFSET :offset
            """
        ),
        params,
    )
    return [_evidence_from_row(row) for row in rows]


def list_patient_episodes(session: Session, patient_id: int, limit: int = 40, offset: int = 0) -> list[PatientEpisodeOut]:
    evidence = list_patient_evidence(session, patient_id, limit=2500, offset=0)
    dated = [item for item in evidence if item.event_date is not None]
    undated = [item for item in evidence if item.event_date is None]
    dated.sort(key=lambda item: (item.event_date or date.min, item.source_kind, item.source_id))

    buckets: list[list[PatientEvidenceItemOut]] = []
    current: list[PatientEvidenceItemOut] = []
    for item in dated:
        if not current:
            current = [item]
            continue
        last_date = current[-1].event_date or item.event_date
        gap = (item.event_date - last_date).days if item.event_date and last_date else 0
        if gap > 3:
            buckets.append(current)
            current = [item]
        else:
            current.append(item)
    if current:
        buckets.append(current)
    if undated:
        buckets.append(undated[:300])

    episodes = [_episode_from_bucket(patient_id, index + 1, bucket) for index, bucket in enumerate(buckets)]
    episodes.sort(key=lambda item: (item.end_date or date.min, item.start_date or date.min), reverse=True)
    return episodes[offset : offset + limit]


def reconstruct_case_with_evidence(session: Session, payload: ClinicalCaseReconstructRequest) -> ClinicalCase:
    person = resolve_reconstruction_person(session, payload.patient_id, payload.rut_norm, payload.rut_last4)
    case = session.get(ClinicalCase, payload.case_id) if payload.case_id else None
    if payload.case_id and case is None:
        raise ValueError("Caso no encontrado.")
    if case is not None and case.patient_id is not None and case.patient_id != person.id:
        raise ValueError("El caso pertenece a otro paciente; crea un caso nuevo o usa el paciente correcto.")
    if case is None:
        case = ClinicalCase(
            patient_id=person.id,
            title=payload.title or default_case_title(person),
            status="draft",
            case_kind="reconstructed",
            reconstruction_status="running",
            reconstruction_scope={},
            reconstruction_stats={},
            summary_sources=[],
        )
        session.add(case)
        session.flush()
    elif payload.title:
        case.title = payload.title
    case.patient_id = person.id
    case.case_kind = "reconstructed"
    session.flush()

    added, skipped, candidates = add_filtered_evidence_to_case(
        session,
        case,
        person,
        limit=payload.limit,
        date_from=payload.date_from,
        date_to=payload.date_to,
    )
    now = datetime.now(timezone.utc)
    case.reconstruction_status = "completed"
    case.reconstruction_scope = {
        "patient_id": person.id,
        "rut_norm": person.rut_norm,
        "rut_last4": person.rut_last4,
        "limit": payload.limit,
        "date_from": payload.date_from.isoformat() if payload.date_from else None,
        "date_to": payload.date_to.isoformat() if payload.date_to else None,
        "engine": "patient_evidence_v2",
    }
    case.reconstruction_stats = {
        "candidate_total": len(candidates),
        "auto_eligible": sum(1 for item in candidates if item.auto_eligible),
        "items_added": added,
        "duplicates_skipped": skipped,
        "summary_stale": bool(case.summary_text),
    }
    case.last_reconstructed_at = now
    case.updated_at = now
    session.commit()
    return _case_with_items(session, case.id)


def rebuild_case_evidence(session: Session, case_id: int, limit: int = 500) -> ClinicalCase | None:
    case = session.get(ClinicalCase, case_id)
    if case is None:
        return None
    if case.patient_id is None:
        raise ValueError("El caso no tiene paciente asociado.")
    person = session.get(Person, case.patient_id)
    if person is None:
        raise ValueError("Paciente no encontrado.")
    added, skipped, candidates = add_filtered_evidence_to_case(session, case, person, limit=limit)
    stats = dict(case.reconstruction_stats or {})
    stats.update(
        {
            "candidate_total": len(candidates),
            "auto_eligible": sum(1 for item in candidates if item.auto_eligible),
            "items_added_last_rebuild": added,
            "duplicates_skipped_last_rebuild": skipped,
            "summary_stale": bool(case.summary_text),
            "engine": "patient_evidence_v2",
        }
    )
    case.reconstruction_stats = stats
    case.reconstruction_status = "completed"
    case.last_reconstructed_at = datetime.now(timezone.utc)
    case.updated_at = datetime.now(timezone.utc)
    session.commit()
    return _case_with_items(session, case.id)


def add_filtered_evidence_to_case(
    session: Session,
    case: ClinicalCase,
    person: Person,
    limit: int,
    date_from: date | None = None,
    date_to: date | None = None,
) -> tuple[int, int, list[ClinicalCaseReconstructionCandidate]]:
    candidates = case_reconstruction_candidates(session, case, person, limit=limit, date_from=date_from, date_to=date_to)
    run_id = f"case-evidence-{case.id}-{int(time.time())}"
    added = 0
    skipped = 0
    for candidate in candidates:
        if not candidate.auto_eligible or candidate.already_in_case:
            skipped += int(candidate.already_in_case)
            continue
        if not candidate.evidence_hash or _existing_case_evidence_hash(session, case.id, candidate.evidence_hash):
            skipped += 1
            continue
        session.add(
            ClinicalCaseItem(
                case_id=case.id,
                item_type=candidate.item_type,
                file_id=candidate.file_id,
                assertion_id=candidate.assertion_id,
                title=candidate.title[:300],
                note_text=None,
                source_payload={
                    "source": "patient_evidence_v2",
                    "reconstruction_run": run_id,
                    "patient_id": person.id,
                    "rut_norm": person.rut_norm,
                    "source_kind": candidate.source_kind,
                    "source_id": candidate.source_id,
                    "event_date": candidate.document_date.isoformat() if candidate.document_date else None,
                    "domain": candidate.domain,
                    "evidence_hash": candidate.evidence_hash,
                    "match_type": candidate.match_type,
                    "auto_eligible": candidate.auto_eligible,
                    "candidate_reason": candidate.candidate_reason,
                    "is_patient_slice": candidate.source_kind != "document",
                },
            )
        )
        added += 1
    return added, skipped, candidates


def case_reconstruction_candidates(
    session: Session,
    case: ClinicalCase,
    person: Person,
    limit: int,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[ClinicalCaseReconstructionCandidate]:
    clauses = ["patient_id = :patient_id"]
    params: dict[str, object] = {"patient_id": person.id, "limit": limit}
    if date_from:
        clauses.append("event_date >= :date_from")
        params["date_from"] = date_from
    if date_to:
        clauses.append("event_date <= :date_to")
        params["date_to"] = date_to
    rows = session.execute(
        text(
            f"""
            SELECT *
            FROM patient_evidence_items
            WHERE {" AND ".join(clauses)}
            ORDER BY
                CASE source_kind
                    WHEN 'handover_row' THEN 0
                    WHEN 'fact' THEN 1
                    WHEN 'assertion' THEN 2
                    WHEN 'registry_row' THEN 3
                    WHEN 'document_profile' THEN 4
                    ELSE 5
                END,
                event_date DESC NULLS LAST,
                confidence DESC,
                source_id DESC
            LIMIT :limit
            """
        ),
        params,
    )
    candidates: list[ClinicalCaseReconstructionCandidate] = []
    seen: set[str] = set()
    for row in rows:
        evidence = _evidence_from_row(row)
        if evidence.source_hash in seen:
            continue
        seen.add(evidence.source_hash)
        already = _existing_case_evidence_hash(session, case.id, evidence.source_hash)
        auto_eligible = _evidence_auto_eligible(evidence)
        candidates.append(
            ClinicalCaseReconstructionCandidate(
                item_type=_case_item_type_for_source(evidence.source_kind),
                file_id=evidence.file_id,
                assertion_id=evidence.source_id if evidence.source_kind == "assertion" else None,
                patient_id=evidence.patient_id,
                rut_norm=evidence.rut_norm,
                rut_last4=evidence.rut_norm[-6:-2] if evidence.rut_norm else None,
                path_tail=evidence.path_tail,
                document_date=evidence.event_date,
                document_kind=evidence.domain,
                title=evidence.title,
                snippet=evidence.evidence_text[:300],
                match_type="evidence",
                candidate_reason=_evidence_candidate_reason(evidence, already, auto_eligible),
                auto_eligible=auto_eligible,
                already_in_case=already,
                issue_flags=evidence.quality_flags,
                extracted_chars=len(evidence.evidence_text),
                assertion_count=None,
                confidence=evidence.confidence,
                source_kind=evidence.source_kind,
                source_id=evidence.source_id,
                domain=evidence.domain,
                evidence_hash=evidence.source_hash,
            )
        )
    candidates.sort(
        key=lambda item: (
            0 if item.auto_eligible and not item.already_in_case else 1 if not item.already_in_case else 2,
            -(item.document_date.toordinal() if item.document_date else 0),
            -(item.confidence or 0.0),
            item.source_kind or "",
            item.source_id or 0,
        )
    )
    return candidates


def summarize_case_with_evidence(session: Session, case_id: int, settings: ApiSettings) -> ClinicalCase | None:
    case = _case_with_items(session, case_id)
    if case is None:
        return None
    if case.patient_id is None:
        raise ValueError("El caso no tiene paciente asociado.")
    person = session.get(Person, case.patient_id)
    if person is None:
        raise ValueError("Paciente no encontrado.")
    sources = build_case_context_sources(session, case, person)
    if not sources:
        raise ValueError("El caso no tiene evidencia segura para resumir.")
    prompt, evidence_hash = build_case_prompt(case, person, sources)
    run = CaseSummaryRun(
        case_id=case.id,
        status="running",
        model="pacmed-extractive-v1",
        prompt_version=PROMPT_VERSION,
        evidence_hash=evidence_hash,
        source_count=len(sources),
        prompt_text=prompt,
        sources=[_source_metadata(item) for item in sources],
    )
    session.add(run)
    session.commit()
    summary = build_extractive_case_summary(case, person, sources, evidence_hash)
    run.status = "completed"
    run.summary_text = summary
    run.finished_at = datetime.now(timezone.utc)
    case.summary_text = summary
    case.summary_model = "pacmed-extractive-v1"
    case.summary_prompt_version = PROMPT_VERSION
    case.summary_sources = [_source_metadata(item) for item in sources]
    stats = dict(case.reconstruction_stats or {})
    stats["summary_stale"] = False
    stats["summary_evidence_hash"] = evidence_hash
    case.reconstruction_stats = stats
    case.updated_at = datetime.now(timezone.utc)
    session.commit()
    return _case_with_items(session, case.id)


def build_extractive_case_summary(
    case: ClinicalCase,
    person: Person,
    sources: list[ContextSource],
    evidence_hash: str,
) -> str:
    dated = sorted(sources, key=lambda item: (item.event_date or date.min, item.source_kind, item.source_id))
    identity = f"Paciente #{person.id}"
    if person.rut_norm:
        identity += f" | RUT {person.rut_norm}"
    lines: list[str] = [
        f"# {case.title}",
        "",
        "## Identificacion",
        f"- {identity}.",
        f"- Fuentes seguras usadas: {len(sources)}. Hash evidencia: `{evidence_hash[:16]}`.",
        "",
        "## Episodios",
    ]
    for source in _episode_sources(dated)[:12]:
        when = source.event_date.isoformat() if source.event_date else "sin fecha"
        lines.append(f"- {when}: {source.title} [{source.label}]")

    buckets = {
        "Problemas y diagnosticos": ("diagnost", "sindrome", "enfermedad", "shock", "insuficiencia", "infeccion"),
        "Tratamientos y medicamentos": ("tratamiento", "aspirina", "clopidogrel", "insulina", "antibiot", "dosis", "mg", "ui"),
        "Examenes y observaciones": ("examen", "troponina", "creatinina", "ecg", "electro", "eco", "fevi", "pcr", "leucocitos"),
        "Pendientes y plan": ("pendiente", "plan", "control", "seguimiento", "alta", "urgencia", "alarma"),
    }
    used_summary_keys: set[str] = set()
    for title, needles in buckets.items():
        selected = _summary_lines_for_sources(dated, needles, limit=8, used_keys=used_summary_keys)
        lines.extend(["", f"## {title}"])
        if selected:
            lines.extend(f"- {line}" for line in selected)
        else:
            lines.append("- No hay evidencia estructurada suficiente en las fuentes seleccionadas.")

    lines.extend(["", "## Alertas de calidad"])
    if any(source.event_date is None for source in sources):
        lines.append("- Hay fuentes sin fecha clinica; revisar antes de usar como ficha definitiva.")
    if len(sources) >= 80:
        lines.append("- Caso con muchas fuentes; considerar depurar episodios principales.")
    lines.append("- Resumen extractivo: no infiere datos ausentes y no usa memoria de Ollama.")
    lines.extend(["", "## Fuentes usadas"])
    lines.extend(
        f"- [{source.label}] {source.source_kind}:{source.source_id} file={source.file_id or 'n/a'} fecha={source.event_date or 'sin_fecha'}"
        for source in sources
    )
    return "\n".join(lines).strip()


def _episode_sources(sources: list[ContextSource]) -> list[ContextSource]:
    selected: list[ContextSource] = []
    seen: set[tuple[date | None, str]] = set()
    for source in sources:
        key = (source.event_date, source.title[:80])
        if key in seen:
            continue
        seen.add(key)
        selected.append(source)
    return selected


def _summary_lines_for_sources(
    sources: list[ContextSource],
    needles: tuple[str, ...],
    limit: int,
    used_keys: set[str] | None = None,
) -> list[str]:
    selected: list[str] = []
    seen: set[str] = used_keys if used_keys is not None else set()
    for source in sources:
        for raw_line in source.text.splitlines():
            line = " ".join(raw_line.strip().split())
            if len(line) < 12:
                continue
            normalized = line.lower()
            if not any(needle in normalized for needle in needles):
                continue
            key = normalized[:160]
            if key in seen:
                continue
            seen.add(key)
            selected.append(f"{line[:190]} [{source.label}]")
            if len(selected) >= limit:
                return selected
    return selected


def list_case_summary_runs(session: Session, case_id: int, limit: int = 20, offset: int = 0) -> list[CaseSummaryRunOut]:
    rows = session.scalars(
        select(CaseSummaryRun)
        .where(CaseSummaryRun.case_id == case_id)
        .order_by(CaseSummaryRun.created_at.desc(), CaseSummaryRun.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [CaseSummaryRunOut.model_validate(item) for item in rows]


def case_evidence_audit(session: Session, case_id: int) -> CaseEvidenceAuditOut | None:
    case = _case_with_items(session, case_id)
    if case is None:
        return None
    person = session.get(Person, case.patient_id) if case.patient_id else None
    warnings: list[str] = []
    safe_items = 0
    hashes: list[str] = []
    for item in case.items:
        payload = item.source_payload or {}
        if payload.get("patient_id") not in (None, case.patient_id):
            warnings.append(f"Item {item.id} apunta a otro patient_id.")
            continue
        if item.item_type == "document" and not payload.get("is_patient_slice"):
            warnings.append(f"Documento {item.file_id} requiere segmentacion antes de resumen.")
            continue
        safe_items += 1
        if payload.get("evidence_hash"):
            hashes.append(str(payload["evidence_hash"]))
    if not hashes and person is not None:
        try:
            context_sources = build_case_context_sources(session, case, person)
            hashes = [f"{source.source_hash}:{source.text}" for source in context_sources]
            safe_items = max(safe_items, len(context_sources))
        except ValueError as exc:
            warnings.append(str(exc))
    evidence_hash = _hash_text("\n\n".join(hashes)) if hashes else None
    stale_summary = bool(case.summary_text) and (case.reconstruction_stats or {}).get("summary_evidence_hash") != evidence_hash
    return CaseEvidenceAuditOut(
        case_id=case.id,
        patient_id=case.patient_id,
        rut_norm=person.rut_norm if person else None,
        total_items=len(case.items),
        safe_items=safe_items,
        stale_summary=stale_summary,
        warnings=warnings,
        evidence_hash=evidence_hash,
    )


def build_case_context_sources(session: Session, case: ClinicalCase, person: Person) -> list[ContextSource]:
    sources: list[ContextSource] = []
    for item in case.items:
        payload = item.source_payload or {}
        source_kind = str(payload.get("source_kind") or item.item_type)
        source_id = payload.get("source_id")
        if source_kind in {"assertion", "fact", "handover_row", "registry_row", "document_profile"} and source_id:
            source = _context_from_evidence_view(session, person, source_kind, int(source_id))
        elif item.item_type == "assertion" and item.assertion_id:
            source = _context_from_assertion(session, person, item.assertion_id)
        elif item.item_type == "document" and item.file_id:
            if payload.get("is_patient_slice") or payload.get("source_kind") == "document_slice":
                source = _context_from_document(session, person, item.file_id)
            else:
                source = None
        else:
            source = None
        if source is None:
            continue
        if source.patient_id != person.id:
            raise ValueError(f"Fuente {source.source_kind}:{source.source_id} no pertenece al paciente del caso.")
        sources.append(source)
    if not sources:
        evidence = list_patient_evidence(session, person.id, limit=80)
        for item in evidence:
            if not _evidence_auto_eligible(item):
                continue
            source = _context_from_evidence_item(item)
            sources.append(source)
    deduped: list[ContextSource] = []
    seen: set[str] = set()
    total_chars = 0
    for source in sorted(sources, key=lambda item: (item.event_date or date.min, item.source_kind, item.source_id)):
        if source.source_hash in seen:
            continue
        next_size = len(source.text)
        if total_chars + next_size > MAX_CONTEXT_CHARS:
            continue
        seen.add(source.source_hash)
        total_chars += next_size
        source.label = f"S{len(deduped) + 1}"
        deduped.append(source)
    return deduped


def build_case_prompt(case: ClinicalCase, person: Person, sources: list[ContextSource]) -> tuple[str, str]:
    if any(source.patient_id != person.id for source in sources):
        raise ValueError("El paquete de evidencia contiene otro paciente.")
    body = "\n\n".join(
        (
            f"[{source.label}] {source.source_kind}:{source.source_id} "
            f"fecha={source.event_date or 'sin_fecha'} titulo={source.title}\n{source.text}"
        )
        for source in sources
    )
    evidence_hash = _hash_text("\n\n".join(f"{source.source_hash}:{source.text}" for source in sources))
    header = (
        f"case_id={case.id}\n"
        f"patient_id={person.id}\n"
        f"rut_norm={person.rut_norm or 'sin_rut'}\n"
        f"source_count={len(sources)}\n"
        f"evidence_hash={evidence_hash}\n"
    )
    prompt = (
        "Eres PacMed, un asistente medico local. Resume SOLO el paquete de evidencia del paciente indicado. "
        "Si falta informacion, dilo. No uses memoria, conocimiento previo ni otros pacientes. "
        "Cada afirmacion clinica debe citar al menos una fuente [S#]. "
        "Devuelve secciones: Identificacion, Problema actual, Antecedentes, Evolucion por episodios, "
        "Tratamientos, Examenes, Pendientes, Alertas de calidad y Fuentes usadas.\n\n"
        f"Cabecera obligatoria:\n{header}\n"
        f"Titulo del caso: {case.title}\n\n"
        f"Evidencia:\n{body}"
    )
    return prompt, evidence_hash


def resolve_reconstruction_person(
    session: Session,
    patient_id: int | None,
    rut_norm: str | None,
    rut_last4: str | None,
) -> Person:
    if patient_id is not None:
        person = session.get(Person, patient_id)
        if person is None:
            raise ValueError("Paciente no encontrado.")
        return person
    normalized = normalize_rut(rut_norm or "")
    if normalized:
        person = session.scalar(select(Person).where(Person.rut_norm == normalized))
        if person is None:
            raise ValueError("RUT no encontrado en pacientes.")
        return person
    if rut_last4:
        people = list(session.scalars(select(Person).where(Person.rut_last4 == rut_last4)))
        if not people:
            raise ValueError("last4 no encontrado.")
        if len(people) > 1:
            options = ", ".join(f"{item.id}:{item.rut_norm or item.rut_last4}" for item in people[:10])
            raise ValueError(f"last4 ambiguo; elige patient_id. Candidatos: {options}")
        return people[0]
    raise ValueError("Debes indicar patient_id, rut_norm o rut_last4.")


def default_case_title(person: Person) -> str:
    return f"Caso reconstruido: {person.rut_norm or 'paciente #' + str(person.id)}"


def _evidence_from_row(row: Any) -> PatientEvidenceItemOut:
    flags = list(row.quality_flags or [])
    return PatientEvidenceItemOut(
        patient_id=row.patient_id,
        rut_norm=row.rut_norm,
        source_kind=row.source_kind,
        source_id=row.source_id,
        file_id=row.file_id,
        event_date=row.event_date,
        domain=row.domain,
        title=row.title or row.domain or row.source_kind,
        evidence_text=(row.evidence_text or "").strip(),
        confidence=float(row.confidence or 0.0),
        quality_flags=flags,
        source_hash=row.source_hash,
        path_tail=path_tail(getattr(row, "source_path", None)),
    )


def _episode_from_bucket(patient_id: int, index: int, bucket: list[PatientEvidenceItemOut]) -> PatientEpisodeOut:
    dates = [item.event_date for item in bucket if item.event_date is not None]
    start = min(dates) if dates else None
    end = max(dates) if dates else None
    domains = sorted({item.domain for item in bucket if item.domain})
    files = {item.file_id for item in bucket if item.file_id is not None}
    flags = sorted({flag for item in bucket for flag in item.quality_flags})
    main = bucket[0]
    title_date = f"{start} a {end}" if start and end and start != end else str(start or "sin fecha")
    title = f"Episodio {index}: {title_date}"
    summary_parts = [item.title for item in bucket[:4]]
    return PatientEpisodeOut(
        episode_id=f"episode-{patient_id}-{index}",
        patient_id=patient_id,
        start_date=start,
        end_date=end,
        title=title,
        summary="; ".join(summary_parts) or main.title,
        evidence_count=len(bucket),
        file_count=len(files),
        domains=domains,
        quality_flags=flags,
        top_evidence=bucket[:6],
    )


def _evidence_auto_eligible(evidence: PatientEvidenceItemOut) -> bool:
    if not evidence.evidence_text:
        return False
    if len(evidence.evidence_text.strip()) < 30:
        return False
    if "document_full_text_candidate" in evidence.quality_flags:
        return False
    if any(flag not in {"missing_date", "structured_only"} for flag in evidence.quality_flags):
        return False
    if evidence.source_kind == "document":
        return False
    if evidence.confidence < 0.50:
        return False
    return True


def _evidence_candidate_reason(evidence: PatientEvidenceItemOut, already: bool, auto_eligible: bool) -> str:
    if already:
        return "ya agregado"
    if "document_full_text_candidate" in evidence.quality_flags:
        return "documento completo requiere segmentacion"
    if any(flag not in {"missing_date", "structured_only"} for flag in evidence.quality_flags):
        return "evidencia requiere validacion"
    if len(evidence.evidence_text.strip()) < 30:
        return "evidencia demasiado breve"
    if "missing_date" in evidence.quality_flags:
        return "evidencia sin fecha"
    if auto_eligible:
        return "evidencia segura por paciente"
    return "requiere revision"


def _case_item_type_for_source(source_kind: str) -> str:
    mapping = {
        "assertion": "assertion",
        "fact": "fact",
        "handover_row": "handover_row",
        "registry_row": "registry_row",
        "document_profile": "fact",
        "document": "document",
    }
    return mapping.get(source_kind, "fact")


def _existing_case_evidence_hash(session: Session, case_id: int, evidence_hash: str) -> bool:
    found = session.scalar(
        text(
            """
            SELECT 1
            FROM clinical_case_items
            WHERE case_id = :case_id
              AND source_payload ->> 'evidence_hash' = :evidence_hash
            LIMIT 1
            """
        ),
        {"case_id": case_id, "evidence_hash": evidence_hash},
    )
    return bool(found)


def _case_with_items(session: Session, case_id: int) -> ClinicalCase | None:
    return session.scalar(select(ClinicalCase).options(selectinload(ClinicalCase.items)).where(ClinicalCase.id == case_id))


def _context_from_evidence_view(session: Session, person: Person, source_kind: str, source_id: int) -> ContextSource | None:
    row = session.execute(
        text(
            """
            SELECT *
            FROM patient_evidence_items
            WHERE patient_id = :patient_id
              AND source_kind = :source_kind
              AND source_id = :source_id
            LIMIT 1
            """
        ),
        {"patient_id": person.id, "source_kind": source_kind, "source_id": source_id},
    ).first()
    if row is None:
        return None
    evidence = _evidence_from_row(row)
    if evidence.source_kind == "handover_row":
        return _context_from_handover_row(session, person, evidence.source_id)
    if evidence.source_kind == "document":
        return _context_from_document(session, person, evidence.file_id or evidence.source_id)
    return _context_from_evidence_item(evidence)


def _context_from_evidence_item(evidence: PatientEvidenceItemOut) -> ContextSource:
    return ContextSource(
        label="",
        source_kind=evidence.source_kind,
        source_id=evidence.source_id,
        file_id=evidence.file_id,
        patient_id=evidence.patient_id,
        rut_norm=evidence.rut_norm,
        event_date=evidence.event_date,
        title=evidence.title,
        text=evidence.evidence_text[:3000],
        source_hash=evidence.source_hash,
    )


def _context_from_assertion(session: Session, person: Person, assertion_id: int) -> ContextSource | None:
    assertion = session.get(ClinicalAssertion, assertion_id)
    if assertion is None:
        return None
    if assertion.patient_id != person.id:
        raise ValueError(f"Assertion {assertion_id} no pertenece al paciente del caso.")
    document = session.scalar(select(ClinicalDocument).where(ClinicalDocument.file_id == assertion.file_id))
    text_value = assertion.source_span or assertion.text_value
    return ContextSource(
        label="",
        source_kind="assertion",
        source_id=assertion.id,
        file_id=assertion.file_id,
        patient_id=person.id,
        rut_norm=person.rut_norm,
        event_date=document.document_date if document else None,
        title=f"{assertion.assertion_type}: {assertion.text_value[:120]}",
        text=text_value[:3000],
        source_hash=_hash_text(f"assertion:{assertion.id}:{text_value}"),
    )


def _context_from_handover_row(session: Session, person: Person, handover_id: int) -> ContextSource | None:
    row = session.get(HandoverRow, handover_id)
    if row is None:
        return None
    if row.patient_id != person.id:
        raise ValueError(f"Entrega de turno {handover_id} no pertenece al paciente del caso.")
    structured = "\n".join(
        item
        for item in [
            f"Paciente: {row.patient_label}" if row.patient_label else "",
            f"Diagnostico: {row.diagnosis_text}" if row.diagnosis_text else "",
            f"Evolucion: {row.evolution_text}" if row.evolution_text else "",
            f"Tratamiento: {row.treatment_text}" if row.treatment_text else "",
            f"Pendientes: {row.pending_text}" if row.pending_text else "",
        ]
        if item
    )
    text_value = structured
    if row.source_span and person.rut_norm:
        try:
            text_value, _, _ = _patient_safe_text_slice(row.source_span, person.rut_norm, "entrega_turno", len(row.source_span))
        except ValueError:
            text_value = structured
    if not text_value.strip():
        return None
    return ContextSource(
        label="",
        source_kind="handover_row",
        source_id=row.id,
        file_id=row.file_id,
        patient_id=person.id,
        rut_norm=person.rut_norm,
        event_date=row.document_date,
        title=f"Entrega de turno {row.document_date or 'sin fecha'}",
        text=text_value[:3000],
        source_hash=_hash_text(f"handover_row:{row.id}:{text_value[:1000]}"),
    )


def _context_from_document(session: Session, person: Person, file_id: int) -> ContextSource | None:
    row = session.execute(
        select(SourceFile, RawText.text, ClinicalDocument)
        .outerjoin(RawText, RawText.file_id == SourceFile.id)
        .outerjoin(ClinicalDocument, ClinicalDocument.file_id == SourceFile.id)
        .where(SourceFile.id == file_id)
    ).first()
    if row is None:
        return None
    source, raw_text, document = row
    text_value = raw_text or ""
    if not text_value.strip():
        raise ValueError(f"Documento {file_id} no tiene texto para resumir.")
    if document and document.patient_id not in (None, person.id):
        raise ValueError(f"Documento {file_id} esta ligado a otro paciente.")
    slice_text, start, end = _patient_safe_text_slice(text_value, person.rut_norm, source.doc_kind, source.extracted_chars)
    return ContextSource(
        label="",
        source_kind="document_slice" if (start > 0 or end < len(text_value)) else "document",
        source_id=source.id,
        file_id=source.id,
        patient_id=person.id,
        rut_norm=person.rut_norm,
        event_date=document.document_date if document else None,
        title=f"{document.document_kind if document else source.doc_kind or 'documento'} #{source.id}",
        text=slice_text[:4000],
        source_hash=_hash_text(f"document:{source.id}:{start}:{end}:{slice_text[:1000]}"),
    )


def _patient_safe_text_slice(text_value: str, rut_norm: str | None, doc_kind: str | None, extracted_chars: int) -> tuple[str, int, int]:
    normalized_target = normalize_rut(rut_norm or "")
    matches = list(RUT_RE.finditer(text_value))
    normalized_matches = [(match, normalize_rut(match.group(0))) for match in matches]
    distinct = {norm for _, norm in normalized_matches if norm}
    target_match = next((match for match, norm in normalized_matches if normalized_target and norm == normalized_target), None)
    if normalized_target and target_match is None:
        raise ValueError("Documento no contiene el RUT del paciente del caso; no se resume.")
    if target_match is not None:
        if _rut_match_role(text_value, target_match) == "clinician":
            raise ValueError("El RUT objetivo aparece como medico/profesional, no como paciente.")
        start = max(0, target_match.start() - 1200)
        end = min(len(text_value), target_match.end() + 2800)
        previous_match = next((match for match, _ in reversed(normalized_matches) if match.start() < target_match.start()), None)
        next_match = next((match for match, _ in normalized_matches if match.start() > target_match.start()), None)
        if previous_match is not None:
            start = max(start, _nearest_boundary_after(text_value, previous_match.end()))
        if next_match is not None:
            end = min(end, _nearest_boundary_before(text_value, next_match.start()))
        if previous_match is None:
            start = _nearest_boundary_before(text_value, start)
        if next_match is None:
            end = _nearest_boundary_after(text_value, end)
        return text_value[start:end].strip(), start, end
    if distinct and not normalized_target:
        raise ValueError("Documento contiene RUT, pero el caso no tiene RUT objetivo para aislar al paciente.")
    if len(distinct) > 1:
        raise ValueError("Documento multi-paciente sin fragmento inequívoco para el RUT del caso.")
    if (doc_kind in {"entrega_turno", "evolucion"} or extracted_chars > 9000) and not normalized_target:
        raise ValueError("Documento longitudinal/largo sin RUT objetivo; usa handover_rows o evidencia segmentada.")
    return text_value[:4000].strip(), 0, min(len(text_value), 4000)


def _nearest_boundary_before(text_value: str, index: int) -> int:
    boundary = text_value.rfind("\n", 0, index)
    return boundary + 1 if boundary >= 0 else index


def _rut_match_role(text_value: str, match: re.Match[str]) -> str:
    start = max(0, match.start() - 180)
    end = min(len(text_value), match.end() + 180)
    context = text_value[start:end]
    if CLINICIAN_CONTEXT_RE.search(context):
        return "clinician"
    if PATIENT_CONTEXT_RE.search(context):
        return "patient"
    return "unknown"


def _nearest_boundary_after(text_value: str, index: int) -> int:
    boundary = text_value.find("\n\n", index)
    if boundary < 0:
        boundary = text_value.find("\n", index)
    return boundary if boundary >= 0 else index


def _source_metadata(source: ContextSource) -> dict[str, object]:
    return {
        "label": source.label,
        "kind": source.source_kind,
        "id": source.source_id,
        "file_id": source.file_id,
        "patient_id": source.patient_id,
        "rut_norm": source.rut_norm,
        "event_date": source.event_date.isoformat() if source.event_date else None,
        "title": source.title,
        "source_hash": source.source_hash,
    }


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", errors="replace")).hexdigest()
