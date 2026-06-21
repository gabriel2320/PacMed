import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";
import { Sidebar } from "@/components/sidebar";

export const metadata: Metadata = {
  title: "PacMed",
  description: "Dashboard clinico local PacMed",
  icons: [{ rel: "icon", url: "/pacmed-icon.svg" }]
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="es">
      <body>
        <Sidebar />
        <main className="min-h-screen overflow-x-hidden lg:pl-64">
          <div className="border-b border-border bg-white px-4 py-3 lg:px-8">
            <div className="w-[calc(100vw-2rem)] break-words text-xs font-medium leading-5 text-danger lg:w-auto">
              PHI visible: uso local medico. No exponga esta interfaz en red publica.
            </div>
          </div>
          <div className="px-4 py-6 lg:px-8">{children}</div>
        </main>
      </body>
    </html>
  );
}
