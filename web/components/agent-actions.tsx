"use client";

import { useState } from "react";
import { publicApiBase, type AgentTask, type DocumentScopePreview } from "@/lib/api";
import { fmt } from "@/lib/utils";

type RunMode = "chat" | "audit" | "deep_scan" | "ocr_scan" | "reindex" | "wiki_rebuild" | "repair";

export function AgentCommandPanel() {
  const [message, setMessage] = useState("Audita la base y recomienda la siguiente pasada");
  const [mode, setMode] = useState<RunMode>("chat");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [preview, setPreview] = useState<DocumentScopePreview | null>(null);

  async function previewScope(formData: FormData) {
    setBusy(true);
    setStatus("Calculando candidatos...");
    try {
      const response = await fetch(`${publicApiBase}/documents/scope/preview`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(scopePayload(formData))
      });
      const data = (await response.json()) as DocumentScopePreview;
      if (!response.ok) throw new Error(JSON.stringify(data));
      setPreview(data);
      setStatus(`${fmt(data.total)} documentos coinciden con el alcance.`);
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Error al previsualizar");
    } finally {
      setBusy(false);
    }
  }

  async function runTask(formData: FormData) {
    setBusy(true);
    setStatus("Creando tarea...");
    try {
      const scope = scopePayload(formData);
      const endpoint = mode === "chat" ? "/agent/chat" : "/agent/tasks";
      const payload =
        mode === "chat"
          ? { message, scope, allow_apply: formData.get("allow_apply") === "on" }
          : {
              task_type: mode,
              instruction: message,
              scope,
              parameters: {
                issue: String(formData.get("issue") || "priority"),
                limit: Number(formData.get("limit") || 25),
                max_chars: Number(formData.get("max_chars") || 8000),
                apply_suggestions: formData.get("allow_apply") === "on",
                ocr_enabled: formData.get("allow_ocr") === "on"
              }
            };
      const response = await fetch(`${publicApiBase}${endpoint}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Fallo creando tarea");
      const taskId = "task_id" in data ? data.task_id : (data as AgentTask).id;
      setStatus(`Tarea #${taskId} creada. Actualiza la vista para ver pasos y resultado.`);
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="space-y-3">
      <textarea
        className="min-h-24 w-full rounded border border-border px-3 py-2 text-sm"
        value={message}
        onChange={(event) => setMessage(event.target.value)}
      />
      <div className="grid gap-2 md:grid-cols-[180px_1fr_1fr]">
        <select className="h-9 rounded border border-border bg-white px-3 text-sm" value={mode} onChange={(event) => setMode(event.target.value as RunMode)}>
          <option value="chat">Chat decide</option>
          <option value="audit">Auditar</option>
          <option value="deep_scan">Pasada 2 IA</option>
          <option value="ocr_scan">Pasada 3 OCR</option>
          <option value="repair">Reparar base</option>
          <option value="wiki_rebuild">Reconstruir wiki</option>
          <option value="reindex">Crear indices</option>
        </select>
        <input className="h-9 rounded border border-border px-3 text-sm" name="subfolder_path" placeholder="Subcarpeta contiene..." />
        <input className="h-9 rounded border border-border px-3 text-sm" name="rut_last4" placeholder="RUT last4" />
      </div>
      <div className="grid gap-2 md:grid-cols-4">
        <select className="h-9 rounded border border-border bg-white px-3 text-sm" name="issue" defaultValue="priority">
          <option value="priority">Prioridad</option>
          <option value="missing_patient">Sin paciente</option>
          <option value="missing_date">Sin fecha</option>
          <option value="unknown_kind">Tipo dudoso</option>
          <option value="no_assertions">Sin assertions</option>
          <option value="needs_review">Revision</option>
        </select>
        <select className="h-9 rounded border border-border bg-white px-3 text-sm" name="issue_flag" defaultValue="">
          <option value="">Sin bandera</option>
          <option value="missing_patient">Sin paciente</option>
          <option value="missing_date">Sin fecha</option>
          <option value="unknown_kind">Tipo dudoso</option>
          <option value="no_assertions">Sin assertions</option>
          <option value="needs_review">Revision</option>
          <option value="ocr_candidate">OCR</option>
        </select>
        <input className="h-9 rounded border border-border px-3 text-sm" name="extension" placeholder=".pdf" />
        <input className="h-9 rounded border border-border px-3 text-sm" name="limit" type="number" defaultValue={25} min={1} max={500} />
      </div>
      <div className="flex flex-wrap items-center gap-4 text-sm">
        <label className="flex items-center gap-2">
          <input name="allow_apply" type="checkbox" />
          Permitir correcciones reversibles
        </label>
        <label className="flex items-center gap-2">
          <input name="allow_ocr" type="checkbox" />
          Confirmar OCR para alcance
        </label>
      </div>
      <div className="flex flex-wrap gap-2">
        <button className="h-9 rounded border border-border px-3 text-sm font-semibold" disabled={busy} formAction={previewScope}>
          Estimar candidatos
        </button>
        <button className="h-9 rounded bg-primary px-3 text-sm font-semibold text-white disabled:opacity-50" disabled={busy} formAction={runTask}>
          Lanzar agente
        </button>
      </div>
      {status ? <div className="text-xs text-slate-600">{status}</div> : null}
      {preview?.items.length ? (
        <div className="max-h-64 overflow-auto rounded border border-border">
          {preview.items.slice(0, 12).map((item) => (
            <div className="grid gap-2 border-b border-border px-3 py-2 text-xs md:grid-cols-[80px_1fr_140px_120px]" key={item.file_id}>
              <span className="font-semibold text-primary">#{item.file_id}</span>
              <span className="truncate">{item.path_tail}</span>
              <span>{item.document_kind || item.doc_category || item.status}</span>
              <span>{item.issue_flags.join(", ") || "sin bandera"}</span>
            </div>
          ))}
        </div>
      ) : null}
    </form>
  );
}

function scopePayload(formData: FormData) {
  const scope: Record<string, unknown> = {};
  const subfolder = String(formData.get("subfolder_path") || "").trim();
  const rutLast4 = String(formData.get("rut_last4") || "").trim();
  const extension = String(formData.get("extension") || "").trim();
  const issueFlag = String(formData.get("issue_flag") || "").trim();
  const limit = Number(formData.get("limit") || 25);
  if (subfolder) scope.subfolder_path = subfolder;
  if (rutLast4) scope.rut_last4 = rutLast4;
  if (extension) scope.extension = extension;
  if (issueFlag) scope.issue_flags = [issueFlag];
  scope.limit = limit;
  return scope;
}
