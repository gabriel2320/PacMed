from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
from pathlib import Path
import argparse
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .config import AppConfig, ExtractionConfig
from .db import Database
from .exporters import export_deidentified_dataset, export_fhir_ndjson
from .pipeline import PipelineOptions, ScanSummary, hash_file, process_file, scan_files
from .quality import build_quality_report


class PacMedApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("PacMed")
        self.geometry("980x720")
        self.minsize(860, 620)

        app_config = AppConfig.from_env()
        self.events: queue.Queue[tuple[str, object]] = queue.Queue()
        self.busy = False

        self.folder_var = tk.StringVar(value=str(Path.cwd() / "examples"))
        self.db_url_var = tk.StringVar(value=app_config.database_url)
        self.workers_var = tk.IntVar(value=min(8, max(2, (os.cpu_count() or 4) // 2)))
        self.max_file_mb_var = tk.IntVar(value=500)
        self.max_text_mb_var = tk.IntVar(value=2)
        self.pdf_min_chars_var = tk.IntVar(value=200)
        self.pdf_sample_min_chars_var = tk.IntVar(value=80)
        self.keep_raw_text_var = tk.BooleanVar(value=True)
        self.translate_literature_var = tk.BooleanVar(value=False)
        self.ai_max_chunks_var = tk.IntVar(value=20)
        self.ai_max_chars_var = tk.IntVar(value=4000)
        self.ollama_model_var = tk.StringVar(value=app_config.ollama_model)
        self.progress_value_var = tk.DoubleVar(value=0.0)
        self.progress_text_var = tk.StringVar(value="Sin tarea activa")

        self._build()
        self.after(150, self._drain_events)

    def _build(self) -> None:
        root = ttk.Frame(self, padding=12)
        root.pack(fill=tk.BOTH, expand=True)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(4, weight=1)

        title = ttk.Label(root, text="PacMed", font=("Segoe UI", 18, "bold"))
        title.grid(row=0, column=0, sticky="w")

        db_frame = ttk.LabelFrame(root, text="Base de datos")
        db_frame.grid(row=1, column=0, sticky="ew", pady=(10, 8))
        db_frame.columnconfigure(1, weight=1)
        ttk.Label(db_frame, text="DATABASE_URL").grid(row=0, column=0, sticky="w", padx=8, pady=8)
        ttk.Entry(db_frame, textvariable=self.db_url_var).grid(row=0, column=1, sticky="ew", padx=8, pady=8)
        self._button(db_frame, "Iniciar DB", self._init_db).grid(row=0, column=2, padx=4, pady=8)
        self._button(db_frame, "Docker up", self._docker_up).grid(row=0, column=3, padx=8, pady=8)

        folder_frame = ttk.LabelFrame(root, text="Ingesta")
        folder_frame.grid(row=2, column=0, sticky="ew", pady=8)
        folder_frame.columnconfigure(1, weight=1)
        ttk.Label(folder_frame, text="Carpeta").grid(row=0, column=0, sticky="w", padx=8, pady=8)
        ttk.Entry(folder_frame, textvariable=self.folder_var).grid(row=0, column=1, sticky="ew", padx=8, pady=8)
        self._button(folder_frame, "Elegir", self._choose_folder).grid(row=0, column=2, padx=4, pady=8)
        self._button(folder_frame, "Escanear", self._scan).grid(row=0, column=3, padx=8, pady=8)

        limits = ttk.LabelFrame(root, text="Limites")
        limits.grid(row=3, column=0, sticky="ew", pady=8)
        for col in range(8):
            limits.columnconfigure(col, weight=1)

        self._spin(limits, "Workers", self.workers_var, 1, 32, 0, 0)
        self._spin(limits, "Max archivo MB", self.max_file_mb_var, 1, 5000, 0, 2)
        self._spin(limits, "Max texto MB", self.max_text_mb_var, 1, 200, 0, 4)
        self._spin(limits, "PDF min chars", self.pdf_min_chars_var, 0, 10000, 0, 6)
        self._spin(limits, "PDF muestra", self.pdf_sample_min_chars_var, 0, 10000, 1, 0)
        self._spin(limits, "IA chunks", self.ai_max_chunks_var, 0, 1000, 1, 2)
        self._spin(limits, "IA chars/chunk", self.ai_max_chars_var, 500, 20000, 1, 4)

        ttk.Checkbutton(limits, text="Guardar texto crudo", variable=self.keep_raw_text_var).grid(
            row=1, column=6, sticky="w", padx=8, pady=6
        )
        ttk.Checkbutton(limits, text="Traducir literatura con Ollama", variable=self.translate_literature_var).grid(
            row=2, column=0, columnspan=2, sticky="w", padx=8, pady=6
        )
        ttk.Label(limits, text="Modelo").grid(row=2, column=2, sticky="e", padx=8, pady=6)
        ttk.Entry(limits, textvariable=self.ollama_model_var, width=18).grid(
            row=2, column=3, columnspan=2, sticky="ew", padx=8, pady=6
        )

        actions = ttk.Frame(root)
        actions.grid(row=4, column=0, sticky="nsew", pady=(8, 0))
        actions.columnconfigure(0, weight=1)
        actions.rowconfigure(2, weight=1)

        button_bar = ttk.Frame(actions)
        button_bar.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self._button(button_bar, "Export FHIR", self._export_fhir).pack(side=tk.LEFT, padx=(0, 8))
        self._button(button_bar, "Export dataset", self._export_dataset).pack(side=tk.LEFT, padx=(0, 8))
        self._button(button_bar, "Calidad", self._quality_report).pack(side=tk.LEFT, padx=(0, 8))
        self._button(button_bar, "Optimizar base", self._repair_db).pack(side=tk.LEFT, padx=(0, 8))
        self._button(button_bar, "Acceso escritorio", self._desktop_shortcut).pack(side=tk.LEFT, padx=(0, 8))
        self._button(button_bar, "Abrir salida", self._open_out).pack(side=tk.LEFT, padx=(0, 8))
        self._button(button_bar, "Desbloquear", self._manual_unlock).pack(side=tk.LEFT, padx=(0, 8))

        progress_frame = ttk.Frame(actions)
        progress_frame.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        progress_frame.columnconfigure(0, weight=1)
        self.progress_bar = ttk.Progressbar(
            progress_frame,
            orient=tk.HORIZONTAL,
            mode="determinate",
            maximum=100,
            variable=self.progress_value_var,
        )
        self.progress_bar.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        ttk.Label(progress_frame, textvariable=self.progress_text_var, width=42).grid(row=0, column=1, sticky="e")

        self.log_text = tk.Text(actions, height=18, wrap="word", font=("Consolas", 10))
        self.log_text.grid(row=2, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(actions, orient=tk.VERTICAL, command=self.log_text.yview)
        scroll.grid(row=2, column=1, sticky="ns")
        self.log_text.configure(yscrollcommand=scroll.set)
        self._log("Listo. Recomendado: workers moderados, texto maximo bajo, Ollama apagado para primera pasada.")

    def _button(self, parent: tk.Widget, text: str, command) -> ttk.Button:
        button = ttk.Button(parent, text=text, command=command)
        return button

    def _spin(self, parent: tk.Widget, label: str, var: tk.IntVar, start: int, end: int, row: int, col: int) -> None:
        ttk.Label(parent, text=label).grid(row=row, column=col, sticky="e", padx=8, pady=6)
        ttk.Spinbox(parent, from_=start, to=end, textvariable=var, width=8).grid(
            row=row, column=col + 1, sticky="w", padx=8, pady=6
        )

    def _choose_folder(self) -> None:
        folder = filedialog.askdirectory(initialdir=self.folder_var.get() or str(Path.cwd()))
        if folder:
            self.folder_var.set(folder)

    def _init_db(self) -> None:
        def job() -> None:
            db = Database(self.db_url_var.get().strip())
            db.init_schema()
            self._emit("Esquema PostgreSQL listo.")

        self._run_background("Inicializando base...", job)

    def _docker_up(self) -> None:
        def job() -> None:
            existing = subprocess.run(
                [
                    "docker",
                    "ps",
                    "-a",
                    "--filter",
                    "name=^/pacmed-postgres$",
                    "--format",
                    "{{.Status}}",
                ],
                text=True,
                capture_output=True,
                check=False,
                timeout=30,
            )
            if existing.returncode == 0 and existing.stdout.strip():
                start = subprocess.run(
                    ["docker", "start", "pacmed-postgres"],
                    text=True,
                    capture_output=True,
                    check=False,
                    timeout=30,
                )
                if start.returncode != 0:
                    raise RuntimeError(start.stderr.strip() or "No se pudo iniciar pacmed-postgres")
                self._emit("Contenedor pacmed-postgres reutilizado/iniciado.")
                return

            compose_file = _resource_path("docker-compose.yml")
            proc = subprocess.run(
                ["docker", "compose", "-f", str(compose_file), "up", "-d"],
                cwd=compose_file.parent,
                text=True,
                capture_output=True,
                check=False,
                timeout=180,
            )
            if proc.stdout.strip():
                self._emit(proc.stdout.strip())
            if proc.stderr.strip():
                self._emit(proc.stderr.strip())
            if proc.returncode != 0:
                raise RuntimeError(f"docker compose fallo con codigo {proc.returncode}")
            self._emit("PostgreSQL Docker iniciado.")

        self._run_background("Levantando Docker...", job)

    def _scan(self) -> None:
        folder = Path(self.folder_var.get()).expanduser().resolve()
        if not folder.exists() or not folder.is_dir():
            messagebox.showerror("PacMed", f"Carpeta no encontrada:\n{folder}")
            return

        def job() -> None:
            app_config = replace(AppConfig.from_env(), database_url=self.db_url_var.get().strip())
            db = Database(app_config.database_url)
            db.init_schema()
            extraction = ExtractionConfig(
                pdf_min_chars=self.pdf_min_chars_var.get(),
                pdf_sample_min_chars=self.pdf_sample_min_chars_var.get(),
                max_file_mb=self.max_file_mb_var.get(),
                max_text_chars=self.max_text_mb_var.get() * 1024 * 1024,
            )
            options = PipelineOptions(
                root=folder,
                workers=max(1, self.workers_var.get()),
                keep_raw_text=self.keep_raw_text_var.get(),
                translate_literature=self.translate_literature_var.get(),
                ollama_model=self.ollama_model_var.get().strip() or app_config.ollama_model,
                ai_max_chunks=max(0, self.ai_max_chunks_var.get()),
                ai_max_chars_per_chunk=max(500, self.ai_max_chars_var.get()),
                extraction=extraction,
            )
            summary = _run_scan(db, app_config, options, self._emit, self._emit_progress)
            self._emit_progress(summary.total, summary.total, "Escaneo terminado")
            self._emit(
                "Terminado: "
                f"guardados={summary.saved}, existentes={summary.skipped_existing}, "
                f"clinicos={summary.clinical}, literatura={summary.literature}, "
                f"pdf omitidos={summary.skipped_unreadable_pdf}, fallidos={summary.failed}"
            )

        self._run_background("Escaneando carpeta...", job)

    def _export_fhir(self) -> None:
        output = filedialog.asksaveasfilename(
            defaultextension=".ndjson",
            filetypes=[("NDJSON", "*.ndjson"), ("JSONL", "*.jsonl"), ("Todos", "*.*")],
            initialfile="fhir.ndjson",
            initialdir=str(Path.cwd() / "out"),
        )
        if not output:
            return

        def job() -> None:
            db = Database(self.db_url_var.get().strip())
            count = export_fhir_ndjson(db, Path(output), include_rut=False)
            self._emit(f"Export FHIR-lite listo: {count} recursos -> {output}")

        self._run_background("Exportando FHIR...", job)

    def _export_dataset(self) -> None:
        output = filedialog.asksaveasfilename(
            defaultextension=".jsonl",
            filetypes=[("JSONL", "*.jsonl"), ("Todos", "*.*")],
            initialfile="clinical_dataset.jsonl",
            initialdir=str(Path.cwd() / "out"),
        )
        if not output:
            return

        def job() -> None:
            db = Database(self.db_url_var.get().strip())
            count = export_deidentified_dataset(db, Path(output), include_evidence=True)
            self._emit(f"Dataset desidentificado listo: {count} registros -> {output}")

        self._run_background("Exportando dataset...", job)

    def _quality_report(self) -> None:
        def job() -> None:
            db = Database(self.db_url_var.get().strip())
            db.init_schema()
            self._emit(build_quality_report(db))

        self._run_background("Calculando calidad...", job)

    def _repair_db(self) -> None:
        def job() -> None:
            db = Database(self.db_url_var.get().strip())
            db.init_schema()
            self._emit_progress(0, 5, "Marcando temporales")
            temp_count = db.mark_temporary_files_skipped()
            self._emit(f"Temporales omitidos: {temp_count}")

            self._emit_progress(1, 5, "Extrayendo fechas")
            dates = db.backfill_clinical_document_dates()
            self._emit(f"Fechas clinicas: revisados={dates['scanned']} actualizados={dates['updated']}")

            self._emit_progress(2, 5, "Reclasificando tipos")
            kinds = db.backfill_clinical_kinds()
            self._emit(f"Tipos clinicos: revisados={kinds['scanned']} actualizados={kinds['updated']}")

            self._emit_progress(3, 5, "Reconstruyendo literatura")
            literature = db.rebuild_literature_chunks()
            self._emit(f"Literatura: archivos={literature['files']} chunks={literature['chunks']}")

            self._emit_progress(4, 5, "Generando reporte")
            self._emit(build_quality_report(db))
            self._emit_progress(5, 5, "Optimizacion terminada")

        self._run_background("Optimizando base...", job)

    def _desktop_shortcut(self) -> None:
        def job() -> None:
            script = _resource_path("scripts/create_desktop_shortcut.ps1")
            proc = subprocess.run(
                ["powershell", "-ExecutionPolicy", "Bypass", "-File", str(script)],
                cwd=_app_dir(),
                text=True,
                capture_output=True,
                check=False,
                timeout=60,
            )
            if proc.stdout.strip():
                self._emit(proc.stdout.strip())
            if proc.stderr.strip():
                self._emit(proc.stderr.strip())
            if proc.returncode != 0:
                raise RuntimeError(f"No se pudo crear acceso directo: codigo {proc.returncode}")

        self._run_background("Creando acceso directo...", job)

    def _open_out(self) -> None:
        out = Path.cwd() / "out"
        out.mkdir(exist_ok=True)
        os.startfile(out)  # type: ignore[attr-defined]

    def _manual_unlock(self) -> None:
        self.busy = False
        self._set_progress(0, 100, "Desbloqueado manualmente")
        self._log("Interfaz desbloqueada manualmente. Si una tarea externa sigue ejecutandose, espera o reinicia PacMed.")

    def _run_background(self, title: str, job) -> None:
        if self.busy:
            messagebox.showinfo("PacMed", "Hay una tarea en curso.")
            return
        self.busy = True
        self._log(title)
        self._set_progress(0, 100, title)

        def wrapper() -> None:
            try:
                job()
                self.events.put(("done", "Listo."))
            except Exception as exc:
                self.events.put(("error", str(exc)))

        threading.Thread(target=wrapper, daemon=True).start()

    def _emit(self, message: str) -> None:
        self.events.put(("log", message))

    def _emit_progress(self, current: int, total: int, message: str) -> None:
        self.events.put(("progress", {"current": current, "total": total, "message": message}))

    def _drain_events(self) -> None:
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "log":
                    self._log(str(payload))
                elif kind == "progress":
                    data = payload if isinstance(payload, dict) else {}
                    self._set_progress(
                        int(data.get("current", 0)),
                        int(data.get("total", 100)),
                        str(data.get("message", "")),
                    )
                elif kind == "done":
                    self.busy = False
                    self._set_progress(100, 100, str(payload))
                    self._log(str(payload))
                elif kind == "error":
                    self.busy = False
                    self.progress_text_var.set("Error")
                    self._log(f"ERROR: {payload}")
                    messagebox.showerror("PacMed", str(payload))
        except queue.Empty:
            pass
        except Exception as exc:
            self.busy = False
            self.progress_text_var.set("Error interno - desbloqueado")
            self._log(f"ERROR INTERNO GUI: {exc}")
            try:
                messagebox.showerror("PacMed", f"Error interno de interfaz:\n{exc}")
            except Exception:
                pass
        finally:
            self.after(150, self._drain_events)

    def _set_progress(self, current: int, total: int, message: str) -> None:
        if total <= 0:
            percent = 100.0 if current > 0 else 0.0
            label = message or "Sin archivos"
        else:
            current = max(0, min(current, total))
            percent = (current / total) * 100
            label = f"{message} ({current}/{total}, {percent:.0f}%)" if message else f"{current}/{total} ({percent:.0f}%)"
        self.progress_value_var.set(percent)
        self.progress_text_var.set(label)

    def _log(self, message: str) -> None:
        self.log_text.insert(tk.END, message.rstrip() + "\n")
        self.log_text.see(tk.END)


def _run_scan(db: Database, app_config: AppConfig, options: PipelineOptions, log, progress=None) -> ScanSummary:
    files = scan_files(options.root)
    summary = ScanSummary(total=len(files))
    log(f"Archivos soportados encontrados: {summary.total}")
    _progress(progress, 0, summary.total, "Archivos encontrados")
    if not files:
        _progress(progress, 0, 0, "Sin archivos soportados")
        return summary

    existing_hashes = db.existing_hashes()
    futures = {}
    with ThreadPoolExecutor(max_workers=options.workers) as executor:
        for scan_index, path in enumerate(files, start=1):
            sha256 = hash_file(path)
            if sha256 in existing_hashes:
                summary.skipped_existing += 1
            else:
                futures[executor.submit(process_file, path, app_config, options, sha256)] = path
            if scan_index % 25 == 0 or scan_index == len(files):
                _progress(progress, scan_index, summary.total, "Calculando hashes")

        if not futures:
            _progress(progress, 1, 1, "Sin archivos nuevos")
            log(_status(summary, done=0, queued=0))
            return summary

        _progress(progress, 0, len(futures), "Procesando archivos nuevos")

        with db.connect() as conn:
            for index, future in enumerate(as_completed(futures), start=1):
                path = futures[future]
                try:
                    processed = future.result()
                    db.save_processed_file_in_connection(conn, processed, keep_raw_text=options.keep_raw_text)
                    conn.commit()
                    _update_summary(summary, processed)
                    summary.saved += 1
                except Exception as exc:
                    conn.rollback()
                    summary.failed += 1
                    log(f"[failed] {path}: {exc}")
                _progress(progress, index, len(futures), "Procesando archivos nuevos")
                if index % 10 == 0:
                    log(_status(summary, done=index, queued=len(futures)))
    log(_status(summary, done=len(futures), queued=len(futures)))
    _progress(progress, summary.total, summary.total, "Escaneo terminado")
    return summary


def _progress(progress, current: int, total: int, message: str) -> None:
    if progress is not None:
        progress(current, total, message)


def _update_summary(summary: ScanSummary, processed) -> None:
    status = processed.extraction.status
    if status == "skipped_unreadable_pdf":
        summary.skipped_unreadable_pdf += 1
    elif status == "skipped_unsupported":
        summary.skipped_unsupported += 1
    elif status.startswith("failed"):
        summary.failed += 1

    if processed.classification:
        if processed.classification.category == "clinical":
            summary.clinical += 1
        elif processed.classification.category == "literature":
            summary.literature += 1
        else:
            summary.unknown += 1
    else:
        summary.unknown += 1


def _status(summary: ScanSummary, done: int, queued: int) -> str:
    return (
        f"Progreso {done}/{queued} | guardados={summary.saved} | existentes={summary.skipped_existing} | "
        f"clinicos={summary.clinical} | literatura={summary.literature} | "
        f"pdf_omitidos={summary.skipped_unreadable_pdf} | fallidos={summary.failed}"
    )


def _app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path.cwd()


def _resource_path(relative_path: str) -> Path:
    candidates = [
        Path(getattr(sys, "_MEIPASS", _app_dir())) / relative_path,
        _app_dir() / relative_path,
        Path.cwd() / relative_path,
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="PacMed GUI")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    if args.self_test:
        print("pacmed gui ok")
        return
    app = PacMedApp()
    app.mainloop()


if __name__ == "__main__":
    main()
