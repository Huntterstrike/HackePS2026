# Rodi Vision

**La inspección de entrada de un coche en el taller, en menos de 3 minutos.**

App móvil (web y APK de Android) para los talleres de RODI Motor Services. El técnico fotografía las cuatro ruedas y graba una vuelta de 360° al coche. La IA lee los neumáticos y localiza los daños de la carrocería, el mecánico lo revisa y el cliente recibe un informe claro, con el semáforo de RODI y su coche en 3D con los daños marcados.

Proyecto de la HackEPS 2026 para el reto de RODI Motor Services.

## Demo

[![Vídeo de demo de Rodi Vision (60 s)](docs/demo/poster.jpg)](docs/demo/rodi-vision-promo.mp4)

▶ **[Vídeo de demo](docs/demo/rodi-vision-promo.mp4)** (60 s, narrado en catalán): una inspección completa, de la tarjeta del técnico al informe del cliente.

| Fotos de cada rueda | Vuelta de 360° | Revisión del mecánico | Inspección confirmada | Informe del cliente |
| :---: | :---: | :---: | :---: | :---: |
| ![Rueda](docs/demo/screens/1-rueda.jpg) | ![Vuelta de 360°](docs/demo/screens/2-vuelta-360.jpg) | ![Revisión](docs/demo/screens/3-revision.jpg) | ![Confirmada](docs/demo/screens/4-confirmada.jpg) | ![Informe](docs/demo/screens/5-informe.jpg) |

- **App en la nube:** [rodi-vision.web.app](https://rodi-vision.web.app) (entra con la cuenta del taller en Auth0).
- **APK de Android:** artefacto `Rodi-Vision-debug` de cada ejecución del flujo de GitHub Actions en `main`.

## Qué hace

1. **Identificación.** El técnico entra con su tarjeta NFC o con su PIN. Recepción da de alta el coche por la matrícula (la ficha del cliente y el histórico salen solos) y se lo asigna a un mecánico.
2. **Neumáticos.** Dos fotos por rueda, del flanco y de la banda. La IA lee la medida, el índice de carga y velocidad y el DOT, y avisa de grietas o bultos en el flanco. La profundidad se dicta con el pie de rey (guía por voz) o se estima con una foto de cada ranura.
3. **Vuelta de 360°.** Un vídeo dando la vuelta al coche. Los detectores marcan rayadas, golpes y piezas rotas, Gemini revisa cada candidato y cada daño queda con su foto y la pieza del coche donde está.
4. **Revisión.** El mecánico corrige cualquier dato automático, confirma o descarta cada daño y cierra la inspección.
5. **Informe.** El cliente recibe por correo y por Telegram un enlace al informe web y un PDF con QR: semáforo de cada rueda, qué cambiar y por qué, y el coche en 3D con los daños marcados.

La app está en castellano, catalán e inglés, y tiene tema claro y oscuro.

## Cómo responde al reto

| Nivel | Cómo lo resolvemos | Código |
| --- | --- | --- |
| 1 · Descifrar el código | Parser propio, sin IA: medidas, descripción de servicio, DOT y marcas (`XL`, `M+S`, `ZR`…), con confianza y avisos | [`ai/tyres/code_parser.py`](ai/tyres/code_parser.py) |
| 2 · Leer el flanco | Gemini lee la foto y el resultado pasa por el parser del nivel 1, así que un código imposible se descarta. Con 15 fotos validadas a mano: 27 de 30 DOT bien (3 no vistos, ninguno mal) y 30 de 30 medidas | [`ai/tyres/sidewall_ai.py`](ai/tyres/sidewall_ai.py) |
| 3 · Profundidad del dibujo | En la app, los mm del pie de rey (dictados o escritos). La foto de cada ranura da una estimación que el técnico confirma. El perfil a contraluz con una moneda, probado solo con fotos sintéticas, es el método candidato para medir desde foto | [`ai/tyres`](ai/tyres/README.md), [`ai/tread_wear`](ai/tread_wear/README.md) |
| 4 · Informe para el cliente | Semáforo de RODI (< 1,6 · 1,6–3 · 3–4 · ≥ 4 mm), recomendación por eje, patrón de desgaste, edad del neumático, informe web, PDF y envío por n8n | [`backend/app/rules.py`](backend/app/rules.py), [`backend/app/report_pdf.py`](backend/app/report_pdf.py) |
| 5 · Vuelta de 360° | Dos detectores YOLO en ONNX (GPU en Cloud Run) hasta 4 fotogramas por segundo, un modelo de piezas para situar cada daño, agrupación de las detecciones repetidas y revisión de Gemini. En 14 vídeos de prueba, 24 de los 36 daños reales etiquetados quedan en la lista principal | [`ai/vehicle360`](ai/vehicle360/README.md) |

Lo que aún no está resuelto o se ha simplificado para la demo está en [`docs/DEUDA.md`](docs/DEUDA.md).

### Script de corrección (niveles 1–3)

Devuelve un objeto JSON por elemento y nunca aborta. Si no puede leer algo, deja el campo a `null` con un aviso, nunca inventa un valor.

```powershell
.venv\Scripts\python.exe -m pip install -r ai/tyres/requirements.txt
.venv\Scripts\python.exe -m ai.tyres.grade --level 1 --input codes.txt  --output out_l1.json
.venv\Scripts\python.exe -m ai.tyres.grade --level 2 --input sidewalls/ --output out_l2.json
.venv\Scripts\python.exe -m ai.tyres.grade --level 3 --input treads/    --output out_l3.json
```

Formatos de entrada, evaluación y detalles de cada nivel en el [README de neumáticos](ai/tyres/README.md).

## IA y servicios externos

| Qué | Para qué |
| --- | --- |
| Google Gemini (`gemini-4-hydrogen`) | Leer el flanco: medida, DOT, marca, modelo y estado (nivel 2) |
| Google Gemini (`gemini-3.1-flash-lite`) | Revisar los recortes de cada daño candidato del 360° |
| [DamageLens ONNX](https://huggingface.co/tommy33355/damagelens-onnx) y [ColCar](https://huggingface.co/beaunix/colcar-vision) | Detectores de daños y de piezas del 360° |
| ElevenLabs | Audios de la guía por voz, generados una sola vez ([`backend/tools/voice.py`](backend/tools/voice.py)); la app solo reproduce los mp3 |
| Supabase | Base de datos, cola de trabajos de neumáticos y almacenamiento de fotos y vídeos |
| Auth0 | Acceso de cada taller |
| Google Cloud Run y Firebase Hosting | API, workers de neumáticos y 360°, y la web |
| n8n | Envío del informe por correo y Telegram |
| [Family Sedan](https://tevy.dev/models/family-sedan) (CC0) | Coche 3D del informe |

El vídeo de demo está hecho con HyperFrames, con voz de edge-tts y música generada con Lyria. Usa solo material del equipo, ningún vídeo de RODI.

## Arquitectura

```
Móvil (React + Capacitor) ──REST /api──▶ API FastAPI (Cloud Run) ──▶ Supabase: inspecciones, cola, fotos y vídeos
                                            │       │
                                            │       ├── Job rodi-tyre-worker ── ai/tyres + Gemini
                                            │       └── Job rodi-360-worker ─── ai/vehicle360 (GPU) + Gemini
                                            └── webhook ──▶ n8n ── correo + Telegram ──▶ Cliente (informe /r/{token})
```

El contrato entre el front, la API y los workers está en [`docs/CONTRATO.md`](docs/CONTRATO.md). El despliegue, en [`infra/cloud`](infra/cloud/README.md).

## Estructura del repositorio

| Carpeta | Contenido |
| --- | --- |
| [`frontend/`](frontend) | App en React + Vite, con los proyectos de Android e iOS de Capacitor |
| [`backend/`](backend/README.md) | API en FastAPI: inspecciones, reglas del semáforo, informe web y PDF, envío |
| [`ai/tyres/`](ai/tyres/README.md) | Niveles 1–3: parser, lectura del flanco, profundidad, script de corrección y worker |
| [`ai/tread_wear/`](ai/tread_wear/README.md) | Profundidad con el perfil a contraluz y una moneda (prototipo) |
| [`ai/vehicle360/`](ai/vehicle360/README.md) | Detector de daños del vídeo de 360° y revisión de Gemini |
| [`supabase/`](supabase) | Migraciones y datos de prueba |
| [`infra/`](infra) | Despliegue en Google Cloud y workflow de n8n |
| [`docs/`](docs) | Contrato de la API, planning, informe PDF, deuda técnica y demo |

## Arranque local

Requisitos: Python 3.11+ y Node.js 22.12+. Todos los comandos se ejecutan desde la raíz del repositorio.

**1. API**

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --port 8000
```

Necesita un `.env` en la raíz con las claves de Supabase (plantilla en [`.env.example`](.env.example) y detalles en el [README del backend](backend/README.md)). El esquema interactivo de la API queda en [localhost:8000/docs](http://localhost:8000/docs). En macOS o Linux, usa `.venv/bin/python`.

**2. Worker de neumáticos** (necesita `GEMINI_API_KEY` en el `.env`). La cola es compartida: con un worker encendido basta para todos.

```powershell
.venv\Scripts\python.exe -m pip install -r ai/tyres/requirements.txt
.venv\Scripts\python.exe -m ai.tyres.worker
```

**3. Interfaz**

```powershell
npm --prefix frontend ci
npm --prefix frontend run dev
```

Abre [localhost:5173](http://localhost:5173), o la dirección **Network** de Vite desde un móvil en la misma red. Entra con el PIN `1234` y usa la matrícula `1234ABC` (coche con histórico) o una inventada.

**Sin backend:** `npm --prefix frontend run dev:mock` simula toda la inspección en el navegador.

**Vídeo de 360° en local:** arranca la API con `WALKAROUND_LOCAL=1` y descarga antes los modelos como explica el [README del detector](ai/vehicle360/README.md).

**Auth0 (opcional en local):** añade `VITE_AUTH0_DOMAIN`, `VITE_AUTH0_CLIENT_ID` y `VITE_AUTH0_AUDIENCE` al `.env`. Sin ellos, el técnico entra solo con la tarjeta NFC o el PIN. En el móvil, el NFC necesita HTTPS o el flag `chrome://flags/#unsafely-treat-insecure-origin-as-secure` con la URL de Vite.

<details>
<summary><b>APK de Android y app de iPhone</b></summary>

**Android:** `npm --prefix frontend run apk` compila la web, la copia al proyecto de Capacitor y genera el APK de depuración. Para apuntar a la nube, compila con `VITE_API_URL=https://rodi-vision.web.app` (más detalles en [`infra/cloud`](infra/cloud/README.md)).

**iPhone (sin probar):** el proyecto está en `frontend/ios/`, con el mismo lector NFC que la APK (CoreNFC). Hace falta un Mac con Xcode 16 o posterior y una cuenta de Apple Developer de pago.

1. En el Mac: `VITE_API_URL=http://<IP-del-PC>:8000 npm --prefix frontend run ios`.
2. En Xcode, target **App** → *Signing & Capabilities*: elige tu equipo y añade **Near Field Communication Tag Reading**.
3. Conecta un iPhone 7 o posterior y pulsa ▶. En Auth0, añade `capacitor://localhost` a *Allowed Web Origins* y *Allowed Origins (CORS)*.

</details>

## Tests

```powershell
.venv\Scripts\python.exe -m pytest -q backend/tests ai/tyres ai/tread_wear
.venv\Scripts\python.exe -m unittest ai.vehicle360.test_detector
node --test frontend/tests/*.test.mjs
```

La CI de GitHub Actions pasa los tests del backend, del detector y del front en cada PR, y despliega en cada push a `main`.

## Documentación

| Documento | Contenido |
| --- | --- |
| [`docs/CONTRATO.md`](docs/CONTRATO.md) | Endpoints y payloads implementados (lo que manda) |
| [`docs/PLANNING.md`](docs/PLANNING.md) | Reto, criterios de evaluación, arquitectura objetivo, planning y riesgos |
| [`docs/INFORME-PDF.md`](docs/INFORME-PDF.md) | Maqueta y contrato del informe PDF |
| [`docs/DEUDA.md`](docs/DEUDA.md) | Atajos tomados para la demo y cómo se harían bien |
| [`infra/cloud/README.md`](infra/cloud/README.md) | Despliegue en Cloud Run y Firebase, CI/CD y APK |
| [`infra/n8n/README.md`](infra/n8n/README.md) | Envío del informe por correo y Telegram |

## Equipo

| Persona | Parte |
| --- | --- |
| Gaizka | Frontend y app móvil |
| Arnau | Backend, base de datos e integración |
| Eric | Neumáticos (niveles 1–3) |
| Josep | Inspección de 360° y despliegue en la nube |

Los datos de RODI (fotos y vídeos del reto) no están en el repositorio: solo se pueden usar dentro de la HackEPS.
