# PacMed

PacMed es una aplicacion local para minar miles de documentos medicos con prioridad en velocidad.

La interfaz principal nueva es un dashboard web local:

- Frontend: Next.js + Tailwind + componentes estilo shadcn/ui.
- Backend: FastAPI + Pydantic + SQLAlchemy.
- Base: PostgreSQL.
- IA: Ollama local opcional, solo bajo accion explicita.

El MVP hace:

1. Recorre una carpeta local y evita reprocesar archivos ya vistos.
2. Extrae texto de archivos legibles.
3. Omite PDFs no legibles sin OCR.
4. Detecta y valida RUT/RUN chileno para enlazar individuos en PostgreSQL.
5. Extrae assertions clinicas simples, trazables y rapidas.
6. Exporta datos para ficha medica electronica y datasets desidentificados.
7. Repara datos ya extraidos: fechas clinicas, tipos documentales, temporales Office y chunks de literatura.

## Instalacion

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -U pip
python -m pip install -e .
```

Tambien puedes abrir la interfaz visual desde el entorno local:

```powershell
pacmed-gui
```

O con el lanzador:

```powershell
.\PacMed GUI.cmd
```

Dashboard web local:

```powershell
docker compose up -d --build
```

Luego abre:

```text
http://127.0.0.1:13000
```

API/OpenAPI:

```text
http://127.0.0.1:18000/docs
```

App local Tauri:

```powershell
.\PacMed Dashboard.cmd
```

El lanzador levanta PostgreSQL/API/web con Docker, espera que respondan en
`127.0.0.1` y abre la ventana nativa PacMed. Si ya existe el ejecutable Tauri
compilado, lo usa; si no, cae a modo desarrollo con `npm.cmd run tauri:dev`.

Para escanear una carpeta desde Docker, monta la carpeta como `/data`:

```powershell
$env:PACMED_INPUT_DIR = "D:\CarpetaMedica"
docker compose up -d --build
```

Para levantar PostgreSQL local con Docker:

```powershell
docker compose up -d
```

PacMed usa por defecto:

```text
postgresql://pacmed:pacmed@127.0.0.1:15432/pacmed
```

Inicializa la base:

```powershell
pacmed init-db
```

Procesa una carpeta:

```powershell
pacmed scan "D:\CarpetaMedica" --workers 8
```

## Salidas Clinicas

La tabla `clinical_assertions` guarda hechos clinicos rapidos:

```text
diagnosis
history
medication
observation
allergy
procedure
care_plan
```

Cada assertion conserva:

```text
patient_id
file_id
assertion_type
text_value
source_span
source_start / source_end
confidence
negated
temporality
```

Esto permite alimentar una ficha medica electronica sin volver a parsear documentos, y tambien crear datasets para entrenamiento o evaluacion.

## Exportacion

FHIR-lite en NDJSON:

```powershell
pacmed export-fhir .\out\fhir.ndjson
```

Por defecto no incluye RUT en claro. Para un entorno local controlado:

```powershell
pacmed export-fhir .\out\fhir.ndjson --include-rut
```

Dataset desidentificado para LLM/evaluacion:

```powershell
pacmed export-dataset .\out\clinical_dataset.jsonl
```

Con evidencia desidentificada:

```powershell
pacmed export-dataset .\out\clinical_dataset.jsonl --include-evidence
```

Reporte agregado de calidad, sin mostrar PHI ni rutas:

```powershell
pacmed quality-report
```

Optimiza la base ya barrida sin releer PDFs/DOCX:

```powershell
pacmed repair-db
```

Para recalcular tambien las assertions clinicas con las reglas nuevas:

```powershell
pacmed repair-db --refresh-assertions
```

## Registros y Entregas de Turno

PacMed puede importar planillas clinicas locales con PHI para usarlas como
trazadores de pacientes, episodios, camas, diagnosticos y origen/destino. Para
archivos `.xlsx/.xlsm` accesibles dentro del contenedor API:

```text
POST /registry/import-spreadsheet
```

Si la planilla esta en un drive virtual de Windows/Google Drive que Docker ve
como carpeta vacia, la interfaz puede leer el archivo localmente y enviarlo por
contenido al API local:

```text
POST /registry/import-spreadsheet-content
```

Las filas quedan en `patient_registry_rows`, enlazadas a `persons` por RUT
normalizado/hash cuando existe. No se modifica la planilla original.

Las entregas de turno PDF ya extraidas se pueden convertir a filas procesables
sin OCR ni IA:

```text
POST /handovers/convert-document
POST /handovers/convert-batch
GET  /handovers/rows
POST /exports/handover-rows
```

El resultado queda en `handover_rows` con `file_id`, cama, paciente, RUT,
fecha, unidad, diagnostico, evolucion, pendientes, tratamiento y confianza. La
exportacion crea un `.xlsx` auditable en `out/` y sanitiza caracteres de control
de PDFs sin alterar el texto fuente guardado.

## Decisiones de velocidad

- No hay OCR. Si un PDF no tiene texto extraible suficiente, queda como `skipped_unreadable_pdf`.
- Ollama esta apagado por defecto. Se usa solo si se activa explicitamente.
- El RUT/RUN se detecta por patron, se normaliza y se valida con modulo 11.
- Los hechos clinicos salen por regex y encabezados, sin LLM en la ruta critica.
- El texto extraido se corta por limite configurable para evitar saturar memoria.
- La traduccion con Ollama tiene limite de chunks y caracteres por chunk.
- PostgreSQL guarda texto completo, clasificacion, enlaces a personas, assertions y chunks de literatura.
- Los documentos grandes se procesan por partes para literatura.
- Los archivos temporales de Office (`~$...docx`) se ignoran en el scanner y se pueden marcar como omitidos con `repair-db`.
- `document_date` se extrae desde el texto ya guardado para crear linea de tiempo clinica.

## Uso de los datos

La vista `clinical_timeline` combina paciente, documento, fecha y assertion clinica. Sirve como base rapida para:

- timeline por paciente;
- busqueda de problemas, farmacos, examenes y planes;
- exportacion hacia ficha medica electronica;
- cohortes clinicas y revision de calidad.

Para entrenamiento o evaluacion de LLM, usa `export-dataset`; incluye fecha documental cuando existe y aplica desidentificacion basica de RUT, correo, telefono y fichas/folios. Antes de sacar datos del entorno local, sigue siendo necesaria una revision de desidentificacion de nombres propios y contexto sensible.

## Dashboard Clinico

El dashboard web incluye:

- Inicio con KPIs de archivos, pacientes, timeline, assertions y literatura.
- Ingesta con barrido rapido sin OCR y progreso por job.
- Barrido profundo IA con Ollama local por lotes limitados para entender mejor documentos clinicos complejos.
- Pacientes con busqueda por RUT/hash/last4 o texto clinico.
- Detalle de paciente con timeline y acceso al documento fuente completo.
- Casos clinicos curados desde documentos, assertions y notas manuales.
- Wiki clinica separada por origen, alimentada desde literatura.
- Calidad con cobertura de fecha, paciente, assertions, fallos y acciones de reparacion.
- Curacion de documentos problematicos para corregir paciente, fecha, tipo y categoria sin reprocesar archivos.
- Configuracion con estado API/PostgreSQL/Ollama.

La interfaz muestra PHI completa porque esta pensada para uso medico local. Docker enlaza web/API/PostgreSQL a `127.0.0.1`.

## App Local Tauri

Tauri se usa como shell nativo ligero para PacMed. No reemplaza PostgreSQL,
FastAPI ni el motor de ingesta: abre el dashboard local y mantiene el stack
clinico separado para que la mineria de documentos siga siendo rapida.

Artefactos generados:

```text
web\src-tauri\target\release\pacmed_desktop.exe
web\src-tauri\target\release\bundle\msi\PacMed_0.3.0_x64_es-ES.msi
web\src-tauri\target\release\bundle\nsis\PacMed_0.3.0_x64-setup.exe
```

Reconstruir app e instaladores:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\package_tauri_windows.ps1
```

Recrear iconos PacMed/PacMac:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\generate_tauri_icons.ps1
```

Reparar el acceso directo:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\create_desktop_shortcut.ps1
```

## API

Endpoints principales:

```text
GET  /health
GET  /quality
GET  /curation/summary
GET  /curation/documents
PATCH /curation/documents/{file_id}
POST /registry/import-spreadsheet
POST /registry/import-spreadsheet-content
GET  /registry/rows
GET  /registry/summary
POST /handovers/convert-document
POST /handovers/convert-batch
GET  /handovers/rows
POST /jobs/scan
POST /jobs/repair
POST /jobs/deep-scan
GET  /patients
GET  /patients/{patient_id}/timeline
GET  /documents/{file_id}
GET  /assertions
GET  /ai-insights
GET  /clinical-cases
POST /clinical-cases
POST /clinical-cases/{id}/items
POST /clinical-cases/{id}/summarize
GET  /wiki/search
POST /wiki/rebuild
POST /exports/fhir
POST /exports/handover-rows
POST /exports/dataset
```

`/clinical-cases/{id}/summarize` usa Ollama solo cuando el medico lo ejecuta y solo con fuentes seleccionadas dentro del caso.

## Curacion de Datos

La vista `Calidad y curacion` prioriza documentos accionables:

- documentos clinicos sin paciente;
- documentos clinicos sin fecha;
- tipos documentales dudosos;
- documentos sin assertions;
- assertions marcadas para revision;
- fallos reales de extraccion.

Cada fila permite corregir categoria, tipo documental, fecha, ID de paciente y nota de curacion. Los cambios se guardan en PostgreSQL y sincronizan `clinical_documents`, `source_files` y las assertions del archivo cuando se cambia el paciente.

## Barrido Profundo IA

El barrido profundo usa Ollama local solo bajo accion explicita. No reemplaza el barrido rapido ni usa OCR. Procesa lotes acotados de documentos ya extraidos y guarda sugerencias trazables en `document_ai_insights`:

- categoria y tipo documental sugeridos;
- fecha documental sugerida;
- resumen clinico breve en espanol;
- problemas, medicamentos, examenes, procedimientos, planes y alertas;
- modelo, version de prompt, timestamp, confianza y caracteres usados.

Por defecto no aplica cambios clinicos automaticamente. Si se activa `apply_suggestions`, solo aplica fecha/tipo/categoria cuando la confianza es alta y el dato actual esta vacio o dudoso. El paciente no se cambia por IA: eso sigue siendo trazado por RUT/reglas y curacion manual.

Desde la interfaz:

```text
Ingesta y procesamiento -> Barrido profundo IA
```

## Interfaz Windows

La GUI permite:

- Elegir carpeta de entrada.
- Levantar PostgreSQL con Docker.
- Inicializar base.
- Escanear con limites de workers, tamano de archivo y tamano de texto.
- Ver avance con barra por fases: calculo de hashes y procesamiento de archivos nuevos.
- Activar o desactivar guardado de texto crudo.
- Activar traduccion con Ollama con limites de chunks/caracteres.
- Exportar FHIR-lite y dataset desidentificado.
- Ver reporte agregado de calidad.
- Optimizar datos ya extraidos sin repetir barrido.
- Crear acceso directo en el escritorio.
- Desbloquear la interfaz si una tarea externa falla o queda colgada.

Ejecutable empaquetado:

```text
dist\PacMed\PacMed.exe
```

Acceso directo creado:

```text
%USERPROFILE%\OneDrive\Escritorio\PacMed.lnk
```

## Empaquetado Windows

Para reconstruir el ejecutable:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\package_windows.ps1 -Clean
```

Para crear o reparar el acceso directo:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\create_desktop_shortcut.ps1
```

## Variables de entorno

Copia `.env.example` si quieres dejar configuracion persistente.

```text
DATABASE_URL=postgresql://pacmed:pacmed@127.0.0.1:15432/pacmed
PACMED_RUT_HASH_SECRET=cambia-esto
PACMED_STORE_PLAIN_RUT=false
OLLAMA_URL=http://localhost:11434
OLLAMA_MODEL=llama3.2
```

## Comandos

```powershell
pacmed init-db
pacmed scan "D:\CarpetaMedica" --workers 8
pacmed scan "D:\CarpetaMedica" --workers 12 --no-raw-text
pacmed scan "D:\CarpetaMedica" --workers 6 --max-file-mb 500 --max-text-chars 2000000
pacmed scan "D:\CarpetaMedica" --translate-literature --ollama-model llama3.2
pacmed validate-rut "12.345.678-5"
pacmed export-fhir .\out\fhir.ndjson
pacmed export-dataset .\out\clinical_dataset.jsonl
pacmed quality-report
pacmed repair-db
pacmed repair-db --refresh-assertions
```

## Seguridad

PacMed trabaja con datos personales y datos de salud. Debe ejecutarse localmente, con disco cifrado, acceso restringido y respaldos protegidos. Los logs no imprimen texto clinico completo ni RUTs completos.

Por defecto no se guarda `rut_norm` en claro; se conserva `rut_hash` para enlazar documentos sin exponer el RUT completo. Para uso medico local donde se requiera trazabilidad por RUT visible, define explicitamente:

```powershell
$env:PACMED_STORE_PLAIN_RUT = "true"
```

Para entrenamiento de LLM, usa `export-dataset`: no exporta RUT en claro y reemplaza patrones tipo RUT, correo, telefono y fichas/folios en los campos de texto. La desidentificacion de nombres propios todavia debe revisarse antes de liberar datos fuera del entorno local.
