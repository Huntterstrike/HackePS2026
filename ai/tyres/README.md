# Servicio de neumáticos (niveles 1–3) · Eric

Librería Python con funciones puras; la CLI de corrección y el worker de la cola de Supabase
son envoltorios finos sobre ellas.

| Nivel | Función | Estado |
| --- | --- | --- |
| 1 · Descifrar el código | `code_parser.parse_code(text) -> TyreSpec` | Hecho, con tests |
| 2 · Leer el flanco | `sidewall.read_sidewall(path) -> TyreSpec` | v1 con PaddleOCR (sin VLM) |
| 3 · Profundidad | `tread.measure_tread(paths) -> TreadDepth` | Con moneda (`coin.py`); sin moneda, pendiente |

## Uso

```powershell
.venv\Scripts\python.exe -m pip install -r ai/tyres/requirements.txt
.venv\Scripts\python.exe -m pytest ai/tyres -q

# Script de corrección: un objeto JSON por elemento, nunca aborta
.venv\Scripts\python.exe -m ai.tyres.grade --level 1 --input codes.txt   --output out_l1.json
.venv\Scripts\python.exe -m ai.tyres.grade --level 2 --input sidewalls/  --output out_l2.json
.venv\Scripts\python.exe -m ai.tyres.grade --level 3 --input treads/     --output out_l3.json
```

Entrada del nivel 1: `.txt` (una línea por código, opcionalmente `id<TAB>código` o `id;código`),
`.json` (lista de textos, lista de `{id, text}` o `{id: texto}`) o `.csv` (`id,text`).

## Nivel 1: qué entiende el parser

- Medidas: `205/55 R16`, `205/55R16`, `205 55 R16`, `P215/65R16`, `225/45 ZR17`, `215/65 R16C`, `R17.5`
  y llanta pegada al índice (`R1691V`).
- Descripción de servicio: `91V`, `109/107T` (doble índice), `(100Y)`, `101(Y)` (> 300 km/h).
  Si no hay, deduce la velocidad de `VR`/`ZR`/`HR`.
- DOT: grupo de 4 cifras tras `DOT` (semana + año) o, sin `DOT`, el último número suelto de 4 cifras
  que sea una fecha válida. 3 cifras = anterior al 2000. Edad en años a fecha de hoy.
- Flags: `XL`, `M+S`, `3PMSF`, `RUN_FLAT`, `C`, `ZR`…
- `confidence` (0–1) baja con cada pieza que falta o no cuadra; `warnings` dice cuál. El nivel 2
  usará la misma puntuación (`validity`) para elegir entre lecturas del OCR.

## Nivel 2: cómo lee el flanco (v1)

1. PaddleOCR (PP-OCRv5 mobile, inglés, con clasificador de orientación para el texto boca abajo)
   sobre la foto completa. Si no sale una lectura buena (confianza ≥ 0,9 y DOT), se repite con la
   foto girada 90° a cada lado: la medida puede caer en un lateral de la rueda, en vertical.
   Entre 40 s y 2 min por foto de 24 MP en CPU; la primera vez descarga los modelos.
2. Fragmentos con confianza ≥ 0,5. Se generan candidatos de medida: cada fragmento, su versión con
   las confusiones típicas corregidas (`O→0`, `I→1`, `S→5`…) y pares de cajas vecinas ("185/60" + "R15").
3. Índice y velocidad: en el propio fragmento o en el fragmento cercano que sea solo eso ("88H").
4. DOT: tras la palabra `DOT` o, sin ella, un número suelto de 4 cifras con fecha válida (menos fiable).
5. Cada candidato pasa por el parser del nivel 1; gana el de mayor `validity × confianza del OCR`.
   Entre orientaciones gana la lectura con más confianza, y si le falta el DOT se toma de otra.

Detalle con fragmentos y caja del texto: `sidewall.read_sidewall_detailed(path)`.
Importante: las fotos a resolución completa. A 768 px (WhatsApp) el texto ya no se lee.

## Nivel 3: profundidad

`measure_tread` devuelve `TreadDepth` (contrato): mm por zona, `min_mm`, semáforo de RODI
(`illegal` < 1,6 · `replace` < 3 · `plan` < 4 · `ok`), `wear_pattern` (`center` = presión alta,
`both_edges` = presión baja, `inner_edge`/`outer_edge` = alineación, `uniform`) y `wear_map`
(4×6, columnas de interior a exterior, 0 = nuevo, 1 = en el mínimo legal).

- **Con moneda** (`coin.py`): moneda de 1 € de canto en la ranura, foto de cara y a la altura de
  la banda. Detecta la moneda por sus dos círculos concéntricos, ajusta una elipse al borde
  exterior (23,25 mm) y mide cuánto queda oculto bajo la goma. Una foto por zona, en orden
  exterior → centro → interior. `python -m ai.tyres.coin foto.jpg --debug carpeta/` guarda la
  imagen anotada. IMG_1208: 3,3 mm.
- **Sin moneda**: pendiente de calibrar con medidas reales; devuelve `null` + warning, nunca un
  número inventado.

Evaluación (error medio por zona, lo que decide el desempate):

```powershell
.venv\Scripts\python.exe -m ai.tyres.grade --level 3 --input treads/ --output out_l3.json
.venv\Scripts\python.exe -m ai.tyres.eval --level 3 --pred out_l3.json --truth ai/tyres/data/depth_gt.csv
```

## Dataset

- Fotos del parking (iPhone, HEIC 24 MP): convertir con
  `python -m ai.tyres.tools.heic_to_jpg <carpeta> data/raw/tyres/parking`. `data/raw/` está en
  `.gitignore`: las fotos no se suben (coches ajenos, condición de RODI con sus datos).
- Etiquetas: `ai/tyres/data/labels_parking.csv` (`file, car, kind, raw_text, dot, notes`).
  `kind`: `wheel` (rueda entera), `sidewall` (primer plano del flanco), `tread` (banda).

## Worker de la cola (integración con el backend)

Consume `tyre_jobs` de Supabase (contrato de Arnau): reclama el trabajo, descarga flanco y banda,
analiza el flanco y completa el trabajo. No devuelve `depth`: los mm los dicta el operario.

```powershell
.venv\Scripts\python.exe -m pip install -r ai/tyres/requirements.txt
.venv\Scripts\python.exe -m ai.tyres.worker            # escucha la cola sin parar
.venv\Scripts\python.exe -m ai.tyres.worker --once     # un trabajo y sale
.venv\Scripts\python.exe -m ai.tyres.worker --local flanco.jpg banda.jpg   # sin tocar la cola
```

Necesita en el `.env` local (no se sube): `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `TYRE_BUCKET`
y `GEMINI_API_KEY` (opcional `GEMINI_MODEL`, por defecto `gemini-3.1-flash-lite`).
PaddleOCR es opcional: sin él, el DOT sale como `dot_unverified`.

`p_result` por rueda:

| Campo | Contenido |
| --- | --- |
| `spec` | TyreSpec + `brand` y `model`; `warnings` incluye `size_not_read`, `dot_unverified`… |
| `sidewall_condition` | `status` (`ok`/`warning`/`damaged`/`unknown`) y `findings` (tipo, gravedad, descripción, `bbox`) |
| `text_bbox`, `dot_bbox` | Dónde están la medida y el DOT en la foto, `[x, y, w, h]` en 0–1 |
| `wear_map` | Mapa de la foto de banda (orientativo, ver abajo) o `null` si no hay foto de banda válida |
| `reader`, `notes`, `seconds` | Quién leyó el código, avisos internos (p. ej. `dot_suggestion`) y tiempo |

`p_new_code` es la medida sin DOT (`205/55R16 91V`), para comparar con la visita anterior.

### Mapa de calor de la banda (`tread_ai.py`)

El worker devuelve el mapa que sale de la foto (`source: "photo"`, `confidence: "low"`):
`tyre_bbox` (dónde está la banda en la foto), `values` 4 × 6 (0 = nuevo, 1 = en el mínimo legal,
columnas de interior a exterior), `photo_level` / `photo_level_mm` (nivel general),
`photo_wear_pattern` (solo pista), `twi_at_surface` (`yes`/`no`/`unknown`) y `notes`.
Avisos en `tread.warnings`: `twi_at_surface` (testigo a ras: posible rueda bajo 1,6 mm),
`tread_not_visible`, `tread_side_unknown`, `invalid_image`, `wear_map_unavailable`.

Probado con fotos reales, el detalle celda a celda de la foto es ruido (casi todo «uniforme»,
confunde perspectiva con desgaste). El mapa que se enseña al cliente sale de los mm dictados:

```python
from ai.tyres.tread_ai import anchor_wear_map
mapa = anchor_wear_map(result["wear_map"], inner_mm, center_mm, outer_mm)
# values del pie de rey, tyre_bbox de la foto, wear_pattern real, source "caliper",
# warnings ["photo_caliper_mismatch"] si la foto y lo dictado difieren 2 mm o más
```

Orientación: se supone la foto de banda hecha desde delante de la rueda (izquierdas: el
interior queda a la izquierda de la foto; derechas, a la derecha).

### Profundidad con el vídeo de la banda (`tread_video.py`, revisión automática)

Solo OpenCV, sin IA. El operario graba la banda entera a un palmo con la linterna encendida y **desliza** el
móvil 5–10 cm a lo largo de la banda, sin girarlo. Al desplazarse la cámara, el fondo de una ranura (más
lejos) se mueve en la imagen un poco menos que los tacos de al lado (paralaje):

    tacos: D_s = f·B / Z      fondo: D_b = f·B / (Z + d)      →      d = Z · (D_s − D_b) / D_b

1. Fotogramas en gris a 960 px; fuera los movidos; correlación de fase para emparejar fotogramas que se
   han movido 18–90 px.
2. Ranuras: se quita la caída de luz de la linterna, se buscan el giro que deja las ranuras en vertical,
   los bordes de la banda y las ranuras (valles del perfil transversal).
3. Por ranura y tira de 64 filas: desplazamiento del centro de la ranura y de los tacos de los dos lados
   (correlación local + ECC subpíxel). Mediana por zona (tercio de la banda) y entre pares.
4. Escala: Z = focal × ancho real de la banda (78 % de la medida del neumático) / ancho en píxeles.

Con la banda 3D sintética de los tests (ranuras de 3,0 / 5,5 / 7,0 mm) sale ±0,6 mm deslizando a lo largo
o a lo ancho, 1,4 / 2,1 / 2,4 en una gastada de 1,2 / 2,0 / 2,5, y si el móvil solo gira lo detecta
(`no_parallax`). Con vídeos reales falta calibrar la focal del móvil:

```powershell
.venv\Scripts\python.exe -m ai.tyres.tread_video measure banda.mp4 --position di --width-mm 205 --debug out\
.venv\Scripts\python.exe -m ai.tyres.tread_video calibrate --input data\raw\tyres\videos --truth data\raw\tyres\videos\medidas.csv --write
```

Dataset para calibrar (`data/raw/`, no se sube): vídeos `R1_di.mp4` (id + rueda, la rueda dice qué lado es
el interior) y `medidas.csv` con `id,width_mm,inner_mm,center_mm,outer_mm` medidos con profundímetro en la
parte de la banda que sale en el vídeo. `calibrate` guarda la recta en `data/tread_video_calibration.json`.
De los repos públicos revisados solo `Ishan-Bhargava/nsd_tbr_depth` saca mm de un vídeo (camión, red
neuronal con pesos privados); de ahí la idea de descartar los fotogramas movidos.

Lectura del flanco (`sidewall_ai.py`): Gemini lee el código y revisa el flanco en una llamada (~4 s).
El DOT de Gemini no es fiable (se inventa o cambia cifras), así que Gemini solo lo localiza y
PaddleOCR lee las cifras en el recorte. PaddleOCR completo solo si Gemini no responde.
