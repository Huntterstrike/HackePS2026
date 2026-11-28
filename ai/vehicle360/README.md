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

## Resultats

`result.json` conté el nombre de fotogrames analitzats i els candidats amb tipus, confiança, segon del vídeo i rectangle normalitzat `[x, y, amplada, alçada]`. Els JPG d'evidència són a `frames/`, al costat del JSON. Si el model no permet identificar una peça concreta, `part` queda a `null`. La gravetat queda pendent de revisió. La branca conté el detector executable i el MVP encara crida el mock.

El model està entrenat en fotos i les gravacions poden donar falsos positius per reflexos, aigua o brutícia. Les marques petites es poden perdre amb la resolució o el moviment del vídeo. L'agrupació és temporal i pot conservar duplicats d'una marca si reapareix després d'un canvi de vista.

## Models

Exports ONNX de YOLO11x-seg de danys i YOLO11n-seg de peces, publicats amb llicència AGPL-3.0. El model de danys es basa en CarDD. [Exports i models originals](https://huggingface.co/tommy33355/damagelens-onnx) · [CarDD i llicència de les dades](https://cardd-ustc.github.io/)

## Proves

```powershell
python -m unittest ai.vehicle360.test_detector
```
