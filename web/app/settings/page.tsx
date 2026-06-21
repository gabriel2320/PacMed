import { apiBase, publicApiBase, apiGet, type HealthStatus } from "@/lib/api";
import { Badge, Card, CardTitle } from "@/components/ui";

export default async function SettingsPage() {
  const health = await apiGet<HealthStatus>("/health", { api: "ok", database: false, ollama: false, ollama_model: "desconocido" });

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold">Configuración</h1>
        <p className="mt-1 text-sm text-slate-600">Parámetros de conexión local y límites operativos.</p>
      </header>
      <section className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardTitle>Conexiones</CardTitle>
          <dl className="mt-4 space-y-3 text-sm">
            <Row label="API interna" value={apiBase} />
            <Row label="API navegador" value={publicApiBase} />
            <Row label="Ollama modelo" value={health.ollama_model} />
          </dl>
        </Card>
        <Card>
          <CardTitle>Estado</CardTitle>
          <div className="mt-4 flex gap-2">
            <Badge tone={health.database ? "ok" : "danger"}>PostgreSQL {health.database ? "OK" : "fallo"}</Badge>
            <Badge tone={health.ollama ? "ok" : "warn"}>Ollama {health.ollama ? "OK" : "opcional"}</Badge>
          </div>
          <p className="mt-4 text-sm text-slate-600">
            El dashboard muestra PHI completa porque está diseñado para uso médico local. Mantén los puertos enlazados a 127.0.0.1.
          </p>
        </Card>
      </section>
    </div>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between gap-4 border-b border-border pb-2">
      <dt className="text-slate-500">{label}</dt>
      <dd className="text-right font-medium">{value}</dd>
    </div>
  );
}

