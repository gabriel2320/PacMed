import Link from "next/link";
import { apiGet, type ClinicalFact, type TimelineEvent } from "@/lib/api";
import { Badge, Card, CardTitle, EmptyState } from "@/components/ui";
import { CreateCaseForm } from "@/components/case-actions";

export default async function PatientDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const patientId = Number(id);
  const timeline = await apiGet<TimelineEvent[]>(`/patients/${patientId}/timeline?limit=300`, []);
  const facts = await apiGet<ClinicalFact[]>(`/clinical-facts?patient_id=${patientId}&limit=300`, []);
  const byType = groupByType(timeline);
  const factsByType = groupFacts(facts);

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Paciente #{patientId}</h1>
          <p className="mt-1 text-sm text-slate-600">Timeline, documentos fuente y datos clínicos extraídos.</p>
        </div>
        <Link className="rounded bg-primary px-3 py-2 text-sm font-semibold text-white" href="/patients">Volver</Link>
      </header>

      <section className="grid gap-4 xl:grid-cols-[1fr_360px]">
        <Card>
          <CardTitle>Timeline clínica</CardTitle>
          <div className="mt-4 space-y-2">
            {timeline.length ? timeline.map((event) => (
              <div key={event.assertion_id} className="rounded border border-border p-3">
                <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
                  <Badge>{event.assertion_type}</Badge>
                  <span>{event.document_date || "sin fecha"}</span>
                  <span>{event.document_kind || "documento"}</span>
                  {event.needs_review ? <Badge tone="warn">revisar</Badge> : null}
                </div>
                <div className="mt-2 text-sm">{event.text_value}</div>
                <div className="mt-2 flex gap-3 text-xs">
                  <Link className="text-primary" href={`/documents/${event.file_id}`}>Abrir documento</Link>
                  <span>assertion #{event.assertion_id}</span>
                </div>
              </div>
            )) : <EmptyState title="Sin timeline" detail="No hay eventos clínicos asociados a este paciente." />}
          </div>
        </Card>
        <div className="space-y-4">
          <Card>
            <CardTitle>Crear caso desde paciente</CardTitle>
            <div className="mt-4">
              <CreateCaseForm patientId={patientId} />
            </div>
          </Card>
          <Card>
            <CardTitle>Resumen por tipo</CardTitle>
            <div className="mt-3 grid gap-2">
              {Object.entries(byType).map(([type, count]) => (
                <div key={type} className="flex items-center justify-between rounded border border-border px-3 py-2 text-sm">
                  <span>{type}</span>
                  <Badge>{count}</Badge>
                </div>
              ))}
            </div>
          </Card>
          <Card>
            <CardTitle>Facts clinicos</CardTitle>
            <div className="mt-3 space-y-3">
              {Object.entries(factsByType).length ? (
                Object.entries(factsByType).map(([type, items]) => (
                  <div className="rounded border border-border p-3" key={type}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-semibold">{type}</span>
                      <Badge>{items.length}</Badge>
                    </div>
                    <div className="mt-2 space-y-1">
                      {items.slice(0, 5).map((fact) => (
                        <Link className="block text-xs text-slate-700 hover:text-primary" href={`/documents/${fact.file_id}`} key={fact.id}>
                          {fact.text_value}
                        </Link>
                      ))}
                    </div>
                  </div>
                ))
              ) : (
                <EmptyState title="Sin facts" detail="Los facts apareceran al validar assertions o sugerencias IA." />
              )}
            </div>
          </Card>
        </div>
      </section>
    </div>
  );
}

function groupByType(events: TimelineEvent[]) {
  return events.reduce<Record<string, number>>((acc, event) => {
    acc[event.assertion_type] = (acc[event.assertion_type] || 0) + 1;
    return acc;
  }, {});
}

function groupFacts(facts: ClinicalFact[]) {
  return facts.reduce<Record<string, ClinicalFact[]>>((acc, fact) => {
    acc[fact.fact_type] = acc[fact.fact_type] || [];
    acc[fact.fact_type].push(fact);
    return acc;
  }, {});
}
