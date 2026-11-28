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

Flujo acordado por el equipo: el mecánico solo introduce la matrícula, porque marca, modelo e histórico salen de la base de datos de clientes. Después hace dos fotos por rueda, una del flanco (la rueda entera de frente) y otra de la banda de rodadura, que el backend analiza en segundo plano, y por último el vídeo 360°. El frontend de `feat/front-gaizka` ya usa este contrato. Mientras el backend no lo implemente, se prueba con el mock del navegador: `npm --prefix frontend run dev:mock` (`frontend/src/mock.js`).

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

Mientras no esté Auth0, el frontend envía la cabecera `X-Technician-Id` en cada petición y el backend la guarda en `Inspection.technician = {id, name}`. El informe público incluye `technician: {name}`.

**Con Auth0 (premio del patrocinador):** el técnico inicia sesión con Auth0 Universal Login y cada petición lleva `Authorization: Bearer <access token>`. El backend valida el JWT (issuer `https://{AUTH0_DOMAIN}/`, audience `AUTH0_AUDIENCE`). Después, `POST /auth/nfc` comprueba que el UID coincide con el `app_metadata.nfc_uid` del usuario autenticado: Auth0 autentica y el NFC demuestra que el técnico está delante del coche.
