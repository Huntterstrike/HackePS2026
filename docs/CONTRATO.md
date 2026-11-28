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

## Propuesta v2: flujo por matrícula (pendiente en el backend)

Flujo acordado por el equipo: el mecánico solo introduce la matrícula, porque marca, modelo e histórico salen de la base de datos de clientes. Después hace una foto por rueda, que el backend analiza en segundo plano, y por último el vídeo 360°. El frontend de `feat/front-gaizka` ya usa este contrato. Mientras el backend no lo implemente, se prueba con el mock del navegador: `npm --prefix frontend run dev:mock` (`frontend/src/mock.js`).

Las ruedas se identifican por código: `dd` (delantera derecha), `di` (delantera izquierda), `td` (trasera derecha) y `ti` (trasera izquierda). El frontend las captura en el orden `di` → `dd` → `ti` → `td`, dando la vuelta al coche. La matrícula viaja normalizada: en mayúsculas y sin espacios ni guiones (`1234ABC`).

| Método y ruta | Entrada | Salida |
| --- | --- | --- |
| `POST /api/v1/inspections` | `{plate}` | `201 Inspection` (abre la inspección de esa matrícula y la rellena con la ficha del cliente) |
| `GET /api/v1/vehicles/{plate}/inspection` | — | `200 Inspection` abierta (el frontend la consulta cada 2 s hasta `ready_for_review`) |
| `POST /api/v1/vehicles/{plate}/tyres/{dd\|di\|td\|ti}` | multipart `file` (1 foto) | `202 {photo_id}`; el análisis es asíncrono |
| `POST /api/v1/vehicles/{plate}/video` | multipart `file` | `202 {video_id}`; el análisis es asíncrono |
| `PATCH /api/v1/vehicles/{plate}/tyres/{dd\|di\|td\|ti}` | `{depth: {inner_mm, center_mm, outer_mm}}` | `200 Tyre` |
| `PATCH /api/v1/vehicles/{plate}/damages/{damage_id}` | `{confirmed: boolean}` | `200 Damage` |
| `POST /api/v1/vehicles/{plate}/confirm` | `{send: false}` | `200 {public_url, pdf_url}` |
| `GET /api/v1/reports/{token}` | — | Igual que en v1, pero cada rueda lleva `code` en lugar de `position` |

`Inspection` en v2:

```json
{
  "id": "…",
  "status": "draft | ready_for_review | confirmed",
  "vehicle": { "plate": "1234ABC", "make": "SEAT", "model": "León" },
  "history": [{ "date": "2026-05-12", "summary": "Cambio de neumáticos delanteros" }],
  "tyres": [{
    "code": "di", "photo": { "id": "…", "url": null },
    "analysis_status": "pending | analysing | done",
    "spec": { "raw_text": "205/55 R16 91V DOT 3423" },
    "depth": { "inner_mm": 4.5, "center_mm": 4.8, "outer_mm": 4.7, "min_mm": 4.5, "status": "ok" }
  }],
  "video": { "id": "…", "analysis_status": "pending | analysing | done" },
  "damages": [{ "id": "…", "part": "front_bumper", "description": "…", "confidence": 0.81, "confirmed": false }],
  "report": { "public_url": "/r/{token}", "pdf_url": null }
}
```

`make`, `model` e `history` pueden venir a `null` o vacíos si la matrícula no está en la base de datos. La inspección pasa a `ready_for_review` cuando las 4 ruedas y el vídeo están en `done`.

### Identificación del técnico (v2)

El técnico se identifica al abrir la app acercando su tarjeta NFC al móvil, o con un PIN como plan B, y la inspección queda firmada con su nombre. El UID es el número de serie de la tarjeta tal como lo da Web NFC: hexadecimal en minúsculas separado por `:`.

| Método y ruta | Entrada | Salida |
| --- | --- | --- |
| `POST /api/v1/auth/nfc` | `{uid: "04:60:50:b0:8f:61:80"}` | `200 {technician: {id, name, role}}` o `401` |
| `POST /api/v1/auth/pin` | `{pin: "1234"}` | `200 {technician: {id, name, role}}` o `401` |

Mientras no esté Auth0, el frontend envía la cabecera `X-Technician-Id` en cada petición y el backend la guarda en `Inspection.technician = {id, name}`. El informe público incluye `technician: {name}`.

**Con Auth0 (premio del patrocinador):** el técnico inicia sesión con Auth0 Universal Login y cada petición lleva `Authorization: Bearer <access token>`. El backend valida el JWT (issuer `https://{AUTH0_DOMAIN}/`, audience `AUTH0_AUDIENCE`). Después, `POST /auth/nfc` comprueba que el UID coincide con el `app_metadata.nfc_uid` del usuario autenticado: Auth0 autentica y el NFC demuestra que el técnico está delante del coche.

## Cola de neumáticos (Supabase)

Esquema en [`supabase/migrations/`](../supabase/migrations/) (`01_tyres_schema.sql`, `02_tyres_secure_functions.sql`, `03_tyres_grants.sql`). Fotos en el bucket privado `tyre-images`; la cola es la tabla `tyre_jobs`.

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
