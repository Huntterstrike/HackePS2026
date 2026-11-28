# Informe PDF de Rodi Vision · especificación y tareas

Objetivo: al confirmar una inspección, el cliente recibe **por correo y por Telegram** un PDF prácticamente igual al ejemplo de RODI (*Informe de estado del vehículo*, 3 páginas), con lo propio de Rodi Vision: título con la marca, página de neumáticos y QR al informe interactivo. El contrato de las APIs está en [`CONTRATO.md`](CONTRATO.md) → "Informe PDF".

Decisiones (28/11): página de neumáticos **sí**, QR **sí**, aviso del umbral del cliente **no** en el PDF (va en el correo); daños **confirmados + pendientes**; km, color y "mojado" los **mete el técnico** (color sugerido por Gemini) y el nº de orden lo **genera el backend**; la hoja de conformidad va **prerrellenada y se firma en papel** (DNI y firma en blanco).

## Maqueta (A4, mismo estilo que el ejemplo)

En todas las páginas:

- **Cabecera:** izquierda `RODI MOTOR SERVICES`; derecha `Rodi Vision · Informe de entrada · {matrícula}`.
- **Pie:** `Documento generado por Rodi Vision a partir del vídeo 360° y de la revisión de neumáticos.` y `Página N de M`.
- Tipografía Fira Sans (licencia OFL, se incluye en el repo); colores del ejemplo: texto `#2c2c2a`, gris `#5f5e5a`, "Pendiente de verificar" en ocre `#9a7400`, marcas de daño en rojo `#c0262d`.

**Página 1 · Resumen**

- Título **Informe Rodi Vision** y subtítulo *Estado del vehículo a la entrada en taller · carrocería y neumáticos*.
- Tabla de datos (2 columnas, como el ejemplo): Matrícula · Fecha del informe · Vehículo · Nº de orden · Color · Kilómetros · Cliente · Centro.
- **Resumen** (texto generado) + tabla `Nº · Zona · Estado` de los daños + línea "Sin daños apreciables en: …" + condición ("Inspección realizada con el vehículo mojado.").
- Línea de neumáticos: `Neumáticos: {headline} (detalle en la página 2)`.
- Columna derecha: foto de portada del coche (fotograma del 360) y, debajo, **QR** al informe interactivo con el texto "Informe interactivo".

**Página 2 · Estado de los neumáticos** (nuevo, propio de Rodi Vision)

- Recomendación por eje (`summary.headline`) en grande.
- Cuatro fichas (DD, DI, TD, TI), en cuadrícula 2×2 como el coche: semáforo (color + etiqueta), profundidad mínima y las tres zonas (interior · centro · exterior), medida + marca/modelo, DOT (o "DOT sin confirmar"), estado del flanco con sus daños, miniatura de la foto del flanco.
- Leyenda: `< 1,6 mm ilegal · < 3 mm cambiar · < 4 mm planificar · resto bien`.

**Páginas 3… · Detalle de los desperfectos** (igual que la página 2 del ejemplo; 2–3 daños por página)

- Por daño: vista general (fotograma completo con elipse roja numerada sobre `bbox`) · ampliación (recorte alrededor de `bbox`, con la elipse) · título `{n} {Zona}` · descripción · `Estado: Confirmado | Pendiente de verificar` · pie `Izquierda: vista general. Derecha: ampliación de la zona.`
- Sin daños: la sección no aparece y el resumen dice "No se han detectado desperfectos en la carrocería."

**Última página · Conformidad del cliente** (igual que la página 3 del ejemplo)

- Texto legal del ejemplo, casillas "Conforme con el informe" / "Conforme con observaciones", líneas de observaciones.
- Recuadro **Cliente**: nombre (de la ficha), fecha (la del informe), DNI/NIE y firma en blanco.
- Recuadro **Recepción · Rodi Motor Services**: nombre del técnico, fecha, DNI/NIE y firma en blanco.

## De dónde sale cada dato

| Dato del PDF | Origen | Estado | Quién |
| --- | --- | --- | --- |
| Matrícula, fecha | `inspections.plate`, `confirmed_at` | ✅ | — |
| Vehículo (marca y modelo) | `vehicles.make/model`; en alta nueva el front ya pide la marca | 🟡 falta el modelo y editarlo | Gaizka + Arnau |
| Nº de orden | Generado al crear la inspección: `RV-AAAAMMDD-NNNN` | 🔴 | Arnau |
| Color | `vehicles.color`, sugerido por Gemini sobre la portada, editable | 🔴 | Josep (sugerencia) · Gaizka (campo) · Arnau (BD) |
| Kilómetros | `inspections.odometer_km`, lo mete el técnico | 🔴 | Gaizka + Arnau |
| Cliente | `vehicles.owner_name` | ✅ (si la ficha lo tiene) | — |
| Centro | `technicians.workshop` del técnico (hoy "RODI Lleida") | 🟡 falta exponerlo | Arnau |
| Resumen y "Sin daños apreciables en" | Calculado de los daños por grupos de piezas | 🔴 | Arnau |
| "Vehículo mojado" | `inspections.conditions.wet`, casilla del técnico | 🔴 | Gaizka + Arnau |
| Foto de portada | Fotograma del 360 con el coche entero (frontal ¾) | 🔴 | Josep |
| Daños: zona, estado | `damages[].part`, `location`, `review_status` | 🟡 `part` a menudo `null`; `location` solo dentro de `gemini_review` | Josep + Arnau |
| Daños: descripción en castellano | Textos por código (tipo + pieza + zona) en el backend | 🔴 hoy la revisión de Gemini la escribe en catalán | Arnau (Josep si usa texto libre) |
| Daños: vista general y ampliación | `evidence_views[].storage_path` + `bbox` | ✅ (el backend dibuja la elipse y recorta) | Arnau |
| Neumáticos | `report.tyres` (profundidad, spec, flanco) + foto del flanco | ✅ | — |
| QR | `PUBLIC_BASE_URL/r/{token}` | 🟡 necesita una URL estable | Equipo |
| Conformidad (nombres y fecha) | `owner_name`, técnico, fecha del informe | ✅ | — |

## Tareas

### Arnau · backend y n8n (P0)

1. **Migración `12_report_pdf.sql`:** `vehicles.color`; `inspections.order_number` (único), `odometer_km`, `conditions jsonb default '{}'`; bucket privado `reports`.
2. **Datos de la entrada:** `POST /inspections` acepta `odometer_km`, `model`, `color` y `conditions`; nuevo `PATCH /vehicles/{plate}/inspection` para editarlos hasta confirmar; la inspección devuelve `order_number`, `odometer_km`, `conditions`, `centre`, `vehicle.color` y `suggestions`.
3. **Informe congelado:** al confirmar, guardar los datos nuevos, daños confirmados + pendientes (sin los `review_only` pendientes) numerados, con `zone` y `status`, `undamaged_groups` y `summary.bodywork_text`.
4. **Generador** `backend/app/report_pdf.py` (ReportLab + Pillow + qrcode, sin dependencias del sistema: funciona en Windows y en Cloud Run). Textos en castellano por código (`PART_ES`, `TYPE_ES`, `LOCATION_ES`).
5. **Generar y subir** el PDF tras confirmar (antes de llamar a n8n) a `reports/{plate}/{inspection_id}/informe.pdf`; `pdf_url` = URL firmada de 7 días en la respuesta de `confirm`, en `Inspection.report` y en el webhook. `GET /reports/{token}/pdf` → 302 a la URL firmada.
6. **n8n:** descargar `pdf_url` (HTTP Request, respuesta fichero) → adjunto del correo y `sendDocument` de Telegram; si no hay PDF, se envía como hoy. Exportar el JSON al repo.
7. **Probar** con `1234XYZ` (13 daños reales del 360) y con una inspección con las 4 ruedas; comparar con el ejemplo y guardar un PDF de muestra en `docs/`.

### Gaizka · frontend (P0)

1. Formulario **Datos de la entrada** (en el paso de matrícula, para matrículas nuevas y conocidas): kilómetros, modelo, color (prerrellenado con `vehicle.color` o `suggestions.color`) y casilla "Vehículo mojado". Se envía en `POST /inspections` y se corrige con `PATCH /vehicles/{plate}/inspection` (p. ej. el color en la revisión, cuando llega la sugerencia del 360).
2. Enseñar `order_number` en la cabecera de la inspección.
3. Confirmar con `send: true` y botón **Descargar PDF** con `report.pdf_url`.
4. (P1) En el informe público `/r/{token}`, enlace "Descargar PDF" a `GET /reports/{token}/pdf`.

### Josep · 360 (P0)

1. **Portada:** guardar un fotograma con el coche entero (al empezar la vuelta, frente al morro) en `video.cover = {storage_path, timestamp_s}` (bucket `walkaround-media`).
2. **Sugerencias:** con Gemini sobre la portada, `video.suggestions = {color, make, model}` (en castellano, `null` si no está claro).
3. (P1) Cada daño con `part` (no `null` salvo que no se sepa) y `location` en el primer nivel, no solo dentro de `gemini_review`; la primera `evidence_view` es la mejor.
4. (P1) Si se usa texto libre de Gemini (`gemini_review.description`), en castellano.

### Eric

Nada obligatorio: el PDF usa lo que ya devuelve el worker (`spec`, `sidewall_condition`).

### Equipo

- URL pública **estable** para el QR y el callback de n8n: la de Cloud Run/Firebase (`https://rodi-vision.web.app`) en `PUBLIC_BASE_URL`. Con el túnel, la URL cambia en cada arranque y el QR de un PDF ya enviado deja de funcionar.

## Riesgos y atajos

- **Ruido del 360:** una vuelta real da 10+ candidatos, muchos `review_only`. Regla: entran los confirmados y los pendientes principales; los `review_only` solo si el mecánico los confirma.
- **Sin portada** (Josep no llega): se usa el fotograma del primer daño o un recuadro "Sin foto de portada".
- **Peso:** fotos reescaladas a 1200 px en JPEG para que el PDF quede por debajo de ~3 MB (adjunto de correo y Telegram).
- **Datos personales:** el PDF lleva el nombre del cliente y se puede descargar con el token público del informe. No lleva DNI (en blanco, por decisión) ni email ni teléfono.
