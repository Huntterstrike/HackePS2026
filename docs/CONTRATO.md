# Contrato de la API del MVP

El [documento Rodi Vision](../rodi-vision-contexto.md) describe el contrato objetivo. La API implementa el contrato v2 de abajo y publica su esquema interactivo en [localhost:8000/docs](http://localhost:8000/docs). `GET /health` → `200 {status: "ok"}`. Los errores tienen la forma `{error: {code, message, retryable}}`.

El contrato v1 (inspección por `id` con dos fotos por rueda) se retiró al implementar v2.

## Contrato v2: flujo por matrícula (implementado)

Flujo acordado por el equipo: el mecánico solo introduce la matrícula, porque marca, modelo e histórico salen de la base de datos de clientes. Después hace dos fotos por rueda, una del flanco (la rueda entera de frente) y otra de la banda de rodadura, que el backend analiza en segundo plano, y por último el vídeo 360°. El frontend lo usa con `npm --prefix frontend run dev` (backend real) o `dev:mock` (mock del navegador, `frontend/src/mock.js`).

Implementado también en el backend: las dos fotos por rueda (`view` obligatorio; sin él, `422`), `GET /inspections` y los campos `username`, `employee_id` y `workshop` del técnico.

Cómo lo resuelve el backend:

- La inspección vive en la tabla `inspections` de Supabase; `make`, `model` e `history` salen de `vehicles` y `vehicle_history`.
- Las fotos se guardan en `inspection_photos` (una por rueda y vista; repetir una vista la sustituye y conserva su `id`). Cuando la rueda tiene las dos, se crea un trabajo en `tyre_jobs` con `image_path` = flanco y `tread_image_path` = banda (ver Cola de neumáticos). Repetir una foto con las dos ya subidas crea otro trabajo y manda el último.
- `GET /inspections` lista las de hoy (hora local del servidor) sin las descartadas, la más reciente primero. Un borrador sale como `ready_for_review` si ya está listo. La rueda está en `analysing` mientras el trabajo está `pending` o `processing`, y en `done` cuando termina. Si el worker falla, la rueda pasa igualmente a `done` con `spec` y `depth` a `null` y `error` relleno, para que el mecánico la complete a mano.
- Cada rueda lleva además `previous_code`, `new_code`, `matches` y `error` (comparación con la última visita).
- Una profundidad corregida con `PATCH` gana a la del worker y lleva `source: "manual"`.
- El vídeo sigue con el mock de `ai/vehicle360`: se analiza al momento y el archivo se descarta.
- Crear una inspección para una matrícula con otra abierta descarta la anterior. `GET /vehicles/{plate}/inspection` devuelve la abierta o, si ya se confirmó, la última confirmada.

Las ruedas se identifican por código: `dd` (delantera derecha), `di` (delantera izquierda), `td` (trasera derecha) y `ti` (trasera izquierda). El frontend las captura en el orden `di` → `dd` → `ti` → `td`, dando la vuelta al coche. La matrícula viaja normalizada: en mayúsculas y sin espacios ni guiones (`1234ABC`).

| Método y ruta | Entrada | Salida |
| --- | --- | --- |
| `POST /api/v1/inspections` | `{plate}` | `201 Inspection` (abre la inspección de esa matrícula y la rellena con la ficha del cliente) |
| `GET /api/v1/inspections` | — | `200 [{id, plate, make, model, status, created_at, report_url}]`: las inspecciones de hoy del taller, para la pantalla de inicio |
| `GET /api/v1/vehicles/{plate}/inspection` | — | `200 Inspection` abierta (el frontend la consulta cada 2 s hasta `ready_for_review`) |
| `POST /api/v1/vehicles/{plate}/tyres/{dd\|di\|td\|ti}` | multipart `file` + `view` (`sidewall` = flanco, `tread` = banda) | `202 {photo_id}`; el análisis es asíncrono y empieza al tener las dos vistas |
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
    "code": "di", "photos": { "sidewall": { "id": "…", "url": null }, "tread": { "id": "…", "url": null } },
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
| `POST /api/v1/auth/nfc` | `{uid: "04:60:50:b0:8f:61:80"}` | `200 {technician: {id, name, username, employee_id, role, workshop}}` o `401` |
| `POST /api/v1/auth/pin` | `{pin: "1234"}` | `200 {technician: {id, name, username, employee_id, role, workshop}}` o `401` |

Los técnicos están en la tabla `technicians` (seed: `tec_1`, Gaizka, PIN `1234`). Mientras no esté Auth0, el frontend envía la cabecera `X-Technician-Id` en cada petición y el backend la guarda en `Inspection.technician = {id, name}`. El informe público incluye `technician: {name}`.

**Con Auth0 (premio del patrocinador, pendiente en el backend: todavía no valida el JWT):** el técnico inicia sesión con Auth0 Universal Login y cada petición lleva `Authorization: Bearer <access token>`. El backend valida el JWT (issuer `https://{AUTH0_DOMAIN}/`, audience `AUTH0_AUDIENCE`). Después, `POST /auth/nfc` comprueba que el UID coincide con el `app_metadata.nfc_uid` del usuario autenticado: Auth0 autentica y el NFC demuestra que el técnico está delante del coche.

## Envío del informe por n8n (implementado en el backend)

Contrato D de [`rodi-vision-contexto.md`](../rodi-vision-contexto.md). Workflow importable en [`infra/n8n/rodi-report.workflow.json`](../infra/n8n/rodi-report.workflow.json).

- `POST /vehicles/{plate}/confirm` con `{send: true}` congela el informe y lanza el envío. Con `send: false` solo confirma. Responde `{public_url, pdf_url, delivery}`. Un segundo `confirm` no reenvía si ya está `sending` o `sent`.
- `POST /vehicles/{plate}/send` → `202 {public_url, pdf_url, delivery}`: reenvía siempre (botón "Reenviar").
- `Inspection.delivery` = `null` o `{status: "sending" | "sent" | "send_failed", channel, message_id, error, updated_at}`. El `status` de la inspección sigue siendo `confirmed` (no pasa a `sent`, para no romper el front).
- El informe (`GET /reports/{token}`) lleva además `summary: {worst_tyre_status, damages_count, headline}`. `headline` es la recomendación por eje (`Cambiar el eje trasero`, `Planificar el cambio de los cuatro neumáticos`, ...).

Backend → n8n: `POST {N8N_WEBHOOK_URL}` con cabecera `X-Rodi-Secret: {N8N_SECRET}`:

```json
{
  "event": "report.confirmed",
  "inspection_id": "…",
  "customer": { "name": "Laura P.", "email": "cliente@example.com", "phone": "+34600000000" },
  "vehicle": { "plate": "1234ABC", "make": "SEAT", "model": "Ibiza" },
  "technician": { "name": "Gaizka" },
  "summary": { "worst_tyre_status": "replace", "damages_count": 1, "headline": "Cambiar el eje trasero" },
  "tyres": [{ "code": "di", "depth": { "min_mm": 4.5, "status": "ok", "...": "…" } }],
  "damages": [{ "part": "front_bumper", "type": "scratch", "severity": "low", "description": "…" }],
  "pdf_url": null,
  "public_url": "{PUBLIC_BASE_URL}/r/{token}",
  "callback_url": "{PUBLIC_BASE_URL}/api/v1/inspections/{id}/delivery"
}
```

n8n → backend: `POST {callback_url}` con la misma cabecera y `{status: "sent" | "failed", channel: "email", message_id?, error?}` → `200 delivery`, o `401` si el secreto no coincide. Si el cliente no tiene email, n8n no está configurado o el webhook falla, el backend pone `send_failed` con `error` (`no_customer_email`, `n8n_not_configured`, `webhook: …`).

Los datos de contacto salen de `vehicles.owner_name`, `owner_email` y `owner_phone`.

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
2. Descarga `image_path` (flanco) y, si viene, `tread_image_path` (banda) del bucket `tyre-images` y ejecuta el modelo. `previous_code` viene en el trabajo. Los trabajos de `/tyres/scans` solo tienen `image_path`.
3. `complete_tyre_job(p_id, p_new_code, p_matches?, p_confidence?, p_result?)` → `done`. Si `p_matches` no se pasa, la BD compara `p_new_code` con `previous_code` ignorando espacios y mayúsculas. `p_result` es JSON libre (por ejemplo, el `TyreSpec`).
   O bien `fail_tyre_job(p_id, p_error)` → `failed`.

Para la inspección v2, `p_result` debe llevar `spec` (`TyreSpec`, al menos `raw_text`) y `depth` (`{inner_mm, center_mm, outer_mm}`). Si falta `depth`, el mecánico la introduce en la revisión. Los trabajos de una inspección llevan `inspection_id`; los de `/tyres/scans`, `null`.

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
