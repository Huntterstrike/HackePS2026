# Contrato de la API del MVP

El [documento Rodi Vision](../rodi-vision-contexto.md) describe el contrato objetivo. La API de desarrollo implementa este subconjunto y publica su esquema interactivo en [localhost:8000/docs](http://localhost:8000/docs).

| Método y ruta | Entrada | Salida |
| --- | --- | --- |
| `GET /health` | — | `200 {status: "ok"}` |
| `POST /api/v1/inspections` | `{vehicle: {plate, make, model}, moment?}` | `201 {id, status}` |
| `GET /api/v1/inspections/{id}` | — | `200 Inspection` con ruedas, vídeo y daños |
| `POST /api/v1/inspections/{id}/tyres/{position}/photos` | multipart `file`, `kind` (`sidewall` o `tread`), `index?` (1–3) | `202 {photo_id, url}` |
| `POST /api/v1/inspections/{id}/video` | multipart `file` | `202 {video_id}` |
| `PATCH /api/v1/inspections/{id}/tyres/{position}` | `{depth: {inner_mm, center_mm, outer_mm}}` | `200 Tyre` |
| `PATCH /api/v1/inspections/{id}/damages/{damage_id}` | `{confirmed: boolean}` | `200 Damage` |
| `POST /api/v1/inspections/{id}/confirm` | `{send: false}` | `200 {status, public_url, pdf_url}` |
| `GET /api/v1/reports/{token}` | — | `200` con marca, modelo, profundidad de las cuatro ruedas y daños confirmados |

El backend importa las funciones de ejemplo de `ai/tyres/mock.py` y `ai/vehicle360/mock.py`. Los mocks procesan las cargas de forma inmediata y descartan los archivos, por lo que `url` y `evidence` valen `null`. La inspección pasa de `draft` a `ready_for_review` al completar las cuatro ruedas y el vídeo, y de ahí a `confirmed`. La confirmación devuelve la misma URL en los reintentos. `pdf_url` vale `null`. El informe omite matrícula y datos de contacto.

## Cola de neumáticos (Supabase)

Esquema en [`supabase/migrations/01_tyres_schema.sql`](../supabase/migrations/01_tyres_schema.sql) y [`02_tyres_secure_functions.sql`](../supabase/migrations/02_tyres_secure_functions.sql). Fotos en el bucket privado `tyre-images`; la cola es la tabla `tyre_jobs`.

Posiciones: el front puede mandar `DD` (`front_right`), `DI` (`front_left`), `TD` (`rear_right`) o `TI` (`rear_left`); en la BD y en las respuestas se usa el nombre largo. Las matrículas se normalizan a mayúsculas sin espacios ni guiones (`1234 abc` → `1234ABC`).

### Front → backend

| Método y ruta | Entrada | Salida |
| --- | --- | --- |
| `POST /api/v1/tyres/scans` | multipart `plate`, `position`, `file` (JPEG/PNG/WebP) | `202 {scan_id, status: "pending", plate, position, vehicle_found, previous_code}` |
| `GET /api/v1/tyres/scans/{scan_id}` | — | `200 {scan_id, status, plate, position, previous_code, new_code, matches, confidence, error, image_url, created_at, finished_at}` |
| `GET /api/v1/vehicles/{plate}/tyres` | — | `200 {vehicle, tyres: {front_left: code\|null, ...}}` o `404` |

`status`: `pending` → `processing` → `done` \| `failed`. El front hace polling del GET hasta `done` o `failed`. `matches` es `null` si el vehículo no tenía código anterior. `image_url` es una URL firmada de 1 h.

### Backend ↔ worker de visión (Eric)

El worker usa el cliente de Supabase con la service key y llama a tres funciones RPC:

1. `claim_tyre_job()` → lista con 0 o 1 trabajo, que pasa a `processing`. Es atómico: varios workers no cogen el mismo. Un trabajo en `processing` más de 5 min vuelve a estar disponible.
2. Descarga `image_path` del bucket `tyre-images` y ejecuta el modelo. `previous_code` viene en el trabajo.
3. `complete_tyre_job(p_id, p_new_code, p_matches?, p_confidence?, p_result?)` → `done`. Si `p_matches` no se pasa, la BD compara `p_new_code` con `previous_code` ignorando espacios y mayúsculas. `p_result` es JSON libre (por ejemplo, el `TyreSpec`).
   O bien `fail_tyre_job(p_id, p_error)` → `failed`.

Al pasar a `done`, un trigger crea el vehículo si no existía y guarda la lectura en `tyre_readings`, así la siguiente visita ya tiene `previous_code`.

```python
from supabase import create_client
sb = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)
jobs = sb.rpc("claim_tyre_job").execute().data
if jobs:
    job = jobs[0]
    image = sb.storage.from_("tyre-images").download(job["image_path"])
    code = leer_codigo(image)  # modelo
    sb.rpc("complete_tyre_job", {"p_id": job["id"], "p_new_code": code, "p_confidence": 0.9}).execute()
```

Referencia ejecutable: `backend/tools/fake_worker.py`.
