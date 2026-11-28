# Rodi Vision · Planning del equipo y contratos de API

> Contexto del proyecto para HackEPS 2026 (reto RODI Motor Services). Equipo: Gaizka (frontend), Arnau (backend), Eric (servicio de neumáticos), Lluis (servicio 360°). Última actualización: 28/11/2026.
>
> Objetivo: app web móvil para que el recepcionista/mecánico de un taller RODI haga la inspección de entrada de un vehículo (4 neumáticos + vuelta de 360° en vídeo) y genere un informe para el cliente en menos de 3 minutos. El informe se envía en PDF por n8n con un QR y un enlace a una versión interactiva con un modelo 3D del coche donde se marcan los daños detectados.

## El reto y qué condiciona el diseño

Hay 1.200 puntos en 5 niveles y el 60 % de la nota sale de ellos: el nivel 5 (360°, 400 pts) y el nivel 3 (profundidad, 300 pts y desempate) son donde se gana.

| Nivel | Qué hay que hacer | Puntos | Cómo se corrige | Dueño |
| --- | --- | --- | --- | --- |
| 1 · Descifrar el código | De texto transcrito (205/55 R16 91V 3423) a campos | 100 | Script automático | Eric |
| 2 · Leer el flanco | Lo mismo, desde una foto real del flanco | 200 | Script automático | Eric |
| 3 · Profundidad del dibujo | mm en zona interior, centro y exterior, con 1–3 fotos | 300 | Script: error medio ≤ 0,5 mm = completo, ≤ 1 mm = parcial | Eric |
| 4 · Informe para el cliente | Profundidad por rueda + recomendación (semáforo) | 200 | Jurado | Arnau + Gaizka |
| 5 · Vuelta de 360° | Daños localizados en el coche, con foto | 400 | Jurado | Lluis + Gaizka |

Resto de la nota: 20 % utilidad real (rápido para el recepcionista, claro para el cliente), 10 % calidad técnica (robustez con fotos malas, código claro), 10 % presentación. En caso de empate gana quien tenga menos error en el nivel 3.

Lo que esto implica para la arquitectura:

- **Los niveles 1–3 se corrigen con un script, no con la app.** El script recibe imágenes y devuelve un JSON por elemento, así que la lógica de Eric tiene que ser una librería que se pueda llamar tanto desde la API como desde una CLI.
- **Los 3 minutos son del recepcionista, no del procesado.** El tiempo de cálculo no penaliza, así que el análisis puede ser asíncrono: mientras se fotografía la siguiente rueda, la anterior ya se procesa.
- **Todo dato automático debe poder corregirse a mano.** Si un nivel falla se introducen los datos manualmente y los siguientes siguen puntuando, y además el mecánico tiene que revisar antes de confirmar.
- **Semáforo fijado por RODI:** < 1,6 mm ilegal · 1,6–3 mm cambiar · 3–4 mm planificar · ≥ 4 mm correcto (nuevo ≈ 8 mm).
- **Se puede usar una referencia en la foto** (moneda de 1 €, unos 3,5 mm hasta el borde dorado; testigos de desgaste a 1,6 mm) y APIs de IA, indicándolo en el README.
- **Basta con una web móvil.** El móvil hace de cámara y el cálculo corre en el portátil o en la nube.
- **Entregables:** repo + README, script de corrección, prototipo en el móvil que funcione, demo de 5–10 min con vídeo de reserva.
- **Extra del nivel 5:** comparar la vuelta de entrada con la de salida. Si el modelo de datos guarda la inspección por "momento" (entrada/salida), sale casi gratis.
- **Datos de RODI:** no se pueden publicar ni reutilizar fuera de la HackEPS.

## Arquitectura y cómo interactúan

```
┌─────────────────────────────────┐              ┌─────────────────────────────────┐
│ Frontend · React · Gaizka       │              │ Cliente del taller              │
│ Móvil: captura guiada, revisión │              │ Recibe email con PDF + QR       │
│ Informe interactivo con 3D      │              │ Abre el informe en /r/{token}   │
└───────────────┬─────────────────┘              └───────┬─────────────────▲───────┘
                │ REST /api/v1 (ida y vuelta)             │ GET /reports/{token}
                ▼                                         ▼                 │
┌─────────────────────────────────────────────────────────────┐           │ email + PDF
│ Backend · FastAPI · Arnau                                   │           │
│ Dueño de la Inspection: guarda, orquesta y fusiona          │           │
│ Semáforo, PDF, token público y aviso a n8n                  │           │
└──────┬──────────────────────┬──────────────────────┬────────┘           │
       │ HTTP síncrono        │ job + polling        │ webhook y callback │
       ▼                      ▼                      ▼                    │
┌──────────────────┐  ┌──────────────────┐  ┌──────────────────┐          │
│ Neumáticos·Eric  │  │ 360° · Lluis     │  │ n8n · Arnau      │──────────┘
│ Niveles 1–3      │  │ Nivel 5, jobs    │  │ Webhook: email   │
│ API HTTP + CLI   │  │ Daños + frames   │  │ Callback entrega │
└──────────────────┘  └────────┬─────────┘  └──────────────────┘
                               ┆
┌────────────────────────────────────────────────────────────────────────┐
│ storage/ compartido (backend y 360): fotos, vídeo, fotogramas, PDF     │
└────────────────────────────────────────────────────────────────────────┘
```

El móvil solo habla con el backend; los servicios de Eric y Lluis no se conocen entre sí y solo los llama Arnau. Flujo de una inspección: el frontend crea la inspección y sube cada foto al momento → el backend llama al servicio de neumáticos por rueda y lanza un job 360 con el vídeo → el frontend hace polling hasta `ready_for_review` → el mecánico corrige y confirma → el backend genera PDF y token y avisa a n8n → el cliente recibe el email y abre el informe interactivo.

## Responsabilidades por miembro

El PDF, n8n y el informe interactivo no tenían dueño en el esquema inicial: PDF + n8n para Arnau y el visor 3D para Gaizka, con Lluis entregando el mapeo de piezas. Gaizka queda como el más cargado, así que el 3D tiene plan B (ver Riesgos).

### Gaizka · Frontend (React, web móvil)

Consume solo la API pública del backend. Nunca habla directamente con los servicios de datos.

- [ ] Flujo guiado de captura en móvil: datos del vehículo → 4 ruedas (flanco + 1–3 fotos de banda) → vídeo 360° → revisión → confirmar
- [ ] Overlay de cámara con guía (silueta de rueda, "pon la moneda aquí") y contador de tiempo visible
- [ ] Subida en segundo plano: cada foto se sube al hacerla, sin esperar al análisis
- [ ] Pantalla de revisión: todos los valores automáticos editables, añadir/quitar daños, ver confianza
- [ ] Heatmap pintado sobre la foto real (canvas encima de la imagen, a partir de la matriz)
- [ ] Informe interactivo público (`/r/{token}`): datos del vehículo, ruedas con semáforo, modelo 3D clicable con popup (tipo, severidad, captura del vídeo)
- [ ] Visor 3D con three.js / react-three-fiber y un modelo glTF gratuito con las mallas renombradas al enum `VehiclePart`
- [ ] Trabajar desde H0 contra mocks (JSON de ejemplo de este documento + MSW o json-server)

### Arnau · Backend (Python, FastAPI recomendado)

Es el orquestador y el dueño del modelo `Inspection`: guarda, llama a los servicios, fusiona resultados y publica.

- [ ] Esqueleto FastAPI + almacenamiento (SQLite o JSON en disco) + carpeta `storage/` compartida con los servicios
- [ ] Endpoints de la API pública (sección Contratos) y mocks de los dos servicios para no depender de ellos
- [ ] Orquestación asíncrona: al subir una foto lanza el análisis de esa rueda (BackgroundTasks o una cola simple)
- [ ] Reglas de negocio: semáforo por rueda, recomendación por eje ("cambiar eje posterior"), interpretación del patrón de desgaste, edad DOT > 5 años
- [ ] Generación del PDF (WeasyPrint o ReportLab) con heatmaps incrustados, lista de daños, QR y enlace al informe interactivo
- [ ] Token público por informe y endpoint de solo lectura que no expone datos internos
- [ ] Workflow n8n: webhook → descarga del PDF → email al cliente → callback de estado
- [ ] docker-compose con todo y exposición HTTPS para la demo (cloudflared o ngrok)

### Eric · Servicio de neumáticos (niveles 1–3)

Una librería Python con tres funciones puras y dos envoltorios finos: la API HTTP y la CLI del script de corrección.

- [ ] Nivel 1: parser del código (regex + tablas de índice de carga y velocidad) y cálculo de la edad DOT
- [ ] Nivel 2: OCR del flanco (VLM tipo Claude/Gemini o PaddleOCR/EasyOCR) → texto → parser del nivel 1
- [ ] Nivel 3: protocolo de foto (moneda de referencia, ángulo, luz rasante), estimación en 3 zonas y matriz de desgaste
- [ ] Dataset propio en la sala: fotos + lectura del profundímetro, para medir el error medio y ajustar
- [ ] CLI `grade` con el formato exacto que pida RODI
- [ ] Devolver siempre `confidence` y nunca fallar sin respuesta: si no hay lectura, `null` + `error`

### Josep Lluis · Servicio 360° (nivel 5)

Recibe el vídeo de la vuelta y devuelve daños con pieza, tipo, severidad y el fotograma donde se ven.

- [ ] Protocolo de grabación fijo (empezar frente al morro y rodear el coche en un sentido acordado) para deducir el lado por el tiempo del vídeo
- [ ] Muestreo de fotogramas (p. ej. 2 fps), descarte de borrosos y extracción de capturas
- [ ] Detección de daños (VLM por fotograma o YOLO preentrenado de car-damage) y asignación a pieza `VehiclePart`
- [ ] Deduplicar el mismo daño visto en varios fotogramas y quedarse con el mejor
- [ ] Validar contra los vídeos anotados de RODI
- [ ] Entregar a Gaizka la lista de piezas y su mapeo a mallas del modelo 3D (contrato compartido)
- [ ] Extra: comparar dos vueltas (entrada vs salida) y marcar daños nuevos

## Planning por fases

El hito que más importa es el de H8: un flujo completo de punta a punta con datos falsos. A partir de ahí cada uno sustituye su mock por lo real sin romper a los demás. Horas desde el arranque, suponiendo unas 24 h hasta la demo.

| | Arranque (H0–H2) | Contra mocks (H2–H8) | Modelos reales (H8–H16) | Pulido y entrega (H16–H22, luego demo) |
| --- | --- | --- | --- | --- |
| **Hito al final** | Contratos fijados | **E2E con mocks** | E2E real (1 coche) | Congelar y ensayar |
| **Gaizka** | Repo React + mocks · Túnel HTTPS en móvil | Flujo de captura y subida de fotos | Revisión + heatmap · Visor 3D (o SVG) | Informe interactivo · Pulido en móvil |
| **Arnau** | FastAPI + modelos · Mocks de servicios | Endpoints públicos · Orquestación async | Reglas y semáforo · PDF con QR | n8n + email · Docker y README |
| **Eric** | Formato del script · Fotos + profundímetro | Niveles 1 y 2 · CLI de corrección | Nivel 3 + wear_map · eval.py: error medio | Bajar el error · Fotos malas, robustez |
| **Lluis** | Protocolo de vuelta · Lista de piezas | Muestreo de frames · Detección de daños | Daño a pieza · Deduplicar, capturas | Validar con RODI · Extra: entrada/salida |

Criterio de cada hito: **Contratos fijados** = este documento aceptado por los cuatro y mocks publicados · **E2E con mocks** = desde el móvil se crea una inspección, se suben fotos y vídeo y se ve una revisión con datos de ejemplo · **E2E real** = un coche de verdad con 4 ruedas y vídeo acaba en PDF · **Congelar y ensayar** = solo arreglos, grabar el vídeo de reserva y ensayar la demo de 5–10 min.

## Modelos de datos compartidos

Estos tipos son el idioma común: el backend los guarda, los servicios los devuelven y el frontend los pinta. Conviene definirlos una vez en Pydantic (backend y servicios) y generar los tipos TypeScript desde el OpenAPI de FastAPI (`openapi-typescript`).

Convenciones: JSON en `snake_case`; distancias en mm y fechas ISO 8601; coordenadas de imagen normalizadas 0–1 (`[x, y, w, h]` desde la esquina superior izquierda); todo valor automático lleva `confidence` (0–1) y `source` (`auto` | `manual`).

### Enums

```json
{
  "TyrePosition": ["front_left", "front_right", "rear_left", "rear_right"],
  "TreadStatus": ["illegal", "replace", "plan", "ok"],
  "WearPattern": ["uniform", "center", "both_edges", "inner_edge", "outer_edge", "patchy"],
  "DamageType": ["scratch", "dent", "crack", "rim_scuff", "broken_part", "paint_chip", "other"],
  "Severity": ["low", "medium", "high"],
  "VehiclePart": ["front_bumper", "rear_bumper", "hood", "roof", "trunk", "windshield", "rear_window",
    "front_left_fender", "front_right_fender", "front_left_door", "front_right_door",
    "rear_left_door", "rear_right_door", "rear_left_quarter", "rear_right_quarter",
    "left_mirror", "right_mirror", "front_left_wheel", "front_right_wheel",
    "rear_left_wheel", "rear_right_wheel", "headlight_left", "headlight_right",
    "taillight_left", "taillight_right"],
  "InspectionStatus": ["draft", "processing", "ready_for_review", "confirmed", "sent", "send_failed"]
}
```

`VehiclePart` es también el nombre de cada malla del modelo 3D: así el frontend resalta la pieza sin traducir nada.

### TyreSpec (niveles 1–2)

```json
{
  "raw_text": "205/55 R16 91V DOT 3423",
  "width_mm": 205,
  "aspect_ratio": 55,
  "construction": "R",
  "rim_in": 16,
  "load_index": 91,
  "load_kg": 615,
  "speed_rating": "V",
  "speed_kmh": 240,
  "dot": { "week": 34, "year": 2023, "age_years": 3.3 },
  "confidence": 0.92,
  "source": "auto"
}
```

### TreadDepth + WearMap (nivel 3)

```json
{
  "inner_mm": 4.1, "center_mm": 4.8, "outer_mm": 4.6,
  "min_mm": 4.1,
  "status": "ok",
  "wear_pattern": "inner_edge",
  "confidence": 0.7,
  "method": "coin_reference",
  "source": "auto",
  "wear_map": {
    "photo_id": "ph_7f3a",
    "tyre_bbox": [0.12, 0.20, 0.76, 0.55],
    "rows": 4, "cols": 6,
    "values": [[0.8, 0.6, 0.3, 0.3, 0.2, 0.2], [0.9, 0.6, 0.3, 0.2, 0.2, 0.1], [0.8, 0.5, 0.3, 0.3, 0.2, 0.2], [0.7, 0.5, 0.2, 0.2, 0.2, 0.1]]
  }
}
```

`values` va de 0 (sin desgaste) a 1 (desgaste máximo), en filas × columnas dentro de `tyre_bbox`; las columnas van de interior a exterior. `status` se calcula sobre `min_mm` con el semáforo de RODI.

### Damage (nivel 5)

```json
{
  "id": "dmg_01",
  "type": "scratch",
  "part": "front_bumper",
  "severity": "medium",
  "description": "Ralladura horizontal de unos 15 cm en el lado izquierdo del parachoques",
  "confidence": 0.81,
  "source": "auto",
  "confirmed": false,
  "evidence": {
    "timestamp_s": 3.4,
    "frame_url": "/files/insp_123/frames/0068.jpg",
    "bbox": [0.31, 0.52, 0.18, 0.09]
  },
  "anchor_3d": null
}
```

`anchor_3d` es opcional (`[x, y, z]` en coordenadas del modelo) por si da tiempo a colocar un pin exacto; sin él se resalta la malla entera.

### Inspection (el objeto que guarda el backend)

```json
{
  "id": "insp_123",
  "moment": "check_in",
  "status": "ready_for_review",
  "created_at": "2026-11-28T10:02:11Z",
  "workshop": { "id": "rodi_lleida_01", "name": "Rodi Lleida" },
  "vehicle": { "plate": "1234ABC", "make": "Seat", "model": "León", "year": 2019, "km": 84500 },
  "customer": { "name": "Laura P.", "email": "laura@example.com", "phone": "+34600000000" },
  "tyres": [
    {
      "position": "front_left",
      "photos": [ { "id": "ph_7f3a", "kind": "tread", "url": "/files/insp_123/ph_7f3a.jpg" } ],
      "spec": { "...": "TyreSpec" },
      "depth": { "...": "TreadDepth" },
      "analysis_status": "done",
      "errors": []
    }
  ],
  "video": { "id": "vid_9", "url": "/files/insp_123/walkaround.mp4", "analysis_status": "done" },
  "damages": [ { "...": "Damage" } ],
  "recommendations": [
    { "scope": "rear_axle", "action": "replace", "text": "Cambiar los dos neumáticos del eje posterior" }
  ],
  "report": { "pdf_url": null, "public_token": null, "public_url": null, "sent_at": null },
  "timings": { "capture_started_at": "2026-11-28T10:00:05Z", "confirmed_at": null }
}
```

`timings` sirve para enseñar en la demo que la captura baja de 3 minutos. `moment` (`check_in` | `check_out`) habilita la comparación entrada/salida.

## Contratos de API

Son cuatro fronteras: frontend → backend, backend → servicio de neumáticos, backend → servicio 360 y backend ↔ n8n. Cada dueño publica un mock que respeta el contrato en las 2 primeras horas, y nadie cambia un contrato sin avisar en el canal del equipo.

Errores, en todos los servicios: código HTTP + `{"error": {"code": "low_quality_image", "message": "Foto borrosa, repítela", "retryable": true}}`. Un análisis que no se puede hacer no es un 500: devuelve 200 con el campo a `null` y un `warnings[]` que el frontend muestra para repetir la foto.

### A · API pública del backend (Arnau → Gaizka)

Base `/api/v1`. Sin auth en la demo; un `X-Workshop-Id` fijo basta.

| Método | Ruta | Entrada | Respuesta |
| --- | --- | --- | --- |
| POST | `/inspections` | `{vehicle, customer, moment}` | `201 {id, status: "draft"}` |
| POST | `/inspections/{id}/tyres/{position}/photos` | multipart: `file`, `kind` (`sidewall` \| `tread`), `index` (1–3) | `202 {photo_id, url}` y lanza el análisis |
| POST | `/inspections/{id}/video` | multipart: `file` (mp4/webm, ≤ 60 s) | `202 {video_id}` y lanza el análisis 360 |
| GET | `/inspections/{id}` | — | `200 Inspection` (hacer polling cada 2 s hasta `ready_for_review`) |
| GET | `/inspections/{id}/events` | — | SSE opcional con `{type: "tyre_done", position}` / `"video_done"` |
| PATCH | `/inspections/{id}/tyres/{position}` | `{spec?, depth?}` parcial | `200 Tyre` y marca `source: "manual"` |
| POST | `/inspections/{id}/damages` | `Damage` sin `id` | `201 Damage` (daño añadido a mano) |
| PATCH / DELETE | `/inspections/{id}/damages/{damage_id}` | `{confirmed?, severity?, part?, type?}` | `200` / `204` |
| POST | `/inspections/{id}/confirm` | `{send: true}` | `200 {pdf_url, public_url, status: "confirmed"}` y dispara n8n |
| GET | `/reports/{token}` | — | `200 PublicReport` (sin datos internos ni contacto del cliente) |
| GET | `/files/{path}` | — | Ficheros estáticos (fotos, fotogramas, PDF) |

`PublicReport` es `Inspection` sin `customer.email`, `customer.phone`, `timings` ni campos `confidence` y `source`, y solo con los daños `confirmed: true`.

### B · Servicio de neumáticos (Eric, llamado por Arnau)

Base `http://tyre-service:8001`. Sin estado: recibe imágenes y devuelve resultados, y el backend guarda todo.

| Método | Ruta | Entrada | Respuesta |
| --- | --- | --- | --- |
| POST | `/v1/code/parse` | `{"text": "205/55 R16 91V 3423"}` | `200 TyreSpec` (nivel 1) |
| POST | `/v1/sidewall/read` | multipart: `image` | `200 {spec: TyreSpec, text_bbox, warnings[]}` (nivel 2) |
| POST | `/v1/tread/depth` | multipart: `images[]` (1–3), `reference` (`coin_1eur` \| `none`), `position` | `200 {depth: TreadDepth, warnings[]}` (nivel 3, incluye `wear_map`) |
| GET | `/health` | — | `{ok: true, models: {...}}` |

Tiempo orientativo: ≤ 15 s por llamada. Si se usa un VLM externo, la clave va en `.env` del servicio y se indica en el README.

### C · Servicio 360 (Lluis, llamado por Arnau)

Base `http://vehicle360-service:8002`. Asíncrono porque un vídeo tarda.

| Método | Ruta | Entrada | Respuesta |
| --- | --- | --- | --- |
| POST | `/v1/walkaround/jobs` | `{video_path, inspection_id, protocol: "front_start_ccw", callback_url?}` | `202 {job_id}` |
| GET | `/v1/walkaround/jobs/{job_id}` | — | `{status: "queued" \| "running" \| "done" \| "failed", progress: 0–1, damages: Damage[], frames_dir}` |
| POST | `/v1/walkaround/compare` | `{check_in_job_id, check_out_job_id}` | `{new_damages: Damage[], unchanged: [id]}` (extra) |
| GET | `/health` | — | `{ok: true}` |

Vídeos y fotogramas se pasan por ruta en el volumen compartido `storage/` (`storage/{inspection_id}/...`), no por HTTP: el vídeo pesa y así el backend sirve las capturas con `/files`. Si hay `callback_url`, el servicio hace `POST` ahí con el mismo cuerpo que el `GET` cuando termina.

### D · n8n (Arnau)

El backend avisa a n8n; n8n envía el correo y confirma de vuelta.

Backend → n8n, `POST {N8N_URL}/webhook/rodi-report` con cabecera `X-Rodi-Secret`:

```json
{
  "event": "report.confirmed",
  "inspection_id": "insp_123",
  "customer": { "name": "Laura P.", "email": "laura@example.com", "phone": "+34600000000" },
  "vehicle": { "plate": "1234ABC", "make": "Seat", "model": "León" },
  "summary": { "worst_tyre_status": "replace", "damages_count": 3, "headline": "Cambiar el eje posterior" },
  "pdf_url": "https://<host-público>/api/v1/files/insp_123/report.pdf",
  "public_url": "https://<host-público>/r/9fK2xQ",
  "callback_url": "https://<host-público>/api/v1/inspections/insp_123/delivery"
}
```

n8n → backend, `POST {callback_url}` con la misma cabecera: `{"status": "sent" | "failed", "channel": "email", "message_id": "...", "error": null}`. El backend pasa la inspección a `sent` o `send_failed`.

El `pdf_url` tiene que ser accesible desde n8n: si n8n corre en la nube, el backend necesita el túnel HTTPS. Alternativa: enviar el PDF en base64 dentro del webhook.

## Script de corrección (niveles 1–3)

Vale 600 puntos sin que nadie mire la app, así que lo primero es preguntar al equipo de RODI el formato exacto de entrada y salida, y adaptar esto a su respuesta.

Propuesta mientras tanto: una CLI dentro del paquete de Eric que llama a las mismas funciones que la API, sin pasar por HTTP.

```bash
python -m rodi_tyres.grade --level 1 --input codes.txt   --output out_l1.json
python -m rodi_tyres.grade --level 2 --input sidewalls/  --output out_l2.json
python -m rodi_tyres.grade --level 3 --input treads/     --output out_l3.json
```

Salida: un objeto por elemento, con la clave igual al nombre del fichero (o la línea en el nivel 1).

```json
[
  { "id": "tyre_01.jpg", "width_mm": 205, "aspect_ratio": 55, "construction": "R", "rim_in": 16,
    "load_index": 91, "speed_rating": "V", "dot_week": 34, "dot_year": 2023 },
  { "id": "tread_07", "inner_mm": 4.1, "center_mm": 4.8, "outer_mm": 4.6 }
]
```

Reglas para no perder puntos:

- Nunca abortar: si un elemento falla, se escribe con los campos a `null` y se sigue con el siguiente.
- En el nivel 3, si un elemento tiene varias fotos (carpeta por neumático), se procesan juntas.
- Un script `eval.py` propio que compara contra vuestras lecturas del profundímetro e imprime el error medio por zona. Es el número que decide el desempate.

## Riesgos y planes B

| Riesgo | Plan B | Dueño |
| --- | --- | --- |
| La cámara del móvil no abre: `getUserMedia` exige HTTPS | Servir el frontend por túnel HTTPS (cloudflared/ngrok) desde H0, o usar `<input type="file" capture>`, que funciona sin HTTPS | Gaizka + Arnau |
| El modelo 3D no llega a tiempo | Vista cenital en SVG (como la de la diapositiva 9 del reto), con las mismas piezas `VehiclePart` clicables; el popup no cambia | Gaizka |
| La detección de daños falla o da falsos positivos | El mecánico confirma o descarta en revisión; solo los confirmados van al informe. Fallback: VLM sobre 1 fotograma por segundo | Lluis |
| No se sabe en qué pieza está el daño | Protocolo de vuelta fijo: el tiempo del vídeo da el lado y el VLM da la pieza | Lluis |
| Error de profundidad > 1 mm | Moneda de 1 € como referencia obligatoria en el protocolo, 3 fotos por rueda, calibrar con el profundímetro de la sala | Eric |
| Un nivel no sale | Entrada manual en la app; los niveles siguientes siguen puntuando | Todos |
| n8n no alcanza el PDF | PDF en base64 dentro del webhook | Arnau |
| La demo falla en directo | Vídeo grabado de un flujo completo y una inspección precargada en la base de datos | Todos |
| Datos de RODI expuestos en un enlace público | Tokens aleatorios largos y no publicar los datos fuera de la HackEPS (condición del reto) | Arnau |

Preguntas abiertas para el equipo de RODI:

- [ ] Formato exacto de entrada y salida del script de corrección
- [ ] Qué piezas y tipos de daño vienen anotados en los vídeos 360° (para alinear los enums)
- [ ] Si la comparación entrada/salida puntúa aparte
