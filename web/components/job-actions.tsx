"use client";

import { useState } from "react";
import { publicApiBase, type JobStatus } from "@/lib/api";

type Props = {
  mode: "scan" | "repair" | "deep-scan" | "ocr-scan" | "wiki" | "export-fhir" | "export-dataset";
};

export function JobAction({ mode }: Props) {
  const [status, setStatus] = useState<string>("");
  const [busy, setBusy] = useState(false);

  async function run(formData: FormData) {
    setBusy(true);
    setStatus("Ejecutando...");
    try {
      const response = await fetch(`${publicApiBase}${endpoint(mode)}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload(mode, formData))
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Fallo");
      if ("id" in data) {
        setStatus(`Job #${(data as JobStatus).id}: ${data.status}`);
      } else if ("path" in data) {
        setStatus(`Archivo creado: ${data.path}`);
      } else {
        setStatus(JSON.stringify(data));
      }
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form action={run} className="space-y-3">
      {mode === "scan" ? <ScanFields /> : null}
      {mode === "repair" ? <RepairFields /> : null}
      {mode === "deep-scan" ? <DeepScanFields /> : null}
      {mode === "ocr-scan" ? <OcrFields /> : null}
      <button
        className="inline-flex h-9 items-center rounded bg-primary px-3 text-sm font-semibold text-white disabled:opacity-50"
        disabled={busy}
        type="submit"
      >
        {label(mode)}
      </button>
      {status ? <div className="text-xs text-slate-600">{status}</div> : null}
    </form>
  );
}

function ScanFields() {
  return (
    <>
      <input
        className="h-9 w-full rounded border border-border px-3 text-sm"
        name="folder"
        defaultValue="/data"
        placeholder="Carpeta montada, por ejemplo /data"
      />
      <div className="grid grid-cols-2 gap-2">
        <input className="h-9 rounded border border-border px-3 text-sm" name="workers" type="number" defaultValue={8} min={1} max={32} />
        <input className="h-9 rounded border border-border px-3 text-sm" name="max_text_mb" type="number" defaultValue={2} min={1} max={200} />
      </div>
    </>
  );
}

function RepairFields() {
  return (
    <label className="flex items-center gap-2 text-sm">
      <input name="refresh_assertions" type="checkbox" />
      Recalcular assertions clinicas
    </label>
  );
}

function DeepScanFields() {
  return (
    <>
      <select className="h-9 w-full rounded border border-border bg-white px-3 text-sm" name="issue" defaultValue="priority">
        <option value="priority">Prioridad clinica</option>
        <option value="missing_date">Sin fecha</option>
        <option value="missing_patient">Sin paciente</option>
        <option value="unknown_kind">Tipo dudoso</option>
        <option value="no_assertions">Sin assertions</option>
        <option value="needs_review">Requiere revision</option>
        <option value="all_clinical">Clinicos generales</option>
      </select>
      <div className="grid grid-cols-2 gap-2">
        <input className="h-9 rounded border border-border px-3 text-sm" name="limit" type="number" defaultValue={25} min={1} max={500} />
        <input className="h-9 rounded border border-border px-3 text-sm" name="max_chars" type="number" defaultValue={8000} min={1000} max={30000} />
      </div>
      <ScopeFields />
      <label className="flex items-center gap-2 text-sm">
        <input name="refresh_existing" type="checkbox" />
        Reanalizar documentos ya vistos por IA
      </label>
      <label className="flex items-center gap-2 text-sm">
        <input name="apply_suggestions" type="checkbox" />
        Aplicar fecha/tipo si la confianza es alta
      </label>
    </>
  );
}

function OcrFields() {
  return (
    <>
      <div className="grid grid-cols-2 gap-2">
        <input className="h-9 rounded border border-border px-3 text-sm" name="limit" type="number" defaultValue={25} min={1} max={500} />
        <input className="h-9 rounded border border-border px-3 text-sm" name="max_pages" type="number" defaultValue={20} min={1} max={500} />
      </div>
      <input className="h-9 w-full rounded border border-border px-3 text-sm" name="status" defaultValue="skipped_unreadable_pdf" />
      <ScopeFields />
      <label className="flex items-center gap-2 text-sm">
        <input name="ocr_enabled" type="checkbox" />
        Confirmo OCR para este alcance
      </label>
    </>
  );
}

function ScopeFields() {
  return (
    <div className="space-y-2 rounded border border-border bg-slate-50 p-3">
      <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">Alcance selectivo</div>
      <input className="h-9 w-full rounded border border-border px-3 text-sm" name="subfolder_path" placeholder="Subcarpeta contiene..." />
      <div className="grid grid-cols-2 gap-2">
        <input className="h-9 rounded border border-border px-3 text-sm" name="extension" placeholder=".pdf" />
        <input className="h-9 rounded border border-border px-3 text-sm" name="rut_last4" placeholder="RUT last4" />
      </div>
      <select className="h-9 w-full rounded border border-border bg-white px-3 text-sm" name="issue_flag" defaultValue="">
        <option value="">Sin bandera extra</option>
        <option value="missing_patient">Sin paciente</option>
        <option value="missing_date">Sin fecha</option>
        <option value="unknown_kind">Tipo dudoso</option>
        <option value="no_assertions">Sin assertions</option>
        <option value="needs_review">Requiere revision</option>
        <option value="ocr_candidate">Candidato OCR</option>
        <option value="literature_not_indexed">Literatura no indexada</option>
      </select>
    </div>
  );
}

function endpoint(mode: Props["mode"]) {
  if (mode === "scan") return "/jobs/scan";
  if (mode === "repair") return "/jobs/repair";
  if (mode === "deep-scan") return "/jobs/deep-scan";
  if (mode === "ocr-scan") return "/jobs/ocr-scan";
  if (mode === "wiki") return "/wiki/rebuild";
  if (mode === "export-fhir") return "/exports/fhir";
  return "/exports/dataset";
}

function payload(mode: Props["mode"], data: FormData) {
  if (mode === "scan") {
    return {
      folder: String(data.get("folder") || "/data"),
      workers: Number(data.get("workers") || 8),
      max_text_mb: Number(data.get("max_text_mb") || 2),
      keep_raw_text: true,
      translate_literature: false
    };
  }
  if (mode === "repair") {
    return {
      dates: true,
      kinds: true,
      literature: true,
      temporary_files: true,
      refresh_assertions: data.get("refresh_assertions") === "on"
    };
  }
  if (mode === "deep-scan") {
    return {
      issue: String(data.get("issue") || "priority"),
      limit: Number(data.get("limit") || 25),
      max_chars: Number(data.get("max_chars") || 8000),
      refresh_existing: data.get("refresh_existing") === "on",
      apply_suggestions: data.get("apply_suggestions") === "on",
      scope: scopePayload(data)
    };
  }
  if (mode === "ocr-scan") {
    return {
      limit: Number(data.get("limit") || 25),
      max_pages: Number(data.get("max_pages") || 20),
      ocr_enabled: data.get("ocr_enabled") === "on",
      engine: "external",
      scope: scopePayload(data, { status: String(data.get("status") || "skipped_unreadable_pdf") })
    };
  }
  if (mode === "export-dataset") return { include_evidence: true };
  if (mode === "export-fhir") return { include_rut: false };
  return {};
}

function scopePayload(data: FormData, defaults: Record<string, unknown> = {}) {
  const scope: Record<string, unknown> = { ...defaults };
  const subfolder = String(data.get("subfolder_path") || "").trim();
  const extension = String(data.get("extension") || "").trim();
  const rutLast4 = String(data.get("rut_last4") || "").trim();
  const issueFlag = String(data.get("issue_flag") || "").trim();
  if (subfolder) scope.subfolder_path = subfolder;
  if (extension) scope.extension = extension;
  if (rutLast4) scope.rut_last4 = rutLast4;
  if (issueFlag) scope.issue_flags = [issueFlag];
  return Object.keys(scope).length ? scope : null;
}

function label(mode: Props["mode"]) {
  if (mode === "scan") return "Iniciar barrido";
  if (mode === "repair") return "Optimizar base";
  if (mode === "deep-scan") return "Iniciar barrido IA";
  if (mode === "ocr-scan") return "Preparar OCR";
  if (mode === "wiki") return "Reconstruir wiki";
  if (mode === "export-fhir") return "Exportar FHIR";
  return "Exportar dataset";
}
