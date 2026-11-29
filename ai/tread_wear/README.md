# Profundidad del dibujo con el perfil a contraluz · Josep

Una foto por ranura → mm de esa ranura, solo con OpenCV. Es un método para el nivel 3 y la revisión automática,
pensado para sustituir a la foto del testigo (`ai/tyres/groove_photo.py`), que no es estable: con la misma foto
recortada un 10 % pasa de 2,2 a 8,0 mm.

**Estado: probado solo con fotos sintéticas.** Falta medir ruedas reales con profundímetro (abajo, cómo).

## La idea

Con el móvil a ras de la banda y un folio blanco detrás, el contorno de la rueda es su sección: cada ranura sale
como una muesca. Una moneda de 1 € de pie sobre la costilla de al lado, con la base tocando el contorno, está a la
misma distancia que la muesca, así que su diámetro (23,25 mm) da los px por mm sin saber la distancia, el móvil ni
la inclinación:

    profundidad = (fondo de la muesca − recta de las costillas) [px] / (diámetro de la moneda [px] / 23,25)

Es la vista que usan TireEye (PHM 2022, 0,57 mm de error medio en coche con su escala) y Kang et al.
(IEEE Access 2025, 0,9 mm en 864 vídeos con la escala del ancho de banda). Aquí la escala es la moneda.

## Protocolo (una foto por ranura: interior, centro, exterior)

1. Folio blanco detrás de la rueda: en la pantalla, el borde de la banda se recorta contra el blanco. Toca la
   pantalla para enfocar ese borde.
2. Móvil a 25–40 cm, a la altura de la parte de arriba de la rueda, mirando rasante por encima de la banda: el
   contorno sale como una línea horizontal y las ranuras como muescas.
3. La ranura que se mide, en el centro de la imagen, como si viniera hacia ti (alineada se ve entera).
4. Una moneda de 1 € de pie sobre la costilla de al lado, con la base tocando el contorno **tal como se ve en la
   pantalla**. Con el móvil algo inclinado ese punto no es el más alto de la rueda: lo que cuenta es la pantalla.
5. Lejos de los testigos de desgaste (dentro de la muesca restan 1,6 mm).
6. Para validar: el profundímetro justo en el punto del contorno, junto a la moneda.

En coche: ruedas delanteras con el volante girado del todo, o el móvil bajo el paso de rueda.

## Uso

```powershell
.venv\Scripts\python.exe -m pip install -r ai/tread_wear/requirements.txt
.venv\Scripts\python.exe -m ai.tread_wear.silhouette foto.jpg --debug out\
.venv\Scripts\python.exe -m ai.tread_wear.silhouette --input data\raw\tyres\silueta --truth data\raw\tyres\silueta\medidas.csv --debug out\silueta
```

`medidas.csv`: `file,depth_mm,tyre` (los mm del profundímetro; vale coma o punto decimal). El resumen da el error
medio, el sesgo, el error con el sesgo corregido dejando cada foto fuera y, aparte, lo mismo sin las fotos con
avisos. `--debug` guarda cada foto con el contorno (verde), la recta de las costillas (azul), el fondo (rojo) y la
moneda (amarillo).

Desde código: `measure_silhouette(imagen_o_ruta)` → `{depth_mm, px_per_mm, coin, notch, warnings, …}` y
`measure_tread([interior, centro, exterior])` → `{inner_mm, center_mm, outer_mm, min_mm, status, warnings}`
(1 foto = centro; 2 = interior y exterior).

## Cómo funciona

1. Gira la foto de 90 en 90° para que el folio quede arriba. Niveles del folio y de la goma con Otsu en la franja
   central.
2. Contorno subpíxel: en cada columna, donde el perfil vertical cruza el punto medio entre el folio de justo encima
   y la goma de justo debajo.
3. Moneda: mancha dorada casi circular cuya base llega al contorno. Borde subpíxel con rayos desde el centro (cruce
   del punto medio entre el aro y el folio) y elipse ajustada sin la parte que toca la goma. Escala = eje mayor
   (no cambia si la moneda está algo girada).
4. Muescas: el contorno menos su apertura morfológica de 14 mm (la recta de las costillas sin las ranuras). La
   medida es la que tiene la moneda en la costilla de al lado; si hay dos igual de cerca, la más honda.
5. Recta de las costillas con 5 mm a cada lado de la muesca, separada 1,5 mm; fondo = mediana de lo que pasa del
   70 % del máximo de la muesca.

Avisos: `coin_not_found`, `coin_in_front` / `coin_behind_outline` (la base no toca el contorno: la escala no vale),
`coin_turned`, `notch_not_found`, `notch_off_centre`, `ribs_not_visible`, `outline_noisy`, `outline_not_found` y
`low_contrast` (sin folio detrás). Nunca lanza: si algo no se ve, `depth_mm` es None.

## Fotos sintéticas

`silsynth.render` dibuja la foto con trazado de rayos de una 205/55 R16 (`silsim.py`): folio con degradado, goma con
textura, moneda bimetálica, desenfoque, ruido y JPEG. Ranura de 3 mm salvo donde se indica:

| Caso | Error |
| --- | --- |
| Alineada a 30 cm: 1,6 / 3 / 5 / 8 mm | −0,04 / −0,06 / −0,08 / −0,14 mm (≈ −2 %: sale corta) |
| Ranura exterior: 2 / 7 mm | −0,06 / −0,16 mm |
| A 25 o 40 cm; desalineada 5 o 10 mm | −0,05 / −0,06 mm |
| Móvil de −10° a +20°, con la moneda en el contorno de la pantalla | −0,05 a −0,07 mm |
| Foto girada 3°, recortada un 20 % o con el encuadre movido | ±0,01 mm respecto al original |
| Moneda al otro lado; más ruido y desenfoque; folio gris; 4000 px | −0,05 a −0,07 mm |
| 8 mm a 4000 px | −0,15 mm |
| Moneda 10 mm por detrás del contorno, a la altura de la rueda | +0,04 mm |
| Moneda 10 mm por delante del contorno, a la altura de la rueda | −0,16 mm, **sin aviso** (escala un 5 % grande) |

`tests/test_silhouette.py` (4 casos, ~1 min por los renders): ranura alineada a ±0,25 mm, estable al recortar,
mover el encuadre y girar 90°, aviso con la moneda por delante y sin medida sin folio.

Lo que las sintéticas no tienen: brillos de la goma, aristas redondeadas de las costillas, polvo o piedras en la
ranura, fondos con cosas y el error del propio profundímetro. El −2 % se corregirá con el sesgo de las medidas
reales.

## Pendiente

- 15 o más ranuras de ruedas de 2 a 8 mm medidas con profundímetro y fotografiadas con el protocolo, en
  `data/raw/tyres/silueta/` (no se sube). Con eso, el error real y el sesgo a corregir.
- Preguntar a RODI cómo son las fotos del nivel 3: si no siguen este protocolo (folio y moneda), este método no
  sirve para puntuar, solo para la app.
- Enchufarlo en `ai/tyres/tread.measure_tread` (carpeta de Eric) y en la revisión automática de la app (Arnau)
  si el error real queda por debajo de 0,5 mm.
