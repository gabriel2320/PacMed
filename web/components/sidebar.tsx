import Link from "next/link";
import {
  Database,
  FileText,
  Gauge,
  Home,
  Settings,
  Stethoscope,
  Users,
} from "lucide-react";

const nav = [
  { href: "/", label: "Inicio", icon: Home },
  { href: "/patients", label: "Pacientes", icon: Users },
  { href: "/cases", label: "Casos", icon: Stethoscope },
  { href: "/quality", label: "Auditoria", icon: Gauge },
  { href: "/ingesta", label: "Ingesta rapida", icon: Database },
  { href: "/settings", label: "Configuracion", icon: Settings }
];

export function Sidebar() {
  return (
    <aside className="fixed inset-y-0 left-0 z-10 hidden w-64 border-r border-border bg-white lg:block">
      <div className="flex h-16 items-center gap-3 border-b border-border px-5">
        <div className="flex h-9 w-9 items-center justify-center rounded bg-primary text-white">
          <FileText className="h-5 w-5" />
        </div>
        <div>
          <div className="text-base font-semibold">PacMed</div>
          <div className="text-xs text-slate-500">Nucleo clinico local</div>
        </div>
      </div>
      <nav className="space-y-1 px-3 py-4">
        {nav.map((item) => {
          const Icon = item.icon;
          return (
            <Link
              key={item.href}
              href={item.href}
              className="flex items-center gap-3 rounded px-3 py-2 text-sm font-medium text-slate-700 hover:bg-muted hover:text-slate-950"
            >
              <Icon className="h-4 w-4" />
              {item.label}
            </Link>
          );
        })}
      </nav>
      <div className="absolute bottom-0 border-t border-border p-4 text-xs leading-5 text-slate-500">
        PHI visible en entorno local. API y web deben permanecer enlazadas a localhost.
      </div>
    </aside>
  );
}
