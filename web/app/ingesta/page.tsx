import Link from "next/link";
import { apiGet, type DocumentAiInsight, type HealthStatus, type QualitySummary } from "@/lib/api";
import { fmt, pct } from "@/lib/utils";
import { Badge, Card, CardTitle, EmptyState, Metric } from "@/components/ui";
import { JobAction } from "@/components/job-actions";

export default async function IngestaPage() {
  const health = await apiGet<HealthStatus>("/health", { api: "ok", database: false, ollama: false, ollama_model: "desconocido" });
  const quality = await apiGet<QualitySummary>("/quality", {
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
  });
  const insights = await apiGet<DocumentAiInsight[]>("/ai-insights?limit=8", []);

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold">Ingesta y procesamiento</h1>
        <p className="mt-1 text-sm text-slate-600">Pasadas escalonadas: rapido primero, IA selectiva despues, OCR solo con confirmacion.</p>
      </header>

      <section className="grid gap-3 md:grid-cols-4">
        <Metric label="Registrados" value={fmt(quality.total_files)} />
        <Metric label="Extraidos" value={fmt(quality.extracted_files)} />
        <Metric label="Clinicos" value={fmt(quality.clinical_documents)} />
        <Metric label="Fecha clinica" value={pct(quality.coverage_date_pct)} />
      </section>

      <section className="grid gap-4 xl:grid-cols-[420px_1fr]">
        <Card>
          <CardTitle>Pasada 1 rapida</CardTitle>
          <div className="mt-4">
            <JobAction mode="scan" />
          </div>
          <p className="mt-4 text-xs text-slate-500">
            Sin OCR y sin LLM. Hace hashing, deduplicacion por sha256, extraccion legible, RUT, fechas, tipo documental y assertions simples.
          </p>
        </Card>
        <Card>
          <CardTitle>Estado de servicios</CardTitle>
          <div className="mt-4 grid gap-3 md:grid-cols-3">
            <div className="rounded border border-border p-3">
              <div className="text-xs text-slate-500">PostgreSQL</div>
              <div className="mt-2"><Badge tone={health.database ? "ok" : "danger"}>{health.database ? "OK" : "No disponible"}</Badge></div>
            </div>
            <div className="rounded border border-border p-3">
              <div className="text-xs text-slate-500">Ollama</div>
              <div className="mt-2"><Badge tone={health.ollama ? "ok" : "warn"}>{health.ollama ? "OK" : "Opcional"}</Badge></div>
            </div>
            <div className="rounded border border-border p-3">
              <div className="text-xs text-slate-500">Modelo</div>
              <div className="mt-2 text-sm font-semibold">{health.ollama_model}</div>
            </div>
          </div>
        </Card>
      </section>

      <section className="grid gap-4 xl:grid-cols-[420px_1fr]">
        <Card>
          <CardTitle>Pasada 2 IA selectiva</CardTitle>
          <div className="mt-4">
            <JobAction mode="deep-scan" />
          </div>
          <p className="mt-4 text-xs text-slate-500">
            Usa Ollama local por lote, subcarpeta o caracteristica clinica. Propone resumen, tipo, fecha y hechos clinicos con evidencia.
          </p>
        </Card>
        <Card className="p-0">
          <div className="border-b border-border px-4 py-3">
            <CardTitle>Ultimos insights IA</CardTitle>
          </div>
          {insights.length ? (
            <div className="divide-y divide-border">
              {insights.map((item) => (
                <article className="grid gap-3 p-4 xl:grid-cols-[160px_1fr_140px]" key={item.id}>
                  <div>
                    <Link className="text-sm font-semibold text-primary" href={`/documents/${item.file_id}`}>Doc {item.file_id}</Link>
                    <div className="mt-1 text-xs text-slate-500">{item.model}</div>
                  </div>
                  <div>
                    <div className="text-sm font-medium">{item.document_kind || item.doc_category || "sin clasificacion"}</div>
                    <div className="mt-1 line-clamp-2 text-xs text-slate-600">{item.summary_es || firstFact(item) || "Sin resumen."}</div>
                  </div>
                  <div className="flex items-start justify-end gap-2">
                    <Badge tone={item.applied_to_document ? "ok" : "neutral"}>{item.applied_to_document ? "aplicado" : "sugerido"}</Badge>
                    <Badge tone={item.confidence >= 0.75 ? "ok" : item.confidence >= 0.5 ? "warn" : "danger"}>{pct(item.confidence * 100)}</Badge>
                  </div>
                </article>
              ))}
            </div>
          ) : (
            <div className="p-4">
              <EmptyState title="Sin insights IA" detail="Ejecuta un barrido profundo para crear interpretaciones trazables por documento." />
            </div>
          )}
        </Card>
      </section>

      <section className="grid gap-4 xl:grid-cols-[420px_1fr]">
        <Card>
          <CardTitle>Pasada 3 OCR opcional</CardTitle>
          <div className="mt-4">
            <JobAction mode="ocr-scan" />
          </div>
          <p className="mt-4 text-xs text-slate-500">
            Solo prepara o ejecuta OCR para documentos ilegibles o seleccionados. Debe confirmarse por alcance y no modifica textos si no hay motor OCR configurado.
          </p>
        </Card>
        <Card>
          <CardTitle>Modo nucleo</CardTitle>
          <div className="mt-4 grid gap-3 text-sm md:grid-cols-3">
            <div className="rounded border border-border p-3">Ingesta rapida primero: texto, sha256, fecha, tipo y RUT.</div>
            <div className="rounded border border-border p-3">No usar IA para identidad de paciente.</div>
            <div className="rounded border border-border p-3">Casos y resumen solo desde evidencia segura.</div>
          </div>
          <Link className="mt-4 inline-flex h-9 items-center rounded bg-primary px-3 text-sm font-semibold text-white" href="/quality">
            Ir a auditoria
          </Link>
        </Card>
      </section>
    </div>
  );
}

function firstFact(item: DocumentAiInsight) {
  const fact = item.problems[0] || item.medications[0] || item.exams[0] || item.care_plan[0];
  if (!fact) return "";
  return String(fact.text || fact.name || fact.evidence || "");
}
