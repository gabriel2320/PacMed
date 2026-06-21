import Link from "next/link";
import { apiGet, type DocumentClinicalProfile, type DocumentDetail } from "@/lib/api";
import { DocumentIntelligence } from "@/components/document-intelligence";
import { EmptyState } from "@/components/ui";

export default async function DocumentPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const [doc, profile] = await Promise.all([
    apiGet<DocumentDetail | null>(`/documents/${id}`, null),
    apiGet<DocumentClinicalProfile | null>(`/documents/${id}/clinical-profile`, null)
  ]);

  if (!doc) {
    return <EmptyState title="Documento no disponible" detail="No existe o la API local no esta disponible." />;
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Documento #{doc.file_id}</h1>
          <p className="mt-1 text-sm text-slate-600">Ficha clinica reconstruible con PHI real desde PostgreSQL local.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link className="rounded border border-border bg-white px-3 py-2 text-sm font-semibold text-slate-700 hover:bg-muted" href="/cases">
            Casos
          </Link>
          <Link className="rounded bg-primary px-3 py-2 text-sm font-semibold text-white" href="/patients">
            Pacientes
          </Link>
        </div>
      </header>
      <DocumentIntelligence doc={doc} profile={profile} />
    </div>
  );
}
