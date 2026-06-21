import Link from "next/link";
import { Bot, GitBranch, RotateCcw, ShieldCheck } from "lucide-react";
import {
  apiGet,
  type AgentAction,
  type AgentRecommendation,
  type AgentTask,
  type HealthStatus,
  type QualitySummary
} from "@/lib/api";
import { fmt, pct } from "@/lib/utils";
import { AgentCommandPanel } from "@/components/agent-actions";
import { Badge, Card, CardTitle, EmptyState, Metric } from "@/components/ui";

export default async function AgentPage() {
  const health = await apiGet<HealthStatus>("/health", { api: "ok", database: false, ollama: false, ollama_model: "desconocido" });
  const quality = await apiGet<QualitySummary>("/quality", emptyQuality());
  const recommendations = await apiGet<AgentRecommendation[]>("/agent/recommendations", []);
  const tasks = await apiGet<AgentTask[]>("/agent/tasks?limit=8", []);
  const actions = await apiGet<AgentAction[]>("/agent/actions?limit=8", []);

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Agente IA local</h1>
          <p className="mt-1 text-sm text-slate-600">
            Orquesta auditorias, pasadas IA, OCR gobernado, reparaciones, wiki e indices sin tocar la ingesta rapida.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Badge tone={health.ollama ? "ok" : "warn"}>Ollama {health.ollama ? "OK" : "opcional"}</Badge>
          <Badge tone="neutral">{health.ollama_model}</Badge>
        </div>
      </header>

      <section className="grid gap-3 md:grid-cols-4">
        <Metric label="Documentos" value={fmt(quality.total_files)} detail={`${fmt(quality.extracted_files)} extraidos`} />
        <Metric label="Pacientes" value={fmt(quality.patients_with_docs)} detail={`${pct(quality.coverage_patient_pct)} trazado`} />
        <Metric label="Timeline" value={fmt(quality.timeline_events)} detail={`${pct(quality.coverage_date_pct)} con fecha`} />
        <Metric label="Literatura" value={fmt(quality.literature_chunks)} detail={`${pct(quality.translated_literature_pct)} traducida`} />
      </section>

      <section className="grid gap-4 xl:grid-cols-[1fr_360px]">
        <Card>
          <div className="flex items-center gap-2">
            <Bot className="h-5 w-5 text-primary" />
            <CardTitle>Comando del agente</CardTitle>
          </div>
          <div className="mt-4">
            <AgentCommandPanel />
          </div>
        </Card>

        <Card>
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-5 w-5 text-emerald-700" />
            <CardTitle>Guardrails</CardTitle>
          </div>
          <div className="mt-4 space-y-3 text-sm text-slate-700">
            <div className="rounded border border-border p-3">Pasada 1: rapida, sin OCR y sin IA en ruta critica.</div>
            <div className="rounded border border-border p-3">Pasada 2: IA solo por alcance, lote o subcarpeta seleccionada.</div>
            <div className="rounded border border-border p-3">Pasada 3: OCR requiere confirmacion explicita y queda auditado.</div>
            <div className="rounded border border-border p-3">Correcciones automaticas guardan antes/despues y rollback cuando aplica.</div>
          </div>
        </Card>
      </section>

      <section className="grid gap-4 xl:grid-cols-[420px_1fr]">
        <Card>
          <CardTitle>Recomendaciones</CardTitle>
          <div className="mt-4 space-y-3">
            {recommendations.length ? (
              recommendations.map((item) => (
                <div className="rounded border border-border p-3" key={`${item.task_type}-${item.title}`}>
                  <div className="flex items-center justify-between gap-2">
                    <div className="text-sm font-semibold">{item.title}</div>
                    <Badge tone={item.priority === "high" ? "danger" : item.priority === "medium" ? "warn" : "neutral"}>{item.priority}</Badge>
                  </div>
                  <div className="mt-1 text-xs text-slate-600">{item.detail}</div>
                  <div className="mt-2 text-xs text-slate-500">Tarea: {item.task_type}</div>
                </div>
              ))
            ) : (
              <EmptyState title="Sin recomendaciones" detail="La API local no devolvio recomendaciones accionables." />
            )}
          </div>
        </Card>

        <Card>
          <div className="flex items-center gap-2">
            <GitBranch className="h-5 w-5 text-primary" />
            <CardTitle>Flujo por pasadas</CardTitle>
          </div>
          <div className="mt-5 grid gap-3 md:grid-cols-3">
            <FlowStep title="1. Ingesta rapida" detail="Hash, deduplicacion, texto legible, RUT, fechas, tipo y assertions simples." tone="ok" />
            <FlowStep title="2. IA selectiva" detail="Ollama analiza solo candidatos elegidos por SQL, lote o subcarpeta." tone="warn" />
            <FlowStep title="3. OCR opcional" detail="Solo documentos ilegibles o seleccionados con confirmacion explicita." tone="neutral" />
          </div>
        </Card>
      </section>

      <section className="grid gap-4 xl:grid-cols-2">
        <Card className="p-0">
          <div className="border-b border-border px-4 py-3">
            <CardTitle>Tareas recientes</CardTitle>
          </div>
          {tasks.length ? (
            <div className="divide-y divide-border">
              {tasks.map((task) => (
                <article className="p-4" key={task.id}>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <div className="font-semibold">#{task.id} {task.title}</div>
                      <div className="text-xs text-slate-500">{task.task_type} · {task.phase || "sin fase"}</div>
                    </div>
                    <Badge tone={task.status === "completed" ? "ok" : task.status === "failed" ? "danger" : "warn"}>{task.status}</Badge>
                  </div>
                  {task.steps.length ? (
                    <div className="mt-3 grid gap-2 md:grid-cols-2">
                      {task.steps.slice(-4).map((step) => (
                        <div className="rounded border border-border p-2 text-xs" key={step.id}>
                          <div className="font-semibold">{step.step_index}. {step.tool_name}</div>
                          <div className="mt-1 text-slate-600">{step.message || step.status}</div>
                        </div>
                      ))}
                    </div>
                  ) : null}
                  {typeof task.result.job_id === "number" ? (
                    <Link className="mt-3 inline-block text-xs font-semibold text-primary" href={`/ingesta`}>
                      Job #{String(task.result.job_id)} delegado
                    </Link>
                  ) : null}
                </article>
              ))}
            </div>
          ) : (
            <div className="p-4">
              <EmptyState title="Sin tareas recientes" detail="Crea una auditoria o una pasada selectiva desde el comando del agente." />
            </div>
          )}
        </Card>

        <Card className="p-0">
          <div className="flex items-center gap-2 border-b border-border px-4 py-3">
            <RotateCcw className="h-4 w-4 text-primary" />
            <CardTitle>Acciones auditables</CardTitle>
          </div>
          {actions.length ? (
            <div className="divide-y divide-border">
              {actions.map((action) => (
                <article className="grid gap-2 p-4 text-sm md:grid-cols-[1fr_120px]" key={action.id}>
                  <div>
                    <div className="font-semibold">{action.description}</div>
                    <div className="mt-1 text-xs text-slate-500">
                      {action.action_type} · {action.target_type} {action.target_id || ""}
                    </div>
                  </div>
                  <Badge tone={Object.keys(action.rollback_payload || {}).length ? "ok" : "neutral"}>
                    {Object.keys(action.rollback_payload || {}).length ? "rollback" : "sin rollback"}
                  </Badge>
                </article>
              ))}
            </div>
          ) : (
            <div className="p-4">
              <EmptyState title="Sin acciones" detail="Las correcciones y jobs iniciados por el agente apareceran aqui." />
            </div>
          )}
        </Card>
      </section>
    </div>
  );
}

function FlowStep({ title, detail, tone }: { title: string; detail: string; tone: "ok" | "warn" | "neutral" }) {
  return (
    <div className="rounded border border-border p-4">
      <Badge tone={tone}>{title}</Badge>
      <div className="mt-3 text-sm text-slate-700">{detail}</div>
    </div>
  );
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
