# Detector de vídeo 360°

Prototip local en CPU. Un model YOLO segmenta els desperfectes i un segon model segmenta les peces visibles. Per defecte s'analitzen dos fotogrames per segon. Les deteccions de la mateixa classe en fotogrames propers s'agrupen si les caixes se solapen. En cada grup es conserva una captura per revisar.

## Execució

Des de l'arrel del repositori, amb Python 3.13 i un entorn virtual actiu:

```powershell
python -m pip install -r ai/vehicle360/requirements.txt
python -m ai.vehicle360.fetch_models
python -m ai.vehicle360.scan ../info/videos-360/angel.mp4 --output data/raw/vehicle360/prova-01
```

Fes servir un directori de sortida nou per a cada prova. `--fps`, `--size`, `--confidence` i `--part-confidence` permeten ajustar el mostreig, la resolució i els llindars. La mida per defecte és 640 píxels pel costat més llarg. Els pesos ocupen uns 260 MB i només es descarreguen un cop. Els vídeos, pesos i resultats es queden al PC durant l'execució.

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
de 640 × 640. Manté el mateix segmentador de peces que el detector CarDD per
poder comparar la detecció per separat. [Model ColCar](https://huggingface.co/beaunix/colcar-vision)

```powershell
python -m ai.vehicle360.fetch_models --detector colcar
python -m ai.vehicle360.scan ../info/videos-360/angel.mp4 --detector colcar --output data/raw/vehicle360/colcar/angel
python -m ai.vehicle360.benchmark data/raw/vehicle360/annotations.json --full data/raw/vehicle360/full --alternate data/raw/vehicle360/colcar --output data/raw/vehicle360/comparison-colcar.json
```

Es poden combinar dues passades equivalents. El mode combinat conserva les
deteccions de CarDD de tipus diferents d'abonyegadura i utilitza ColCar per a les abonyegadures amb peça assignada.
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

Gemini retorna una decisió per candidat (`visible`, `discarded` o
`uncertain`), peça, tipus, ubicació i vistes. Peça, tipus i ubicació
admeten `unknown`. El programa valida els valors, comprova que cada vista
pertanyi al candidat i genera localment els recomptes i la descripció amb
una plantilla en català. Quan Gemini proposa un descart amb una sola
vista, el programa el conserva com a `uncertain`. El valor original queda
a `gemini_decision`. Les decisions són propostes per a la revisió del
mecànic.

## Resultats

`result.json` conté el nombre de fotogrames analitzats i els candidats amb tipus, confiança, segon del vídeo i rectangle normalitzat `[x, y, amplada, alçada]`. Els JPG d'evidència són a `frames/`, al costat del JSON. Si el model no permet identificar una peça concreta, `part` queda a `null`. La gravetat queda pendent de revisió. La branca conté el detector executable i el MVP encara crida el mock.

El model està entrenat en fotos i les gravacions poden donar falsos positius per reflexos, aigua o brutícia. Les marques petites es poden perdre amb la resolució o el moviment del vídeo. L'agrupació és temporal i pot conservar duplicats d'una marca si reapareix després d'un canvi de vista.

## Models

Exports ONNX de YOLO11x-seg de danys i YOLO11n-seg de peces, publicats amb llicència AGPL-3.0. El model de danys es basa en CarDD. [Exports i models originals](https://huggingface.co/tommy33355/damagelens-onnx) · [CarDD i llicència de les dades](https://cardd-ustc.github.io/)

## Proves

```powershell
python -m unittest ai.vehicle360.test_detector
```
