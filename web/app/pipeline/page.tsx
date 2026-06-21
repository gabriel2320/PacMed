import Link from "next/link";
import type { ReactNode } from "react";
import { Activity, ArrowRight, FileText, ShieldCheck, Stethoscope } from "lucide-react";
import { apiGet, type JobStatus, type PipelineSummary, type RegistryHandoverSummary } from "@/lib/api";
import { fmt, pct } from "@/lib/utils";
import { Badge, Card, CardTitle, EmptyState, Metric } from "@/components/ui";
import { PipelineQueueActions, QueuePriority } from "@/components/pipeline-actions";

export default async function PipelinePage() {
  const summary = await apiGet<PipelineSummary>("/pipeline/summary", emptyPipeline());
  const registry = await apiGet<RegistryHandoverSummary>("/registry/summary", emptyRegistrySummary());
  const jobs = await apiGet<JobStatus[]>("/jobs?limit=10", []);
  const coverage = summary.clinical_convertible ? (summary.profile_count / summary.clinical_convertible) * 100 : 0;

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Pipeline PacMed</h1>
          <p className="mt-1 text-sm text-slate-600">
            Linea de produccion local: ingesta rapida, ficha clinica, reconstruccion de casos, curacion y salida FHIR/dataset.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link className="rounded border border-border bg-white px-3 py-2 text-sm font-semibold text-slate-700 hover:bg-muted" href="/jobs">
            Trabajos
          </Link>
          <Link className="rounded bg-primary px-3 py-2 text-sm font-semibold text-white" href="/ingesta">
            Ingesta
          </Link>
        </div>
      </header>

      <section className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        <Metric label="Clinicos convertibles" value={fmt(summary.clinical_convertible)} detail="legibles, sin OCR" />
        <Metric label="Fichas creadas" value={fmt(summary.profile_count)} detail={`${pct(coverage)} del corpus clinico`} />
        <Metric label="Pendientes ficha" value={fmt(summary.pending_profiles)} detail={`${fmt(summary.epicrisis_pending_profiles)} epicrisis prioritarias`} />
        <Metric label="Facts de ficha" value={fmt(summary.document_profile_facts)} detail={`${fmt(summary.document_sections)} secciones guardadas`} />
      </section>

      <section className="grid gap-3 lg:grid-cols-5">
        <PipelineStep icon={<FileText className="h-4 w-4" />} title="1. Ingesta rapida" detail="sha256, texto, RUT, fecha, tipo" tone="ok" />
        <PipelineStep icon={<Activity className="h-4 w-4" />} title="2. Ficha documento" detail="secciones + facts + evidencia" tone="warn" />
        <PipelineStep icon={<Stethoscope className="h-4 w-4" />} title="3. Caso paciente" detail="RUT/patient_id + timeline" tone="neutral" />
        <PipelineStep icon={<ShieldCheck className="h-4 w-4" />} title="4. Curacion" detail="sugerido, validado, rollback" tone="neutral" />
        <PipelineStep icon={<ArrowRight className="h-4 w-4" />} title="5. Salidas" detail="FHIR, JSON, dataset seguro" tone="neutral" />
      </section>

      <section className="grid gap-4 lg:grid-cols-[340px_1fr]">
        <Card>
          <CardTitle>Registros PHI</CardTitle>
          <div className="mt-4 grid grid-cols-2 gap-3 text-sm">
            <MiniStat label="Filas" value={fmt(registry.registry_rows)} />
            <MiniStat label="Pacientes" value={fmt(registry.registry_linked_patients)} />
            <MiniStat label="Con RUT" value={fmt(registry.registry_with_rut)} />
            <MiniStat label="Con diagnostico" value={fmt(registry.registry_with_diagnosis)} />
          </div>
        </Card>
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <CardTitle>Entregas de turno convertidas</CardTitle>
            <Badge tone="ok">SQL-first</Badge>
          </div>
          <div className="mt-4 grid gap-3 md:grid-cols-4">
            <MiniStat label="Filas" value={fmt(registry.handover_rows)} />
            <MiniStat label="PDF fuente" value={fmt(registry.handover_files)} />
            <MiniStat label="Pacientes" value={fmt(registry.handover_patients)} />
            <MiniStat label="Con fecha" value={fmt(registry.handover_with_date)} />
          </div>
          <div className="mt-3 grid gap-3 md:grid-cols-3">
            <MiniStat label="Diagnostico" value={fmt(registry.handover_with_diagnosis)} />
            <MiniStat label="Evolucion" value={fmt(registry.handover_with_evolution)} />
            <MiniStat label="Pendientes" value={fmt(registry.handover_with_pending)} />
          </div>
          {registry.latest_handover_export_path ? (
            <div className="mt-3 rounded border border-border bg-slate-50 p-3 text-xs text-slate-600">
              <span className="font-semibold text-slate-700">Ultimo Excel:</span>{" "}
              <code className="break-all">{registry.latest_handover_export_path}</code>
            </div>
          ) : null}
        </Card>
      </section>

      <section className="grid gap-4 xl:grid-cols-[1fr_360px]">
        <Card className="p-0">
          <div className="border-b border-border px-4 py-3">
            <CardTitle>Colas accionables</CardTitle>
          </div>
          {summary.queues.length ? (
            <div className="divide-y divide-border">
              {summary.queues.map((queue) => (
                <article className="grid gap-3 p-4 xl:grid-cols-[1fr_130px_1fr]" key={queue.key}>
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold">{queue.label}</span>
                      <QueuePriority priority={queue.priority} />
                      <Badge>{queue.job_type}</Badge>
                    </div>
                    <p className="mt-1 text-sm text-slate-600">{queue.detail}</p>
                  </div>
                  <div>
                    <div className="text-2xl font-semibold">{fmt(queue.total)}</div>
                    <div className="text-xs text-slate-500">documentos</div>
                  </div>
                  <div className="flex items-center xl:justify-end">
                    <PipelineQueueActions queue={queue} />
                  </div>
                </article>
              ))}
            </div>
          ) : (
            <div className="p-4">
              <EmptyState title="Sin colas" detail="La API local no devolvio colas de pipeline." />
            </div>
          )}
        </Card>

        <div className="space-y-4">
          <Card>
            <CardTitle>Orden recomendado</CardTitle>
            <ol className="mt-4 space-y-3 text-sm text-slate-700">
              <li className="rounded border border-border p-3">Procesar primero epicrisis sin ficha en lotes de 250.</li>
              <li className="rounded border border-border p-3">Crear fichas para el resto de clinicos legibles en lotes de 500.</li>
              <li className="rounded border border-border p-3">Enviar sin paciente/sin fecha a deep scan IA selectivo.</li>
              <li className="rounded border border-border p-3">Reconstruir casos desde documentos indice con buen perfil.</li>
              <li className="rounded border border-border p-3">Dejar OCR solo para cola explicita y autorizada.</li>
            </ol>
          </Card>
          <Card>
            <CardTitle>Limite OCR</CardTitle>
            <div className="mt-4 text-3xl font-semibold">{fmt(summary.unreadable_pdf)}</div>
            <p className="mt-1 text-sm text-slate-600">PDF no legibles omitidos en ingesta rapida.</p>
          </Card>
        </div>
      </section>

      <Card className="p-0">
        <div className="border-b border-border px-4 py-3">
          <CardTitle>Ultimos trabajos</CardTitle>
        </div>
        {jobs.length ? (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[860px] text-left text-sm">
              <thead className="border-b border-border bg-slate-50 text-xs uppercase text-slate-500">
                <tr>
                  <th className="px-3 py-2">Job</th>
                  <th className="px-3 py-2">Estado</th>
                  <th className="px-3 py-2">Progreso</th>
                  <th className="px-3 py-2">Guardado</th>
                  <th className="px-3 py-2">Mensaje</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {jobs.map((job) => (
                  <tr key={job.id}>
                    <td className="px-3 py-2 font-semibold">#{job.id} {job.job_type}</td>
                    <td className="px-3 py-2"><JobBadge status={job.status} /></td>
                    <td className="px-3 py-2">{fmt(job.processed)} / {fmt(job.total)}</td>
                    <td className="px-3 py-2">{fmt(job.saved)} ok - {fmt(job.skipped_existing)} skip - {fmt(job.failed)} fallos</td>
                    <td className="px-3 py-2 text-slate-600">{job.message || job.phase || "n/a"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="p-4">
            <EmptyState title="Sin trabajos" detail="Lanza una cola para empezar a poblar el historial." />
          </div>
        )}
      </Card>
    </div>
  );
}

function MiniStat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded border border-border bg-white p-3">
      <div className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</div>
      <div className="mt-1 text-lg font-semibold text-slate-950">{value}</div>
    </div>
  );
}

function PipelineStep({
  icon,
  title,
  detail,
  tone
}: {
  icon: ReactNode;
  title: string;
  detail: string;
  tone: "ok" | "warn" | "neutral";
}) {
  return (
    <Card>
      <div className="flex items-center gap-2">
        <span className="flex h-8 w-8 items-center justify-center rounded bg-slate-100 text-slate-700">{icon}</span>
        <Badge tone={tone}>{tone === "ok" ? "activo" : tone === "warn" ? "siguiente" : "cola"}</Badge>
      </div>
      <div className="mt-3 text-sm font-semibold">{title}</div>
      <div className="mt-1 text-xs text-slate-500">{detail}</div>
    </Card>
  );
}

function JobBadge({ status }: { status: string }) {
  if (status === "completed") return <Badge tone="ok">completed</Badge>;
  if (status === "failed") return <Badge tone="danger">failed</Badge>;
  if (status === "running") return <Badge tone="warn">running</Badge>;
  return <Badge>{status}</Badge>;
}

function emptyPipeline(): PipelineSummary {
  return {
    clinical_convertible: 0,
    profile_count: 0,
    pending_profiles: 0,
    document_profile_facts: 0,
    document_sections: 0,
    epicrisis_convertible: 0,
    epicrisis_pending_profiles: 0,
    unreadable_pdf: 0,
    queues: []
  };
}

function emptyRegistrySummary(): RegistryHandoverSummary {
  return {
    registry_rows: 0,
    registry_linked_patients: 0,
    registry_with_rut: 0,
    registry_with_diagnosis: 0,
    handover_rows: 0,
    handover_files: 0,
    handover_patients: 0,
    handover_with_date: 0,
    handover_with_diagnosis: 0,
    handover_with_evolution: 0,
    handover_with_pending: 0,
    latest_handover_export_path: null
  };
}
