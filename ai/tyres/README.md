# Servicio de neumáticos (niveles 1–3) · Eric

Librería Python con funciones puras; la CLI de corrección y el worker de la cola de Supabase
son envoltorios finos sobre ellas.

| Nivel | Función | Estado |
| --- | --- | --- |
| 1 · Descifrar el código | `code_parser.parse_code(text) -> TyreSpec` | Hecho, con tests |
| 2 · Leer el flanco | `sidewall_ai.analyze_sidewall(path)` → `.spec: TyreSpec` | Gemini 4 Hydrogen, validado a mano |
| 3 · Profundidad | mm dictados con pie de rey (backend `caliper`) + `tread_ai` para la foto | Hecho |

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
- `confidence` (0–1) baja con cada pieza que falta o no cuadra; `warnings` dice cuál.

## Nivel 2: cómo lee el flanco

Una llamada a Gemini (`sidewall_ai.py`, modelo `gemini.tyre_model()`, por defecto
`gemini-4-hydrogen`) devuelve medida, descripción de servicio, DOT, marca, modelo, dónde están
(`size_box_2d`, `dot_box_2d`) y el estado del flanco. La medida y el DOT pasan por el parser del
nivel 1, así que un código imposible se descarta igual que en el nivel 1. Sin clave de Gemini o
si falla, sale todo a `null` con `size_not_read`: nunca se inventa una lectura.

- El DOT de la IA va marcado con `dot_from_ai` para que el mecánico lo confirme.
- Solo cuentan las 4 cifras de la fecha (semana + año). Los códigos de fábrica (`U3AE 1DW`) no son
  fecha: si en esa cara no hay 4 cifras, la fecha está en el otro flanco y sale `dot_not_found`.
- El estado del flanco (grietas, cortes, bultos) es orientativo: lo confirma el mecánico.
- Fotos a resolución completa: a 768 px (WhatsApp) el texto ya no se lee.

Comparativa del 28/11 con las 15 fotos de rueda entera validadas a mano (2 intentos, 30 lecturas;
DOT bien / mal / no visto): 3.5-flash-lite 12/11/7 · 3.8-flash 10/12/8 · pro-latest 16/4/10 ·
4-argon 21/8/1 · 4-carbon 26/3/0 · 4-neon 24/0/2 (4 timeouts) · **4-hydrogen 27/0/3 y 30/30
medidas**. Para cambiarlo: `GEMINI_TYRE_MODEL` en el entorno.

## Nivel 3: profundidad

En la app, el operario mide cada rueda con el profundímetro (interior, centro y exterior), dictado
o escrito. Con esos mm salen el semáforo de RODI (`illegal` < 1,6 · `replace` < 3 · `plan` < 4 ·
`ok`), el `wear_pattern` (`center` = presión alta, `both_edges` = presión baja,
`inner_edge`/`outer_edge` = alineación, `uniform`) y el `wear_map` (4 × 6, columnas de interior a
exterior, 0 = nuevo, 1 = en el mínimo legal): `tread.build_depth` y `tread_ai.anchor_wear_map`.

Desde fotos todavía no hay método: `measure_tread`, el del script de corrección, devuelve los mm a
`null` con el aviso `depth_from_photo_not_available`, nunca un número inventado.

Evaluación (error medio por zona, lo que decide el desempate):

```powershell
.venv\Scripts\python.exe -m ai.tyres.grade --level 3 --input treads/ --output out_l3.json
.venv\Scripts\python.exe -m ai.tyres.eval --level 3 --pred out_l3.json --truth ai/tyres/data/depth_gt.csv
```

## Dataset

- Fotos del parking (iPhone, HEIC 24 MP): convertir con
  `python -m ai.tyres.tools.heic_to_jpg <carpeta> data/raw/tyres/parking`. `data/raw/` está en
  `.gitignore`: las fotos no se suben (coches ajenos, condición de RODI con sus datos).
- Etiquetas: `ai/tyres/data/labels_parking.csv` (`file, kind, raw_text, dot, condition, notes`),
  validadas a mano foto a foto el 28/11. `kind`: `wheel` (rueda entera), `sidewall` (primer plano
  del flanco), `tread` (banda; para el mapa de calor y el desgaste, no para la profundidad).
  `condition`: estado real del flanco (`ok`/`warning`/`damaged`/`unknown` si no se ve).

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
y `GEMINI_API_KEY` (opcional `GEMINI_TYRE_MODEL`, por defecto `gemini-4-hydrogen`).

`p_result` por rueda:

| Campo | Contenido |
| --- | --- |
| `spec` | TyreSpec + `brand` y `model`; `warnings` incluye `size_not_read`, `dot_from_ai`, `dot_not_found`… |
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

Orientación: Gemini dice en qué lado de la foto queda el interior (`inner_side`): el flanco y la
llanta que se ven son siempre los de fuera, y el interior da a los bajos y al paso de rueda. Si no lo
deja claro (primer plano solo de banda, banda en horizontal), se usa la regla del protocolo, foto
desde delante de la rueda: izquierdas con el interior a la izquierda de la foto y derechas a la
derecha. Esa regla falla si la foto se hace desde el otro lado, por ejemplo una trasera desde detrás
del coche. El mapa lleva `inner_side` e `inner_side_source` (`photo` o `position`).

### Profundidad con la foto del testigo de cada ranura (`groove_photo.py`, revisión automática)

Solo OpenCV, sin IA. Una foto de cerca por ranura (interior, centro y exterior) con el testigo y la pared de la
ranura vista de lado. Tres líneas a lo largo de la ranura, como las etiqueta el técnico: **borde superior** (rojo,
la arista del taco), **canto del testigo** (azul) y **nivel base** (verde). De la base al canto hay 1,6 mm, así
que `mm = 1,6 × (base → borde) / (base → canto)`, medido en horizontal a media altura del testigo (el borde y la
base se prolongan con la inclinación de la ranura). Sin factor de calibración (k = 1): la proporción es física.

- El canto del testigo se encuentra como el borde horizontal corto más marcado; el borde superior, el borde
  vertical más fuerte fuera del testigo; la base, el de signo contrario dentro del testigo.
- Incertidumbre por foto (`sigma_mm`): el error de situar cada borde (1,5 px) y de prolongarlo con la inclinación,
  propagado a los mm; pocos px entre la base y el canto → mucho error. Confianza alta ≤ 0,8 mm, media ≤ 1,5.
- Prior de la rueda (`apply_tyre_prior`): media de las 3 ranuras ponderada por 1/σ², cada ranura se acerca a ella
  según su incertidumbre (1 mm entre ranuras), como mucho ±2 mm, todo entre 1 y 8,5 mm.
- Líneas paralelas (como en la foto etiquetada con curvas): el rojo es la arista del taco (el borde vertical más
  marcado fuera del testigo, ±1,4 px de la etiqueta); el verde, el siguiente borde de signo contrario hacia dentro
  (la base de la pared); el azul no se busca: va paralelo a la verde a 1,6 mm, que en las etiquetas es siempre un
  34 % del ancho del testigo (`FACE_SHARE`). Rojo y verde se siguen como curvas a lo largo de la ranura y la
  profundidad usa la mediana de su separación en todas las filas: `mm = 1,6 × (verde − rojo) / (0,34 × testigo)`.
- Evaluación (N1 y N2, 6 fotos de 5,0 mm): por foto 4,7 / 4,6 / 5,4 / 4,8 / 2,5 / 2,2 → error medio 1,10 mm (antes
  1,43). N2_g2 y N2_g3 salen cortas con confianza alta y arrastran el prior de su rueda (1,47 mm con el prior). Hacen
  falta más fotos etiquetadas para afinar la elección del verde. `--debug carpeta/` guarda las fotos con las líneas.

### Profundidad con el vídeo de la banda (`tread_video.py`, ya no lo usa el front)

Solo OpenCV, sin IA. El operario graba con el móvil **en horizontal a ras de suelo**, a un palmo de la parte
baja de la banda (la que se ve entre el suelo y el paso de rueda), con la linterna encendida y los dos bordes
de la banda en la imagen, y **desliza** el móvil 5–10 cm de lado a lado, sin girarlo. Delanteras desde delante
con el volante girado y traseras desde detrás: el interior queda a la izquierda de la imagen en `di` y `td`.
La distancia no tiene que ser exacta: la escala sale del ancho de la banda y la medida del neumático.

Además de los mm, `estimate.overlay` trae el fotograma más nítido enderezado y recortado a la banda (se guarda
como foto de la banda), dónde cae cada ranura, sus mm y los mm por franjas a lo largo de la banda, y un
`wear_grid` 4 × 6 de interior a exterior: el desgaste se pinta sobre el neumático real. Al desplazarse la cámara, el fondo de una ranura (más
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

Patrón de desgaste y presión: sale de los tres mm del pie de rey (`wear_pattern`). Probado el 28/11
con 4 modelos, ninguno distingue desde la foto 1 mm de diferencia entre zonas (la rueda R1, 2|3|2 mm,
sale «uniforme»), así que `photo_wear_pattern` no se usa para avisar de presión ni alineación.
