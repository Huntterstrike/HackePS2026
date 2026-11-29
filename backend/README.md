# Backend · Rodi Vision

API en FastAPI que conecta el front (Gaizka), el worker de neumáticos (Eric) y la inspección 360° (Josep). Responsable: Arnau.

Implementa el **contrato v2** de [`docs/CONTRATO.md`](../docs/CONTRATO.md): el técnico se identifica (NFC o PIN), abre una inspección con solo la matrícula, sube dos fotos por rueda (flanco y banda) y el vídeo, revisa y confirma. Todo se guarda en Supabase (proyecto **HackEPS26**).

| Parte | Estado |
| --- | --- |
| Técnicos (NFC/PIN) | Funciona contra la tabla `technicians`, con los datos de la tarjeta técnica. Auth0 pendiente |
| Inspección por matrícula | Funciona. Marca, modelo e histórico salen de Supabase. Lista de las de hoy |
| Análisis de neumáticos | Dos fotos por rueda → un trabajo en la cola. Probado con el worker falso; falta el worker real de Eric |
| Vídeo 360° | Mock de `ai/vehicle360` (un daño de ejemplo al momento). Propuesta de integración en el contrato |
| Informe público | Funciona (`/r/{token}`), con resumen y recomendación por eje. PDF pendiente |
| Envío por n8n | Correo + Telegram. Backend listo (webhook + callback por canal). Workflow creado en n8n Cloud y en [`infra/n8n/`](../infra/n8n/README.md); faltan credenciales y activarlo |

**Estado de Supabase:** la base de datos funciona, con tablas, cola, bucket y datos de prueba. El backend solo la usa si tienes un `.env` con la service key (ver [Variables de entorno](#variables-de-entorno)); sin él, todo responde `503 supabase_not_configured` salvo `/health`.

## Estructura

```
backend/
├── main.py              # App FastAPI: errores JSON, /health y routers
├── requirements.txt
├── app/
│   ├── config.py        # Lee .env de la raíz del repo
│   ├── db.py            # Cliente de Supabase con la service key
│   ├── common.py        # fail(), db(), normalize_plate()
│   ├── rules.py         # Semáforo de profundidad y resumen del informe (recomendación por eje)
│   ├── auth.py          # /auth/nfc y /auth/pin
│   ├── inspections.py   # Contrato v2: inspección por matrícula, fotos, vídeo, revisión, informe
│   ├── delivery.py      # Envío del informe por n8n: webhook de salida y callback
│   └── tyres.py         # Subir fotos, crear trabajos de la cola, /tyres/scans
└── tools/
    └── walkaround_worker.py
supabase/
├── migrations/
│   ├── 01_tyres_schema.sql            # vehicles, tyre_readings, tyre_jobs, bucket, funciones de la cola
│   ├── 02_tyres_secure_functions.sql  # Fija search_path en las funciones (aviso de seguridad)
│   ├── 03_tyres_grants.sql            # Permisos de service_role (sin esto: "permission denied")
│   ├── 04_inspections_v2.sql          # inspections, technicians, vehicle_history, tyre_jobs.inspection_id
│   ├── 05_report_delivery.sql         # Contacto del cliente (vehicles.owner_*) e inspections.delivery
│   ├── 06_two_photos_and_technician_card.sql  # inspection_photos, tyre_jobs.tread_image_path, tarjeta técnica
│   ├── 07_hardening_and_indexes.sql   # Sin permisos para anon/authenticated e índices
│   ├── 08_caliper_country_registration.sql  # País, umbral del cliente, evidencias del pie de rey y alta de técnicos
│   ├── 09_telegram_delivery.sql       # vehicles.owner_telegram_chat_id
│   ├── 10_tyre_code_ignores_dot.sql   # matches compara la medida sin el DOT
│   ├── 11_vehicle_owner_dni.sql       # DNI/NIE del cliente al dar de alta una matrícula nueva
│   ├── 12_vehicle_color_year.sql      # Color y año del coche
│   ├── 17_workshops.sql               # Centros (Lleida, Tarragona): cuenta de Auth0, técnicos e inspecciones por centro
│   └── 18_staff_names.sql             # Nombres de recepción sin «(recepción)» (el rol ya se enseña aparte)
└── seed.sql             # Coches, códigos, cliente, técnico tec_1 e histórico (idempotente)
infra/n8n/
├── rodi-report.workflow.json  # Workflow importable: webhook → correo → callback
└── README.md                  # Puesta en marcha con n8n Cloud y túnel
```

## Arranque

Desde la **raíz del repositorio** (los imports son `backend.app...` y `ai...`):

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --port 8000
```

Y en otra terminal, para que las fotos se analicen (worker real de Eric, ver [`ai/tyres/README.md`](../ai/tyres/README.md)):

```powershell
.venv\Scripts\python.exe -m pip install -r ai/tyres/requirements.txt
.venv\Scripts\python.exe -m ai.tyres.worker
```

- Documentación interactiva: [localhost:8000/docs](http://localhost:8000/docs).
- Comprobación rápida: `GET http://localhost:8000/health` → `{"status": "ok"}`.
- Sin worker, las ruedas se quedan en `analysing` y la inspección nunca llega a `ready_for_review`.
- **Un solo worker para todo el equipo.** La cola de HackEPS26 es compartida: si dos personas tienen el worker encendido, se reparten los trabajos. El `fake_worker` ya no existe: si alguien tiene una copia antigua encendida, que la apague (devuelve datos simulados con `worker: "fake"`). Acordad quién lo tiene encendido.
- Tras hacer `git pull`, reinicia el backend y el worker: un backend antiguo crea un trabajo por foto en vez de uno por rueda.

### Variables de entorno

Crea un archivo `.env` en la **raíz** del repo (está en `.gitignore`, nunca se sube; los nombres están en `.env.example`):

```env
SUPABASE_URL=https://quhfcgrtgxkzyoeszsks.supabase.co
SUPABASE_SERVICE_KEY=<service_role key, pídesela a Arnau por privado>
# Opcionales
TYRE_BUCKET=tyre-images
SIGNED_URL_TTL=3600
# Envío por n8n (ver infra/n8n/README.md)
N8N_WEBHOOK_URL=https://<tu-espacio>.app.n8n.cloud/webhook/rodi-report
N8N_SECRET=<valor largo aleatorio, el mismo en la credencial de n8n>
PUBLIC_BASE_URL=https://xxxx.trycloudflare.com
```

| Variable | Para qué | Por defecto |
| --- | --- | --- |
| `SUPABASE_URL` | URL del proyecto HackEPS26 | — |
| `SUPABASE_SERVICE_KEY` | Clave `service_role` (Supabase → Project Settings → API Keys → Legacy API Keys). Salta RLS: solo backend y workers, **nunca en el front ni en el repo** | — |
| `TYRE_BUCKET` | Bucket de las fotos | `tyre-images` |
| `SIGNED_URL_TTL` | Validez en segundos de la URL de la foto en `/tyres/scans` | `3600` |
| `N8N_WEBHOOK_URL` | Production URL del webhook de n8n. Sin él, el envío queda en `send_failed` | — |
| `N8N_SECRET` | Cabecera `X-Rodi-Secret` en los dos sentidos | — |
| `PUBLIC_BASE_URL` | URL pública del front: enlace del correo y `callback_url` (con n8n Cloud, la del túnel) | `http://localhost:5173` |
| `TELEGRAM_DEFAULT_CHAT_ID` | Chat de Telegram si el cliente no tiene `owner_telegram_chat_id` (demo) | — |
| `REPORTS_BUCKET` | Bucket privado de los informes PDF | `reports` |
| `PDF_URL_TTL` | Validez en segundos de la URL firmada del PDF | `604800` (7 días) |

El front también lee el `.env` de la raíz (solo las variables `VITE_*`, para Auth0).

## Endpoints

Base `/api/v1`. Errores siempre en JSON: `{"error": {"code", "message", "retryable"}}` (`422` datos, `502` base de datos, `503` sin `.env`, `500` inesperado). Ruedas: `dd`, `di`, `td`, `ti`. La matrícula se normaliza (`1234 abc` → `1234ABC`). Detalle de cada respuesta en [`docs/CONTRATO.md`](../docs/CONTRATO.md).

### Contrato v2 (lo que usa el front)

| Método y ruta | Entrada | Salida |
| --- | --- | --- |
| `POST /auth/nfc` | `{uid}` | `200 {technician: {id, name, username, employee_id, role, workshop}}` o `401` |
| `POST /auth/pin` | `{pin}` | `200 {technician}` o `401` |
| `GET /inspections` | — | `200 [{id, plate, make, model, status, created_at, report_url}]` (las de hoy) |
| `POST /inspections` | `{plate}` + cabecera `X-Technician-Id` | `201 Inspection` |
| `GET /vehicles/{plate}/inspection` | — | `200 Inspection` (abierta o última confirmada) |
| `POST /vehicles/{plate}/tyres/{code}` | multipart `file` (JPEG/PNG/WebP) + `view` (`sidewall` \| `tread`) | `202 {photo_id}`; con las dos vistas encola el análisis |
| `POST /vehicles/{plate}/video` | multipart `file` (vídeo) | `202 {video_id}` |
| `PATCH /vehicles/{plate}/tyres/{code}` | `{depth: {inner_mm, center_mm, outer_mm}}` | `200 Tyre` |
| `PATCH /vehicles/{plate}/damages/{id}` | `{confirmed}` | `200 Damage` |
| `POST /vehicles/{plate}/confirm` | `{send: true\|false}` | `200 {public_url, pdf_url, delivery}` (idempotente; `send: true` envía por n8n) |
| `POST /vehicles/{plate}/send` | — | `202 {public_url, pdf_url, delivery}` (reenvía) |
| `GET /reports/{token}` | — | `200 {vehicle: {make, model}, summary, tyres: [{code, depth}], damages, technician: {name}}` |
| `GET /reports/{token}/pdf` | — | `302` a la URL firmada del informe PDF ([`docs/INFORME-PDF.md`](../docs/INFORME-PDF.md)) |
| `PATCH /vehicles/{plate}/inspection` | `{odometer_km?, conditions?, vehicle?}` | `200 Inspection`: datos de la entrada para el PDF |
| `POST /inspections/{id}/delivery` | Callback de n8n con `X-Rodi-Secret` | `200 delivery` |

Estado de la inspección: `draft` → `ready_for_review` (las 4 ruedas y el vídeo en `done`) → `confirmed`. Semáforo de la profundidad mínima: `< 1.6 mm` ilegal, `< 3` cambiar, `< 4` planificar, resto ok.

### Cola de neumáticos suelta (para pruebas y para Eric)

| Método y ruta | Entrada | Salida |
| --- | --- | --- |
| `POST /tyres/scans` | multipart `plate`, `position`, `file` | `202 {scan_id, status, plate, position, vehicle_found, previous_code}` |
| `GET /tyres/scans/{scan_id}` | — | `200 {scan_id, status, new_code, matches, confidence, error, image_url, ...}` |
| `GET /vehicles/{plate}/tyres` | — | `200 {vehicle, tyres: {front_left: código\|null, ...}}` o `404` |

## Base de datos (Supabase · HackEPS26)

| Objeto | Qué es |
| --- | --- |
| `vehicles` | Un coche por matrícula (`make`, `model`, contacto del cliente `owner_name/email/phone`) |
| `vehicle_history` | Visitas anteriores (`date`, `summary`) |
| `tyre_readings` | Histórico de códigos leídos por rueda |
| `tyre_jobs` | Cola de análisis (`pending` / `processing` / `done` / `failed`): `image_path` = flanco, `tread_image_path` = banda, `inspection_id` |
| `inspection_photos` | Las dos fotos (`sidewall`, `tread`) de cada rueda de una inspección |
| `inspections` | Inspección v2: estado, técnico, profundidades manuales, vídeo, daños, informe congelado y estado del envío |
| `technicians` | Técnicos con `nfc_uid`, `pin` y los datos de la tarjeta (`username`, `employee_id`, `workshop`) |
| Bucket `tyre-images` (privado) | Fotos, en `{matrícula}/{inspección}/{rueda}/{vista}-{aleatorio}.{ext}` (o `{matrícula}/scans/...`) |
| `claim_tyre_job()` / `complete_tyre_job(...)` / `fail_tyre_job(...)` | Funciones de la cola para el worker |
| Trigger `tyre_jobs_done` | Al terminar un trabajo: crea el vehículo si no existía y guarda la lectura en `tyre_readings` |

Seguridad: RLS activo sin políticas y permisos solo para `service_role` (`anon` y `authenticated` no tienen ninguno). El aviso "RLS enabled, no policy" de Supabase es intencionado.

Datos de prueba (`seed.sql`, se puede ejecutar varias veces):

| Dato | Valor |
| --- | --- |
| `1234ABC` | SEAT Ibiza, códigos en las 4 ruedas, una visita el 2026-05-12, cliente `cliente@example.com` |
| `5678DEF` | Renault Clio, códigos en las delanteras |
| Técnico | `tec_1` Gaizka (`@gaizka`, `RV-0427`, RODI Lleida) · PIN `1234` · NFC `04:60:50:b0:8f:61:80` |

Cualquier otra matrícula sirve para probar un coche nuevo (sin marca, modelo ni histórico).

Las migraciones se aplicaron en HackEPS26 por MCP, así que su historial tiene otros números de versión: no uses `supabase db push` contra ese proyecto. Para recrear el esquema en otro proyecto, pega en el SQL Editor las migraciones de `01_` a `17_` en orden y después `seed.sql`.

## Cómo os conectáis

La pieza compartida es **Supabase**, no mi portátil. Todo el que necesite datos reales usa el mismo `.env` (os paso la service key por privado, nunca por el repo ni por el chat del equipo).

```
Front (Gaizka) ──HTTP──▶ Backend (FastAPI :8000) ──▶ Supabase HackEPS26 ◀── Worker visión (Eric)
                           │        │                inspecciones, cola, fotos
                           │        └── ai/vehicle360/mock.py (Josep)
                           └── webhook ──▶ n8n Cloud ── correo + Telegram ──▶ Cliente (enlace /r/{token})
                                              └── callback por el túnel HTTPS ──▶ Backend
```

### Gaizka · frontend

El front ya habla v2 con el backend real: `npm --prefix frontend run dev` (sin `:mock`). Vite redirige `/api` a `http://127.0.0.1:8000`.

1. **Recomendado: backend y worker en tu portátil** con el mismo `.env` (ver Arranque). Ves los mismos datos que yo y no dependes de la red. Si ya hay otro worker encendido en el equipo, no arranques el tuyo.
2. **Usar mi backend por la red:** arranco con `--host 0.0.0.0` y te paso mi IP; cambias el destino del proxy en `vite.config.js` (sin subirlo).

Para probar: PIN `1234`, matrícula `1234ABC` (coche conocido con histórico) o una inventada (coche nuevo).

Pendiente en el front para el envío por n8n: confirmar con `send: true` (hoy `ReviewStep` manda `send: false`), enseñar `delivery.status` con un botón "Reenviar" (`POST /vehicles/{plate}/send`) y añadir `allowedHosts: ['.trycloudflare.com']` en `vite.config.js` para el túnel. Opcional: enseñar `tyres[].warnings` para pedir repetir una foto.

### Eric · worker de neumáticos

**No necesitas mi API.** Tu worker habla con Supabase con la service key:

1. `claim_tyre_job()` → 0 o 1 trabajo. Si no hay, espera 1–2 s.
2. Descarga `job["image_path"]` (flanco, para el código) y `job["tread_image_path"]` (banda, para la profundidad) del bucket `tyre-images`. El trabajo trae `plate`, `position` y `previous_code`. Los de `/tyres/scans` solo traen `image_path`.
3. `complete_tyre_job` con el código y, en `p_result`, `spec` (`TyreSpec.model_dump()`) y `depth` (`TreadDepth.model_dump()`); o `fail_tyre_job` con el error.

```python
from supabase import create_client
sb = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)
jobs = sb.rpc("claim_tyre_job").execute().data
if jobs:
    job = jobs[0]
    bucket = sb.storage.from_("tyre-images")
    sidewall = bucket.download(job["image_path"])                                   # bytes
    tread = bucket.download(job["tread_image_path"]) if job["tread_image_path"] else None
    spec, depth = leer_flanco(sidewall), medir_banda(tread)                          # TyreSpec, TreadDepth
    sb.rpc("complete_tyre_job", {"p_id": job["id"], "p_new_code": spec.raw_text, "p_confidence": spec.confidence,
                                 "p_result": {"spec": spec.model_dump(), "depth": depth.model_dump()}}).execute()
```

Si `depth` viene con las zonas a `null` (como hoy `measure_tread`), la rueda queda sin profundidad y el mecánico la mete a mano; los `warnings` de `spec` y `depth` llegan al front. Implementación real: [`ai/tyres/worker.py`](../ai/tyres/worker.py). Además de `spec`, el backend expone `sidewall_condition`, `text_bbox` y `dot_bbox` en cada rueda, y el informe lleva marca/modelo y el estado del flanco.

### Josep · inspección 360°

La app sube el vídeo por URL firmada al bucket privado y avisa a la API para ejecutar el análisis. Para configurarlo en local o en el proyecto compartido, consulta [el despliegue del 360°](../infra/cloud/README.md).

## Pendiente

- Probar el workflow de n8n en n8n Cloud con SMTP y bot de Telegram reales y el túnel ([`infra/n8n/README.md`](../infra/n8n/README.md)).
- Vídeo real: acordar la propuesta con Josep e implementarla (Storage + `video_jobs`).
- Validar el JWT de Auth0.
- Reglas: edad DOT > 5 años (`spec.dot.age_years`). PDF con QR (y adjuntarlo en n8n).
- Atajos tomados: [`docs/DEUDA.md`](../docs/DEUDA.md).
