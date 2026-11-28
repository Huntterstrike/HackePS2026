# Backend · Rodi Vision

API en FastAPI que conecta el front (Gaizka), el worker de neumáticos (Eric) y la inspección 360° (Josep). Responsable: Arnau, rama `feat/api-arnau`.

Hay dos partes:

| Parte | Dónde guarda los datos | Estado |
| --- | --- | --- |
| **Inspecciones** (`/api/v1/inspections`, `/api/v1/reports`) | En memoria; se pierden al reiniciar | Funciona con los mocks de `ai/` |
| **Escaneo de neumáticos** (`/api/v1/tyres`, `/api/v1/vehicles`) | Supabase (proyecto **HackEPS26**): tablas, cola y fotos | Esquema aplicado y probado; falta el worker real de Eric |

**Estado de Supabase:** la base de datos funciona. Las tablas, la cola, el bucket y las funciones están creados y probados, con los dos coches de prueba cargados. Lo que falta es local: el backend solo la usa si tienes un `.env` con la service key (ver [Variables de entorno](#variables-de-entorno)); sin él, los endpoints de neumáticos responden `503`.

El contrato completo está en [`docs/CONTRATO.md`](../docs/CONTRATO.md). Si cambia un payload, se actualiza allí en la misma PR.

## Estructura

```
backend/
├── main.py              # App FastAPI: inspecciones e informes (en memoria) + monta el router de neumáticos
├── requirements.txt
├── app/
│   ├── config.py        # Lee .env de la raíz del repo
│   ├── db.py            # Cliente de Supabase con la service key
│   └── tyres.py         # Endpoints de escaneo de neumáticos (cola en Supabase)
└── tools/
    └── fake_worker.py   # Worker falso: simula el de Eric contra la cola real
supabase/
├── migrations/
│   ├── 01_tyres_schema.sql            # Tablas, cola, bucket, funciones y trigger
│   ├── 02_tyres_secure_functions.sql  # Fija search_path en las funciones (aviso de seguridad)
│   └── 03_tyres_grants.sql            # Permisos de service_role (sin esto: "permission denied")
└── seed.sql             # Dos coches de prueba con sus códigos
```

## Arranque

Desde la **raíz del repositorio** (los imports son `backend.app...` y `ai.tyres...`):

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --port 8000
```

- Documentación interactiva: [localhost:8000/docs](http://localhost:8000/docs). Desde ahí se puede probar cada endpoint, incluida la subida de fotos.
- Comprobación rápida: `GET http://localhost:8000/health` → `{"status": "ok"}`.

### Variables de entorno

Crea un archivo `.env` en la **raíz** del repo (está en `.gitignore`, nunca se sube):

```env
SUPABASE_URL=https://quhfcgrtgxkzyoeszsks.supabase.co
SUPABASE_SERVICE_KEY=<service_role key, pídesela a Arnau por privado>
# Opcionales
TYRE_BUCKET=tyre-images
SIGNED_URL_TTL=3600
```

| Variable | Para qué | Por defecto |
| --- | --- | --- |
| `SUPABASE_URL` | URL del proyecto HackEPS26 | — |
| `SUPABASE_SERVICE_KEY` | Clave `service_role`. Salta RLS: solo backend y workers, **nunca en el front ni en el repo** | — |
| `TYRE_BUCKET` | Bucket de las fotos | `tyre-images` |
| `SIGNED_URL_TTL` | Validez en segundos de la URL de la foto que devuelve la API | `3600` |

Sin `.env`, la API arranca igual: las inspecciones funcionan y los endpoints de neumáticos responden `503 supabase_not_configured`.

## Endpoints

Todos los errores tienen la forma `{"error": {"code", "message", "retryable"}}`.

### Inspecciones (en memoria, con mocks)

| Método y ruta | Entrada | Salida |
| --- | --- | --- |
| `GET /health` | — | `200 {status: "ok"}` |
| `POST /api/v1/inspections` | `{vehicle: {plate, make, model, year?, km?}, customer?, moment?}` | `201 {id, status: "draft"}` |
| `GET /api/v1/inspections/{id}` | — | `200` inspección con ruedas, vídeo y daños |
| `POST /api/v1/inspections/{id}/tyres/{position}/photos` | multipart `file` (imagen), `kind` (`sidewall`\|`tread`), `index?` (1–3) | `202 {photo_id, url}` |
| `POST /api/v1/inspections/{id}/video` | multipart `file` (vídeo) | `202 {video_id}` |
| `PATCH /api/v1/inspections/{id}/tyres/{position}` | `{depth: {inner_mm, center_mm, outer_mm}}` | `200` rueda |
| `PATCH /api/v1/inspections/{id}/damages/{damage_id}` | `{confirmed: bool}` | `200` daño |
| `POST /api/v1/inspections/{id}/confirm` | `{send: false}` | `200 {status, public_url, pdf_url}` |
| `GET /api/v1/reports/{token}` | — | `200` informe público (sin matrícula ni contacto) |

Flujo: `draft` → `ready_for_review` (cuatro ruedas con flanco y banda + vídeo) → `confirmed`. Las fotos y el vídeo se descartan; los resultados salen de `ai/tyres/mock.py` y `ai/vehicle360/mock.py`. Profundidad mínima: `< 1.6 mm` ilegal, `< 3` cambiar, `< 4` planificar, resto ok.

### Escaneo de neumáticos (Supabase)

| Método y ruta | Entrada | Salida |
| --- | --- | --- |
| `POST /api/v1/tyres/scans` | multipart `plate`, `position`, `file` (JPEG/PNG/WebP) | `202 {scan_id, status: "pending", plate, position, vehicle_found, previous_code}` |
| `GET /api/v1/tyres/scans/{scan_id}` | — | `200 {scan_id, status, plate, position, previous_code, new_code, matches, confidence, error, image_url, created_at, finished_at}` |
| `GET /api/v1/vehicles/{plate}/tyres` | — | `200 {vehicle, tyres: {front_left: código\|null, ...}}` o `404 vehicle_not_found` |

- `position` acepta `DD` (delantera derecha), `DI`, `TD`, `TI` o el nombre largo (`front_right`, ...). Las respuestas siempre usan el nombre largo.
- La matrícula se normaliza: `1234 abc` → `1234ABC`.
- `status`: `pending` → `processing` → `done` | `failed`. El front hace polling del GET cada 1–2 s.
- `matches`: `true`/`false` comparando con el último código guardado de esa rueda; `null` si no había ninguno.
- `image_url`: URL firmada de la foto, válida 1 h.

## Base de datos (Supabase · HackEPS26)

| Objeto | Qué es |
| --- | --- |
| `vehicles` | Un coche por matrícula normalizada (`plate` único) |
| `tyre_readings` | Histórico: una fila por código leído de una rueda |
| `tyre_jobs` | Cola de trabajos de visión (`pending` / `processing` / `done` / `failed`) |
| Bucket `tyre-images` (privado) | Fotos, en `{matrícula}/{scan_id}/{posición}.{ext}` |
| `claim_tyre_job()` | Reclama el siguiente trabajo de forma atómica (`FOR UPDATE SKIP LOCKED`). Recupera los que llevan > 5 min en `processing` |
| `complete_tyre_job(p_id, p_new_code, p_matches?, p_confidence?, p_result?)` | Marca `done`. Si no se pasa `p_matches`, compara con `previous_code` ignorando espacios y mayúsculas |
| `fail_tyre_job(p_id, p_error)` | Marca `failed` con el motivo |
| Trigger `tyre_jobs_done` | Al pasar a `done`: crea el vehículo si no existía y guarda la lectura en `tyre_readings` |

Seguridad: RLS activo sin políticas en las tres tablas y las funciones revocadas para `anon` y `authenticated`. Solo la `service_role` key accede. El aviso "RLS enabled, no policy" de Supabase es intencionado.

Datos de prueba (`seed.sql`):

| Matrícula | Coche | Ruedas con código |
| --- | --- | --- |
| `1234ABC` | SEAT Ibiza | Las cuatro (delanteras `205/55 R16 91V DOT 3423`, traseras `... DOT 1222`) |
| `5678DEF` | Renault Clio | Solo las delanteras (`185/65 R15 88H DOT 0524`) |

Una matrícula que no está en la tabla sirve para probar un coche nuevo (`vehicle_found: false`, `matches: null`).

Para recrear el esquema en otro proyecto: pega en el SQL Editor las tres migraciones en orden y después `seed.sql`.

## Cómo os conectáis

La pieza compartida es **Supabase**, no mi portátil. Todo el que necesite datos reales usa el mismo `.env` (os paso la service key por privado, nunca por el repo ni por el chat del equipo).

```
Front (Gaizka) ──HTTP──▶ Backend (FastAPI :8000) ──▶ Supabase HackEPS26 ◀── Worker visión (Eric)
                                │                     tablas + cola + fotos
                                └── ai/vehicle360/mock.py (Josep)
```

### Gaizka · frontend

El front llama a rutas relativas `/api/v1/...` y Vite las redirige a `http://127.0.0.1:8000` (`frontend/vite.config.js`). Dos formas de trabajar:

1. **Recomendada: levanta el backend en tu portátil.** `git pull` de `main` (o de mi rama), crea el `.env` y ejecuta el arranque de arriba. Como la base de datos es la misma, ves exactamente lo mismo que yo y no dependes de la red de la hackathon.
2. **Usar mi backend por la red.** Yo arranco con `--host 0.0.0.0` (y acepto el aviso del firewall de Windows para redes privadas) y os paso mi IP (`ipconfig` → IPv4). Tú cambias en `vite.config.js` el destino del proxy a `http://<mi-ip>:8000`. No lo subas así: si queréis, lo pasamos a una variable de entorno de Vite.

Flujo del escaneo de una rueda:

```js
const form = new FormData();
form.append('plate', '1234ABC');
form.append('position', 'DI');
form.append('file', fileInput.files[0]);
const { scan_id } = await (await fetch('/api/v1/tyres/scans', { method: 'POST', body: form })).json();

let scan;
do {
  await new Promise((r) => setTimeout(r, 1500));
  scan = await (await fetch(`/api/v1/tyres/scans/${scan_id}`)).json();
} while (scan.status === 'pending' || scan.status === 'processing');
// scan.matches: true (mismo neumático), false (cambiado) o null (sin histórico)
```

Para pintar el estado de un coche antes de escanear: `GET /api/v1/vehicles/1234ABC/tyres`.

### Eric · worker de neumáticos

**No necesitas mi API.** Tu worker habla directamente con Supabase con el cliente de Python y la service key (mismo `.env`):

1. `claim_tyre_job()` → lista con 0 o 1 trabajo. Si está vacía, espera 1–2 s y repite.
2. Descarga `job["image_path"]` del bucket `tyre-images`. En el trabajo tienes `plate`, `position` y `previous_code`.
3. Ejecuta el modelo y llama a `complete_tyre_job` con el código leído, o a `fail_tyre_job` con el error.

```python
from supabase import create_client
sb = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)
jobs = sb.rpc("claim_tyre_job").execute().data
if jobs:
    job = jobs[0]
    image = sb.storage.from_("tyre-images").download(job["image_path"])  # bytes
    code = leer_codigo(image)
    sb.rpc("complete_tyre_job", {"p_id": job["id"], "p_new_code": code, "p_confidence": 0.9,
                                 "p_result": {"spec": ...}}).execute()
```

La referencia que ya funciona es [`tools/fake_worker.py`](tools/fake_worker.py). Para probar de punta a punta sin el front:

1. Arranca el backend y sube una foto desde [localhost:8000/docs](http://localhost:8000/docs) → `POST /api/v1/tyres/scans`.
2. Arranca tu worker (o el falso: `.venv\Scripts\python.exe -m backend.tools.fake_worker`, con `--mismatch` para simular un neumático cambiado).
3. Consulta `GET /api/v1/tyres/scans/{scan_id}` hasta ver `done`.

No pongas dos workers a la vez si no quieres que se repartan los trabajos (el falso y el tuyo competirían por la cola).

### Josep · inspección 360°

De momento el backend importa `mock_walkaround_damage()` de `ai/vehicle360/mock.py` y la llama al subir el vídeo. Si cambias el nombre de la función o la forma del daño que devuelve (`id`, `part`, `type`, `severity`, `description`, `confirmed`...), avísame en la PR para adaptar `main.py` y el contrato. Cuando tengas un modelo real, lo integramos igual que los neumáticos (cola en Supabase) o como llamada directa si es rápido.

## Pendiente y atajos

- Las inspecciones viven en memoria: pasarlas a Supabase.
- Sin CORS: el front tiene que ir por el proxy de Vite.
- Cola por polling de una tabla; los endpoints usan el cliente síncrono con la service key. Ver [`docs/DEUDA.md`](../docs/DEUDA.md).
