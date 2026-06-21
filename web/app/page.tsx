import { Activity, Database, FileText, Stethoscope, Users } from "lucide-react";
import type { ReactNode } from "react";
import { apiGet, type HealthStatus, type QualitySummary } from "@/lib/api";
import { fmt, pct } from "@/lib/utils";
import { Badge, ButtonLink, Card, CardTitle, Metric } from "@/components/ui";
import { JobAction } from "@/components/job-actions";

export default async function HomePage() {
  const quality = await apiGet<QualitySummary>("/quality", emptyQuality());
  const health = await apiGet<HealthStatus>("/health", { api: "ok", database: false, ollama: false, ollama_model: "desconocido" });

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Dashboard clínico</h1>
          <p className="mt-1 text-sm text-slate-600">Procesamiento rápido, datos clínicos trazables y casos consultables.</p>
        </div>
        <div className="flex gap-2">
          <ButtonLink href="/patients">Abrir pacientes</ButtonLink>
          <ButtonLink href="/cases">Casos clínicos</ButtonLink>
        </div>
      </header>

      <section className="grid gap-3 md:grid-cols-2 xl:grid-cols-5">
        <Metric label="Archivos extraídos" value={fmt(quality.extracted_files)} detail={`${fmt(quality.total_files)} registrados`} />
        <Metric label="Pacientes" value={fmt(quality.patients_with_docs)} detail={`${pct(quality.coverage_patient_pct)} docs con trazador`} />
        <Metric label="Eventos timeline" value={fmt(quality.timeline_events)} detail={`${pct(quality.coverage_date_pct)} docs con fecha`} />
        <Metric label="Assertions" value={fmt(quality.assertions)} detail={`${pct(quality.coverage_assertion_docs_pct)} docs cubiertos`} />
        <Metric label="Literatura" value={fmt(quality.literature_chunks)} detail={`${pct(quality.translated_literature_pct)} traducido`} />
      </section>

      <section className="grid gap-4 xl:grid-cols-[1fr_360px]">
        <Card>
          <CardTitle>Estado operativo</CardTitle>
          <div className="mt-4 grid gap-3 md:grid-cols-3">
            <Status icon={<Activity />} label="API" ok />
            <Status icon={<Database />} label="PostgreSQL" ok={health.database} />
            <Status icon={<Stethoscope />} label={`Ollama ${health.ollama_model}`} ok={health.ollama} />
          </div>
          <div className="mt-5 grid gap-3 md:grid-cols-3">
            <ButtonLink href="/ingesta">Ingesta</ButtonLink>
            <ButtonLink href="/quality">Calidad</ButtonLink>
            <ButtonLink href="/wiki">Wiki clínica</ButtonLink>
          </div>
        </Card>

        <Card>
          <CardTitle>Acciones rápidas</CardTitle>
          <div className="mt-4 space-y-4">
            <JobAction mode="repair" />
            <div className="grid grid-cols-2 gap-2">
              <JobAction mode="export-fhir" />
              <JobAction mode="export-dataset" />
            </div>
          </div>
        </Card>
      </section>

      <section className="grid gap-3 md:grid-cols-3">
        <Card>
          <Users className="h-5 w-5 text-primary" />
          <h2 className="mt-3 font-semibold">Casos reales</h2>
          <p className="mt-1 text-sm text-slate-600">Construye casos curados desde timeline, documentos y assertions.</p>
        </Card>
        <Card>
          <FileText className="h-5 w-5 text-primary" />
          <h2 className="mt-3 font-semibold">Fuente trazable</h2>
          <p className="mt-1 text-sm text-slate-600">Cada dato clínico conserva documento, fecha, paciente y confianza.</p>
        </Card>
        <Card>
          <Badge tone={quality.failed_real ? "warn" : "ok"}>{quality.failed_real} fallos reales</Badge>
          <h2 className="mt-3 font-semibold">Calidad accionable</h2>
          <p className="mt-1 text-sm text-slate-600">Repara fechas, reclasifica y reconstruye literatura desde el dashboard.</p>
        </Card>
      </section>
    </div>
  );
}

function Status({ icon, label, ok }: { icon: ReactNode; label: string; ok: boolean }) {
  return (
    <div className="flex items-center justify-between rounded border border-border px-3 py-2">
      <div className="flex items-center gap-2 text-sm">
        <span className="h-4 w-4 text-primary">{icon}</span>
        {label}
      </div>
      <Badge tone={ok ? "ok" : "danger"}>{ok ? "OK" : "No disponible"}</Badge>
    </div>
  );
}

function emptyQuality(): QualitySummary {
  return {
    total_files: 0,
    extracted_files: 0,
    clinical_documents: 0,
    patients_with_docs: 0,
    documents_with_date: 0,
    assertions: 0,
    timeline_events: 0,
    literature_chunks: 0,
    failed_real: 0,
    unknown_documents: 0,
    coverage_patient_pct: 0,
    coverage_date_pct: 0,
    coverage_assertion_docs_pct: 0,
    translated_literature_pct: 0
  };
}
