# Detector de vídeo 360°

Prototip local en CPU. Un model YOLO segmenta els desperfectes i un segon model segmenta les peces visibles. Per defecte s'analitzen dos fotogrames per segon. Les deteccions de la mateixa classe en fotogrames propers s'agrupen si les caixes se solapen. En cada grup es conserva una captura per revisar.

## Execució

Des de l'arrel del repositori, amb Python 3.13 i un entorn virtual actiu:

```powershell
python -m pip install -r ai/vehicle360/requirements.txt
python -m ai.vehicle360.fetch_models
python -m ai.vehicle360.scan ../info/videos-360/angel.mp4 --output data/raw/vehicle360/prova-01
```

Fes servir un directori de sortida nou per a cada prova. `--fps`, `--size`, `--confidence` i `--part-confidence` permeten ajustar el mostreig, la resolució i els llindars. El detector de danys treballa per defecte a 960 píxels pel costat més llarg, també amb vídeos més petits. El de peces es queda a 640. Els pesos ocupen uns 260 MB i només es descarreguen un cop. Els vídeos, pesos i resultats es queden al PC durant l'execució.

## Resolució i velocitat

La mida de 960 píxels surt d'una revisió visual de 370 marques proposades pel detector en 14 vídeos: els cinc del repte i nou gravacions de mòbil a 1080p. Contenen 36 danys reals diferents. La taula és la mitjana de dues fases de mostreig a 2 fps amb llindar 0,35.

| Mida | Danys reals trobats | Falsos avisos de ratllada o esquerda | Avisos de vidre o far |
| --- | ---: | ---: | ---: |
| 640 | 9 de 36 | 67,5 | 42,5 |
| 960 | 17,5 de 36 | 38,5 | 18,5 |
| 1280 | 21 de 36 | 57,5 | 20,5 |

Als cinc vídeos del repte, amb menys resolució i poca llum, cap mida troba les ratllades anotades. La confiança del model no separa els danys reals dels reflexos, emblemes i juntes, de manera que cada candidat continua necessitant la revisió de Gemini i del mecànic.

`fetch_models` desa, al costat de cada detector de danys, una còpia sense la branca de màscares (`car_damage_boxes.onnx` i `car_defects_boxes.onnx`). La còpia retorna les mateixes caixes en un terç menys de temps, i l'anàlisi la fa servir quan existeix. Si ja tenies els models baixats, torna a executar la instal·lació de dependències i `fetch_models` (també amb `--detector colcar`) per crear-les. Sense les còpies, l'anàlisi fa servir els models complets i dona el mateix resultat més a poc a poc. Amb vuit CPU o més, els dos detectors de danys treballen alhora.

Temps d'anàlisi en un portàtil (Ryzen 7 4800H) amb dos vídeos de 26 i 33 s, 120 fotogrames en total. El nombre de CPU es va limitar amb `PYTHON_CPU_COUNT`.

| CPU disponibles | Abans, a 640 píxels | Ara, a 960 píxels |
| --- | ---: | ---: |
| 2 | 1,75 s per fotograma | 1,81 s per fotograma |
| 8 | 1,09 s per fotograma | 1,18 s per fotograma |

Amb una GPU NVIDIA l'anàlisi la fa servir sola, sempre que ONNX Runtime tingui CUDA. Això és el que instal·la `requirements-gpu.txt`, que substitueix `requirements.txt` a la imatge del worker i en un PC amb GPU. Si el controlador no veu cap GPU, continua amb la CPU. En el mateix portàtil, amb una RTX 3050, els dos vídeos de la taula passen de 141 s a 18 s i donen els mateixos candidats.

Amb GPU, el worker analitza quatre fotogrames per segon amb el detector de ratllades en lloc de dos, perquè les marques fines només surten en alguns fotogrames. ColCar es queda a dos. El llindar del detector de ratllades és 0,30 i el de ColCar 0,35: la revisió de Gemini manté la precisió de la llista principal al voltant del 45 % encara que el detector sigui més sensible. Amb els 14 vídeos de prova i la revisió de Gemini, 24 dels 36 danys reals etiquetats queden a la llista principal; a dos fotogrames per segon i llindar 0,35 se'n detectaven 17,5.

Per activar la GPU al job de Cloud Run, que demana un mínim de 4 CPU i 16 GiB:

```powershell
gcloud run jobs update rodi-360-worker --gpu 1 --gpu-type nvidia-l4 --cpu 4 --memory 16Gi --no-gpu-zonal-redundancy --region europe-west1
```

Per tornar a la CPU, `--gpu 0 --cpu 8 --memory 4Gi`. El registre de cada execució diu si els detectors han fet servir `CUDAExecutionProvider` o `CPUExecutionProvider`. Per comprovar-ho sense cap inspecció, el worker té una autocomprovació que carrega el detector i cronometra un fotograma:

```powershell
gcloud run jobs execute rodi-360-worker --args=--self-check --wait --region europe-west1
```

## Mode amb retalls i comparativa

Afegeix `--crops` a la comanda de detecció per analitzar dos retalls solapats al llarg de
l'eix més llarg de cada fotograma. Les caixes es traslladen al fotograma original, i
l'assignació de peces continua utilitzant tot el fotograma. El mode predeterminat
analitza el fotograma complet.

```powershell
python -m ai.vehicle360.scan ../info/videos-360/angel.mp4 --crops --output data/raw/vehicle360/retalls-01
python -m ai.vehicle360.benchmark data/raw/vehicle360/annotations.json --full data/raw/vehicle360/full --crops data/raw/vehicle360/crops --output data/raw/vehicle360/comparison.json
```

Per a la comparativa, organitza les dues carpetes de sortida per vídeo, amb un
`result.json` per subcarpeta. El JSON d'anotacions usa el nom de la subcarpeta com a
clau i una llista d'elements com ara:

```json
{
  "nom_del_video": [
    {"id": "1", "type": ["scratch"], "windows": [[9, 12]], "parts": ["front_bumper"]},
    {"id": "2", "type": ["dent"], "windows": [[23, 26]], "uncertain": true},
    {"id": "3", "type": []}
  ]
}
```

Una detecció només pot correspondre a una anotació. Primer es compten les
coincidències de tipus i temps en anotacions clares, i després quantes també
encerten la peça. Les anotacions dubtoses es compten a part i una llista buida
de tipus exclou del càlcul les marques que el model no contempla o que ja
estan representades per una altra anotació. Els candidats sense coincidència
queden pendents de revisió.

En una prova local amb cinc vídeos anotats a 2 fps i 640 píxels, el fotograma
complet va obtenir 1 coincidència de tipus i temps de 7 anotacions clares i
19 candidats. Els retalls van obtenir 0 de 7 i 49 candidats. Cap mode va
encertar la peça en aquest grup d'anotacions. La mostra és petita i les
coincidències temporals encara requereixen comprovació visual.

## Detector alternatiu

`--detector colcar` selecciona ColCar, un detector YOLO11m-seg amb entrada fixa
de 640 × 640, que no fa cas de `--size`. Manté el mateix segmentador de peces que el detector CarDD per
poder comparar la detecció per separat. [Model ColCar](https://huggingface.co/beaunix/colcar-vision)

```powershell
python -m ai.vehicle360.fetch_models --detector colcar
python -m ai.vehicle360.scan ../info/videos-360/angel.mp4 --detector colcar --output data/raw/vehicle360/colcar/angel
python -m ai.vehicle360.benchmark data/raw/vehicle360/annotations.json --full data/raw/vehicle360/full --alternate data/raw/vehicle360/colcar --output data/raw/vehicle360/comparison-colcar.json
```

Es poden combinar dues passades equivalents. El mode combinat conserva les
deteccions de CarDD de tipus diferents d'abonyegadura i utilitza ColCar per a les abonyegadures amb peça assignada. Les abonyegadures sobre el parabrisa o el vidre posterior es descarten, perquè són reflexos.
La carpeta de sortida del combinador conté el JSON i tots els fotogrames
referenciats, juntament amb el detector d'origen de cada candidat.

```powershell
python -m ai.vehicle360.scan ../info/videos-360/angel.mp4 --output data/raw/vehicle360/full/angel
python -m ai.vehicle360.hybrid --cardd data/raw/vehicle360/full/angel --colcar data/raw/vehicle360/colcar/angel --output data/raw/vehicle360/hybrid/angel
python -m ai.vehicle360.benchmark data/raw/vehicle360/annotations.json --full data/raw/vehicle360/full --hybrid data/raw/vehicle360/hybrid --output data/raw/vehicle360/comparison-hybrid.json
```

A la mostra local de cinc vídeos, CarDD va obtenir 1 coincidència de tipus
i temps entre 7 anotacions clares, amb 19 candidats. ColCar va obtenir
1 coincidència amb la peça i 66 candidats. El mode combinat va obtenir
2 coincidències de tipus i temps, una amb la peça, i 28 candidats. El criteri
de combinació es va triar amb la mateixa mostra i cal validar-lo amb vídeos
nous.

## Refinament dels candidats

```powershell
python -m ai.vehicle360.refine data/raw/vehicle360/hybrid/angel --output data/raw/vehicle360/refined/angel
```

Aquest pas reutilitza el JSON i els fotogrames desats. Compara punts visuals
en fotogrames propers per compensar el moviment de la càmera. Si les caixes
d'un mateix tipus i una peça compatible se solapen després d'alinear-les,
el resultat conserva una detecció amb un fotograma principal i les altres
vistes a `supporting_observations`.

Al voltant d'una marca prima, com una esquerda, hi ha pocs punts visuals. En
aquest cas la cerca s'amplia per passos, i les caixes molt estretes s'eixamplen
abans de comparar-les. Si tot i així no es pot estimar el moviment, una marca
que és l'única de la seva classe en dos fotogrames consecutius, és a prop
d'on era i té una mida semblant es considera la mateixa. La mida pot arribar
a ser la meitat, perquè una marca que surt del fotograma es detecta a trossos. A les 370 marques revisades, els candidats
repetits d'un mateix dany real baixen de 16,5 a 5 sense fusionar danys diferents.

`evidence_views` conté fins a tres JPG per candidat, amb el fotograma
principal al davant. Entre les captures disponibles, es prioritza la
nitidesa del retall del dany i es deixa almenys 0,45 s entre vistes. Els
candidats amb més d'una vista apareixen primer dins la seva llista de
revisió. Una passada nova pot guardar vistes addicionals que els JSON
antics no conservaven.

El JSON separa les deteccions principals a `damages` i els avisos de vidre o
far possiblement trencat a `review_only`. Les dues llistes conserven els JPG
d'evidència. La cua separada és per a una revisió addicional i pot contenir
trencaments reals.

A les nou gravacions noves de prova, els 167 candidats originals es van
reduir a 108 candidats principals i 47 avisos de revisió separada. Es van
agrupar 12 observacions repetides. Les ratllades revisades dels para-xocs
davanter i posterior van conservar les seves captures d'evidència.

## Prova opcional amb Gemini

Posa `GEMINI_API_KEY` al `.env` local. `.env.example` conté els noms de les
variables. La prova fa servir Gemini 3.1 Flash-Lite per defecte i admet
`GEMINI_MODEL` per configurar el model. [Claus de Gemini](https://ai.google.dev/gemini-api/docs/api-key)
· [Model de prova](https://aistudio.google.com/docs/models/gemini-3.1-flash-lite)

Prepara una carpeta local amb un manifest i els JPG revisats i retallats
per eliminar matrícules i persones. Cada candidat té entre una i tres vistes
amb un identificador. La comanda només envia els JPG indicats al manifest.

```json
{
  "cases": [
    {
      "id": "inspeccio-prova",
      "candidates": [
        {"id": "marca-1", "views": [{"id": "vista-1", "file": "retall-1.jpg"}]}
      ]
    }
  ]
}
```

```powershell
python -m ai.vehicle360.gemini_review data/raw/vehicle360/gemini-pilot/manifest.json --dry-run
python -m ai.vehicle360.gemini_review data/raw/vehicle360/gemini-pilot/manifest.json --output data/raw/vehicle360/gemini-pilot/review.json
```

A la revisió automàtica del worker, cada retall té un costat mínim del 40 %
del costat curt del fotograma, perquè es vegi la peça, i el candidat hi surt
emmarcat en groc.

Gemini retorna una decisió per candidat (`visible`, `discarded` o
`uncertain`), el motiu (`reason`), peça, tipus, ubicació i vistes. Peça,
tipus i ubicació admeten `unknown`. El programa valida els valors, comprova
que cada vista pertanyi al candidat i genera localment els recomptes i la
descripció amb una plantilla en català. Quan Gemini proposa un descart amb
una sola vista, el programa el conserva com a `uncertain`, tret que el motiu
sigui un element de sèrie (`standard_part`: maneta, retrovisor, emblema,
tapa de combustible, llum, matrícula), el fons (`background`) o un reflex
(`reflection`). El valor original queda a `gemini_decision`. Les decisions
són propostes per a la revisió del mecànic.

A les 340 marques etiquetades, amb una sola vista per marca, Gemini descarta
el 94 % dels falsos avisos i també el 20 % dels danys reals, sobretot com a
reflexos. Donar per bons amb una vista els descarts d'elements de sèrie i de
fons treu 89 dels 249 falsos de la llista principal i hi deixa 35 dels 36
danys reals. Afegir-hi els reflexos en treu 191 i n'hi deixa 28: la llista
principal passa del 35 % al 57 % de precisió, i els danys reals que Gemini
pren per reflexos queden a la llista secundària. Ensenyar-li la mateixa zona
un instant abans i després no ajuda: descarta més danys reals.

## Resultats

`result.json` conté el nombre de fotogrames analitzats i els candidats amb tipus, confiança, segon del vídeo i rectangle normalitzat `[x, y, amplada, alçada]`. Els JPG d'evidència són a `frames/`, al costat del JSON. Si el model no permet identificar una peça concreta, `part` queda a `null`. La gravetat queda pendent de revisió. La branca conté el detector executable i el MVP encara crida el mock.

El model està entrenat en fotos i les gravacions poden donar falsos positius per reflexos, aigua o brutícia. Les marques petites es poden perdre amb la resolució o el moviment del vídeo. L'agrupació és temporal i pot conservar duplicats d'una marca si reapareix després d'un canvi de vista.

## Models

Exports ONNX de YOLO11x-seg de danys i YOLO11n-seg de peces, publicats amb llicència AGPL-3.0. El model de danys es basa en CarDD. [Exports i models originals](https://huggingface.co/tommy33355/damagelens-onnx) · [CarDD i llicència de les dades](https://cardd-ustc.github.io/)

## Proves

```powershell
python -m unittest ai.vehicle360.test_detector
```
