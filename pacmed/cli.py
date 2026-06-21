from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import argparse
import sys

from .config import AppConfig, ExtractionConfig
from .db import Database
from .exporters import export_deidentified_dataset, export_fhir_ndjson
from .pipeline import PipelineOptions, ScanSummary, hash_file, process_file, scan_files
from .quality import build_quality_report
from .rut import mask_rut, normalize_rut


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "init-db":
            cmd_init_db(args)
        elif args.command == "scan":
            cmd_scan(args)
        elif args.command == "validate-rut":
            cmd_validate_rut(args)
        elif args.command == "export-fhir":
            cmd_export_fhir(args)
        elif args.command == "export-dataset":
            cmd_export_dataset(args)
        elif args.command == "quality-report":
            cmd_quality_report(args)
        elif args.command == "repair-db":
            cmd_repair_db(args)
        else:
            parser.print_help()
    except KeyboardInterrupt:
        print("\nInterrumpido.", file=sys.stderr)
        raise SystemExit(130)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pacmed", description="Mineria local rapida de documentos medicos.")
    sub = parser.add_subparsers(dest="command")

    init_db = sub.add_parser("init-db", help="Crea o actualiza el esquema PostgreSQL.")
    init_db.add_argument("--database-url", default=None)

    scan = sub.add_parser("scan", help="Procesa una carpeta local.")
    scan.add_argument("folder", type=Path)
    scan.add_argument("--database-url", default=None)
    scan.add_argument("--workers", type=int, default=8)
    scan.add_argument("--force", action="store_true", help="Reprocesa aunque el hash ya exista.")
    scan.add_argument("--no-raw-text", action="store_true", help="No guarda texto completo en raw_texts.")
    scan.add_argument("--translate-literature", action="store_true", help="Traduce chunks de literatura con Ollama.")
    scan.add_argument("--ollama-model", default=None)
    scan.add_argument("--pdf-min-chars", type=int, default=200)
    scan.add_argument("--pdf-sample-min-chars", type=int, default=80)
    scan.add_argument("--max-file-mb", type=int, default=500)
    scan.add_argument("--max-text-chars", type=int, default=2_000_000)
    scan.add_argument("--ai-max-chunks", type=int, default=20)
    scan.add_argument("--ai-max-chars-per-chunk", type=int, default=4000)

    validate = sub.add_parser("validate-rut", help="Normaliza y valida un RUT/RUN chileno.")
    validate.add_argument("rut")

    export_fhir = sub.add_parser("export-fhir", help="Exporta recursos FHIR-lite en NDJSON.")
    export_fhir.add_argument("output", type=Path)
    export_fhir.add_argument("--database-url", default=None)
    export_fhir.add_argument("--include-rut", action="store_true", help="Incluye RUT en claro si existe.")

    export_dataset = sub.add_parser("export-dataset", help="Exporta assertions desidentificadas en JSONL.")
    export_dataset.add_argument("output", type=Path)
    export_dataset.add_argument("--database-url", default=None)
    export_dataset.add_argument("--include-evidence", action="store_true", help="Incluye source_span desidentificado.")

    quality = sub.add_parser("quality-report", help="Muestra metricas agregadas de calidad sin PHI.")
    quality.add_argument("--database-url", default=None)

    repair = sub.add_parser("repair-db", help="Mejora datos ya extraidos sin rebarrer archivos.")
    repair.add_argument("--database-url", default=None)
    repair.add_argument("--skip-temp", action="store_true", help="No marca temporales de Office como omitidos.")
    repair.add_argument("--skip-dates", action="store_true", help="No recalcula document_date desde raw_texts.")
    repair.add_argument("--skip-kinds", action="store_true", help="No reclasifica tipos clinicos 'otro'.")
    repair.add_argument("--skip-literature", action="store_true", help="No reconstruye chunks de literatura.")
    repair.add_argument(
        "--refresh-assertions",
        action="store_true",
        help="Recalcula assertions clinicas; tarda mas, pero aplica reglas nuevas a documentos ya guardados.",
    )

    return parser


def cmd_init_db(args: argparse.Namespace) -> None:
    app_config = AppConfig.from_env()
    database_url = args.database_url or app_config.database_url
    db = Database(database_url)
    db.init_schema()
    print("Esquema PostgreSQL listo.")


def cmd_scan(args: argparse.Namespace) -> None:
    folder = args.folder.resolve()
    if not folder.exists() or not folder.is_dir():
        raise SystemExit(f"Carpeta no encontrada: {folder}")

    app_config = AppConfig.from_env()
    if args.database_url:
        app_config = AppConfig(
            database_url=args.database_url,
            rut_hash_secret=app_config.rut_hash_secret,
            store_plain_rut=app_config.store_plain_rut,
            ollama_url=app_config.ollama_url,
            ollama_model=app_config.ollama_model,
        )
    db = Database(app_config.database_url)
    db.init_schema()

    extraction = ExtractionConfig(
        pdf_min_chars=args.pdf_min_chars,
        pdf_sample_min_chars=args.pdf_sample_min_chars,
        max_file_mb=args.max_file_mb,
        max_text_chars=args.max_text_chars,
    )
    options = PipelineOptions(
        root=folder,
        workers=max(1, args.workers),
        force=args.force,
        keep_raw_text=not args.no_raw_text,
        translate_literature=args.translate_literature,
        ollama_model=args.ollama_model,
        ai_max_chunks=max(0, args.ai_max_chunks),
        ai_max_chars_per_chunk=max(500, args.ai_max_chars_per_chunk),
        extraction=extraction,
    )

    files = scan_files(folder)
    summary = ScanSummary(total=len(files))
    print(f"Archivos soportados encontrados: {summary.total}")
    if not files:
        return

    existing_hashes = set() if options.force else db.existing_hashes()

    with ThreadPoolExecutor(max_workers=options.workers) as executor:
        futures = {}
        for path in files:
            sha256 = hash_file(path)
            if not options.force:
                if sha256 in existing_hashes:
                    summary.skipped_existing += 1
                    continue
            futures[executor.submit(process_file, path, app_config, options, sha256)] = path

        with db.connect() as conn:
            for index, future in enumerate(as_completed(futures), start=1):
                path = futures[future]
                try:
                    processed = future.result()
                    db.save_processed_file_in_connection(conn, processed, keep_raw_text=options.keep_raw_text)
                    conn.commit()
                    update_summary(summary, processed)
                    summary.saved += 1
                except Exception as exc:
                    conn.rollback()
                    summary.failed += 1
                    print(f"[failed] {path}: {exc}", file=sys.stderr)
                if index % 25 == 0:
                    print_status(summary, done=index, queued=len(futures))

    print_status(summary, done=len(futures), queued=len(futures))


def update_summary(summary: ScanSummary, processed) -> None:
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


def print_status(summary: ScanSummary, done: int, queued: int) -> None:
    print(
        "Progreso "
        f"{done}/{queued} | guardados={summary.saved} | existentes={summary.skipped_existing} | "
        f"clinicos={summary.clinical} | literatura={summary.literature} | "
        f"pdf_omitidos={summary.skipped_unreadable_pdf} | fallidos={summary.failed}"
    )


def cmd_validate_rut(args: argparse.Namespace) -> None:
    normalized = normalize_rut(args.rut)
    if not normalized:
        raise SystemExit("RUT invalido.")
    print(f"RUT valido: {normalized} ({mask_rut(normalized)})")


def cmd_export_fhir(args: argparse.Namespace) -> None:
    app_config = AppConfig.from_env()
    db = Database(args.database_url or app_config.database_url)
    count = export_fhir_ndjson(db, args.output.resolve(), include_rut=args.include_rut)
    print(f"Export FHIR-lite listo: {count} recursos -> {args.output}")


def cmd_export_dataset(args: argparse.Namespace) -> None:
    app_config = AppConfig.from_env()
    db = Database(args.database_url or app_config.database_url)
    count = export_deidentified_dataset(db, args.output.resolve(), include_evidence=args.include_evidence)
    print(f"Dataset desidentificado listo: {count} registros -> {args.output}")


def cmd_quality_report(args: argparse.Namespace) -> None:
    app_config = AppConfig.from_env()
    db = Database(args.database_url or app_config.database_url)
    db.init_schema()
    print(build_quality_report(db))


def cmd_repair_db(args: argparse.Namespace) -> None:
    app_config = AppConfig.from_env()
    db = Database(args.database_url or app_config.database_url)
    db.init_schema()
    if not args.skip_temp:
        print(f"Temporales omitidos: {db.mark_temporary_files_skipped()}")
    if not args.skip_dates:
        result = db.backfill_clinical_document_dates()
        print(f"Fechas clinicas: revisados={result['scanned']} actualizados={result['updated']}")
    if not args.skip_kinds:
        result = db.backfill_clinical_kinds()
        print(f"Tipos clinicos: revisados={result['scanned']} actualizados={result['updated']}")
    if not args.skip_literature:
        result = db.rebuild_literature_chunks()
        print(f"Literatura: archivos={result['files']} chunks={result['chunks']}")
    if args.refresh_assertions:
        result = db.refresh_clinical_structures()
        print(f"Assertions recalculadas: documentos={result['scanned']} assertions={result['assertions']}")
    print()
    print(build_quality_report(db))


if __name__ == "__main__":
    main()
