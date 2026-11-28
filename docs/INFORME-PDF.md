# Informe PDF de Rodi Vision · especificación y tareas

Objetivo: al confirmar una inspección, el cliente recibe **por correo y por Telegram** un PDF prácticamente igual al ejemplo de RODI (*Informe de estado del vehículo*, 3 páginas), con lo propio de Rodi Vision: título con la marca, página de neumáticos y QR al informe interactivo. El contrato de las APIs está en [`CONTRATO.md`](CONTRATO.md) → "Informe PDF".

Decisiones (28/11): página de neumáticos **sí**, QR **sí**, aviso del umbral del cliente **no** en el PDF (va en el correo); daños **confirmados + pendientes**; los datos del coche (marca, modelo, color, año) salen de la **base de datos** (si la matrícula es nueva, el front ya los pide); km y "mojado" son opcionales; el nº de orden lo **genera la base de datos**; la hoja de conformidad va **prerrellenada y se firma en papel** (DNI y firma en blanco).

## Maqueta (A4, mismo estilo que el ejemplo)

En todas las páginas:

- **Cabecera:** izquierda `RODI MOTOR SERVICES`; derecha `Rodi Vision · Informe de entrada · {matrícula}`.
- **Pie:** `Documento generado por Rodi Vision a partir del vídeo 360° y de la revisión de neumáticos.` y `Página N de M`.
- Tipografía: Fira Sans si está en `backend/assets/fonts/` (licencia OFL), si no Vera; colores del ejemplo: texto `#2c2c2a`, gris `#5f5e5a`, "Pendiente de verificar" en ocre `#9a7400`, marcas de daño en rojo `#c0262d`.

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

| Dato del PDF | Origen | Estado |
| --- | --- | --- |
| Matrícula, fecha | `inspections.plate`, `confirmed_at` (hora de Madrid) | ✅ |
| Vehículo | `vehicles.make`, `model`, `year`; en una matrícula nueva el front pide marca, color y año | ✅ (el modelo solo si está en la ficha o viene en `model`) |
| Nº de orden | `inspections.order_number` = `RV-AAAAMMDD-NNNN`, al crear la inspección | ✅ |
| Color | `vehicles.color` (código), escrito en castellano | ✅ |
| Kilómetros | `inspections.odometer_km` | 🟡 el backend lo acepta; falta pedirlo en el front (si no, línea en blanco) |
| Cliente | `vehicles.owner_name` | ✅ si la ficha lo tiene |
| Centro | `technicians.workshop` del técnico | ✅ |
| Resumen, "Sin daños apreciables en" | calculado de los daños por grupos de piezas | ✅ |
| "Vehículo mojado" | `inspections.conditions.wet` | 🟡 el backend lo acepta; falta la casilla en el front |
| Foto de portada | `video.cover` del 360 | 🟡 Josep; mientras, el fotograma del primer daño |
| Daños: zona y descripción en castellano | `part`/`location` del daño o de `gemini_review` | ✅ (`part` a veces `null` → "Zona sin identificar") |
| Daños: vista general y ampliación | `evidence_views[0]` + `bbox`; el backend dibuja la elipse y recorta | ✅ |
| Neumáticos | `report.tyres` + foto del flanco | ✅ |
| QR | `PUBLIC_BASE_URL/r/{token}` | ✅ (con una URL estable, ver abajo) |
| Conformidad | nombre del cliente, técnico y fecha; DNI y firma en blanco | ✅ |

## Cómo funciona

- Al **confirmar** se congela el informe con los campos nuevos (`CONTRATO.md` → "Informe PDF").
- Con `send: true`, la tarea de envío genera el PDF (`backend/app/report_pdf.py`, ReportLab + Pillow), lo sube a `reports/{matrícula}/{inspección}/…pdf`, guarda la ruta en `report.pdf_path` y llama a n8n con el PDF en base64. n8n lo adjunta al correo y lo manda por Telegram como documento.
- Con `send: false` se genera igual en segundo plano, para que `report.pdf_url` y el botón "Descargar PDF" funcionen.
- `GET /api/v1/reports/{token}/pdf` lo sirve (o lo genera si falta).
- Fuente: Fira Sans si se dejan los TTF en `backend/assets/fonts/` (`FiraSans-Regular.ttf`, `FiraSans-SemiBold.ttf`, `FiraSans-Italic.ttf`); si no, Vera, que viene con ReportLab.
- Probado con `1234XYZ` (3 daños reales del 360, 5 páginas, 1,2 MB) y `1234ABC` (sin fotos: recuadros "Sin imagen").

## Lo que queda

### Gaizka · frontend

1. Pedir **kilómetros** y la casilla **"Vehículo mojado"** (y el **modelo** si falta): en `POST /inspections` o con `PATCH /vehicles/{plate}/inspection`.
2. Enseñar `order_number` en la inspección.
3. Confirmar con `send: true` y botón **Descargar PDF** con `report.pdf_url` (o `GET /reports/{token}/pdf`).

### Josep · 360

1. Portada `video.cover` (coche entero, frontal ¾).
2. `video.suggestions = {color, make, model}` con Gemini (color con los códigos de la ficha).
3. `part` y `location` en el primer nivel de cada daño; textos libres de Gemini en castellano.

### Equipo

- `PUBLIC_BASE_URL` estable (Cloud Run/Firebase, `https://rodi-vision.web.app`) para el QR y el aviso de n8n: con el túnel la URL cambia y el QR de un PDF enviado deja de funcionar.

## Riesgos y atajos

- **Ruido del 360:** entran los confirmados y los pendientes principales; los `review_only` y los que Gemini descarta, solo si el mecánico los confirma.
- **Peso:** fotos reescaladas a 1200 px en JPEG; un informe con 3 daños pesa ~1,2 MB (adjunto de correo y Telegram sin problema).
- **Tiempo:** al subir el flanco se guarda una miniatura de 1200 px (`…-pdf.jpg`) y las fotos se descargan en paralelo (6 hilos). Con `1234XYZ` el PDF pasa de 4–6 s a ~1,3 s.
- **Datos personales:** el PDF lleva el nombre del cliente y se descarga con el token público del informe. No lleva DNI, email ni teléfono.
