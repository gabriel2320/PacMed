"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { publicApiBase, type AiSuggestion, type DocumentCurationItem } from "@/lib/api";

const documentKinds = [
  "ingreso",
  "epicrisis",
  "evolucion",
  "entrega_turno",
  "laboratorio",
  "imagen",
  "receta",
  "interconsulta",
  "procedimiento",
  "otro"
];

export function CurationEditForm({ item }: { item: DocumentCurationItem }) {
  const router = useRouter();
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);

  async function save(formData: FormData) {
    setBusy(true);
    setStatus("Guardando...");
    const patientRaw = clean(formData.get("patient_id"));
    const payload = {
      doc_category: clean(formData.get("doc_category")),
      document_kind: clean(formData.get("document_kind")),
      document_date: clean(formData.get("document_date")),
      patient_id: patientRaw ? Number(patientRaw) : null,
      status_reason: clean(formData.get("status_reason"))
    };

    try {
      const response = await fetch(`${publicApiBase}/curation/documents/${item.file_id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "No se pudo guardar");
      setStatus("Guardado");
      router.refresh();
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form action={save} className="grid gap-2 lg:grid-cols-[120px_150px_130px_120px_1fr_auto]">
      <select className="h-9 rounded border border-border bg-white px-2 text-xs" name="doc_category" defaultValue={item.doc_category || ""}>
        <option value="">Sin categoria</option>
        <option value="clinical">Clinico</option>
        <option value="literature">Literatura</option>
        <option value="administrative">Administrativo</option>
        <option value="unknown">Dudoso</option>
      </select>
      <select className="h-9 rounded border border-border bg-white px-2 text-xs" name="document_kind" defaultValue={item.document_kind || item.source_doc_kind || ""}>
        <option value="">Sin tipo</option>
        {documentKinds.map((kind) => (
          <option key={kind} value={kind}>
            {kind}
          </option>
        ))}
      </select>
      <input className="h-9 rounded border border-border px-2 text-xs" name="document_date" type="date" defaultValue={item.document_date || ""} />
      <input
        className="h-9 rounded border border-border px-2 text-xs"
        name="patient_id"
        inputMode="numeric"
        placeholder="ID paciente"
        defaultValue={item.patient_id ?? ""}
      />
      <input
        className="h-9 rounded border border-border px-2 text-xs"
        name="status_reason"
        placeholder="Nota de curacion"
        defaultValue={item.status_reason || ""}
      />
      <button className="h-9 rounded bg-primary px-3 text-xs font-semibold text-white disabled:opacity-50" disabled={busy} type="submit">
        Guardar
      </button>
      {status ? <div className="text-xs text-slate-500 lg:col-span-6">{status}</div> : null}
    </form>
  );
}

export function CurationSuggestionActions({ suggestion }: { suggestion: AiSuggestion }) {
  const router = useRouter();
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);

  async function decide(action: "apply" | "reject") {
    setBusy(true);
    setStatus(action === "apply" ? "Aplicando..." : "Rechazando...");
    try {
      const response = await fetch(`${publicApiBase}/curation/suggestions/${action}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ suggestion_ids: [suggestion.id], min_confidence: 0.65 })
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "No se pudo actualizar la sugerencia");
      setStatus(action === "apply" ? "Aplicada" : "Rechazada");
      router.refresh();
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-2">
      <button className="h-8 rounded bg-primary px-2 text-xs font-semibold text-white disabled:opacity-50" disabled={busy} onClick={() => decide("apply")} type="button">
        Aplicar
      </button>
      <button className="h-8 rounded border border-border px-2 text-xs font-semibold disabled:opacity-50" disabled={busy} onClick={() => decide("reject")} type="button">
        Rechazar
      </button>
      {status ? <span className="text-xs text-slate-500">{status}</span> : null}
    </div>
  );
}

function clean(value: FormDataEntryValue | null) {
  if (typeof value !== "string") return null;
  const trimmed = value.trim();
  return trimmed.length ? trimmed : null;
}
