import Link from "next/link";
import { apiGet, type PatientListItem } from "@/lib/api";
import { fmt, shortHash } from "@/lib/utils";
import { Badge, Card, EmptyState } from "@/components/ui";

export default async function PatientsPage({ searchParams }: { searchParams: Promise<{ q?: string }> }) {
  const params = await searchParams;
  const q = params.q || "";
  const patients = await apiGet<PatientListItem[]>(`/patients?limit=100${q ? `&q=${encodeURIComponent(q)}` : ""}`, []);

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Pacientes</h1>
          <p className="mt-1 text-sm text-slate-600">Búsqueda por RUT/RUN, hash, últimos dígitos o texto clínico extraído.</p>
        </div>
        <form className="flex gap-2">
          <input className="h-9 w-80 rounded border border-border px-3 text-sm" name="q" defaultValue={q} placeholder="Buscar paciente o dato clínico" />
          <button className="rounded bg-primary px-3 text-sm font-semibold text-white">Buscar</button>
        </form>
      </header>

      <Card className="p-0">
        {patients.length ? (
          <table className="w-full border-collapse text-sm">
            <thead className="bg-muted text-left text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-3 py-2">Paciente</th>
                <th className="px-3 py-2">Documentos</th>
                <th className="px-3 py-2">Assertions</th>
                <th className="px-3 py-2">Rango</th>
                <th className="px-3 py-2">Sin fecha</th>
              </tr>
            </thead>
            <tbody>
              {patients.map((patient) => (
                <tr key={patient.id} className="border-t border-border hover:bg-slate-50">
                  <td className="px-3 py-2">
                    <Link className="font-semibold text-primary" href={`/patients/${patient.id}`}>
                      {patient.rut_norm || `hash:${shortHash(patient.rut_hash)}`}
                    </Link>
                    <div className="text-xs text-slate-500">ID {patient.id} · last4 {patient.rut_last4 || "n/a"}</div>
                  </td>
                  <td className="px-3 py-2">{fmt(patient.document_count)}</td>
                  <td className="px-3 py-2">{fmt(patient.assertion_count)}</td>
                  <td className="px-3 py-2 text-xs">{patient.first_document_date || "s/f"} → {patient.last_document_date || "s/f"}</td>
                  <td className="px-3 py-2">
                    <Badge tone={patient.missing_date_count ? "warn" : "ok"}>{fmt(patient.missing_date_count)}</Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <EmptyState title="Sin pacientes" detail="No hay pacientes para este filtro o la API no está disponible." />
        )}
      </Card>
    </div>
  );
}

