import Link from "next/link";
import { apiGet, type AiSuggestion, type CurationQueueSummary, type DocumentCurationItem, type QualitySummary } from "@/lib/api";
import { fmt, pct, shortHash } from "@/lib/utils";
import { Badge, Card, CardTitle, EmptyState, Metric } from "@/components/ui";
import { JobAction } from "@/components/job-actions";
import { CurationEditForm, CurationSuggestionActions } from "@/components/curation-actions";

const issueTabs = [
  ["all", "Prioridad"],
  ["missing_patient", "Sin paciente"],
  ["missing_date", "Sin fecha"],
  ["unknown_kind", "Tipo dudoso"],
  ["no_assertions", "Sin assertions"],
  ["needs_review", "Revision"],
  ["failed", "Fallos"]
] as const;

export default async function QualityPage({
  searchParams
}: {
  searchParams: Promise<{ issue?: string; q?: string }>;
}) {
  const params = await searchParams;
  const issue = params.issue || "all";
  const qText = params.q || "";
  const query = new URLSearchParams({ issue, limit: "50" });
  if (qText) query.set("q", qText);

  const q = await apiGet<QualitySummary>("/quality", emptyQuality());
  const curation = await apiGet<CurationQueueSummary>("/curation/summary", emptyCuration());
  const documents = await apiGet<DocumentCurationItem[]>(`/curation/documents?${query.toString()}`, []);
  const suggestions = await apiGet<AiSuggestion[]>("/curation/suggestions?status=pending&limit=200", []);
  const suggestionsByFile = groupSuggestions(suggestions);

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Calidad y curacion</h1>
          <p className="mt-1 text-sm text-slate-600">
            Documentos accionables para mejorar fecha, paciente, tipo documental y utilidad clinica del corpus.
          </p>
        </div>
        <form className="flex gap-2">
          <input name="issue" type="hidden" value={issue} />
          <input className="h-9 w-80 rounded border border-border px-3 text-sm" name="q" defaultValue={qText} placeholder="Buscar ruta, hash, RUT o tipo" />
          <button className="rounded bg-primary px-3 text-sm font-semibold text-white">Buscar</button>
        </form>
      </header>

      <section className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        <Metric label="Paciente trazado" value={pct(q.coverage_patient_pct)} detail={`${fmt(q.patients_with_docs)} pacientes con documentos`} />
        <Metric label="Fecha clinica" value={pct(q.coverage_date_pct)} detail={`${fmt(q.documents_with_date)} documentos fechados`} />
        <Metric label="Assertions" value={pct(q.coverage_assertion_docs_pct)} detail={`${fmt(q.assertions)} hechos clinicos`} />
        <Metric label="Docs problematicos" value={fmt(curation.distinct_problematic_documents)} detail={`${fmt(curation.total_issues)} issues detectados`} />
      </section>

      <section className="grid gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Metric label="Sin paciente" value={fmt(curation.missing_patient)} />
        <Metric label="Sin fecha" value={fmt(curation.missing_date)} />
        <Metric label="Tipo dudoso" value={fmt(curation.unknown_kind)} />
        <Metric label="Sin assertions" value={fmt(curation.no_assertions)} />
        <Metric label="Revision" value={fmt(curation.needs_review)} />
        <Metric label="Fallos" value={fmt(curation.failed)} />
      </section>

      <section className="grid gap-4 xl:grid-cols-[1fr_360px]">
        <Card>
          <CardTitle>Filtros de curacion</CardTitle>
          <div className="mt-4 flex flex-wrap gap-2">
            {issueTabs.map(([key, label]) => (
              <Link
                className={`rounded border px-3 py-1.5 text-sm font-medium ${
                  issue === key ? "border-primary bg-primary text-white" : "border-border bg-white text-slate-700 hover:bg-slate-50"
                }`}
                href={`/quality?issue=${key}${qText ? `&q=${encodeURIComponent(qText)}` : ""}`}
                key={key}
              >
                {label}
              </Link>
            ))}
          </div>
          <div className="mt-4 grid gap-3 text-sm md:grid-cols-3">
            <div className="rounded border border-border p-3">Prioridad: paciente y fecha para mejorar timeline y casos.</div>
            <div className="rounded border border-border p-3">Sugerencias IA: aplica solo si hay evidencia y confianza suficiente.</div>
            <div className="rounded border border-border p-3">Facts clinicos: convierten texto en datos utiles para caso, busqueda y export.</div>
          </div>
        </Card>
        <Card>
          <CardTitle>Acciones</CardTitle>
          <div className="mt-4 space-y-4">
            <JobAction mode="repair" />
            <Link className="inline-flex h-9 items-center rounded border border-border bg-white px-3 text-sm font-semibold text-slate-700 hover:bg-muted" href="/cases">
              Revisar casos
            </Link>
            <Link className="inline-flex h-9 items-center rounded border border-border bg-white px-3 text-sm font-semibold text-slate-700 hover:bg-muted" href="/patients">
              Revisar pacientes
            </Link>
          </div>
        </Card>
      </section>

      <Card className="p-0">
        <div className="border-b border-border px-4 py-3">
          <CardTitle>Cola de documentos</CardTitle>
        </div>
        {documents.length ? (
          <div className="divide-y divide-border">
            {documents.map((item) => (
              <article className="space-y-3 p-4 hover:bg-slate-50" key={item.file_id}>
                <div className="grid gap-3 xl:grid-cols-[1fr_240px]">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <Link className="font-semibold text-primary" href={`/documents/${item.file_id}`}>
                        {fileName(item.path)}
                      </Link>
                      <Badge tone={item.status.startsWith("failed") ? "danger" : "neutral"}>{item.status}</Badge>
                      {item.issue_flags.map((flag) => (
                        <Badge key={flag} tone={flag === "fallo" ? "danger" : flag.includes("sin") ? "warn" : "neutral"}>
                          {flag}
                        </Badge>
                      ))}
                    </div>
                    <div className="mt-1 text-xs text-slate-500">
                      ID {item.file_id} · sha {shortHash(item.sha256)} · {fmt(item.extracted_chars)} caracteres · {item.assertion_count} assertions
                    </div>
                    <div className="mt-1 text-xs text-slate-500">
                      {item.pending_suggestions} sugerencias IA pendientes · {item.validated_facts} facts validados
                    </div>
                    <div className="mt-2 line-clamp-2 text-xs text-slate-600">{item.text_preview || item.status_reason || "Sin vista previa disponible."}</div>
                  </div>
                  <div className="text-xs text-slate-600">
                    <div>Paciente: {item.rut_norm || (item.rut_last4 ? `last4 ${item.rut_last4}` : item.patient_id ? `ID ${item.patient_id}` : "sin paciente")}</div>
                    <div>Fecha: {item.document_date || "sin fecha"}</div>
                    <div>Tipo: {item.document_kind || item.source_doc_kind || "sin tipo"}</div>
                    <div>Categoria: {item.doc_category || "sin categoria"}</div>
                  </div>
                </div>
                {suggestionsByFile[item.file_id]?.length ? (
                  <div className="rounded border border-amber-200 bg-amber-50 p-3">
                    <div className="mb-2 text-xs font-semibold uppercase text-amber-900">Sugerencias IA pendientes</div>
                    <div className="grid gap-2">
                      {suggestionsByFile[item.file_id].slice(0, 4).map((suggestion) => (
                        <div className="grid gap-2 rounded border border-amber-200 bg-white p-2 text-xs lg:grid-cols-[1fr_170px]" key={suggestion.id}>
                          <div>
                            <div className="font-semibold">
                              {suggestion.suggestion_type} / {suggestion.target_field} · confianza {pct(suggestion.confidence * 100)}
                            </div>
                            <div className="mt-1 text-slate-700">{suggestionText(suggestion)}</div>
                            {suggestion.evidence_text ? <div className="mt-1 line-clamp-2 text-slate-500">Evidencia: {suggestion.evidence_text}</div> : null}
                          </div>
                          <CurationSuggestionActions suggestion={suggestion} />
                        </div>
                      ))}
                    </div>
                  </div>
                ) : null}
                <CurationEditForm item={item} />
              </article>
            ))}
          </div>
        ) : (
          <div className="p-4">
            <EmptyState title="Sin documentos para este filtro" detail="La cola esta vacia o la API local no esta disponible." />
          </div>
        )}
      </Card>
    </div>
  );
}

function fileName(path: string) {
  return path.split(/[\\/]/).filter(Boolean).pop() || path;
}

function groupSuggestions(items: AiSuggestion[]) {
  return items.reduce<Record<number, AiSuggestion[]>>((acc, item) => {
    acc[item.file_id] = acc[item.file_id] || [];
    acc[item.file_id].push(item);
    return acc;
  }, {});
}

function suggestionText(item: AiSuggestion) {
  const value = item.suggested_value || {};
  const parts = [value.doc_category, value.document_kind, value.document_date, value.text_value, value.text, value.name].filter(Boolean);
  return parts.length ? parts.join(" · ") : JSON.stringify(value).slice(0, 240);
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

function emptyCuration(): CurationQueueSummary {
  return {
    total_problematic: 0,
    total_issues: 0,
    distinct_problematic_documents: 0,
    missing_date: 0,
    missing_patient: 0,
    unknown_kind: 0,
    failed: 0,
    no_assertions: 0,
    needs_review: 0
  };
}
