import Link from "next/link";
import { apiGet, type ClinicalCase, type DocumentClinicalProfileListItem, type PipelineSummary } from "@/lib/api";
import { Badge, Card, CardTitle, EmptyState } from "@/components/ui";
import { CreateCaseForm, ReconstructCaseForm } from "@/components/case-actions";

export default async function CasesPage() {
  const [cases, profiles, pipeline] = await Promise.all([
    apiGet<ClinicalCase[]>("/clinical-cases?limit=100", []),
    apiGet<DocumentClinicalProfileListItem[]>("/documents/clinical-profiles?patient_only=true&limit=80", []),
    apiGet<PipelineSummary>("/pipeline/summary", emptyPipeline())
  ]);

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold">Casos clinicos</h1>
        <p className="mt-1 text-sm text-slate-600">Reconstruccion local desde PHI real, documentos fuente, timeline y hechos clinicos ya indexados.</p>
      </header>
      <section className="grid gap-4 xl:grid-cols-[420px_1fr]">
        <Card className="space-y-5">
          <div>
            <CardTitle>Caso reconstruido desde PHI</CardTitle>
            <p className="mt-2 text-sm text-slate-600">Busca por RUT, paciente o ultimos digitos. PacMed autoagrega solo evidencia filtrada y deja lo dudoso como candidato.</p>
          </div>
          <ReconstructCaseForm />
          <div className="border-t border-border pt-4">
            <CardTitle>Caso manual</CardTitle>
            <div className="mt-3"><CreateCaseForm /></div>
          </div>
        </Card>

        <Card className="p-0">
          {cases.length ? (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[760px] border-collapse text-sm">
                <thead className="bg-muted text-left text-xs uppercase text-slate-500">
                  <tr>
                    <th className="px-3 py-2">Caso</th>
                    <th className="px-3 py-2">Paciente/RUT</th>
                    <th className="px-3 py-2">Items</th>
                    <th className="px-3 py-2">Reconstruccion</th>
                    <th className="px-3 py-2">Estado</th>
                  </tr>
                </thead>
                <tbody>
                  {cases.map((item) => (
                    <tr key={item.id} className="border-t border-border">
                      <td className="px-3 py-2">
                        <Link className="font-semibold text-primary" href={`/cases/${item.id}`}>{item.title}</Link>
                        <div className="mt-1 text-xs text-slate-500">#{item.id} - {item.case_kind || "manual"}</div>
                      </td>
                      <td className="px-3 py-2">
                        <div>{item.patient_id ? `Paciente #${item.patient_id}` : "n/a"}</div>
                        <div className="text-xs text-slate-500">{item.patient_rut_norm || (item.patient_rut_last4 ? `last4 ${item.patient_rut_last4}` : "sin RUT visible")}</div>
                      </td>
                      <td className="px-3 py-2">{item.items.length}</td>
                      <td className="px-3 py-2">
                        <Badge tone={item.reconstruction_status === "completed" ? "ok" : "neutral"}>{item.reconstruction_status || "not_started"}</Badge>
                        {item.last_reconstructed_at ? <div className="mt-1 text-xs text-slate-500">{timeLabel(item.last_reconstructed_at)}</div> : null}
                      </td>
                      <td className="px-3 py-2"><Badge>{item.status}</Badge></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <EmptyState title="Sin casos" detail="Crea un caso reconstruido desde RUT/paciente o inicia un caso manual." />
          )}
        </Card>
      </section>

      <Card className="p-0">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-4 py-3">
          <div>
            <CardTitle>Fichas medicas reconstruidas</CardTitle>
            <p className="mt-1 text-sm text-slate-600">
              Perfiles computables con paciente o RUT; mostrando {profiles.length} fichas listas desde {pipeline.profile_count} perfiles documentales.
            </p>
          </div>
          <Badge tone={pipeline.profile_count ? "ok" : "neutral"}>{pipeline.profile_count}</Badge>
        </div>
        {profiles.length ? (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[980px] border-collapse text-sm">
              <thead className="bg-muted text-left text-xs uppercase text-slate-500">
                <tr>
                  <th className="px-3 py-2">Ficha</th>
                  <th className="px-3 py-2">Paciente/RUT</th>
                  <th className="px-3 py-2">Documento</th>
                  <th className="px-3 py-2">Facts</th>
                  <th className="px-3 py-2">Estado</th>
                  <th className="px-3 py-2">Accion</th>
                </tr>
              </thead>
              <tbody>
                {profiles.map((profile) => (
                  <tr key={profile.file_id} className="border-t border-border">
                    <td className="px-3 py-2">
                      <Link className="font-semibold text-primary" href={`/documents/${profile.file_id}`}>Documento #{profile.file_id}</Link>
                      <div className="mt-1 max-w-[320px] truncate text-xs text-slate-500">{profile.path_tail}</div>
                    </td>
                    <td className="px-3 py-2">
                      <div className="max-w-[260px] truncate">{profile.patient_name || (profile.patient_id ? `Paciente #${profile.patient_id}` : "sin paciente")}</div>
                      <div className="text-xs text-slate-500">{profile.patient_rut_norm || (profile.patient_rut_last4 ? `last4 ${profile.patient_rut_last4}` : "sin RUT visible")}</div>
                    </td>
                    <td className="px-3 py-2">
                      <div>{profile.document_kind || "documento"}</div>
                      <div className="text-xs text-slate-500">{profile.document_date || "sin fecha"} - {fmtChars(profile.extracted_chars)}</div>
                    </td>
                    <td className="px-3 py-2">
                      <div>{profile.facts_count} facts</div>
                      <div className="text-xs text-slate-500">{profile.sections_count} secciones</div>
                    </td>
                    <td className="px-3 py-2">
                      <Badge tone={profile.facts_count ? "ok" : "warn"}>{profile.profile_status}</Badge>
                      {profile.updated_at ? <div className="mt-1 text-xs text-slate-500">{timeLabel(profile.updated_at)}</div> : null}
                    </td>
                    <td className="px-3 py-2">
                      <Link className="rounded border border-border bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-muted" href={`/documents/${profile.file_id}`}>
                        Abrir ficha
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="p-4">
            <EmptyState title="Sin fichas reconstruidas visibles" detail="Ejecuta la cola de ficha clinica en Pipeline para crear perfiles documentales." />
          </div>
        )}
      </Card>
    </div>
  );
}

function fmtChars(value: number) {
  return `${new Intl.NumberFormat("es-CL").format(value)} chars`;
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

function timeLabel(value: string) {
  return new Intl.DateTimeFormat("es-CL", { dateStyle: "short", timeStyle: "short" }).format(new Date(value));
}
