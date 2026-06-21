import Link from "next/link";
import { apiGet, type ClinicalAssertion } from "@/lib/api";
import { Badge, Card, EmptyState } from "@/components/ui";

export default async function AssertionsPage({ searchParams }: { searchParams: Promise<{ q?: string; type?: string }> }) {
  const params = await searchParams;
  const query = new URLSearchParams();
  if (params.q) query.set("q", params.q);
  if (params.type) query.set("assertion_type", params.type);
  query.set("limit", "150");
  const assertions = await apiGet<ClinicalAssertion[]>(`/assertions?${query.toString()}`, []);

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Assertions clínicas</h1>
          <p className="mt-1 text-sm text-slate-600">Búsqueda de datos clínicos estructurados con fuente trazable.</p>
        </div>
        <form className="flex gap-2">
          <input className="h-9 w-72 rounded border border-border px-3 text-sm" name="q" defaultValue={params.q || ""} placeholder="Buscar texto clínico" />
          <input className="h-9 w-40 rounded border border-border px-3 text-sm" name="type" defaultValue={params.type || ""} placeholder="tipo" />
          <button className="rounded bg-primary px-3 text-sm font-semibold text-white">Buscar</button>
        </form>
      </header>
      <Card className="p-0">
        {assertions.length ? (
          <table className="w-full border-collapse text-sm">
            <thead className="bg-muted text-left text-xs uppercase text-slate-500">
              <tr><th className="px-3 py-2">Tipo</th><th className="px-3 py-2">Texto</th><th className="px-3 py-2">Fecha</th><th className="px-3 py-2">Fuente</th></tr>
            </thead>
            <tbody>
              {assertions.map((item) => (
                <tr key={item.id} className="border-t border-border align-top">
                  <td className="px-3 py-2"><Badge tone={item.needs_review ? "warn" : "neutral"}>{item.assertion_type}</Badge></td>
                  <td className="px-3 py-2">{item.text_value}</td>
                  <td className="px-3 py-2 text-xs">{item.document_date || "s/f"}</td>
                  <td className="px-3 py-2 text-xs"><Link className="text-primary" href={`/documents/${item.file_id}`}>doc #{item.file_id}</Link></td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : <EmptyState title="Sin resultados" detail="Prueba otro texto o revisa que la API esté disponible." />}
      </Card>
    </div>
  );
}

