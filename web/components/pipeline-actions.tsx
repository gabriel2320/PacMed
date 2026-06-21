"use client";

import Link from "next/link";
import { useState } from "react";
import { Play, Search } from "lucide-react";
import { publicApiBase, type JobStatus, type PipelineQueue } from "@/lib/api";
import { Badge } from "@/components/ui";

export function PipelineQueueActions({ queue }: { queue: PipelineQueue }) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [jobId, setJobId] = useState<number | null>(null);

  async function launch() {
    setBusy(true);
    setMessage("Creando job...");
    const response = await fetch(`${publicApiBase}${endpoint(queue.job_type)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload(queue))
    });
    const data = (await response.json()) as JobStatus & { detail?: string };
    setBusy(false);
    if (response.ok) {
      setJobId(data.id);
      setMessage(`Job #${data.id}: ${data.status}`);
    } else {
      setMessage(data.detail || "No se pudo iniciar");
    }
  }

  const previewUrl = `${publicApiBase}/documents/scope/preview?${scopeQuery(queue)}`;

  return (
    <div className="flex flex-wrap items-center gap-2">
      <button
        className="inline-flex h-8 items-center gap-1 rounded bg-primary px-2.5 text-xs font-semibold text-white disabled:opacity-50"
        disabled={busy || queue.total === 0}
        onClick={() => void launch()}
        type="button"
      >
        <Play className="h-3.5 w-3.5" />
        Ejecutar
      </button>
      <a
        className="inline-flex h-8 items-center gap-1 rounded border border-border bg-white px-2.5 text-xs font-semibold text-slate-700 hover:bg-muted"
        href={previewUrl}
        target="_blank"
        rel="noreferrer"
      >
        <Search className="h-3.5 w-3.5" />
        API preview
      </a>
      {jobId ? <Link className="text-xs font-semibold text-primary" href="/jobs">Ver job #{jobId}</Link> : null}
      {message ? <span className="text-xs text-slate-500">{message}</span> : null}
    </div>
  );
}

export function QueuePriority({ priority }: { priority: PipelineQueue["priority"] }) {
  if (priority === "high") return <Badge tone="danger">alta</Badge>;
  if (priority === "medium") return <Badge tone="warn">media</Badge>;
  return <Badge>baja</Badge>;
}

function endpoint(jobType: PipelineQueue["job_type"]) {
  if (jobType === "document_enrich") return "/jobs/document-enrich";
  if (jobType === "deep_scan") return "/jobs/deep-scan";
  if (jobType === "ocr_scan") return "/jobs/ocr-scan";
  return "/jobs/repair";
}

function payload(queue: PipelineQueue) {
  if (queue.job_type === "document_enrich") {
    return {
      scope: queue.scope,
      limit: queue.limit,
      use_ai: false,
      refresh: false
    };
  }
  if (queue.job_type === "deep_scan") {
    return {
      issue: queue.key === "missing_patient" ? "missing_patient" : queue.key === "missing_date" ? "missing_date" : "priority",
      limit: Math.min(queue.limit, 100),
      max_chars: 8000,
      apply_suggestions: false,
      refresh_existing: false,
      scope: queue.scope
    };
  }
  if (queue.job_type === "ocr_scan") {
    return {
      scope: queue.scope,
      limit: Math.min(queue.limit, 100),
      ocr_enabled: false,
      engine: "external",
      max_pages: 20
    };
  }
  return {
    dates: true,
    kinds: true,
    literature: true,
    temporary_files: true,
    refresh_assertions: false
  };
}

function scopeQuery(queue: PipelineQueue) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(queue.scope || {})) {
    if (value == null) continue;
    if (Array.isArray(value)) {
      for (const item of value) params.append(key, String(item));
    } else {
      params.set(key, String(value));
    }
  }
  params.set("limit", String(Math.min(queue.limit, 100)));
  return params.toString();
}
