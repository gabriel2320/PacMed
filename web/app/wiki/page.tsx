import { apiGet, type WikiEntry } from "@/lib/api";
import { Card, CardTitle, EmptyState } from "@/components/ui";
import { JobAction } from "@/components/job-actions";

export default async function WikiPage({ searchParams }: { searchParams: Promise<{ q?: string }> }) {
  const params = await searchParams;
  const q = params.q || "";
  const entries = await apiGet<WikiEntry[]>(`/wiki/search?limit=80${q ? `&q=${encodeURIComponent(q)}` : ""}`, []);

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Wiki clínica</h1>
          <p className="mt-1 text-sm text-slate-600">Conocimiento desde literatura. Separado de casos clínicos con PHI.</p>
        </div>
        <form className="flex gap-2">
          <input className="h-9 w-80 rounded border border-border px-3 text-sm" name="q" defaultValue={q} placeholder="Buscar concepto, sección o referencia" />
          <button className="rounded bg-primary px-3 text-sm font-semibold text-white">Buscar</button>
        </form>
      </header>
      <section className="grid gap-4 xl:grid-cols-[320px_1fr]">
        <Card>
          <CardTitle>Reconstrucción</CardTitle>
          <p className="mt-3 text-sm text-slate-600">Recrea entradas wiki desde `literature_chunks`; no mezcla PHI clínico.</p>
          <div className="mt-4"><JobAction mode="wiki" /></div>
        </Card>
        <div className="space-y-3">
          {entries.length ? entries.map((entry) => (
            <Card key={entry.id}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="font-semibold">{entry.title}</h2>
                <span className="text-xs text-slate-500">{entry.reference}</span>
              </div>
              {entry.section_title ? <div className="mt-1 text-xs text-slate-500">{entry.section_title}</div> : null}
              <p className="mt-3 line-clamp-6 text-sm leading-6 text-slate-700">{entry.text_es}</p>
            </Card>
          )) : <EmptyState title="Sin entradas wiki" detail="Reconstruye la wiki o ajusta la búsqueda." />}
        </div>
      </section>
    </div>
  );
}

