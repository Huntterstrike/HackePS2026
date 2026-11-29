# Despliegue del 360°

Firebase Hosting sirve React y reenvía `/api/**` al servicio `rodi-api` de Cloud Run en `europe-west1`. El servicio inicia el job `rodi-360-worker` cuando el cliente termina de subir el vídeo a Supabase. El vídeo y sus fotogramas quedan en el bucket privado `walkaround-media`. La API firma las URLs de carga y de visualización. El worker envía automáticamente a Gemini hasta tres recortes por candidato y guarda su propuesta. Si Gemini falla, la inspección queda disponible para revisión manual. El informe incluye los daños que el operador confirma.

## Preparación

- Copia `.env.example` a `.env` en la raíz. Configura los tres valores públicos `VITE_AUTH0_*` para compilar el frontend.
- En Supabase crea el bucket privado `walkaround-media` con límite de 50 MiB y MIME `video/mp4`, `video/webm`, `video/quicktime` e `image/jpeg`. Esta integración usa los campos JSON existentes de `inspections`.
- En Secret Manager configura `rodi-supabase-url`, `rodi-supabase-service-key` y, para Gemini, `rodi-gemini-api-key`. Monta sus versiones como `SUPABASE_URL`, `SUPABASE_SERVICE_KEY` y `GEMINI_API_KEY`. Monta `GEMINI_API_KEY` también en el worker para la revisión automática. Concede acceso a cada identidad en los secretos correspondientes.
- Configura el servicio con `REQUIRE_AUTH0=1`, `AUTH0_DOMAIN`, `AUTH0_AUDIENCE`, `AUTH0_OPERATOR_SUBJECTS`, `PUBLIC_BASE_URL` y la ruta completa del job en `WALKAROUND_JOB`. Los sujetos se separan por comas. Concede al servicio `roles/run.jobsExecutorWithOverrides` sobre el job. Firebase necesita que Cloud Run acepte peticiones HTTP y la API aplica el control de acceso del taller.
- Añade la URL HTTPS de Hosting a Allowed Callback URLs, Allowed Logout URLs y Allowed Web Origins en Auth0. Conserva también el callback de Android `es.rodi.vision://<dominio-auth0>/capacitor/es.rodi.vision/callback` y el origen `https://localhost` de Capacitor para Android.

## Publicación

El proyecto compartido tiene dos destinos de Hosting, `short` para `rodi-vision.web.app` y `original` para la URL inicial. Ambos publican la misma app. Para desplegar solo el sitio breve usa `--only hosting:short`. Si usas otro proyecto, asigna sus sitios con `firebase target:apply hosting`.

Con Artifact Registry y los servicios habilitados, ejecuta desde la raíz:

```powershell
gcloud builds submit --config infra/cloud/cloudbuild.yaml --substitutions '_REGISTRY=europe-west1-docker.pkg.dev/PROJECT/rodi-vision,_TAG=VERSION' --project=PROJECT .
gcloud run jobs update rodi-360-worker --image=europe-west1-docker.pkg.dev/PROJECT/rodi-vision/worker:VERSION --update-secrets=GEMINI_API_KEY=rodi-gemini-api-key:1 --region=europe-west1 --project=PROJECT
gcloud run services update rodi-api --image=europe-west1-docker.pkg.dev/PROJECT/rodi-vision/api:VERSION --region=europe-west1 --project=PROJECT
npm --prefix frontend run build
firebase deploy --only hosting --project PROJECT
```

Para la web, deja `VITE_API_URL` vacía. Para Android, compila con `VITE_API_URL` apuntando a Firebase Hosting y ejecuta en `frontend`:

```powershell
$env:VITE_API_URL = 'https://PROJECT.web.app'
npm run build
npx cap sync android
Set-Location android
.\gradlew.bat assembleDebug
```

## Prueba local

Instala las dependencias de `backend/requirements.txt` y `ai/vehicle360/requirements.txt`. Descarga los modelos como indica [el detector](../../ai/vehicle360/README.md) y arranca FastAPI con `WALKAROUND_LOCAL=1`. Para desarrollo sin Supabase usa `npm --prefix frontend run dev:mock`. El análisis de neumáticos tiene su propia cola. Si su worker aún está procesando, el operador puede introducir las profundidades de las ruedas en la revisión.

## CI/CD con GitHub Actions

La PR a `main` valida el arranque de FastAPI, las pruebas del detector y las compilaciones web y Android. Un push a `main` también construye las dos imágenes de Cloud Run, las publica en Artifact Registry con el SHA del commit, actualiza el job y la API, despliega los dos sitios de Firebase y comprueba sus respuestas. El mismo flujo se puede ejecutar manualmente desde Actions seleccionando `main`.

El APK de depuración se descarga desde el artefacto `Rodi-Vision-debug` de cada ejecución. Usa `https://rodi-vision.web.app` como URL de la API. La publicación en Google Play requiere una firma de distribución y su propio flujo de lanzamiento.

GitHub se autentica en Google Cloud mediante Workload Identity Federation. El proveedor autoriza el workflow `.github/workflows/deploy.yml` de `main` en este repositorio. Las claves de Supabase y Gemini siguen en Secret Manager para las identidades de ejecución. Los valores `VITE_AUTH0_*` del workflow son la configuración pública del cliente.

## Worker de neumáticos (`rodi-tyre-worker`)

Funciona igual que el job del 360: al crear un trabajo de rueda en `tyre_jobs`, la API arranca el Cloud Run Job `rodi-tyre-worker` (`backend/app/tyres.py`, `launch_tyre_worker`). El job ejecuta `python -m ai.tyres.worker --drain`: procesa lo pendiente y termina. Varias ejecuciones a la vez no se pisan porque `claim_tyre_job` es atómico. La imagen es la etapa `tyre-worker` del `Dockerfile` (la de la API más `pillow-heif`). Lee el flanco con Gemini (`GEMINI_TYRE_MODEL`, por defecto `gemini-4-hydrogen`) con el secreto `rodi-gemini-api-key`.

El workflow construye y publica `tyre-worker:$GITHUB_SHA` en cada push a `main` y actualiza el job **si ya existe**; si falla o no existe, el resto del despliegue sigue igual. Hay que crearlo una vez a mano (sustituye `SHA` por el commit de `main` ya desplegado, y `SA_DEL_JOB` / `SA_DE_LA_API` por las identidades de ejecución que ya usan `rodi-360-worker` y `rodi-api`):

```powershell
gcloud run jobs create rodi-tyre-worker `
  --image=europe-west1-docker.pkg.dev/gen-lang-client-0696158655/rodi-vision/tyre-worker:SHA `
  --region=europe-west1 --project=gen-lang-client-0696158655 `
  --service-account=SA_DEL_JOB `
  --set-secrets=SUPABASE_URL=rodi-supabase-url:latest,SUPABASE_SERVICE_KEY=rodi-supabase-service-key:latest,GEMINI_API_KEY=rodi-gemini-api-key:1 `
  --set-env-vars=TYRE_BUCKET=tyre-images `
  --task-timeout=600 --max-retries=1 --memory=1Gi --cpu=1

gcloud run jobs add-iam-policy-binding rodi-tyre-worker --region=europe-west1 --project=gen-lang-client-0696158655 `
  --member=serviceAccount:SA_DE_LA_API --role=roles/run.jobsExecutor

gcloud run services update rodi-api --region=europe-west1 --project=gen-lang-client-0696158655 `
  --update-env-vars=TYRE_JOB=projects/gen-lang-client-0696158655/locations/europe-west1/jobs/rodi-tyre-worker
```

`SA_DEL_JOB` necesita acceso a los tres secretos. Para comprobarlo: `gcloud run jobs execute rodi-tyre-worker --region=europe-west1 --wait` y en los registros debe salir `eric-tyres-v1 escuchando tyre_jobs…` y `cola vacía · N trabajos procesados · fin`. Sin `TYRE_JOB` en la API no se arranca nada y el worker puede correr en un portátil (`python -m ai.tyres.worker`).

Los buckets, las migraciones SQL de Supabase y el workflow de n8n se gestionan por separado. Antes de automatizar las migraciones, registra el historial de la base compartida para distinguir los cambios ya aplicados de los pendientes.

Para evitar que una copia antigua del worker reclame fotos de producción, la API usa `TYRE_TARGETED_JOBS=1` cuando CI ha actualizado el job. En este modo el job se reserva para Cloud Run y el worker recibe su ID al arrancar. La identidad de la API necesita `roles/run.jobsExecutorWithOverrides` sobre `rodi-tyre-worker` para pasar ese argumento. El modo local sigue usando la cola compartida.

## Envío del informe en la nube (n8n) · `rodi-api`

El envío (PDF + webhook a n8n) y el PDF de `send: false` se ejecutan en `BackgroundTasks`, **después** de responder. Con la CPU de Cloud Run asignada solo durante la petición (por defecto), esa tarea se congela y el envío se queda en `sending`.

**Decisión (28/11): opción A, `--no-cpu-throttling`** (CPU siempre asignada mientras la instancia vive). Es un cambio de configuración, no de código, y cubre también la miniatura del flanco y el PDF. La opción B (hacer el envío dentro de la petición o en un Cloud Run Job) queda descartada para la demo: el PDF ya tarda ~1,3 s, pero n8n tarda varios segundos más y el front esperaría. Red de seguridad: un `sending` de más de 10 min pasa a `send_failed` (`timeout`) al leerlo, y el botón «Reenviar» lo relanza.

1. Comprobar lo que hay (no cambia nada):

```powershell
gcloud run services describe rodi-api --region=europe-west1 --project=gen-lang-client-0696158655 --format="yaml(spec.template.metadata.annotations,spec.template.spec.containers[0].env)"
```

   Busca `run.googleapis.com/cpu-throttling: 'false'` y las variables `N8N_WEBHOOK_URL`, `N8N_SECRET`, `PUBLIC_BASE_URL`.

2. Secreto de n8n en Secret Manager (el mismo valor que la credencial *Header Auth* `X-Rodi-Secret` de n8n y que `N8N_SECRET` del `.env`), con acceso para la identidad de `rodi-api`:

```powershell
gcloud secrets describe rodi-n8n-secret --project=gen-lang-client-0696158655
```

   Si no existe (pega el valor cuando lo pida, sin dejarlo en el historial):

```powershell
gcloud secrets create rodi-n8n-secret --replication-policy=automatic --data-file=- --project=gen-lang-client-0696158655
gcloud secrets add-iam-policy-binding rodi-n8n-secret --member=serviceAccount:SA_DE_LA_API --role=roles/secretmanager.secretAccessor --project=gen-lang-client-0696158655
```

3. Variables, secreto y CPU en una sola revisión:

```powershell
gcloud run services update rodi-api --region=europe-west1 --project=gen-lang-client-0696158655 `
  --no-cpu-throttling `
  --update-env-vars=N8N_WEBHOOK_URL=https://hackepsrodi.app.n8n.cloud/webhook/rodi-report,PUBLIC_BASE_URL=https://rodi-vision.web.app `
  --update-secrets=N8N_SECRET=rodi-n8n-secret:latest
```

   Opcionales: `TELEGRAM_DEFAULT_CHAT_ID` (chat de la demo si el cliente no tiene), `REPORTS_BUCKET` (`reports`), `PDF_URL_TTL` (`604800`). Se añaden a `--update-env-vars` separados por comas.

4. Comprobar: `gcloud run services describe …` otra vez y una inspección de prueba con `POST /api/v1/vehicles/{plate}/send`; `delivery.status` debe pasar de `sending` a `sent` en unos segundos.

El CI (`.github/workflows/deploy.yml`) cambia la imagen y fija `PUBLIC_BASE_URL=https://rodi-vision.web.app` (variable `PUBLIC_URL` del workflow) en cada despliegue; no pisa el resto de variables ni la CPU. Esa URL va en el QR del PDF, en el enlace del correo y en el callback de n8n. Si faltara, en Cloud Run el backend usa igualmente la web de producción, nunca `localhost`. Un PDF generado con otra URL (p. ej. los antiguos con el QR a `localhost`) se rehace la próxima vez que se pide. La misma URL se compila en la web y en el APK como `VITE_PUBLIC_URL`, para el QR de la pantalla «Inspección confirmada».
