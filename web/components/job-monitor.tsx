"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Activity, AlertTriangle, BarChart3, CheckCircle2, Clock, PlayCircle, RefreshCw, XCircle, Zap } from "lucide-react";
import { publicApiBase, type JobStatus } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Badge, Card, CardTitle, EmptyState } from "@/components/ui";

const statusOrder = ["running", "queued", "completed", "failed"] as const;
const phaseOrder = ["queued", "claimed", "discovering", "hashing", "processing", "selecting", "ai", "repair", "guarded", "completed", "failed"];

type StatusKey = (typeof statusOrder)[number];

export function JobMonitor() {
  const [jobs, setJobs] = useState<JobStatus[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [lastRefresh, setLastRefresh] = useState<Date | null>(null);
  const jobsRef = useRef<JobStatus[]>([]);

  async function load() {
    try {
      const response = await fetch(`${publicApiBase}/jobs?limit=80`, { cache: "no-store" });
      if (!response.ok) throw new Error("No se pudo leer /jobs");
      const data = (await response.json()) as JobStatus[];
      jobsRef.current = data;
      setJobs(data);
      setError(null);
      setLastRefresh(new Date());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Error leyendo trabajos");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;

    async function tick() {
      await load();
      if (cancelled) return;
      const hasActiveJobs = jobsRef.current.some((job) => ["running", "queued"].includes(job.status));
      const delayMs = document.hidden ? 30000 : hasActiveJobs ? 2500 : 15000;
      timer = window.setTimeout(tick, delayMs);
    }

    void tick();
    return () => {
      cancelled = true;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, []);

  const stats = useMemo(() => buildStats(jobs), [jobs]);
  const activeJobs = jobs.filter((job) => ["running", "queued"].includes(job.status)).slice(0, 6);
  const recentJobs = jobs.slice(0, 16);

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Trabajos en curso</h1>
          <p className="mt-1 max-w-[calc(100vw-2rem)] text-sm text-slate-600 sm:max-w-none">
            Monitor local de colas, fases y avance de procesamiento PacMed.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            className="inline-flex h-9 items-center gap-2 rounded border border-border bg-white px-3 text-sm font-semibold text-slate-700 hover:bg-muted"
            onClick={() => void load()}
            type="button"
          >
            <RefreshCw className={cn("h-4 w-4", loading ? "animate-spin" : "")} />
            Actualizar
          </button>
          <Badge tone={error ? "danger" : "ok"}>{error ? "API sin respuesta" : "en vivo"}</Badge>
        </div>
      </header>

      <section className="grid gap-3 md:grid-cols-4">
        <MonitorMetric icon={<PlayCircle className="h-5 w-5" />} label="Activos" value={stats.active} tone="text-sky-700" />
        <MonitorMetric icon={<Clock className="h-5 w-5" />} label="En cola" value={stats.queued} tone="text-amber-700" />
        <MonitorMetric icon={<CheckCircle2 className="h-5 w-5" />} label="Completados" value={stats.completed} tone="text-emerald-700" />
        <MonitorMetric icon={<XCircle className="h-5 w-5" />} label="Fallidos" value={stats.failed} tone="text-red-700" />
      </section>

      <section className="grid gap-4 xl:grid-cols-[360px_1fr]">
        <Card>
          <div className="flex items-center gap-2">
            <BarChart3 className="h-5 w-5 text-primary" />
            <CardTitle>Estado global</CardTitle>
          </div>
          <div className="mt-5 grid gap-5 sm:grid-cols-[150px_1fr] sm:items-center">
            <StatusDonut stats={stats} />
            <div className="space-y-3">
              {statusOrder.map((status) => (
                <StatusLegend key={status} label={statusLabel(status)} count={stats.byStatus[status] || 0} color={statusColor(status)} />
              ))}
              <div className="pt-2 text-xs text-slate-500">Ultima lectura: {lastRefresh ? timeLabel(lastRefresh.toISOString()) : "pendiente"}</div>
            </div>
          </div>
        </Card>

        <Card>
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Activity className="h-5 w-5 text-primary" />
              <CardTitle>Flujo por fase</CardTitle>
            </div>
            <Badge tone={stats.active ? "warn" : "neutral"}>{stats.active ? "procesando" : "reposo"}</Badge>
          </div>
          <div className="mt-5">
            <PhaseFlow jobs={jobs} />
          </div>
        </Card>
      </section>

      <section className="grid gap-4 xl:grid-cols-[1.1fr_0.9fr]">
        <Card className="p-0">
          <div className="flex items-center justify-between gap-3 border-b border-border px-4 py-3">
            <CardTitle>Jobs activos</CardTitle>
            <Badge tone="neutral">{activeJobs.length}</Badge>
          </div>
          {activeJobs.length ? (
            <div className="divide-y divide-border">
              {activeJobs.map((job) => (
                <ActiveJobCard job={job} key={job.id} />
              ))}
            </div>
          ) : (
            <div className="p-4">
              <EmptyState title="Sin trabajos activos" detail="Los nuevos barridos apareceran aqui en cuanto entren a la cola." />
            </div>
          )}
        </Card>

        <Card>
          <div className="flex items-center gap-2">
            <Zap className="h-5 w-5 text-primary" />
            <CardTitle>Rendimiento reciente</CardTitle>
          </div>
          <div className="mt-5 space-y-4">
            <ThroughputBar label="Procesados" value={stats.processed} total={stats.totalWork} tone="bg-sky-600" />
            <ThroughputBar label="Guardados" value={stats.saved} total={stats.totalWork} tone="bg-emerald-600" />
            <ThroughputBar label="Duplicados/omitidos" value={stats.skipped} total={stats.totalWork} tone="bg-slate-500" />
            <ThroughputBar label="Fallos" value={stats.failedItems} total={stats.totalWork} tone="bg-red-600" />
          </div>
          <div className="mt-6 grid gap-2 text-xs text-slate-600 sm:grid-cols-3">
            <MiniStat label="Jobs vistos" value={stats.totalJobs} />
            <MiniStat label="Items totales" value={stats.totalWork} />
            <MiniStat label="Tiempo medio" value={stats.averageDurationLabel} />
          </div>
        </Card>
      </section>

      <section className="grid gap-4 xl:grid-cols-[1fr_380px]">
        <Card className="p-0">
          <div className="border-b border-border px-4 py-3">
            <CardTitle>Actividad reciente</CardTitle>
          </div>
          {recentJobs.length ? (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[820px] text-left text-sm">
                <thead className="border-b border-border bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="px-4 py-3">Job</th>
                    <th className="px-4 py-3">Tipo</th>
                    <th className="px-4 py-3">Fase</th>
                    <th className="px-4 py-3">Avance</th>
                    <th className="px-4 py-3">Items</th>
                    <th className="px-4 py-3">Inicio</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {recentJobs.map((job) => (
                    <tr key={job.id}>
                      <td className="px-4 py-3 font-semibold">#{job.id}</td>
                      <td className="px-4 py-3">{jobTypeLabel(job.job_type)}</td>
                      <td className="px-4 py-3">
                        <Badge tone={badgeTone(job.status)}>{job.phase || job.status}</Badge>
                      </td>
                      <td className="px-4 py-3">
                        <ProgressBar job={job} compact />
                      </td>
                      <td className="px-4 py-3 text-slate-600">
                        {fmt(job.processed)} / {fmt(job.total)}
                      </td>
                      <td className="px-4 py-3 text-slate-500">{timeLabel(job.started_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="p-4">
              <EmptyState title="Sin jobs registrados" detail="Ejecuta un barrido, reparacion o pasada IA para iniciar el monitor." />
            </div>
          )}
        </Card>

        <Card>
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-5 w-5 text-amber-700" />
            <CardTitle>Eventos recientes</CardTitle>
          </div>
          <div className="mt-4 space-y-3">
            {stats.events.length ? (
              stats.events.map((event) => (
                <div className="rounded border border-border p-3" key={`${event.jobId}-${event.id}`}>
                  <div className="flex items-center justify-between gap-2">
                    <Badge tone={event.level === "error" ? "danger" : "neutral"}>Job #{event.jobId}</Badge>
                    <span className="text-xs text-slate-500">{timeLabel(event.created_at)}</span>
                  </div>
                  <div className="mt-2 text-sm text-slate-700">{event.message}</div>
                </div>
              ))
            ) : (
              <EmptyState title="Sin eventos" detail="Los mensajes de error o avance apareceran aqui." />
            )}
          </div>
        </Card>
      </section>
    </div>
  );
}

function MonitorMetric({ icon, label, value, tone }: { icon: ReactNode; label: string; value: number; tone: string }) {
  return (
    <Card>
      <div className="flex items-center justify-between gap-3">
        <div className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</div>
        <div className={tone}>{icon}</div>
      </div>
      <div className="mt-3 text-3xl font-semibold text-slate-950">{fmt(value)}</div>
    </Card>
  );
}

function StatusDonut({ stats }: { stats: MonitorStats }) {
  const total = Math.max(stats.totalJobs, 1);
  let cursor = 0;
  const stops = statusOrder.map((status) => {
    const value = stats.byStatus[status] || 0;
    const start = cursor;
    cursor += (value / total) * 100;
    return `${statusColor(status)} ${start}% ${cursor}%`;
  });
  const background = stats.totalJobs ? `conic-gradient(${stops.join(", ")})` : "conic-gradient(#e2e8f0 0 100%)";
  return (
    <div className="relative grid h-[150px] w-[150px] place-items-center rounded-full" style={{ background }}>
      <div className="grid h-[104px] w-[104px] place-items-center rounded-full bg-white text-center shadow-inner">
        <div>
          <div className="text-2xl font-semibold">{fmt(stats.totalJobs)}</div>
          <div className="text-xs text-slate-500">jobs</div>
        </div>
      </div>
    </div>
  );
}

function StatusLegend({ label, count, color }: { label: string; count: number; color: string }) {
  return (
    <div className="flex items-center justify-between gap-3 text-sm">
      <div className="flex items-center gap-2">
        <span className="h-2.5 w-2.5 rounded-sm" style={{ backgroundColor: color }} />
        <span>{label}</span>
      </div>
      <span className="font-semibold">{fmt(count)}</span>
    </div>
  );
}

function PhaseFlow({ jobs }: { jobs: JobStatus[] }) {
  const phaseCounts = new Map<string, number>();
  for (const job of jobs) {
    phaseCounts.set(job.phase || job.status, (phaseCounts.get(job.phase || job.status) || 0) + 1);
  }
  const maxCount = Math.max(...Array.from(phaseCounts.values()), 1);
  return (
    <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
      {phaseOrder.map((phase) => {
        const count = phaseCounts.get(phase) || 0;
        const active = count > 0 && !["completed", "failed"].includes(phase);
        return (
          <div className={cn("relative overflow-hidden rounded border border-border bg-white p-3", active ? "job-flow-active" : "")} key={phase}>
            <div className="flex items-center justify-between gap-2">
              <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">{phaseLabel(phase)}</div>
              <Badge tone={active ? "warn" : phase === "failed" ? "danger" : phase === "completed" ? "ok" : "neutral"}>{fmt(count)}</Badge>
            </div>
            <div className="mt-3 h-2 overflow-hidden rounded bg-slate-100">
              <div className="h-full rounded bg-primary transition-all duration-700" style={{ width: `${Math.max(4, (count / maxCount) * 100)}%` }} />
            </div>
          </div>
        );
      })}
    </div>
  );
}

function ActiveJobCard({ job }: { job: JobStatus }) {
  const latestEvent = job.events?.[job.events.length - 1];
  return (
    <article className="p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <span className="job-pulse-dot" />
            <div className="font-semibold">#{job.id} {jobTypeLabel(job.job_type)}</div>
          </div>
          <div className="mt-1 text-xs text-slate-500">{job.phase || job.status}</div>
        </div>
        <Badge tone={badgeTone(job.status)}>{statusLabel(job.status)}</Badge>
      </div>
      <div className="mt-4">
        <ProgressBar job={job} />
      </div>
      <div className="mt-3 grid gap-2 text-xs text-slate-600 sm:grid-cols-4">
        <MiniStat label="Procesados" value={job.processed} />
        <MiniStat label="Guardados" value={job.saved} />
        <MiniStat label="Omitidos" value={job.skipped_existing} />
        <MiniStat label="Fallos" value={job.failed} />
      </div>
      {job.message || latestEvent ? <div className="mt-3 text-xs text-slate-600">{job.message || latestEvent?.message}</div> : null}
    </article>
  );
}

function ProgressBar({ job, compact = false }: { job: JobStatus; compact?: boolean }) {
  const value = jobProgress(job);
  const indeterminate = job.status === "running" && job.total === 0;
  return (
    <div>
      <div className={cn("relative overflow-hidden rounded bg-slate-100", compact ? "h-2" : "h-3")}>
        <div
          className={cn(
            "h-full rounded transition-all duration-700",
            job.status === "failed" ? "bg-red-600" : job.status === "completed" ? "bg-emerald-600" : "bg-primary",
            indeterminate ? "job-progress-indeterminate w-1/2" : ""
          )}
          style={indeterminate ? undefined : { width: `${value}%` }}
        />
      </div>
      {!compact ? (
        <div className="mt-1 flex items-center justify-between text-xs text-slate-500">
          <span>{fmt(job.processed)} / {fmt(job.total)} items</span>
          <span>{Math.round(value)}%</span>
        </div>
      ) : null}
    </div>
  );
}

function ThroughputBar({ label, value, total, tone }: { label: string; value: number; total: number; tone: string }) {
  const pct = total ? Math.min(100, (value / total) * 100) : 0;
  return (
    <div>
      <div className="flex items-center justify-between gap-3 text-sm">
        <span>{label}</span>
        <span className="font-semibold">{fmt(value)}</span>
      </div>
      <div className="mt-2 h-2 overflow-hidden rounded bg-slate-100">
        <div className={cn("h-full rounded transition-all duration-700", tone)} style={{ width: `${Math.max(value ? 3 : 0, pct)}%` }} />
      </div>
    </div>
  );
}

function MiniStat({ label, value }: { label: string; value: number | string }) {
  return (
    <div className="rounded border border-border bg-white px-3 py-2">
      <div className="text-[11px] uppercase tracking-wide text-slate-500">{label}</div>
      <div className="mt-1 font-semibold text-slate-900">{typeof value === "number" ? fmt(value) : value}</div>
    </div>
  );
}

type MonitorStats = ReturnType<typeof buildStats>;

function buildStats(jobs: JobStatus[]) {
  const byStatus: Record<StatusKey, number> = { running: 0, queued: 0, completed: 0, failed: 0 };
  let processed = 0;
  let saved = 0;
  let skipped = 0;
  let failedItems = 0;
  let totalWork = 0;
  const durations: number[] = [];
  const events: Array<{ id: number; jobId: number; level: string; message: string; created_at: string }> = [];

  for (const job of jobs) {
    if (job.status in byStatus) byStatus[job.status as StatusKey] += 1;
    processed += job.processed || 0;
    saved += job.saved || 0;
    skipped += job.skipped_existing || 0;
    failedItems += job.failed || 0;
    totalWork += Math.max(job.total || 0, job.processed || 0, job.saved || 0, job.skipped_existing || 0, job.failed || 0);
    if (job.finished_at) {
      const duration = new Date(job.finished_at).getTime() - new Date(job.started_at).getTime();
      if (duration > 0) durations.push(duration);
    }
    for (const event of job.events || []) {
      events.push({ ...event, jobId: job.id });
    }
  }

  events.sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime());
  const average = durations.length ? durations.reduce((sum, value) => sum + value, 0) / durations.length : 0;
  return {
    byStatus,
    totalJobs: jobs.length,
    active: byStatus.running + byStatus.queued,
    queued: byStatus.queued,
    completed: byStatus.completed,
    failed: byStatus.failed,
    processed,
    saved,
    skipped,
    failedItems,
    totalWork,
    events: events.slice(0, 8),
    averageDurationLabel: average ? durationLabel(average) : "sin datos"
  };
}

function jobProgress(job: JobStatus) {
  if (job.status === "completed") return 100;
  if (job.status === "failed") return job.total ? Math.min(100, (job.processed / job.total) * 100) : 100;
  if (job.total > 0) return Math.min(100, Math.max(4, (job.processed / job.total) * 100));
  if (job.status === "queued") return 6;
  return 35;
}

function statusLabel(status: string) {
  const labels: Record<string, string> = {
    queued: "en cola",
    running: "en curso",
    completed: "completado",
    failed: "fallido",
    cancelled: "cancelado"
  };
  return labels[status] || status;
}

function phaseLabel(phase: string) {
  const labels: Record<string, string> = {
    queued: "cola",
    claimed: "tomado",
    discovering: "descubrir",
    hashing: "hashing",
    processing: "procesar",
    selecting: "seleccion",
    ai: "IA",
    repair: "reparar",
    guarded: "guardado",
    completed: "listo",
    failed: "fallo"
  };
  return labels[phase] || phase;
}

function jobTypeLabel(type: string) {
  const labels: Record<string, string> = {
    scan: "Barrido rapido",
    repair: "Reparacion",
    deep_scan: "Pasada IA",
    ocr_scan: "OCR gobernado"
  };
  return labels[type] || type;
}

function badgeTone(status: string): "neutral" | "ok" | "warn" | "danger" {
  if (status === "completed") return "ok";
  if (status === "failed") return "danger";
  if (status === "running" || status === "queued") return "warn";
  return "neutral";
}

function statusColor(status: string) {
  const colors: Record<string, string> = {
    running: "#0e7490",
    queued: "#d97706",
    completed: "#059669",
    failed: "#dc2626"
  };
  return colors[status] || "#64748b";
}

function timeLabel(value: string) {
  return new Intl.DateTimeFormat("es-CL", { hour: "2-digit", minute: "2-digit", second: "2-digit" }).format(new Date(value));
}

function durationLabel(ms: number) {
  const seconds = Math.round(ms / 1000);
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes}m`;
  return `${Math.round(minutes / 60)}h`;
}

function fmt(value: number) {
  return new Intl.NumberFormat("es-CL").format(value);
}
