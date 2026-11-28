# Backend · Rodi Vision

API en FastAPI que conecta el front (Gaizka), el worker de neumáticos (Eric) y la inspección 360° (Josep). Responsable: Arnau.

Implementa el **contrato v2** de [`docs/CONTRATO.md`](../docs/CONTRATO.md): el técnico se identifica (NFC o PIN), abre una inspección con solo la matrícula, sube dos fotos por rueda (flanco y banda) y el vídeo, revisa y confirma. Todo se guarda en Supabase (proyecto **HackEPS26**).

| Parte | Estado |
| --- | --- |
| Técnicos (NFC/PIN) | Funciona contra la tabla `technicians`. Auth0 pendiente |
| Inspección por matrícula | Funciona. Marca, modelo e histórico salen de Supabase |
| Análisis de neumáticos | Cola en Supabase. Probado con el worker falso; falta el modelo real de Eric |
| Vídeo 360° | Mock de `ai/vehicle360` (un daño de ejemplo al momento) |
| Informe público | Funciona (`/r/{token}`), con resumen y recomendación por eje. PDF pendiente |
| Envío por n8n | Backend listo (webhook + callback). Workflow en `infra/n8n/`, sin importar aún en un n8n real |

**Estado de Supabase:** la base de datos funciona, con tablas, cola, bucket y datos de prueba. El backend solo la usa si tienes un `.env` con la service key (ver [Variables de entorno](#variables-de-entorno)); sin él, todo responde `503 supabase_not_configured` salvo `/health`.

## Estructura

```
backend/
├── main.py              # App FastAPI: errores, /health y routers
├── requirements.txt
├── app/
│   ├── config.py        # Lee .env de la raíz del repo
│   ├── db.py            # Cliente de Supabase con la service key
│   ├── common.py        # fail(), db(), normalize_plate()
│   ├── rules.py         # Semáforo de profundidad
│   ├── auth.py          # /auth/nfc y /auth/pin
│   ├── inspections.py   # Contrato v2: inspección por matrícula, fotos, vídeo, revisión, informe
│   ├── delivery.py      # Envío del informe por n8n: webhook de salida y callback
│   └── tyres.py         # Cola de neumáticos: subir foto + encolar, /tyres/scans
└── tools/
    └── fake_worker.py   # Worker falso: simula el de Eric contra la cola real
supabase/
├── migrations/
│   ├── 01_tyres_schema.sql            # vehicles, tyre_readings, tyre_jobs, bucket, funciones de la cola
│   ├── 02_tyres_secure_functions.sql  # Fija search_path en las funciones (aviso de seguridad)
│   ├── 03_tyres_grants.sql            # Permisos de service_role (sin esto: "permission denied")
│   ├── 04_inspections_v2.sql          # inspections, technicians, vehicle_history, tyre_jobs.inspection_id
│   ├── 05_report_delivery.sql         # Contacto del cliente (vehicles.owner_*) e inspections.delivery
│   └── 06_two_photos_and_technician_card.sql  # inspection_photos, tyre_jobs.tread_image_path, tarjeta técnica
└── seed.sql             # Coches, códigos, cliente, técnico tec_1 e histórico de prueba
infra/n8n/
├── rodi-report.workflow.json  # Workflow importable: webhook → correo → callback
└── README.md                  # Cómo importarlo y configurarlo
```

## Arranque

Desde la **raíz del repositorio** (los imports son `backend.app...` y `ai...`):

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --port 8000
```

Y en otra terminal, para que las fotos se analicen:

```powershell
.venv\Scripts\python.exe -m backend.tools.fake_worker
```

- Documentación interactiva: [localhost:8000/docs](http://localhost:8000/docs).
- Comprobación rápida: `GET http://localhost:8000/health` → `{"status": "ok"}`.
- Sin worker, las ruedas se quedan en `analysing` y la inspección nunca llega a `ready_for_review`.

### Variables de entorno

Crea un archivo `.env` en la **raíz** del repo (está en `.gitignore`, nunca se sube):

```env
SUPABASE_URL=https://quhfcgrtgxkzyoeszsks.supabase.co
SUPABASE_SERVICE_KEY=<service_role key, pídesela a Arnau por privado>
# Opcionales
TYRE_BUCKET=tyre-images
SIGNED_URL_TTL=3600
# Envío por n8n (ver infra/n8n/README.md)
N8N_WEBHOOK_URL=http://localhost:5678/webhook/rodi-report
N8N_SECRET=<valor largo aleatorio, el mismo en la credencial de n8n>
PUBLIC_BASE_URL=http://localhost:5173
```

| Variable | Para qué | Por defecto |
| --- | --- | --- |
| `SUPABASE_URL` | URL del proyecto HackEPS26 | — |
| `SUPABASE_SERVICE_KEY` | Clave `service_role` (Supabase → Project Settings → API Keys → Legacy API Keys). Salta RLS: solo backend y workers, **nunca en el front ni en el repo** | — |
| `TYRE_BUCKET` | Bucket de las fotos | `tyre-images` |
| `SIGNED_URL_TTL` | Validez en segundos de la URL de la foto en `/tyres/scans` | `3600` |
| `N8N_WEBHOOK_URL` | Webhook de n8n que envía el correo. Sin él, el envío queda en `send_failed` | — |
| `N8N_SECRET` | Cabecera `X-Rodi-Secret` en los dos sentidos | — |
| `PUBLIC_BASE_URL` | URL pública del front: enlace del correo y `callback_url` | `http://localhost:5173` |

## Endpoints

Base `/api/v1`. Errores: `{"error": {"code", "message", "retryable"}}`. Ruedas: `dd`, `di`, `td`, `ti`. La matrícula se normaliza (`1234 abc` → `1234ABC`).

### Contrato v2 (lo que usa el front)

| Método y ruta | Entrada | Salida |
| --- | --- | --- |
| `POST /auth/nfc` | `{uid}` | `200 {technician: {id, name, username, employee_id, role, workshop}}` o `401` |
| `POST /auth/pin` | `{pin}` | `200 {technician}` o `401` |
| `GET /inspections` | — | `200 [{id, plate, make, model, status, created_at, report_url}]` (las de hoy) |
| `POST /inspections` | `{plate}` + cabecera `X-Technician-Id` opcional | `201 Inspection` |
| `GET /vehicles/{plate}/inspection` | — | `200 Inspection` (abierta o última confirmada) |
| `POST /vehicles/{plate}/tyres/{code}` | multipart `file` (JPEG/PNG/WebP) + `view` (`sidewall` \| `tread`) | `202 {photo_id}`; con las dos vistas encola el análisis |
| `POST /vehicles/{plate}/video` | multipart `file` (vídeo) | `202 {video_id}` |
| `PATCH /vehicles/{plate}/tyres/{code}` | `{depth: {inner_mm, center_mm, outer_mm}}` | `200 Tyre` |
| `PATCH /vehicles/{plate}/damages/{id}` | `{confirmed}` | `200 Damage` |
| `POST /vehicles/{plate}/confirm` | `{send: true\|false}` | `200 {public_url, pdf_url, delivery}` (idempotente; `send: true` envía por n8n) |
| `POST /vehicles/{plate}/send` | — | `202 {public_url, pdf_url, delivery}` (reenvía) |
| `GET /reports/{token}` | — | `200 {vehicle: {make, model}, summary, tyres: [{code, depth}], damages, technician: {name}}` |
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
| `vehicles` | Un coche por matrícula (`make`, `model`) |
| `vehicle_history` | Visitas anteriores (`date`, `summary`) |
| `tyre_readings` | Histórico de códigos leídos por rueda |
| `tyre_jobs` | Cola de análisis (`pending` / `processing` / `done` / `failed`): `image_path` = flanco, `tread_image_path` = banda, `inspection_id` |
| `inspection_photos` | Las dos fotos (`sidewall`, `tread`) de cada rueda de una inspección |
| `inspections` | Inspección v2: estado, técnico, profundidades manuales, vídeo, daños e informe congelado |
| `technicians` | Técnicos con `nfc_uid`, `pin` y los datos de la tarjeta (`username`, `employee_id`, `workshop`) |
| Bucket `tyre-images` (privado) | Fotos, en `{matrícula}/{inspección}/{rueda}/{vista}-{aleatorio}.{ext}` (o `{matrícula}/scans/...`) |
| `claim_tyre_job()` / `complete_tyre_job(...)` / `fail_tyre_job(...)` | Funciones de la cola para el worker |
| Trigger `tyre_jobs_done` | Al terminar un trabajo: crea el vehículo si no existía y guarda la lectura en `tyre_readings` |

Seguridad: RLS activo sin políticas y permisos solo para `service_role`. El aviso "RLS enabled, no policy" de Supabase es intencionado.

Datos de prueba (`seed.sql`):

| Dato | Valor |
| --- | --- |
| `1234ABC` | SEAT Ibiza, códigos en las 4 ruedas, una visita el 2026-05-12 |
| `5678DEF` | Renault Clio, códigos en las delanteras |
| Técnico | `tec_1` Gaizka (`@gaizka`, `RV-0427`, RODI Lleida) · PIN `1234` · NFC `04:60:50:b0:8f:61:80` |

Cualquier otra matrícula sirve para probar un coche nuevo (sin marca, modelo ni histórico).

Para recrear el esquema en otro proyecto: pega en el SQL Editor las migraciones en orden y después `seed.sql`.

## Cómo os conectáis

La pieza compartida es **Supabase**, no mi portátil. Todo el que necesite datos reales usa el mismo `.env` (os paso la service key por privado, nunca por el repo ni por el chat del equipo).

```
Front (Gaizka) ──HTTP──▶ Backend (FastAPI :8000) ──▶ Supabase HackEPS26 ◀── Worker visión (Eric)
                                │                   inspecciones, cola, fotos
                                └── ai/vehicle360/mock.py (Josep)
```

### Gaizka · frontend

El front ya habla v2 con el backend real: `npm --prefix frontend run dev` (sin `:mock`). Vite redirige `/api` a `http://127.0.0.1:8000`.

1. **Recomendado: backend y worker falso en tu portátil** con el mismo `.env` (ver Arranque). Ves los mismos datos que yo y no dependes de la red.
2. **Usar mi backend por la red:** arranco con `--host 0.0.0.0` y te paso mi IP; cambias el destino del proxy en `vite.config.js` (sin subirlo).

Para probar: PIN `1234`, matrícula `1234ABC` (coche conocido con histórico) o una inventada (coche nuevo).

### Eric · worker de neumáticos

**No necesitas mi API.** Tu worker habla con Supabase con la service key:

1. `claim_tyre_job()` → 0 o 1 trabajo. Si no hay, espera 1–2 s.
2. Descarga `job["image_path"]` (flanco, para el código) y `job["tread_image_path"]` (banda, para la profundidad) del bucket `tyre-images`. El trabajo trae `plate`, `position` y `previous_code`. Los de `/tyres/scans` solo traen `image_path`.
3. `complete_tyre_job` con el código y, en `p_result`, `spec` y `depth`; o `fail_tyre_job` con el error.

```python
from supabase import create_client
sb = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)
jobs = sb.rpc("claim_tyre_job").execute().data
if jobs:
    job = jobs[0]
    image = sb.storage.from_("tyre-images").download(job["image_path"])  # bytes
    spec, depth = analizar(image)  # spec: TyreSpec; depth: {inner_mm, center_mm, outer_mm}
    sb.rpc("complete_tyre_job", {"p_id": job["id"], "p_new_code": spec["raw_text"],
                                 "p_confidence": spec["confidence"],
                                 "p_result": {"spec": spec, "depth": depth}}).execute()
```

Referencia que funciona: [`tools/fake_worker.py`](tools/fake_worker.py) (`--mismatch` simula un neumático cambiado). No dejes el falso y el tuyo a la vez: se repartirían los trabajos.

### Josep · inspección 360°

El backend llama a `mock_walkaround_damage()` de `ai/vehicle360/mock.py` al subir el vídeo y guarda el daño tal cual (`id`, `part`, `type`, `severity`, `description`, `confidence`, `confirmed`...). Si cambias el nombre o la forma, avísame en la PR. Cuando haya modelo real, el vídeo irá a Storage y a una cola como la de neumáticos.

## Pendiente

- Validar el JWT de Auth0.
- Vídeo real (Storage + cola para Josep).
- Importar y probar el workflow de n8n con SMTP real; túnel HTTPS para el enlace del cliente.
- Reglas: edad DOT > 5 años. PDF con QR (y adjuntarlo en n8n).
- Atajos tomados: [`docs/DEUDA.md`](../docs/DEUDA.md).
