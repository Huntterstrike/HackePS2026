# Rodi Vision · MVP de HackEPS 2026

Prototipo web de inspección de entrada. El técnico se identifica con NFC o PIN, introduce la matrícula, hace dos fotos de cada rueda (flanco y banda) y graba un vídeo 360°. Revisa los resultados, corrige las medidas, selecciona los daños y abre el informe generado.

## Arranque local

Requisitos: Python 3.11+ y Node.js 22.12+.

**Terminal 1, API desde la raíz del repositorio**

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --port 8000
```

En macOS o Linux, usa `.venv/bin/python` en los dos últimos comandos. La API expone OpenAPI en [localhost:8000/docs](http://localhost:8000/docs). Necesita un `.env` en la raíz con las claves de Supabase; detalles en el [README del backend](backend/README.md).

**Terminal 1b, worker de neumáticos** (el real de Eric, `ai/tyres/`; necesita `GEMINI_API_KEY` en el `.env`):

```powershell
.venv\Scripts\python.exe -m pip install -r ai/tyres/requirements.txt
.venv\Scripts\python.exe -m ai.tyres.worker
```

La cola de Supabase es compartida por todo el equipo: basta **un worker encendido para todos**. Si ya hay uno, no arranques otro.

**Terminal 2, interfaz desde la raíz del repositorio**

```sh
npm --prefix frontend ci
npm --prefix frontend run dev
# o, sin backend, contra el mock del contrato v2 del navegador:
npm --prefix frontend run dev:mock
```

**Auth0 (opcional).** Añade al `.env` de la raíz (el mismo que usa el backend) `VITE_AUTH0_DOMAIN`, `VITE_AUTH0_CLIENT_ID` y `VITE_AUTH0_AUDIENCE` (los da el panel de Auth0; pídeselos a Gaizka). Sin ese archivo la app arranca sin Auth0 y el técnico entra solo con la tarjeta NFC o el PIN. En el móvil, el NFC necesita HTTPS o el flag de Chrome `chrome://flags/#unsafely-treat-insecure-origin-as-secure` con la URL de Vite.

Abre [localhost:5173](http://localhost:5173). Desde un móvil en la misma red, usa la dirección **Network** que muestra Vite. Entra con el PIN `1234` y usa la matrícula `1234ABC` (coche conocido con histórico) o una inventada. Las inspecciones, las fotos y los resultados se guardan en Supabase. El backend local analiza el vídeo con los modelos reales si se activa `WALKAROUND_LOCAL=1` y se preparan los modelos. El modo `dev:mock` simula la inspección. El informe es web. El envío del informe por correo con n8n está listo en el backend ([`infra/n8n/`](infra/n8n/README.md)) a falta de probarlo en n8n Cloud. El despliegue del 360° y la compilación para Android se documentan en [infra/cloud](infra/cloud/README.md). El visor 3D y el PDF están pendientes.

**App de iPhone (sin probar).** El proyecto está en `frontend/ios/` con el mismo lector de la tarjeta NFC que la APK (`ios/App/App/NfcReaderPlugin.swift`, CoreNFC). Para compilarlo hace falta un Mac con Xcode 16 o posterior y una cuenta de Apple Developer de pago, porque Apple no deja leer NFC sin ella:

1. En el Mac: `VITE_API_URL=http://<IP-del-PC>:8000 npm --prefix frontend run ios` (compila la web, la copia al proyecto y abre Xcode).
2. En Xcode, target **App** → *Signing & Capabilities*: elige tu equipo y añade la capacidad **Near Field Communication Tag Reading** (ya está en `App.entitlements`).
3. Conecta un iPhone 7 o posterior y pulsa ▶. En Auth0, añade `capacitor://localhost` a *Allowed Web Origins* y *Allowed Origins (CORS)*.

## Ramas de trabajo

Ejecuta `git fetch origin` y abre tu rama con `git switch --track origin/<rama>`. Si ya la tienes en local, usa `git switch <rama>`.

| Persona | Rama | Carpeta principal |
| --- | --- | --- |
| Gaizka | `feat/front-gaizka` | `frontend/` |
| Arnau | `feat/api-arnau-*` (una por tarea) | `backend/`, `supabase/`, `infra/` |
| Eric | `feat/ai-eric` | `ai/tyres/` |
| Josep | `feat/ai-josep` | `ai/vehicle360/` |

Integración mediante PR a `main`. Consulta el [contrato que usa el MVP](docs/CONTRATO.md) y el [planning del equipo](rodi-vision-contexto.md) antes de cambiar un payload compartido.

## Kit del equipo


## Uso (la persona de Infra lo hace una vez)
1. Crea el repo del equipo en GitHub y copia aquí todo el contenido de este kit (incluidas las carpetas ocultas `.claude/` y `.github/`).
2. `git add . && git commit -m "kit inicial" && git push`
3. Cada miembro: `git clone`, copia `CLAUDE.local.md.example` como `CLAUDE.local.md`, deja solo su rol y abre `claude` en la raíz.
4. La primera vez, Claude Code pregunta si confías en el proyecto y en el servidor MCP de Figma de `.mcp.json`: acepta y autentícate con `/mcp` → figma.

## Qué incluye
- `CLAUDE.md`: reglas del equipo, roles 1-2-1 y convenciones.
- `.claude/skills/`: `/hack-kickoff`, `/hack-scaffold`, `/hack-sync` y `/hack-demo`.
- `.claude/settings.json`: permisos (lo rutinario no pregunta; push, PRs e issues sí; `.env` bloqueado).
- `.mcp.json`: servidor MCP remoto de Figma.
- `docs/`: plantillas de PLAN, CONTRATO y DEUDA.
- `.github/pull_request_template.md`, `.gitignore` y `.gitattributes` (saltos de línea LF en Windows).

## Skills de terceros incluidas
- `frontend-design` y `webapp-testing`, de [anthropics/skills](https://github.com/anthropics/skills) (Apache 2.0).
- `webapp-testing` necesita Playwright (una vez por máquina): `pip install playwright` y `python -m playwright install chromium`.
