import Link from "next/link";
import {
  apiGet,
  type CaseEvidenceAudit,
  type CaseSummaryRun,
  type ClinicalCase,
  type ClinicalCaseReconstructionCandidate,
  type PatientEpisode,
  type PatientEvidenceItem
} from "@/lib/api";
import { Badge, Card, CardTitle, EmptyState } from "@/components/ui";
import {
  AddCaseItemForm,
  CaseCandidatePanel,
  RebuildCaseEvidenceButton,
  ReconstructCaseForm,
  SummarizeCaseButton
} from "@/components/case-actions";

export default async function CaseDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const clinicalCase = await apiGet<ClinicalCase | null>(`/clinical-cases/${id}`, null);
  if (!clinicalCase) return <EmptyState title="Caso no encontrado" detail="No existe o la API no esta disponible." />;

  const patientId = clinicalCase.patient_id;
  const [candidates, episodes, evidence, summaryRuns, audit] = await Promise.all([
    apiGet<ClinicalCaseReconstructionCandidate[]>(`/clinical-cases/${id}/reconstruction-candidates?limit=160`, []),
    patientId ? apiGet<PatientEpisode[]>(`/patients/${patientId}/episodes?limit=30`, []) : Promise.resolve([]),
    patientId ? apiGet<PatientEvidenceItem[]>(`/patients/${patientId}/evidence?limit=180`, []) : Promise.resolve([]),
    apiGet<CaseSummaryRun[]>(`/clinical-cases/${id}/summary-runs?limit=8`, []),
    apiGet<CaseEvidenceAudit | null>(`/clinical-cases/${id}/evidence-audit`, null)
  ]);
  const safeCount = audit?.safe_items ?? 0;
  const warnings = audit?.warnings ?? [];

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">{clinicalCase.title}</h1>
          <p className="mt-1 text-sm text-slate-600">
            Caso #{clinicalCase.id} - {clinicalCase.case_kind || "manual"} - paciente {patientId || "n/a"}
          </p>
        </div>
        <Link className="rounded bg-primary px-3 py-2 text-sm font-semibold text-white" href="/cases">Volver</Link>
      </header>

      <section className="grid gap-3 md:grid-cols-4">
        <CaseMetric label="Paciente" value={patientId ? `#${patientId}` : "n/a"} detail={clinicalCase.patient_rut_norm || "sin RUT visible"} />
        <CaseMetric label="Evidencia segura" value={`${safeCount}/${audit?.total_items ?? clinicalCase.items.length}`} detail={audit?.stale_summary ? "resumen obsoleto" : "auditoria actual"} />
        <CaseMetric label="Episodios" value={String(episodes.length)} detail={`${evidence.length} evidencias visibles`} />
        <CaseMetric label="Resumen" value={clinicalCase.summary_model || "pendiente"} detail={clinicalCase.summary_prompt_version || "sin version"} />
      </section>

      {warnings.length || audit?.stale_summary ? (
        <section className="rounded border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-950">
          {audit?.stale_summary ? <div>El resumen fue generado con evidencia anterior; conviene regenerarlo.</div> : null}
          {warnings.slice(0, 5).map((warning) => <div key={warning}>{warning}</div>)}
        </section>
      ) : null}

      <section className="grid gap-4 xl:grid-cols-[360px_1fr]">
        <aside className="space-y-4">
          <Card>
            <CardTitle>Identidad PHI local</CardTitle>
            <dl className="mt-4 grid gap-2 text-sm">
              <InfoRow label="Paciente" value={patientId ? `#${patientId}` : "n/a"} />
              <InfoRow label="RUT" value={clinicalCase.patient_rut_norm || audit?.rut_norm || "no visible"} />
              <InfoRow label="Last4" value={clinicalCase.patient_rut_last4 || "n/a"} />
              <InfoRow label="Estado" value={clinicalCase.status} />
              <InfoRow label="Hash evidencia" value={audit?.evidence_hash ? audit.evidence_hash.slice(0, 14) : "n/a"} />
            </dl>
          </Card>

          <Card>
            <CardTitle>Acciones seguras</CardTitle>
            <div className="mt-4 grid gap-3">
              <RebuildCaseEvidenceButton caseId={clinicalCase.id} />
              <SummarizeCaseButton caseId={clinicalCase.id} />
            </div>
          </Card>

          <Card>
            <CardTitle>Buscar mas datos</CardTitle>
            <div className="mt-4">
              <ReconstructCaseForm caseId={clinicalCase.id} patientId={patientId} />
            </div>
          </Card>

          <Card>
            <CardTitle>Agregar fuente manual</CardTitle>
            <div className="mt-4"><AddCaseItemForm caseId={clinicalCase.id} /></div>
          </Card>
        </aside>

        <div className="space-y-4">
          <Card>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <CardTitle>Episodios reconstruidos</CardTitle>
              <Badge>{episodes.length}</Badge>
            </div>
            <div className="mt-4 grid gap-3">
              {episodes.length ? episodes.map((episode) => (
                <article className="rounded border border-border p-3" key={episode.episode_id}>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="font-semibold">{episode.title}</div>
                    <div className="flex flex-wrap gap-1">
                      <Badge>{episode.evidence_count} evidencias</Badge>
                      <Badge>{episode.file_count} fuentes</Badge>
                    </div>
                  </div>
                  <p className="mt-2 text-sm text-slate-700">{episode.summary}</p>
                  <div className="mt-2 flex flex-wrap gap-1">
                    {episode.domains.slice(0, 8).map((domain) => <Badge key={domain}>{domain}</Badge>)}
                    {episode.quality_flags.map((flag) => <Badge key={flag} tone="warn">{flag}</Badge>)}
                  </div>
                </article>
              )) : <EmptyState title="Sin episodios" detail="Reconstruye evidencia segura para agrupar la ficha por episodios." />}
            </div>
          </Card>

          <Card className="p-0">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-4 py-3">
              <CardTitle>Evidencia por paciente</CardTitle>
              <Badge>{evidence.length}</Badge>
            </div>
            {evidence.length ? (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[980px] text-left text-sm">
                  <thead className="border-b border-border bg-slate-50 text-xs uppercase text-slate-500">
                    <tr>
                      <th className="px-3 py-2">Fecha</th>
                      <th className="px-3 py-2">Tipo</th>
                      <th className="px-3 py-2">Evidencia</th>
                      <th className="px-3 py-2">Fuente</th>
                      <th className="px-3 py-2">Calidad</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {evidence.map((item) => (
                      <tr key={`${item.source_kind}-${item.source_id}`}>
                        <td className="px-3 py-2 text-slate-600">{item.event_date || "sin fecha"}</td>
                        <td className="px-3 py-2">
                          <Badge tone={item.source_kind === "document" ? "warn" : "neutral"}>{item.source_kind}</Badge>
                          <div className="mt-1 text-xs text-slate-500">{item.domain}</div>
                        </td>
                        <td className="px-3 py-2">
                          <div className="font-medium">{item.title}</div>
                          <div className="mt-1 line-clamp-2 text-xs text-slate-600">{item.evidence_text}</div>
                        </td>
                        <td className="px-3 py-2 text-xs text-slate-500">
                          {item.file_id ? <Link className="text-primary" href={`/documents/${item.file_id}`}>Documento #{item.file_id}</Link> : "Fuente estructurada"}
                          <div className="mt-1 max-w-[260px] truncate">{item.path_tail}</div>
                        </td>
                        <td className="px-3 py-2">
                          <div>{Math.round(item.confidence * 100)}%</div>
                          <div className="mt-1 flex flex-wrap gap-1">
                            {item.quality_flags.map((flag) => <Badge key={flag} tone="warn">{flag}</Badge>)}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="p-4"><EmptyState title="Sin evidencia" detail="No hay evidencia unificada para este paciente." /></div>
            )}
          </Card>

          <Card>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <CardTitle>Candidatos revisables</CardTitle>
              <Badge>{candidates.length}</Badge>
            </div>
            <div className="mt-4">
              <CaseCandidatePanel caseId={clinicalCase.id} patientId={patientId} candidates={candidates} />
            </div>
          </Card>

          <Card>
            <CardTitle>Resumen generado</CardTitle>
            <pre className="mt-4 whitespace-pre-wrap rounded bg-slate-50 p-4 text-sm leading-6">
              {clinicalCase.summary_text || "Sin resumen generado."}
            </pre>
            <div className="mt-4 grid gap-2">
              {summaryRuns.length ? summaryRuns.map((run) => (
                <div className="rounded border border-border px-3 py-2 text-xs" key={run.id}>
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={run.status === "completed" ? "ok" : run.status === "failed" ? "danger" : "warn"}>{run.status}</Badge>
                    <span>{run.model}</span>
                    <span>{run.source_count} fuentes</span>
                    <span>{timeLabel(run.created_at)}</span>
                  </div>
                  {run.error_text ? <div className="mt-1 text-red-700">{run.error_text}</div> : null}
                </div>
              )) : <div className="text-sm text-slate-500">Sin ejecuciones de resumen versionadas.</div>}
            </div>
          </Card>
        </div>
      </section>
    </div>
  );
}

function CaseMetric({ label, value, detail }: { label: string; value: string; detail: string }) {
  return (
    <Card>
      <div className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</div>
      <div className="mt-2 truncate text-2xl font-semibold text-slate-950">{value}</div>
      <div className="mt-1 truncate text-xs text-slate-500">{detail}</div>
    </Card>
  );
}

function InfoRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="grid grid-cols-[90px_1fr] gap-3 rounded border border-border px-3 py-2">
      <dt className="text-xs font-semibold uppercase tracking-wide text-slate-500">{label}</dt>
      <dd className="min-w-0 break-words">{value}</dd>
    </div>
  );
}

function timeLabel(value: string) {
  return new Intl.DateTimeFormat("es-CL", { dateStyle: "short", timeStyle: "short" }).format(new Date(value));
}
