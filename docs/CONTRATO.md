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
