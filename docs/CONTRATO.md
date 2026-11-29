# Contrato de la API del MVP

El [documento Rodi Vision](../rodi-vision-contexto.md) describe el contrato objetivo. **Este archivo manda sobre lo implementado.** La API publica su esquema interactivo en [localhost:8000/docs](http://localhost:8000/docs).

- Base `/api/v1`. `GET /health` → `200 {status: "ok"}`.
- Todos los errores son JSON con la forma `{error: {code, message, retryable}}`, también los inesperados: `422 invalid_request` (datos mal formados, con `details`), `502 database_error` (Supabase rechazó la consulta), `503 supabase_not_configured` (falta el `.env`) y `500 internal_error`.
- El contrato v1 (inspección por `id`) se retiró al implementar v2.

## Contrato v2: flujo por matrícula (implementado)

Flujo acordado por el equipo: el mecánico solo introduce la matrícula, porque marca, modelo e histórico salen de la base de datos de clientes. Después hace dos fotos por rueda, una del flanco (la rueda entera de frente) y otra de la banda de rodadura, que el backend analiza en segundo plano, y por último el vídeo 360°. El frontend lo usa con `npm --prefix frontend run dev` (backend real) o `dev:mock` (mock del navegador, `frontend/src/mock.js`).

**Pendiente en el backend:**

- **Validar el JWT de Auth0** (ver «Identificación del técnico»): fuera de producción el técnico se identifica solo con la cabecera `X-Technician-Id`. Con `REQUIRE_AUTH0=1` entran los usuarios de `AUTH0_OPERATOR_SUBJECTS` y los que se dieron de alta con `POST /technicians` (su `auth0_sub`); cualquier usuario verificado de Auth0 puede darse de alta, así que el registro de Auth0 equivale a acceso al taller.
- **Dictado:** necesita `GEMINI_API_KEY` en el entorno del backend. Sin ella, `…/caliper` responde `503 dictation_unavailable` y el frontend pide escribir las medidas.

Implementado con la migración `08_caliper_country_registration.sql`: pie de rey (`…/caliper`, `…/evidence`, `threshold_mm`, `source`), rutas separadas `…/sidewall` y `…/tread`, país de la matrícula (`country`) y alta de técnicos (`POST /technicians`).

Las ruedas se identifican por código: `dd` (delantera derecha), `di` (delantera izquierda), `td` (trasera derecha) y `ti` (trasera izquierda). El frontend las captura en el orden `di` → `dd` → `ti` → `td`, dando la vuelta al coche. La matrícula viaja normalizada: en mayúsculas y sin espacios ni guiones (`1234ABC`); el backend la normaliza igualmente.

| Método y ruta | Entrada | Salida |
| --- | --- | --- |
| `GET /api/v1/inspections` | — | `200 [{id, plate, country, make, model, status, created_at, report_url}]`: las inspecciones de hoy del técnico de la cabecera `X-Technician-Id` (todas si no viene), para la pantalla de inicio |
| `POST /api/v1/inspections` | `{plate, country?}` (+ cabecera `X-Technician-Id`); `country` es el código ISO del país de la matrícula (`ES` por defecto, cualquier país de la UE) | `201 Inspection` (abre la inspección de esa matrícula y la rellena con la ficha del cliente) |
| `GET /api/v1/vehicles/{plate}/inspection` | — (+ `If-None-Match` opcional) | `200 Inspection` abierta o, si ya se confirmó, la última confirmada (el frontend la consulta cada 2 s hasta `ready_for_review`). Lleva `ETag` y `Cache-Control: private, no-cache`; con `If-None-Match` igual responde `304` sin cuerpo (el navegador lo hace solo con `fetch`) |
| `POST /api/v1/vehicles/{plate}/tyres/{dd\|di\|td\|ti}/sidewall` y `…/tread` | multipart `file` (JPEG/PNG/WebP): flanco o banda | `202 {photo_id}`; el análisis es asíncrono y empieza al tener las dos vistas. `…/tyres/{code}` con el campo `view` sigue funcionando |
| `POST /api/v1/vehicles/{plate}/video` | multipart `file` (`video/webm` o `video/mp4`, grabado en la app, ≤ 60 s) | `202 {video_id}` |
| `PATCH /api/v1/vehicles/{plate}/tyres/{dd\|di\|td\|ti}` | `{depth: {inner_mm, center_mm, outer_mm}, source?}`; `source` = `manual` (escrita) o `caliper_audio` (dictada), `manual` por defecto | `200 Tyre` |
| `POST /api/v1/vehicles/{plate}/tyres/{dd\|di\|td\|ti}/caliper` | multipart `file` (audio `audio/webm` o `audio/mp4`, el dictado del pie de rey) | `200 {inner_mm, center_mm, outer_mm, transcript}`; **síncrono** (unos segundos). Una zona que no se entienda va a `null`. `422 dictation_not_understood` si no saca nada |
| `POST /api/v1/vehicles/{plate}/tyres/{dd\|di\|td\|ti}/evidence` | multipart `file` (JPEG/PNG/WebP) + `zone` (`inner`, `center` o `outer`) | `202 {photo_id}`; repetir una zona la sustituye |
| `PATCH /api/v1/vehicles/{plate}/damages/{damage_id}` | `{confirmed: boolean}` | `200 Damage` |
| `PATCH /api/v1/vehicles/{plate}/tyres/{dd\|di\|td\|ti}/spec` | `{size?: string, dot?: "WWYY"}` | `200 Tyre` con `spec.raw_text`/`spec.dot` escritos a mano (`spec.source: "manual"`) y sin los avisos `size_not_read`, `dot_not_found` ni `dot_from_ai`: para lo que la IA no lee ni repitiendo la foto. `422 invalid_dot` si la semana no es 01-53 o el año es futuro |
| `PATCH /api/v1/vehicles/{plate}/tyres/{dd\|di\|td\|ti}/sidewall` | `{confirmed: boolean}` | `200 Tyre` con `sidewall_review` = `confirmed` o `dismissed`: el mecánico confirma o descarta lo que la IA vio en el flanco |
| `POST /api/v1/vehicles/{plate}/confirm` | `{send: boolean}` | `200 {public_url, pdf_url, delivery}`; idempotente. Con `send: true` envía el informe por n8n |
| `POST /api/v1/vehicles/{plate}/send` | — | `202 {public_url, pdf_url, delivery}`: reenvía el informe por n8n |
| `GET /api/v1/reports/{token}` | — | `200 {plate, country, vehicle: {make, model, color, year, body_type}, summary, tyres: [{code, depth, spec: {raw_text, brand, model, dot} | null, sidewall_condition: {status, findings: [{type, severity, description}]} | null}], damages: [{part, type, severity, description}], technician: {name} \| null}` |

`Inspection` en v2:

```json
{
  "id": "…",
  "status": "draft | ready_for_review | confirmed",
  "created_at": "2026-11-28T15:45:05Z",
  "vehicle": { "plate": "1234ABC", "make": "SEAT", "model": "Ibiza", "country": "ES" },
  "history": [{ "date": "2026-05-12", "summary": "Cambio de neumáticos delanteros" }],
  "technician": { "id": "tec_1", "name": "Gaizka" },
  "threshold_mm": 3,
  "customer_threshold_mm": 3,
  "tyres": [{
    "code": "di",
    "photos": { "sidewall": { "id": "…", "url": null }, "tread": { "id": "…", "url": null } },
    "analysis_status": "pending | analysing | done",
    "spec": { "raw_text": "205/55 R16 91V DOT 3423", "confidence": 0.92, "...": "TyreSpec" },
    "depth": { "inner_mm": 4.5, "center_mm": 4.8, "outer_mm": 4.7, "min_mm": 4.5, "status": "ok", "source": "caliper_audio" },
    "evidence": [{ "zone": "inner", "photo_id": "…" }],
    "previous_code": "205/55 R16 91V DOT 3423",
    "new_code": "205/55 R16 91V DOT 3423",
    "matches": true,
    "error": null,
    "warnings": [],
    "sidewall_condition": { "status": "ok | warning | damaged | unknown", "findings": [{ "type": "crack", "severity": "medium", "description": "…", "bbox": [0.1, 0.2, 0.3, 0.1] }], "source": "gemini", "warnings": [] },
    "text_bbox": [0.3, 0.4, 0.2, 0.05],
    "dot_bbox": null,
    "simulated": false
  }],
  "video": { "id": "…", "analysis_status": "done" },
  "damages": [{ "id": "…", "part": "front_bumper", "type": "scratch", "severity": "low", "description": "…", "confidence": 0.81, "confirmed": false }],
  "report": { "public_url": "/r/{token}", "pdf_url": null },
  "delivery": null
}
```

### Profundidad con pie de rey (flujo nuevo)

Plan del equipo: la imagen deja de estimar los milímetros y se usa para el código, el estado del flanco y el mapa de calor. Por cada rueda el operario hace la foto del flanco y la de la banda, y mide con el pie de rey interior, centro y exterior:

1. **A mano o dictada.** Escribe los tres valores o pulsa «Dictar» y los dice en voz alta («interior 2,1, centro 3, exterior 2,2»). El audio va a `…/caliper`, que devuelve los mm y rellena los mismos campos para que el operario los revise. El frontend admite coma decimal.
2. **Umbral del cliente.** Si alguna zona queda por debajo de `Inspection.threshold_mm` (umbral de cambio de la ficha del cliente, `vehicles.threshold_mm`; `1.6` si no hay otro), la app pide en esa misma rueda una foto del pie de rey en esa ranura (`…/evidence` con la `zone`). No deja pasar de rueda sin ella.
   - El **semáforo no cambia**: `depth.status` sigue la tabla fija de la presentación (< 1,6 ilegal, < 3 cambiar, < 4 planificar). La preferencia del cliente es un aviso aparte.
   - `depth.below_threshold`: `true` si `min_mm` < `threshold_mm` (`null` sin profundidad). `customer_threshold_mm` es el de la ficha, `null` si el cliente no tiene preferencia (entonces `threshold_mm` = 1,6).
   - Al confirmar, el informe guarda `threshold_mm` (el de la ficha en ese momento) y `summary.customer_threshold` = `null` o `{threshold_mm, tyres: ["td"], message: "Según tu preferencia de cambio a 3 mm, conviene cambiar: trasera derecha."}`. El titular (`headline`) no cambia; el correo y el Telegram de n8n añaden `message` debajo.
3. **Siguiente rueda.** Al pulsar «Siguiente», el frontend guarda los mm con `PATCH …/tyres/{code}` y `source`. Las fotos siguen analizándose en segundo plano, sin esperar.

Mapa de calor y patrón de desgaste (implementado, `rules.with_wear_map`): en cuanto la rueda tiene los mm (dictados o escritos), `depth` lleva también:

- `sidewall_condition` (grietas, cortes, bultos) es orientativo: lo confirma el mecánico. Si es `warning` o `damaged`, la revisión lo enseña y el mecánico lo confirma o lo descarta (`PATCH …/tyres/{code}/sidewall`); cada rueda lleva `sidewall_review`: `confirmed | dismissed | null`. **Al cliente (informe web, PDF y correo) solo le llega el flanco confirmado**: sin confirmar, `sidewall_condition` va a `null` en el informe. Se guarda en `inspections.conditions.sidewall_review` (ver `docs/DEUDA.md`).
- `depth.wear_pattern`: `uniform | center | both_edges | inner_edge | outer_edge | patchy` (centro gastado = presión alta, bordes = presión baja, un lado = alineación).
- `depth.wear_map`: `{photo_id, tyre_bbox [x, y, w, h] 0–1, rows: 4, cols: 6, values, source: "caliper", confidence: "high", wear_pattern, twi_at_surface, warnings}`. `values` va de 0 (nuevo, 8 mm) a 1 (en el mínimo legal, 1,6 mm), columnas de interior a exterior, interpolado de los tres mm. Para pintarlo: 6 franjas verticales sobre `tyre_bbox` en la foto de banda. `warnings` puede traer `photo_caliper_mismatch` (la foto y lo dictado difieren 2 mm o más). `inner_side` (`left | right | null`) dice en qué lado de la foto queda el interior, para dar la vuelta al mapa al pintarlo encima: lo decide la foto (el flanco y la llanta que se ven son los de fuera, `inner_side_source: "photo"`) o, si la foto no lo deja claro, la posición de la rueda (`"position"`: izquierdas a la izquierda, derechas a la derecha).
- Sin mm no hay mapa: el que sale solo de la foto no es fiable y no se enseña.

Cómo lo resuelve el backend:

- La inspección vive en la tabla `inspections` de Supabase; `make`, `model` e `history` salen de `vehicles` y `vehicle_history`, y pueden venir a `null` o vacíos si la matrícula no estaba en la base de datos: en ese caso `POST /inspections` la da de alta en `vehicles` (solo la matrícula) para que su histórico se guarde desde esta visita.
- Las fotos se guardan en `inspection_photos` (una por rueda y vista; repetir una vista la sustituye y conserva su `id`). Cuando la rueda tiene las dos, se crea un trabajo en `tyre_jobs` con `image_path` = flanco y `tread_image_path` = banda (ver Cola de neumáticos). Si se repite una foto, los trabajos anteriores de esa rueda que el worker aún no había cogido se anulan (`failed`, `error: "superseded"`) y manda el último.
- La rueda está en `pending` hasta tener las dos fotos, en `analysing` mientras el trabajo está `pending` o `processing`, y en `done` cuando termina. Si el worker falla o no puede medir, la rueda pasa igualmente a `done` con `spec` o `depth` a `null`, y `error` o `warnings` rellenos, para que el mecánico la complete a mano.
- `previous_code`, `new_code` y `matches` comparan el código leído con el de la última visita (`matches` es `null` si no había). Se compara solo la medida: el DOT no cuenta (migración `10_tyre_code_ignores_dot.sql`). `warnings` reúne los avisos del worker (`spec.warnings` y `depth.warnings`), por ejemplo `low_quality_image`, para pedir repetir la foto.
- Una profundidad corregida con `PATCH` gana a la del worker y lleva `source: "manual"`. Semáforo de la profundidad mínima: `< 1.6 mm` ilegal, `< 3` cambiar, `< 4` planificar, resto ok.
- El vídeo sigue con el mock de `ai/vehicle360`: se analiza al momento y el archivo se descarta (ver la propuesta del vídeo 360° más abajo).
- La inspección pasa a `ready_for_review` cuando las 4 ruedas y el vídeo están en `done`.
- Crear una inspección para una matrícula con otra abierta descarta la anterior (`abandoned`).
- `GET /inspections` lista las de hoy (día de `Europe/Madrid`) sin las descartadas, la más reciente primero. Un borrador sale como `ready_for_review` si ya está listo.
- `tyres[].simulated`: `true` si el análisis lo hizo una copia antigua del worker falso (`result.worker = "fake"`, código `205/55 R16 91V DOT 3423` siempre). El front debería avisar ("Resultado simulado, repite las fotos") o el mecánico revisar la medida. Esas lecturas tampoco cuentan como `previous_code` de la siguiente visita (migración `14_last_code_ignores_fake.sql`, función `last_tyre_code`).
- Rendimiento (migración `15_inspection_bundle.sql`): cada lectura de la inspección es **una** petición a Supabase (RPC `inspection_bundle` / `current_inspection_bundle`) y la lista de hoy otra (`today_inspections`). Las URLs firmadas de Storage se cachean en el proceso hasta 5 min antes de caducar (`backend/app/signing.py`), así que no cambian en cada GET.

### Revisión automática: profundidad con el vídeo de la banda

Tras los datos del cliente el técnico elige **revisión semi-manual** (lo de arriba: foto de la banda y pie de rey) o **revisión automática**: en cada rueda, foto del flanco y **vídeo de la banda con la linterna** (móvil en horizontal a ras de suelo, a un palmo de la parte baja de la banda, con los dos bordes en la imagen, deslizándolo 5–10 cm de lado a lado sin girarlo; delanteras desde delante con el volante girado, traseras desde detrás). La profundidad de las tres zonas sale del vídeo **solo con OpenCV, por paralaje** (sin Gemini) y el resto del flujo (mapa de calor, vídeo 360°, revisión, informe) no cambia.

- `POST /api/v1/inspections` acepta `review_mode`: `semi_manual` (por defecto) o `automatic`. `Inspection.review_mode` lo devuelve (las inspecciones de antes salen `semi_manual`).
- `POST /api/v1/vehicles/{plate}/tyres/{code}/tread-video`: multipart `file` (`video/webm`, `video/mp4` o `video/quicktime`, ≤ 60 MB). **Síncrono** (3–5 s, como el dictado) → `200 {inner_mm, center_mm, outer_mm, min_mm, status, wear_pattern, confidence, confidence_label, method, warnings, photo_id, overlay, frame_url}`.
  - El fotograma más nítido, **enderezado (ranuras en vertical) y recortado a la banda**, se guarda como **foto de la banda** (`photo_id`; `frame_url` es su URL firmada): el análisis de la rueda arranca igual que con la foto y el desgaste se pinta sobre él. El vídeo se descarta.
  - `overlay` (también en `depth.estimate.overlay`), coordenadas en fracciones 0–1 de ese fotograma: `{frame: "straightened", band: [x0, x1], inner_side: left | right | null, rows: 4, grooves: [{x, width, mm, strips: [mm | null × 4], zone: inner | center | outer | null}], wear_grid: 4 × 6}`. `grooves` va de izquierda a derecha de la imagen; `strips`, de arriba abajo; `wear_grid` (0 = nuevo, 1 = mínimo legal) con columnas de interior a exterior. Interior a la izquierda en `di` y `td` (delanteras desde delante, traseras desde detrás).
  - `depth.wear_map` de una rueda medida por vídeo: `source: "video"`, `tyre_bbox` = la banda en el fotograma y las filas de `wear_grid` (variación medida a lo largo de la banda) con las columnas ajustadas a los mm guardados.
  - Los mm quedan guardados como `depth` con `source: "video_auto"` y `depth.estimate = {method: "parallax", confidence (0–1), confidence_label (low | medium | high), frames_used, pairs_used, raw_mm (sin calibrar), spread_mm, scale: {tyre_width_mm, tyre_width_source: sidewall | previous_visit | assumed, distance_mm, band_px}, calibration, warnings, photo_id}`. El operario puede corregirlos con el `PATCH …/tyres/{code}` de siempre (`source: "manual"`); si pulsa «Siguiente» sin tocarlos, el front manda `source: "video_auto"` y se conserva `estimate`.
  - Zonas por debajo de `threshold_mm`: el fotograma queda como evidencia (`tyre_evidence` con `source: "video"`), no hace falta la foto del pie de rey. Si el operario corrige los mm a mano, vuelve a pedirse.
  - Escala: la medida del neumático (205 en 205/55 R16) que ya ha leído el worker en el flanco de esta inspección o, si aún no ha terminado, la de la visita anterior; sin ninguna, 205 mm y `tyre_width_assumed`.
  - `warnings`: `tyre_width_assumed`, `tread_edges_not_visible` (no se ven los dos bordes de la banda: escala a un palmo supuesto), `zone_interpolated` (una zona sin ranura medida sale de la media de las otras), `tread_orientation_rotated` (vídeo en horizontal: el interior puede ir cambiado), `tread_side_unknown`. Sin medida (`422`): `no_parallax` (el móvil ha girado en vez de desplazarse), `too_little_motion`, `grooves_not_found`, `video_too_short`, `video_unreadable`.
  - Errores: `415 invalid_media_type`, `413 video_too_large`, `422 tread_not_measured` (con `warnings` y `photo_id`; el front deja escribir los mm), `503 tread_video_unavailable` (imagen sin OpenCV).
- `GET /reports/{token}`: `depth.estimate` solo lleva `{method, confidence_label}`.
- Cómo se calcula: [`ai/tyres/tread_video.py`](../ai/tyres/tread_video.py) y su sección en [`ai/tyres/README.md`](../ai/tyres/README.md).
- El front ya no usa el vídeo: la revisión automática pasa a ser la foto del testigo de cada ranura (abajo). El endpoint sigue disponible.

### Revisión automática: foto del testigo de cada ranura (la que usa el front)

El modo se elige **en cada rueda** y lo elige el técnico («Semiautomática»: pie de rey, como arriba; «Automática»). Recepción ya no lo elige: `POST /inspections` sigue aceptando `review_mode`, pero el front manda siempre `semi_manual` y solo sirve como modo con el que empiezan las ruedas.

- `POST /api/v1/vehicles/{plate}/tyres/{code}/groove-photo`: multipart `file` (JPEG, PNG, WebP o HEIC, ≤ 25 MB) y `groove` (1 = interior, 2 = centro, 3 = exterior; si hay dos ranuras centrales, se fotografía la que mejor se vea). Síncrono (< 1 s), solo OpenCV ([`ai/tyres/groove_photo.py`](../ai/tyres/groove_photo.py)): el testigo de 1,6 mm es la regla. → `200 {groove, depth_mm, sigma_mm, confidence (low | medium | high), lines, band: [x0, x1], scale, warnings, frame_path, frame_url}`.
  - `lines` = las tres líneas a lo largo de la ranura, como las marca el técnico: `{axis: "x", surface (borde superior, rojo), twi (canto del testigo, azul), floor (nivel base, verde)}` como posición horizontal (fracción del ancho de la foto original, `frame_url`) en la fila `y_measure` (a media altura del testigo); `slope` (inclinación de la ranura, dx/dy en fracciones), `twi_y` y `y: [y0, y1]` (tramo donde se dibujan). `mm = 1,6 × (floor − surface) / (floor − twi)`; `scale` (k) = 1.
  - `sigma_mm`: incertidumbre de la foto (pocos px entre la base y el canto o la inclinación sin seguir → más). `confidence`: `high` ≤ 0,8 mm, `medium` ≤ 1,5, `low`.
  - `warnings`: `surface_not_found`, `floor_not_found` (esa línea se ha supuesto), `slope_not_found`, `twi_edge_weak`, `twi_not_found`, `lines_inconsistent`, `invalid_image`.
  - Errores: `415 invalid_media_type`, `413 photo_too_large`, `422 invalid_image`, `503 groove_photo_unavailable`.
- Prior de la rueda (en el front al rellenar las zonas, y `apply_tyre_prior`): media de las tres ranuras ponderada por 1/σ²; cada ranura se acerca a ella tanto más cuanto menos segura es (desviación entre ranuras de 1 mm), como mucho ±2 mm, y todo entre 1 y 8,5 mm.
- Zonas: interior = ranura 1, centro = ranura 2, exterior = ranura 3 (ya con el prior). Las líneas no se mueven: si no cuadran, se repite la foto o se escriben los mm.
- `PATCH …/tyres/{code}` con `source: "photo_auto"` y `grooves: [{groove, depth_mm (con el prior), raw_depth_mm, sigma_mm, confidence, lines, frame_path}]` (el `frame_path` tiene que ser de esa rueda: si no, `422 invalid_grooves`). Se guarda `depth.estimate = {method: "twi_photo", confidence_label (la de la ranura menos segura), grooves}` y la foto de la ranura de cada zona bajo el umbral del cliente queda como evidencia (no hace falta la foto del pie de rey).
- El mapa de calor sale de los mm, como con el pie de rey.

### Identificación del técnico (v2)

El técnico se identifica al abrir la app acercando su tarjeta NFC al móvil, o con un PIN como plan B, y la inspección queda firmada con su nombre. El UID es el número de serie de la tarjeta tal como lo da Web NFC: hexadecimal en minúsculas separado por `:`.

| Método y ruta | Entrada | Salida |
| --- | --- | --- |
| `POST /api/v1/auth/nfc` | `{uid: "04:60:50:b0:8f:61:80"}` | `200 {technician: {id, name, username, employee_id, role, workshop}}` o `401` |
| `POST /api/v1/auth/pin` | `{pin: "1234"}` | `200 {technician: {id, name, username, employee_id, role, workshop}}` o `401` |
| `POST /api/v1/technicians` | `{name, pin, nfc_uid?}` (+ `Authorization: Bearer` si viene de Auth0) | `201 {technician: {…}}` como `/auth/pin`; `409 pin_taken` o `409 card_taken` si el PIN o la tarjeta ya son de otro técnico. Con token, guarda el `sub` de Auth0 para que su tarjeta valga en `/auth/nfc` |

Los técnicos están en la tabla `technicians` (seed: `tec_1`, Gaizka, PIN `1234`). El frontend envía la cabecera `X-Technician-Id` en cada petición, también con Auth0 mientras el backend no valide el JWT, y el backend la guarda en `Inspection.technician = {id, name}` al crear la inspección. El informe público incluye `technician: {name}`.

**Con Auth0 (premio del patrocinador, pendiente en el backend: todavía no valida el JWT):** el técnico inicia sesión con Auth0 Universal Login y cada petición lleva `Authorization: Bearer <access token>`. El backend validará el JWT (issuer `https://{AUTH0_DOMAIN}/`, audience `AUTH0_AUDIENCE`). Después, `POST /auth/nfc` comprobará que el UID coincide con el `app_metadata.nfc_uid` del usuario autenticado: Auth0 autentica y el NFC demuestra que el técnico está delante del coche. Hoy `/auth/nfc` solo busca el UID en `technicians` e ignora el token.

## Worker real de neumáticos (ai/tyres)

Cada rueda expone, además de `spec` (con `brand` y `model`), lo que devuelve el worker de Eric:

- `sidewall_condition`: `status` `ok | warning | damaged | unknown` (`unknown` = el flanco no se ve bien; nunca `ok` sin verlo) y `findings` con `type` (`crack | cut | bulge | puncture | abrasion | other`), `severity`, `description` y `bbox` `[x, y, w, h]` 0–1 sobre la foto del flanco.
- `text_bbox` / `dot_bbox`: dónde están la medida y el DOT en la foto del flanco (0–1), para pintarlos.
- `warnings` que el front debe enseñar: `size_not_read` (repetir la foto del flanco o meter la medida a mano), `dot_from_ai` ("DOT leído por la IA, confírmalo"; Gemini 4 Hydrogen, 27/30 bien y ninguno erróneo en las fotos validadas), `dot_not_found` (no hay fecha en esa cara: p. ej. solo `DOT U3AE 1DW`, que son códigos de fábrica), `invalid_image` / `low_quality_image` (repetir la foto) y, de la banda, `twi_at_surface` (un testigo de 1,6 mm está a ras: avisar de posible rueda bajo el mínimo legal).
- El worker no mide `depth`: la profundidad la dicta el operario con el pie de rey. El mapa de calor se calcula con esos mm (ver arriba, `depth.wear_map`).

## Envío del informe por n8n (implementado en el backend)

Contrato D de [`rodi-vision-contexto.md`](../rodi-vision-contexto.md). Workflow importable y puesta en marcha en [`infra/n8n/`](../infra/n8n/README.md).

- `POST /vehicles/{plate}/confirm` con `{send: true}` congela el informe y lanza el envío. Con `send: false` solo confirma. Un segundo `confirm` no reenvía si ya está `sending` o `sent`. **El frontend todavía confirma con `send: false`**: hasta que lo cambie, el envío se lanza con `POST /vehicles/{plate}/send`.
- `POST /vehicles/{plate}/send` reenvía siempre (botón "Reenviar").
- `Inspection.delivery` = `null` o `{status: "sending" | "sent" | "send_failed", channel, message_id, error, updated_at, attempt, attempts}`. `attempt` es el id del envío en curso y `attempts` los intentos del webhook. El webhook se reintenta ante error de red o 5xx (esperas de 2, 10 y 30 s, 4 intentos); un 4xx no se reintenta. Un `sending` de más de 10 min se devuelve como `send_failed` con `error: "timeout"` (la tarea se perdió) y se puede relanzar. El `status` de la inspección sigue siendo `confirmed` (no pasa a `sent`, para no romper el front).
- El informe lleva `summary: {worst_tyre_status, damages_count, headline}`. `headline` es la recomendación por eje: `Cambiar el eje trasero`, `Cambiar los cuatro neumáticos`, `Planificar el cambio del eje delantero`, `Neumáticos en buen estado` o `Revisión de neumáticos incompleta` (alguna rueda sin profundidad), con `(por debajo del mínimo legal)` si alguna rueda es ilegal. `worst_tyre_status` es `illegal`, `replace`, `plan`, `unknown` u `ok`.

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
  "callback_url": "{PUBLIC_BASE_URL}/api/v1/inspections/{id}/delivery",
  "delivery_attempt": "…uuid…"
}
```

`customer` lleva también `telegram_chat_id` (`vehicles.owner_telegram_chat_id`, o `TELEGRAM_DEFAULT_CHAT_ID` del `.env` si el cliente no tiene; `null` si no hay ninguno). n8n envía por cada canal que tenga dato: correo si hay `email`, Telegram si hay `telegram_chat_id`.

n8n → backend: `POST {callback_url}` con la misma cabecera, una sola vez tras probar los dos canales:

```json
{
  "status": "sent",
  "channel": "email,telegram",
  "message_id": "<id del correo o del primer canal enviado>",
  "error": "telegram: chat not found",
  "channels": {
    "email":    { "status": "sent",    "message_id": "<…>", "error": null },
    "telegram": { "status": "failed" , "message_id": null,  "error": "chat not found" }
  },
  "delivery_attempt": "…el del webhook…"
}
```

`delivery_attempt` es el que mandó el backend: si no coincide con el del envío en curso (por un «Reenviar» posterior), el backend responde `200` con el estado actual y `ignored: true` sin cambiarlo; sin el campo se acepta igual. `status` es `sent` si **algún** canal ha llegado; `channel` lista los que han llegado; `channels[x].status` es `sent`, `failed` o `skipped` (sin dato de contacto). Respuesta `200 delivery` (con `channels`), o `401` si el secreto no coincide. Si el cliente no tiene ni email ni Telegram, n8n no está configurado, el webhook falla o el backend tiene un error, el envío queda en `send_failed` con `error` (`no_customer_contact`, `n8n_not_configured`, `webhook: …`, `backend: …`).

Los datos de contacto salen de `vehicles.owner_name`, `owner_email`, `owner_phone` y `owner_telegram_chat_id`.

## Informe PDF (implementado en el backend y en n8n)

Maqueta, origen de cada dato y lo que falta por persona: [`INFORME-PDF.md`](INFORME-PDF.md). Migración `13_report_pdf.sql` (nº de orden, km, condiciones y bucket `reports`). Todo es **opcional para el front**: lo que ya funcionaba no cambia.

### Front → backend: datos de la entrada

`POST /api/v1/inspections` acepta además (todos opcionales):

```json
{ "plate": "1543LBN", "country": "ES",
  "make": "Renault", "color": "blue", "year": 2018, "owner_dni": "…", "owner_email": "…",
  "owner_name": "Laura", "owner_phone": "600 123 456", "threshold_mm": 3,
  "model": "Clio", "odometer_km": 84512, "conditions": { "wet": true } }
```

- `make`, `color`, `year`, `owner_dni` y `owner_email` solo se usan al dar de alta una matrícula nueva (lo que ya hace el front). `color` es un código: `white | black | grey | silver | blue | red | green | yellow | orange | brown | beige | other`; el PDF lo escribe en castellano.
- `model`, `odometer_km` (0–2 000 000) y `conditions.wet` son nuevos. Si no vienen, el PDF deja la línea en blanco, como el ejemplo. El formulario de la ficha ya pide modelo y km.
- `owner_name` (≤ 80, el saludo del correo), `owner_phone` (`+34 600 123 456`, cifras, espacios, guiones y paréntesis) y `threshold_mm` (preferencia de cambio del cliente, 1,6–8 mm) van a `vehicles`. `threshold_mm` se guarda siempre que venga, también a `null` (el cliente vuelve al mínimo legal); el resto, solo si viene relleno.

`PATCH /api/v1/vehicles/{plate}/inspection` corrige esos datos hasta confirmar; solo cambia lo que viene → `200 Inspection`, `409 inspection_confirmed` si ya está confirmada, `422` si un valor no es válido:

```json
{ "odometer_km": 84512, "conditions": { "wet": true },
  "vehicle": { "make": "Renault", "model": "Clio", "color": "blue", "year": 2018 } }
```

`Inspection` añade:

```json
{
  "order_number": "RV-20261127-0042",
  "odometer_km": 84512,
  "conditions": { "wet": true },
  "centre": "RODI Lleida",
  "suggestions": null,
  "report": { "public_url": "/r/{token}", "pdf_url": "https://…/storage/v1/object/sign/reports/…pdf?token=…" }
}
```

- `order_number`: lo pone la base de datos al crear la inspección (`RV-AAAAMMDD-NNNN`).
- `centre`: el taller del técnico (`technicians.workshop`).
- `suggestions`: `{color, make, model}` del 360 cuando Josep lo añada; hoy `null`.
- `pdf_url`: URL firmada de 7 días. Tras confirmar, el PDF tarda unos segundos en generarse: hasta entonces es `null`. También viene en la respuesta de `POST /vehicles/{plate}/confirm` cuando ya existe.
- `GET /api/v1/reports/{token}/pdf` → `302` a la URL firmada (si aún no existe, lo genera en el momento), `404 report_not_found` o `503 pdf_unavailable`.

### Informe congelado (`report`) y `GET /reports/{token}`

Al confirmar se añaden (los campos de antes no cambian):

```json
{
  "order_number": "RV-20261127-0042",
  "date": "2026-11-27",
  "odometer_km": 84512,
  "centre": "RODI Lleida",
  "conditions": { "wet": true },
  "vehicle": { "make": "Renault", "model": "Clio", "color": "blue", "year": 2018 },
  "damages": [{
    "n": 1, "id": "dmg_004", "part": "front_bumper", "type": "scratch", "severity": null, "location": "near_wheel_arch",
    "zone": "Paragolpes delantero, junto al paso de rueda",
    "description": "Rozadura en el paragolpes delantero.",
    "status": "confirmed | pending",
    "evidence": { "storage_path": "…/evidence/cardd-000150.jpg", "bbox": [0.40, 0.67, 0.19, 0.15] }
  }],
  "undamaged_groups": ["laterales", "techo", "capó", "lunas", "llantas", "ópticas"],
  "summary": { "…": "…", "bodywork_text": "No se han detectado golpes ni piezas dañadas. Se han anotado 2 puntos menores que se revisarán junto al cliente, con el vehículo seco, antes de firmar." }
}
```

- `damages` lleva los **confirmados** y los **pendientes** principales ("Pendiente de verificar"); nunca los descartados por el mecánico o por Gemini, ni los `review_only` sin confirmar. `summary.damages_count` cuenta los dos.
- `zone` y `description` en castellano: la pieza y la zona salen del daño o, si no las tiene, de `gemini_review`.
- `evidence` es la primera captura del 360; `GET /reports/{token}` la devuelve como `{url, bbox}` (URL firmada) para el coche 3D. El front debería enseñar `status` ("Pendiente de verificar") en los pendientes.
- `GET /reports/{token}` no devuelve la ruta interna del PDF ni datos de contacto; el PDF lleva el nombre del cliente.

### Backend → n8n

El webhook añade `order_number`, `pdf_filename` (`Informe-RodiVision-{matrícula}-{AAAA-MM-DD}.pdf`), `pdf_url` y **`pdf_base64`** (el PDF entero, 1–2 MB). n8n lo adjunta al **correo** y lo manda por **Telegram como documento**, con un pie corto (titular, resumen y enlace). Sin PDF (`pdf_base64: null`, si falla la generación) se envía como antes, sin adjunto.

### 360 (Josep) → backend (pendiente)

```json
"video": {
  "…": "…",
  "cover": { "storage_path": "{inspection}/{video}/cover.jpg", "timestamp_s": 0.5 },
  "suggestions": { "color": "blue", "make": "Renault", "model": "Clio" }
},
"damages": [{ "…": "…", "part": "front_bumper", "location": "near_wheel_arch" }]
```

- `cover`: fotograma con el coche entero, mejor frontal ¾. Sin portada, el PDF usa el fotograma del primer daño.
- `suggestions.color` con los mismos códigos de color.
- `location` (`near_wheel_arch | near_panel_edge | lower_area | upper_area | center | unknown`) y `part` en el primer nivel del daño; hoy el backend los toma de `gemini_review` si faltan. La primera `evidence_view` es la que sale en el PDF.

## Cola de neumáticos (Supabase)

Esquema en [`supabase/migrations/`](../supabase/migrations/) (de `01_` a `10_`). Fotos en el bucket privado `tyre-images`; la cola es la tabla `tyre_jobs`.

**Un solo worker contra HackEPS26 a la vez.** La cola es compartida por todo el equipo: el worker real es `ai/tyres/worker.py`. El `fake_worker` se ha borrado; si alguien tiene una copia antigua encendida, compite con el real y mete resultados simulados (`result.worker = "fake"`). El 28/11 seguía uno encendido (último trabajo a las 22:21, `2479MFY`): sus ruedas salen con `simulated: true` y no se usan como código anterior.

Propuesta pendiente de acordar con Eric (no aplicada): que `complete_tyre_job` rechace `p_result->>'worker' = 'fake'` con una excepción, para que el trabajo vuelva a la cola y lo coja el worker real. Texto en `14_last_code_ignores_fake.sql`.

### Front → backend (escaneo suelto, para pruebas)

| Método y ruta | Entrada | Salida |
| --- | --- | --- |
| `POST /api/v1/tyres/scans` | multipart `plate`, `position` (`dd`/`di`/`td`/`ti` en mayúsculas o minúsculas, o el nombre largo), `file` (JPEG/PNG/WebP) | `202 {scan_id, status: "pending", plate, position, vehicle_found, previous_code}` |
| `GET /api/v1/tyres/scans/{scan_id}` | — | `200 {scan_id, status, plate, position, previous_code, new_code, matches, confidence, error, image_url, created_at, finished_at}` |
| `GET /api/v1/vehicles/{plate}/tyres` | — | `200 {vehicle, tyres: {front_left: code\|null, ...}}` o `404` |

En la BD y en estas respuestas la posición usa el nombre largo (`front_right`, `front_left`, `rear_right`, `rear_left`). `status`: `pending` → `processing` → `done` \| `failed`. `matches` es `null` si el vehículo no tenía código anterior. `image_url` es una URL firmada de 1 h.

### Backend ↔ worker de visión (Eric)

El worker usa el cliente de Supabase con la service key y llama a tres funciones RPC:

1. `claim_tyre_job()` → lista con 0 o 1 trabajo, que pasa a `processing`. Es atómico: varios workers no cogen el mismo. Un trabajo en `processing` más de 5 min vuelve a estar disponible.
2. Descarga `image_path` (flanco) y, si viene, `tread_image_path` (banda) del bucket `tyre-images` y ejecuta el modelo. El trabajo trae `plate`, `position` y `previous_code`. Los trabajos de `/tyres/scans` solo tienen `image_path`; los de una inspección llevan `inspection_id`.
3. `complete_tyre_job(p_id, p_new_code, p_matches?, p_confidence?, p_result?)` → `done`. Si `p_matches` no se pasa, la BD compara `p_new_code` con `previous_code` ignorando espacios, mayúsculas y el DOT (`… DOT 3423`).
   O bien `fail_tyre_job(p_id, p_error)` → `failed`.

Para la inspección v2, `p_result = {spec, depth}` con los modelos de `ai/tyres` tal cual:

- `spec`: `TyreSpec.model_dump()` (al menos `raw_text`; `warnings` se muestra al mecánico).
- `depth`: `TreadDepth.model_dump()` (`inner_mm`, `center_mm`, `outer_mm`; si alguna es `null`, el mecánico la introduce en la revisión). El backend recalcula `min_mm` y `status`.

Al pasar a `done`, un trigger crea el vehículo si no existía y guarda la lectura en `tyre_readings`, así la siguiente visita ya tiene `previous_code`.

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

Referencia ejecutable: `ai/tyres/worker.py` (`--local flanco.jpg banda.jpg` para probar sin tocar la cola).

## Propuesta: vídeo 360° (pendiente de acordar con Josep)

Hoy el backend descarta el vídeo y pone un daño de ejemplo. Propuesta para integrarlo igual que los neumáticos, sin servicio HTTP ni volumen compartido:

1. `POST /vehicles/{plate}/video` sube el vídeo al bucket privado `walkaround-videos` (`{matrícula}/{inspección}/walkaround.{ext}`), crea un trabajo en `video_jobs` y responde `202 {video_id}`. `video.analysis_status` pasa a `analysing`.
2. El worker de Josep reclama con `claim_video_job()`, descarga el vídeo y lo analiza con el protocolo `front_start_ccw` (empezar frente al morro y rodear el coche en sentido antihorario).
3. Sube los fotogramas de evidencia al bucket `walkaround-frames` y termina con `complete_video_job(p_id, p_damages, p_result?)`, o `fail_video_job(p_id, p_error)`.
4. `p_damages` es una lista de `Damage` del [documento Rodi Vision](../rodi-vision-contexto.md) (`id`, `type`, `part` de `VehiclePart`, `severity`, `description`, `confidence`, `evidence: {timestamp_s, frame_path, bbox}`), con `confirmed: false`.
5. El backend deriva `video.analysis_status` y `damages` del último trabajo, como hace con las ruedas, y sirve los fotogramas con URL firmada en `evidence.frame_url`.

Hasta que esté, el mock `mock_walkaround_damage()` define la forma del daño que espera el front.

### Coche 3D del informe

Al confirmar, el backend pasa a Gemini el fotograma de la primera captura de un daño del 360° y guarda en `report.vehicle.body_type` la carrocería (`hatchback`, `sedan` o `suv`) y, si la ficha no tiene color, el que ve (`color`). Sin capturas o si Gemini falla: `hatchback` y el color de la ficha. Cada daño del informe lleva `id`, `part`, `location` y `evidence: {url, bbox}` (la captura se firma al abrir el informe); el frontend pinta un punto por daño en su pieza.

### Mapa de calor de la banda en el informe

Cada rueda del informe lleva `depth.wear_map` (de `ai/tyres`, 4 × 6, columnas de interior a exterior, 0 = nuevo, 1 = mínimo legal) y `depth.wear_pattern`. Al confirmar se guarda también la ruta de la foto de banda; `GET /reports/{token}` la devuelve firmada en `tyres[].tread_photo_url` (sin la ruta interna). El frontend pinta la banda con el mapa y, al tocarla, la amplía sobre la foto (en `tyre_bbox`).

### Ficha de una matrícula conocida

`GET /vehicles/{plate}` devuelve `{plate, make, model, color, year, owner_email, owner_name, owner_phone, threshold_mm, owner_dni_hint, last_visit}` (el DNI solo con sus 4 últimos caracteres: `•••••678Z`) para que el técnico compruebe la ficha sin volver a teclearla. `last_visit` = `{odometer_km, date}` de la última inspección con km (no descartada), o `null`: el front la enseña junto al campo de km y avisa si se escriben menos. `POST /inspections` con una matrícula conocida guarda en `vehicles` los campos que lleguen (correo, nombre, teléfono, marca, modelo, color, año y DNI válido); lo que no llega no se borra, salvo `threshold_mm`, que se guarda siempre que venga.

### Recepción y mecánico

Los técnicos tienen `role`: `recepcion` o `tecnico` (mecánico). Recepción registra la entrada y la asigna:

| Método y ruta | Entrada | Salida |
| --- | --- | --- |
| `GET /api/v1/technicians` | — | `200 [{id, name, busy, done, recommended}]`: los mecánicos con su carga de hoy (`busy` = en curso o por revisar, `done` = confirmados); `recommended` = el más libre (empate: el que menos ha hecho) |
| `GET /api/v1/technicians/staff` | — | `200 [{id, name, role, has_card}]`: todo el personal del centro (recepción y mecánicos) y si tiene tarjeta NFC. Solo recepción del centro (`403 reception_only`) |
| `PUT /api/v1/technicians/{id}/card` | `{nfc_uid}` | `200 {id, name, role, has_card: true}`: recepción vincula o cambia la tarjeta de alguien de su centro; la anterior deja de valer. `409 card_taken` si es de otro técnico, `404 technician_not_found` si no es del centro, `403 reception_only` |
| `PUT /api/v1/technicians/{id}/pin` | `{pin}` (4-8 cifras; la app lo genera con `crypto.getRandomValues`) | `200 {id, name}`: recepción pone un PIN nuevo a alguien de su centro que ha olvidado el suyo; el anterior deja de valer. `409 pin_taken`, `404 technician_not_found`, `403 reception_only` |
| `POST /api/v1/inspections` | lo de siempre + `assigned_to` (id del mecánico) | `201 Inspection` con `technician` = el mecánico; se guarda `received_by` = quien la registró |

`GET /inspections`: recepción ve todas las del taller; el mecánico, las suyas. Cada fila lleva `technician: {id, name}` y `received` (la registró recepción). El frontend muestra «Asignada» al mecánico y, al tocarla, empieza por las ruedas. Usuario de demo: Marta (recepción), PIN `5678` (migraciones `16_reception_assignment.sql` y `18_staff_names.sql`).

### Auth0 = la cuenta del taller

La cuenta de Auth0 identifica al **taller**, no a la persona: el jefe de taller o recepción la activa una vez en cada dispositivo (p. ej. con un alias del correo del responsable, `nombre+rodilleida@gmail.com`) y la sesión se queda. Cada persona se identifica con su tarjeta NFC o su PIN; «Salir» solo quita a la persona. En producción, el `sub` de esa cuenta tiene que estar en `AUTH0_OPERATOR_SUBJECTS` (Cloud Run). El alta de técnicos ya no ata el técnico a la cuenta de Auth0, y cualquier cuenta autorizada del taller puede ver y enviar por correo los informes confirmados.

### Varios centros

Tabla `workshops` (`lleida` = RODI Lleida, `tarragona` = RODI Tarragona) con `auth0_sub` = la cuenta de Auth0 de cada centro. Técnicos e inspecciones llevan `workshop_id`; clientes, vehículos e historial se comparten en toda la red. El centro de cada petición (`backend/app/workshops.py`): el de la cuenta de Auth0 del dispositivo, vinculada a mano (`auth0_sub`) o **por su correo**, que lleva el centro antes de la @ (`taller+rodilleida@gmail.com` → Lleida, `taller+roditarragona@gmail.com` → Tarragona; el correo sale del claim `https://rodi-vision/name` de la Action o de `/userinfo`); si no, la cabecera `X-Workshop-Id` (el que se elige en el dispositivo, en la pantalla de la tarjeta); si no, Lleida.

| Método y ruta | Salida |
| --- | --- |
| `GET /api/v1/workshops` | `200 [{id, name}]` |
| `GET /api/v1/workshops/current` | `200 {id, name, source}`; `source` = `account`, `device` o `default` |

Una tarjeta o PIN de otro centro da `403 other_workshop`. `GET /technicians`, `GET /inspections` y la asignación solo ven el propio centro; asignar a un mecánico de otro centro da `422 other_workshop`. Personal de demo de Tarragona: Laura (recepción, PIN `6789`) y los mecánicos Jordi Vidal (`4321`), Núria Puig (`4322`) y Sergi Ferrer (`4323`). Lleida: Marta (recepción, `5678`) y los mecánicos del equipo. Con el correo no hace falta vincular nada (si un correo no lleva el centro: `update workshops set auth0_sub = 'auth0|…' where id = 'lleida';`). En producción, el `sub` de cada cuenta de centro tiene que estar en `AUTH0_OPERATOR_SUBJECTS`.

**Alta de técnicos:** solo recepción, en su centro (`POST /technicians` con `X-Technician-Id` de recepción; si no, `403 reception_only`). En la app, «Dar de alta un técnico» está en el inicio de recepción; la pantalla de la tarjeta ya no permite darse de alta.
