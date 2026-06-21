import Link from "next/link";
import { apiGet, type HybridSearchResult } from "@/lib/api";
import { Badge, Card, CardTitle, EmptyState } from "@/components/ui";

export default async function SearchPage({ searchParams }: { searchParams: Promise<{ q?: string }> }) {
  const params = await searchParams;
  const queryText = params.q || "";
  const results = queryText
    ? await apiGet<HybridSearchResult[]>(`/search/hybrid?q=${encodeURIComponent(queryText)}&limit=80`, [])
    : [];

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Busqueda clinica</h1>
          <p className="mt-1 text-sm text-slate-600">Busca en facts, assertions, documentos, wiki e indices locales.</p>
        </div>
        <form className="flex gap-2">
          <input className="h-9 w-96 rounded border border-border px-3 text-sm" name="q" defaultValue={queryText} placeholder="Diagnostico, farmaco, examen, plan..." />
          <button className="rounded bg-primary px-3 text-sm font-semibold text-white">Buscar</button>
        </form>
      </header>

      <Card className="p-0">
        <div className="border-b border-border px-4 py-3">
          <CardTitle>Resultados</CardTitle>
        </div>
        {results.length ? (
          <div className="divide-y divide-border">
            {results.map((item) => (
              <article className="p-4" key={`${item.source_type}-${item.source_id}`}>
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={item.source_type === "clinical_fact" || item.source_type === "assertion" ? "ok" : "neutral"}>{item.source_type}</Badge>
                  <span className="text-sm font-semibold">{item.title}</span>
                  <span className="text-xs text-slate-500">score {item.score.toFixed(2)}</span>
                </div>
                <p className="mt-2 line-clamp-3 text-sm text-slate-700">{item.snippet}</p>
                <div className="mt-2 flex flex-wrap gap-3 text-xs">
                  {item.file_id ? <Link className="font-semibold text-primary" href={`/documents/${item.file_id}`}>Abrir documento #{item.file_id}</Link> : null}
                  {item.patient_id ? <Link className="font-semibold text-primary" href={`/patients/${item.patient_id}`}>Paciente #{item.patient_id}</Link> : null}
                  {item.reference ? <span className="text-slate-500">{item.reference}</span> : null}
                </div>
              </article>
            ))}
          </div>
        ) : (
          <div className="p-4">
            <EmptyState title={queryText ? "Sin resultados" : "Escribe una busqueda"} detail="La busqueda usa PostgreSQL local y los indices clinicos disponibles." />
          </div>
        )}
      </Card>
    </div>
  );
}
