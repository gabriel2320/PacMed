"use client";

import Link from "next/link";
import { useState } from "react";
import { Plus, RefreshCw, Search, Sparkles } from "lucide-react";
import { publicApiBase, type ClinicalCase, type ClinicalCaseReconstructionCandidate, type PatientListItem } from "@/lib/api";
import { Badge, EmptyState } from "@/components/ui";
import { cn } from "@/lib/utils";

export function CreateCaseForm({ patientId }: { patientId?: number }) {
  const [message, setMessage] = useState("");

  async function submit(formData: FormData) {
    const response = await fetch(`${publicApiBase}/clinical-cases`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        patient_id: patientId || Number(formData.get("patient_id") || 0) || null,
        title: String(formData.get("title") || "Caso clinico")
      })
    });
    const data = await response.json();
    setMessage(response.ok ? `Caso creado #${data.id}` : data.detail || "Error");
  }

  return (
    <form action={submit} className="space-y-3">
      {!patientId ? <input className="h-9 w-full rounded border border-border px-3 text-sm" name="patient_id" placeholder="ID paciente opcional" /> : null}
      <input className="h-9 w-full rounded border border-border px-3 text-sm" name="title" placeholder="Titulo del caso" required />
      <button className="rounded bg-primary px-3 py-2 text-sm font-semibold text-white" type="submit">
        Crear caso manual
      </button>
      {message ? <div className="text-xs text-slate-600">{message}</div> : null}
    </form>
  );
}

export function ReconstructCaseForm({ caseId, patientId }: { caseId?: number; patientId?: number | null }) {
  const [query, setQuery] = useState("");
  const [patients, setPatients] = useState<PatientListItem[]>([]);
  const [selectedPatientId, setSelectedPatientId] = useState(patientId ? String(patientId) : "");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function preview() {
    if (!query.trim()) return;
    setBusy(true);
    setMessage("Buscando pacientes...");
    const response = await fetch(`${publicApiBase}/patients?limit=8&q=${encodeURIComponent(query.trim())}`, { cache: "no-store" });
    const data = response.ok ? ((await response.json()) as PatientListItem[]) : [];
    setPatients(data);
    setMessage(data.length ? `${data.length} coincidencias` : "Sin coincidencias");
    setBusy(false);
  }

  async function submit(formData: FormData) {
    setBusy(true);
    setMessage("Reconstruyendo caso...");
    const payload = {
      case_id: caseId || null,
      patient_id: Number(selectedPatientId || formData.get("patient_id") || 0) || null,
      rut_norm: String(formData.get("rut_norm") || "") || null,
      rut_last4: String(formData.get("rut_last4") || "") || null,
      title: String(formData.get("title") || "") || null,
      limit: Number(formData.get("limit") || 200)
    };
    const response = await fetch(`${publicApiBase}/clinical-cases/reconstruct`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    const data = (await response.json()) as ClinicalCase & { detail?: string };
    if (response.ok) {
      setMessage(`Caso reconstruido #${data.id}`);
      window.location.href = `/cases/${data.id}`;
    } else {
      setMessage(data.detail || "No se pudo reconstruir");
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="rounded border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
        PHI visible local: esta ficha usa RUT y texto real ya indexado en PacMed.
      </div>
      <div className="grid gap-2 sm:grid-cols-[1fr_auto]">
        <input
          className="h-9 rounded border border-border px-3 text-sm"
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Buscar RUT, last4, hash o texto clinico"
          value={query}
        />
        <button
          className="inline-flex h-9 items-center justify-center gap-2 rounded border border-border bg-white px-3 text-sm font-semibold text-slate-700 hover:bg-muted"
          disabled={busy}
          onClick={() => void preview()}
          type="button"
        >
          <Search className="h-4 w-4" />
          Buscar
        </button>
      </div>
      {patients.length ? (
        <div className="grid gap-2">
          {patients.map((patient) => (
            <button
              className={cn(
                "rounded border px-3 py-2 text-left text-sm hover:bg-muted",
                selectedPatientId === String(patient.id) ? "border-primary bg-sky-50" : "border-border bg-white"
              )}
              key={patient.id}
              onClick={() => setSelectedPatientId(String(patient.id))}
              type="button"
            >
              <div className="flex items-center justify-between gap-3">
                <span className="font-semibold">Paciente #{patient.id}</span>
                <Badge>{patient.rut_norm || `last4 ${patient.rut_last4 || "n/a"}`}</Badge>
              </div>
              <div className="mt-1 text-xs text-slate-500">
                {patient.document_count} docs - {patient.assertion_count} assertions - {patient.first_document_date || "s/f"} a {patient.last_document_date || "s/f"}
              </div>
            </button>
          ))}
        </div>
      ) : null}
      <form action={submit} className="grid gap-2">
        <input
          className="h-9 rounded border border-border px-3 text-sm"
          name="patient_id"
          onChange={(event) => setSelectedPatientId(event.target.value)}
          placeholder="patient_id preferente"
          value={selectedPatientId}
        />
        <div className="grid gap-2 sm:grid-cols-2">
          <input className="h-9 rounded border border-border px-3 text-sm" name="rut_norm" placeholder="RUT completo, ej: 12345678-9" />
          <input className="h-9 rounded border border-border px-3 text-sm" name="rut_last4" placeholder="last4 si es unico" />
        </div>
        <input className="h-9 rounded border border-border px-3 text-sm" name="title" placeholder="Titulo opcional" />
        <input className="h-9 rounded border border-border px-3 text-sm" defaultValue={200} name="limit" type="number" min={1} max={1000} />
        <button className="inline-flex h-9 items-center justify-center gap-2 rounded bg-primary px-3 text-sm font-semibold text-white disabled:opacity-50" disabled={busy} type="submit">
          <Sparkles className="h-4 w-4" />
          Reconstruir caso
        </button>
      </form>
      {message ? <div className="text-xs text-slate-600">{message}</div> : null}
    </div>
  );
}

export function AddCaseItemForm({ caseId }: { caseId: number }) {
  const [message, setMessage] = useState("");

  async function submit(formData: FormData) {
    const itemType = String(formData.get("item_type") || "note");
    const response = await fetch(`${publicApiBase}/clinical-cases/${caseId}/items`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        item_type: itemType,
        file_id: Number(formData.get("file_id") || 0) || null,
        assertion_id: Number(formData.get("assertion_id") || 0) || null,
        note_text: String(formData.get("note_text") || "") || null,
        title: String(formData.get("title") || "") || null
      })
    });
    const data = await response.json();
    setMessage(response.ok ? `Item agregado #${data.id}` : data.detail || "Error");
  }

  return (
    <form action={submit} className="grid gap-2">
      <select className="h-9 rounded border border-border px-3 text-sm" name="item_type" defaultValue="note">
        <option value="note">Nota manual</option>
        <option value="document">Documento</option>
        <option value="assertion">Assertion</option>
        <option value="fact">Fact clínico</option>
        <option value="handover_row">Entrega de turno</option>
        <option value="registry_row">Registro Excel</option>
        <option value="timeline">Evento timeline</option>
      </select>
      <input className="h-9 rounded border border-border px-3 text-sm" name="title" placeholder="Titulo breve" />
      <input className="h-9 rounded border border-border px-3 text-sm" name="file_id" placeholder="file_id si aplica" />
      <input className="h-9 rounded border border-border px-3 text-sm" name="assertion_id" placeholder="assertion_id si aplica" />
      <textarea className="min-h-20 rounded border border-border px-3 py-2 text-sm" name="note_text" placeholder="Nota manual o contexto" />
      <button className="rounded bg-primary px-3 py-2 text-sm font-semibold text-white" type="submit">
        Agregar al caso
      </button>
      {message ? <div className="text-xs text-slate-600">{message}</div> : null}
    </form>
  );
}

export function CaseCandidatePanel({
  caseId,
  patientId,
  candidates
}: {
  caseId: number;
  patientId: number | null;
  candidates: ClinicalCaseReconstructionCandidate[];
}) {
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function addCandidate(candidate: ClinicalCaseReconstructionCandidate) {
    setBusy(true);
    const response = await fetch(`${publicApiBase}/clinical-cases/${caseId}/items`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        item_type: candidate.item_type,
        file_id: candidate.file_id,
        assertion_id: candidate.assertion_id,
        title: candidate.title,
        source_payload: {
          source: "case_candidate",
          match_type: candidate.match_type,
          auto_eligible: candidate.auto_eligible,
          candidate_reason: candidate.candidate_reason
        }
      })
    });
    const data = await response.json();
    setMessage(response.ok ? `Agregado #${data.id}` : data.detail || "Error");
    setBusy(false);
    if (response.ok) window.location.reload();
  }

  async function autoAddFiltered() {
    if (!patientId) return;
    setBusy(true);
    setMessage("Autoagregando evidencia filtrada...");
    const response = await fetch(`${publicApiBase}/clinical-cases/reconstruct`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ case_id: caseId, patient_id: patientId, limit: 250 })
    });
    const data = await response.json();
    setMessage(response.ok ? "Reconstruccion actualizada" : data.detail || "Error");
    setBusy(false);
    if (response.ok) window.location.reload();
  }

  const pending = candidates.filter((candidate) => !candidate.already_in_case);
  const autoEligible = pending.filter((candidate) => candidate.auto_eligible).length;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
          <Badge tone="ok">{autoEligible} autoagregables</Badge>
          <Badge>{pending.length} pendientes</Badge>
        </div>
        <button
          className="inline-flex h-9 items-center gap-2 rounded bg-primary px-3 text-sm font-semibold text-white disabled:opacity-50"
          disabled={busy || !patientId}
          onClick={() => void autoAddFiltered()}
          type="button"
        >
          <RefreshCw className="h-4 w-4" />
          Autoagregar filtrados
        </button>
      </div>
      {candidates.length ? (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[920px] text-left text-sm">
            <thead className="border-b border-border bg-slate-50 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-3 py-2">Candidato</th>
                <th className="px-3 py-2">Match</th>
                <th className="px-3 py-2">Senal</th>
                <th className="px-3 py-2">Fecha</th>
                <th className="px-3 py-2">Fuente</th>
                <th className="px-3 py-2">Accion</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {candidates.map((candidate) => (
                <tr key={`${candidate.item_type}-${candidate.file_id}-${candidate.assertion_id || 0}`}>
                  <td className="px-3 py-2">
                    <div className="font-semibold">{candidate.title}</div>
                    {candidate.snippet ? <div className="mt-1 line-clamp-2 text-xs text-slate-500">{candidate.snippet}</div> : null}
                  </td>
                  <td className="px-3 py-2">
                    <Badge tone={candidate.match_type === "rut_text" ? "warn" : "neutral"}>{candidate.match_type}</Badge>
                  </td>
                  <td className="px-3 py-2">
                    <div className="flex flex-wrap gap-1">
                      <Badge tone={candidate.auto_eligible ? "ok" : "warn"}>{candidate.candidate_reason}</Badge>
                      {candidate.already_in_case ? <Badge>ya agregado</Badge> : null}
                    </div>
                  </td>
                  <td className="px-3 py-2 text-slate-600">{candidate.document_date || "sin fecha"}</td>
                  <td className="px-3 py-2 text-xs text-slate-500">
                    <div>{candidate.path_tail || `file ${candidate.file_id}`}</div>
                    {candidate.file_id ? <Link className="text-primary" href={`/documents/${candidate.file_id}`}>Abrir documento</Link> : <span>Fuente estructurada</span>}
                  </td>
                  <td className="px-3 py-2">
                    <button
                      className="inline-flex h-8 items-center gap-1 rounded border border-border bg-white px-2 text-xs font-semibold hover:bg-muted disabled:opacity-50"
                      disabled={busy || candidate.already_in_case}
                      onClick={() => void addCandidate(candidate)}
                      type="button"
                    >
                      <Plus className="h-3.5 w-3.5" />
                      Agregar
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <EmptyState title="Sin candidatos" detail="Reconstruye el caso o revisa que tenga paciente/RUT asociado." />
      )}
      {message ? <div className="text-xs text-slate-600">{message}</div> : null}
    </div>
  );
}

export function RebuildCaseEvidenceButton({ caseId }: { caseId: number }) {
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function rebuild() {
    setBusy(true);
    setMessage("Reconstruyendo evidencia segura...");
    const response = await fetch(`${publicApiBase}/clinical-cases/${caseId}/rebuild-evidence?limit=800`, { method: "POST" });
    const data = await response.json();
    setMessage(response.ok ? "Evidencia reconstruida. Actualizando..." : data.detail || "Error");
    setBusy(false);
    if (response.ok) window.location.reload();
  }

  return (
    <button className="rounded bg-primary px-3 py-2 text-sm font-semibold text-white disabled:opacity-50" disabled={busy} onClick={() => void rebuild()}>
      Reconstruir evidencia segura
      {message ? <span className="ml-3 font-normal">{message}</span> : null}
    </button>
  );
}

export function SummarizeCaseButton({ caseId }: { caseId: number }) {
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function summarize() {
    setBusy(true);
    setMessage("Generando resumen seguro...");
    const response = await fetch(`${publicApiBase}/clinical-cases/${caseId}/summaries`, { method: "POST" });
    const data = await response.json();
    setMessage(response.ok ? "Resumen generado. Actualiza la pagina para verlo." : data.detail || "Error");
    setBusy(false);
  }

  return (
    <button className="rounded bg-primary px-3 py-2 text-sm font-semibold text-white disabled:opacity-50" disabled={busy} onClick={summarize}>
      Generar resumen seguro
      {message ? <span className="ml-3 font-normal">{message}</span> : null}
    </button>
  );
}
