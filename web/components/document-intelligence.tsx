"use client";

import { useMemo, useState } from "react";
import { Braces, FileHeart, RefreshCw, Sparkles } from "lucide-react";
import {
  publicApiBase,
  type ClinicalCase,
  type DocumentClinicalProfile,
  type DocumentDetail,
  type DocumentFhirExport
} from "@/lib/api";
import { Badge, Card, CardTitle, EmptyState } from "@/components/ui";
import { fmt, shortHash } from "@/lib/utils";
import { cn } from "@/lib/utils";

type TabKey = "texto" | "ficha" | "timeline" | "facts" | "json";

export function DocumentIntelligence({
  doc,
  profile
}: {
  doc: DocumentDetail;
  profile: DocumentClinicalProfile | null;
}) {
  const [tab, setTab] = useState<TabKey>(profile?.profile_status === "not_enriched" ? "texto" : "ficha");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [caseId, setCaseId] = useState("");
  const [fhir, setFhir] = useState<DocumentFhirExport | null>(null);
  const patient = asRecord(profile?.profile_json.patient);
  const episode = asRecord(profile?.profile_json.episode);
  const domains = asDomainMap(profile?.profile_json.domains);
  const facts = profile?.facts || [];
  const timeline = useMemo(() => documentTimeline(episode, facts), [episode, facts]);
  const isEnriched = profile && profile.profile_status !== "not_enriched";

  async function enrich() {
    setBusy(true);
    setMessage("Enriqueciendo documento con reglas locales...");
    const response = await fetch(`${publicApiBase}/documents/${doc.file_id}/enrich`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ use_ai: false, refresh: true })
    });
    const data = await response.json();
    setBusy(false);
    if (response.ok) {
      setMessage(`Ficha actualizada: ${data.facts?.length || 0} facts`);
      window.location.reload();
    } else {
      setMessage(data.detail || "No se pudo enriquecer");
    }
  }

  async function createCase(includeReconstruction: boolean) {
    setBusy(true);
    setMessage(includeReconstruction ? "Creando caso y buscando mas datos..." : "Agregando documento al caso...");
    const response = await fetch(`${publicApiBase}/clinical-cases/from-document`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        file_id: doc.file_id,
        case_id: Number(caseId || 0) || null,
        include_patient_reconstruction: includeReconstruction,
        limit: 250
      })
    });
    const data = (await response.json()) as ClinicalCase & { detail?: string };
    setBusy(false);
    if (response.ok) {
      setMessage(`Caso listo #${data.id}`);
      window.location.href = `/cases/${data.id}`;
    } else {
      setMessage(data.detail || "No se pudo crear/agregar al caso");
    }
  }

  async function loadFhir() {
    setBusy(true);
    setMessage("Generando FHIR desde ficha...");
    const response = await fetch(`${publicApiBase}/exports/fhir/document/${doc.file_id}`, { method: "POST" });
    const data = await response.json();
    setBusy(false);
    if (response.ok) {
      setFhir(data as DocumentFhirExport);
      setTab("json");
      setMessage("FHIR generado bajo demanda");
    } else {
      setMessage(data.detail || "No se pudo exportar FHIR");
    }
  }

  return (
    <section className="grid gap-4 xl:grid-cols-[380px_1fr]">
      <div className="space-y-4">
        <Card>
          <div className="flex items-start justify-between gap-3">
            <div>
              <CardTitle>Documento inteligente</CardTitle>
              <p className="mt-2 text-sm text-slate-600">PHI completa local con ficha clínica computable.</p>
            </div>
            <Badge tone={isEnriched ? "ok" : "warn"}>{profile?.profile_status || "sin perfil"}</Badge>
          </div>
          <dl className="mt-4 space-y-2 text-sm">
            <InfoRow label="Hash" value={shortHash(doc.sha256)} />
            <InfoRow label="Estado" value={doc.status} />
            <InfoRow label="Categoria" value={doc.doc_category || "n/a"} />
            <InfoRow label="Tipo" value={String(episode.document_kind || doc.doc_kind || "n/a")} />
            <InfoRow label="Caracteres" value={fmt(doc.extracted_chars)} />
            <InfoRow label="Paginas" value={String(doc.page_count || "n/a")} />
            <InfoRow label="Paciente" value={profile?.patient_id ? `#${profile.patient_id}` : "sin vinculo"} />
            <InfoRow label="RUT paciente" value={String(patient.rut_norm || "no detectado")} />
          </dl>
          <div className="mt-4 flex flex-wrap gap-2">
            <Badge tone="danger">PHI visible</Badge>
            {profile?.quality_flags.map((flag) => <Badge key={flag} tone="warn">{flag}</Badge>)}
          </div>
        </Card>

        <Card>
          <CardTitle>Acciones</CardTitle>
          <div className="mt-4 grid gap-2">
            <button
              className="inline-flex h-9 items-center justify-center gap-2 rounded bg-primary px-3 text-sm font-semibold text-white disabled:opacity-50"
              disabled={busy || !doc.text}
              onClick={() => void enrich()}
              type="button"
            >
              <RefreshCw className="h-4 w-4" />
              Enriquecer ficha
            </button>
            <button
              className="inline-flex h-9 items-center justify-center gap-2 rounded border border-border bg-white px-3 text-sm font-semibold text-slate-700 hover:bg-muted disabled:opacity-50"
              disabled={busy || !doc.text}
              onClick={() => void createCase(true)}
              type="button"
            >
              <FileHeart className="h-4 w-4" />
              Crear caso desde documento
            </button>
            <div className="grid gap-2 sm:grid-cols-[1fr_auto]">
              <input
                className="h-9 rounded border border-border px-3 text-sm"
                onChange={(event) => setCaseId(event.target.value)}
                placeholder="case_id existente"
                value={caseId}
              />
              <button
                className="inline-flex h-9 items-center justify-center gap-2 rounded border border-border bg-white px-3 text-sm font-semibold text-slate-700 hover:bg-muted disabled:opacity-50"
                disabled={busy || !caseId}
                onClick={() => void createCase(false)}
                type="button"
              >
                <Sparkles className="h-4 w-4" />
                Agregar
              </button>
            </div>
            <button
              className="inline-flex h-9 items-center justify-center gap-2 rounded border border-border bg-white px-3 text-sm font-semibold text-slate-700 hover:bg-muted disabled:opacity-50"
              disabled={busy || !doc.text}
              onClick={() => void loadFhir()}
              type="button"
            >
              <Braces className="h-4 w-4" />
              FHIR / JSON
            </button>
          </div>
          {message ? <div className="mt-3 rounded bg-slate-50 px-3 py-2 text-xs text-slate-600">{message}</div> : null}
        </Card>

        <Card>
          <CardTitle>Paciente y episodio</CardTitle>
          <dl className="mt-4 space-y-2 text-sm">
            <InfoRow label="Nombre" value={String(patient.name || "n/a")} />
            <InfoRow label="Genero" value={String(patient.gender || "n/a")} />
            <InfoRow label="Edad" value={String(patient.age || "n/a")} />
            <InfoRow label="Ingreso" value={String(episode.admission_date || "n/a")} />
            <InfoRow label="Egreso" value={String(episode.discharge_date || "n/a")} />
            <InfoRow label="Hospital" value={String(episode.origin_hospital || "n/a")} />
            <InfoRow label="Servicio" value={String(episode.treating_service || "n/a")} />
          </dl>
          {Array.isArray(patient.clinician_ruts) && patient.clinician_ruts.length ? (
            <div className="mt-3 text-xs text-slate-500">RUT medico detectado: {patient.clinician_ruts.join(", ")}</div>
          ) : null}
        </Card>
      </div>

      <Card className="min-h-[76vh] p-0">
        <div className="flex flex-wrap gap-1 border-b border-border bg-slate-50 p-2">
          {[
            ["texto", "Texto"],
            ["ficha", "Ficha"],
            ["timeline", "Timeline"],
            ["facts", "Facts"],
            ["json", "FHIR/JSON"]
          ].map(([key, label]) => (
            <button
              className={cn(
                "h-9 rounded px-3 text-sm font-semibold",
                tab === key ? "bg-white text-slate-950 shadow-sm" : "text-slate-600 hover:bg-white"
              )}
              key={key}
              onClick={() => setTab(key as TabKey)}
              type="button"
            >
              {label}
            </button>
          ))}
        </div>
        <div className="p-4">
          {tab === "texto" ? <TextTab doc={doc} /> : null}
          {tab === "ficha" ? <ProfileTab domains={domains} facts={facts} isEnriched={Boolean(isEnriched)} /> : null}
          {tab === "timeline" ? <TimelineTab timeline={timeline} /> : null}
          {tab === "facts" ? <FactsTab facts={facts} /> : null}
          {tab === "json" ? <JsonTab fhir={fhir} profile={profile} /> : null}
        </div>
      </Card>
    </section>
  );
}

function TextTab({ doc }: { doc: DocumentDetail }) {
  return (
    <pre className="max-h-[72vh] overflow-auto whitespace-pre-wrap rounded bg-slate-950 p-4 text-xs leading-5 text-slate-100">
      {doc.text || "Sin texto guardado."}
    </pre>
  );
}

function ProfileTab({
  domains,
  facts,
  isEnriched
}: {
  domains: Record<string, Array<Record<string, unknown>>>;
  facts: Array<Record<string, unknown>>;
  isEnriched: boolean;
}) {
  if (!isEnriched) {
    return <EmptyState title="Ficha no generada" detail="Pulsa Enriquecer ficha para segmentar el documento y extraer hechos clinicos." />;
  }
  const visibleDomains = Object.entries(domains).filter(([, items]) => items.length);
  return (
    <div className="grid gap-3 lg:grid-cols-2">
      {visibleDomains.length ? visibleDomains.map(([domain, items]) => (
        <div className="rounded border border-border p-3" key={domain}>
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-semibold">{domainLabel(domain)}</h3>
            <Badge>{items.length}</Badge>
          </div>
          <div className="mt-3 space-y-2">
            {items.slice(0, 12).map((fact, index) => (
              <EvidenceFact fact={fact} key={`${domain}-${index}`} />
            ))}
          </div>
        </div>
      )) : <EmptyState title="Sin facts" detail="No se detectaron hechos clinicos estructurados en este documento." />}
      <div className="rounded border border-border p-3">
        <div className="text-sm font-semibold">Resumen computable</div>
        <div className="mt-2 text-3xl font-semibold">{facts.length}</div>
        <div className="text-xs text-slate-500">facts con evidencia textual desde este documento</div>
      </div>
    </div>
  );
}

function TimelineTab({ timeline }: { timeline: Array<Record<string, string>> }) {
  return (
    <div className="space-y-3">
      {timeline.length ? timeline.map((item, index) => (
        <div className="rounded border border-border p-3 text-sm" key={`${item.date}-${index}`}>
          <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
            <Badge>{item.kind}</Badge>
            <span>{item.date}</span>
          </div>
          <div className="mt-2">{item.text}</div>
        </div>
      )) : <EmptyState title="Sin timeline local" detail="Este perfil aun no tiene fechas o hechos suficientes para una secuencia temporal." />}
    </div>
  );
}

function FactsTab({ facts }: { facts: Array<Record<string, unknown>> }) {
  return (
    <div className="overflow-x-auto">
      {facts.length ? (
        <table className="w-full min-w-[900px] text-left text-sm">
          <thead className="border-b border-border bg-slate-50 text-xs uppercase text-slate-500">
            <tr>
              <th className="px-3 py-2">Tipo</th>
              <th className="px-3 py-2">Valor</th>
              <th className="px-3 py-2">Seccion</th>
              <th className="px-3 py-2">Confianza</th>
              <th className="px-3 py-2">Evidencia</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {facts.map((fact, index) => (
              <tr key={`${String(fact.fact_type)}-${index}`}>
                <td className="px-3 py-2"><Badge>{String(fact.fact_type || "fact")}</Badge></td>
                <td className="px-3 py-2 font-medium">{String(fact.text_value || "")}</td>
                <td className="px-3 py-2 text-slate-600">{String(fact.section_title || fact.section_type || "n/a")}</td>
                <td className="px-3 py-2 text-slate-600">{confidenceLabel(fact.confidence)}</td>
                <td className="px-3 py-2 text-xs text-slate-500">{String(fact.evidence_text || "").slice(0, 220)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : <EmptyState title="Sin facts" detail="Enriquece el documento para poblar esta tabla." />}
    </div>
  );
}

function JsonTab({ fhir, profile }: { fhir: DocumentFhirExport | null; profile: DocumentClinicalProfile | null }) {
  const data = fhir?.bundle || profile?.profile_json || {};
  return (
    <pre className="max-h-[72vh] overflow-auto whitespace-pre-wrap rounded bg-slate-950 p-4 text-xs leading-5 text-slate-100">
      {JSON.stringify(data, null, 2)}
    </pre>
  );
}

function EvidenceFact({ fact }: { fact: Record<string, unknown> }) {
  return (
    <div className="rounded bg-slate-50 p-2 text-sm">
      <div className="font-medium">{String(fact.text_value || "")}</div>
      <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
        <span>{String(fact.section_title || fact.section_type || "sin seccion")}</span>
        <span>{confidenceLabel(fact.confidence)}</span>
        {fact.char_start != null ? <span>offset {String(fact.char_start)}</span> : null}
      </div>
      {fact.evidence_text ? <div className="mt-1 text-xs text-slate-600">"{String(fact.evidence_text).slice(0, 220)}"</div> : null}
    </div>
  );
}

function InfoRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between gap-4 border-b border-border pb-2">
      <dt className="text-slate-500">{label}</dt>
      <dd className="min-w-0 break-words text-right font-medium">{value}</dd>
    </div>
  );
}

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value) ? (value as Record<string, unknown>) : {};
}

function asDomainMap(value: unknown): Record<string, Array<Record<string, unknown>>> {
  if (!value || typeof value !== "object" || Array.isArray(value)) return {};
  const output: Record<string, Array<Record<string, unknown>>> = {};
  for (const [key, items] of Object.entries(value as Record<string, unknown>)) {
    output[key] = Array.isArray(items) ? items.filter((item) => item && typeof item === "object").map((item) => item as Record<string, unknown>) : [];
  }
  return output;
}

function documentTimeline(episode: Record<string, unknown>, facts: Array<Record<string, unknown>>) {
  const rows: Array<Record<string, string>> = [];
  if (episode.admission_date) rows.push({ date: String(episode.admission_date), kind: "ingreso", text: "Fecha de ingreso del episodio" });
  if (episode.discharge_date) rows.push({ date: String(episode.discharge_date), kind: "egreso", text: "Fecha de egreso/alta del episodio" });
  for (const fact of facts.slice(0, 20)) {
    if (fact.fact_type === "procedure" || fact.fact_type === "observation" || fact.fact_type === "diagnosis") {
      rows.push({
        date: String(episode.document_date || episode.discharge_date || episode.admission_date || "sin fecha"),
        kind: String(fact.fact_type),
        text: String(fact.text_value || "")
      });
    }
  }
  return rows;
}

function domainLabel(value: string) {
  const labels: Record<string, string> = {
    diagnoses: "Diagnosticos",
    history: "Antecedentes / historia",
    medications: "Medicamentos",
    observations: "Examenes / observaciones",
    procedures: "Procedimientos",
    care_plan: "Indicaciones / plan",
    warnings: "Signos de alarma",
    follow_up: "Controles"
  };
  return labels[value] || value;
}

function confidenceLabel(value: unknown) {
  const number = Number(value || 0);
  return Number.isFinite(number) ? `${Math.round(number * 100)}%` : "n/a";
}
