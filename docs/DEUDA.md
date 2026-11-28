# Atajos tomados para la demo

| Dónde | Atajo | Cómo se haría bien |
|-------|-------|--------------------|
| Toda la API | Sin autenticación: cualquiera con la URL (p. ej. la del túnel) ve la lista de hoy y puede crear o tocar inspecciones | Validar el JWT de Auth0 en cada petición y abrir el túnel solo durante la demo |
| `backend/app/auth.py` | El técnico viaja en `X-Technician-Id` sin firmar y el JWT de Auth0 no se valida | Validar el JWT (issuer + audience) y cruzar `app_metadata.nfc_uid` |
| `technicians.pin` | PIN guardado en claro | Hash (bcrypt/argon2) y límite de intentos |
| `tyre_jobs` | Cola por polling de una tabla con `FOR UPDATE SKIP LOCKED`, compartida por todo el equipo (un `fake_worker` olvidado compite con el real) | Supabase Queues (pgmq) o Realtime, y una cola por entorno |
| `tyre_jobs` | Repetir una foto anula los trabajos aún `pending`, pero uno ya en `processing` se termina igual (y deja su lectura en el histórico) | Cancelación cooperativa: el worker comprueba si su trabajo sigue vigente antes de completarlo |
| Bucket `tyre-images` | Las fotos sustituidas no se borran | Borrar la anterior al sustituirla, o una limpieza periódica |
| `backend/app/tyres.py` | Endpoints síncronos con el cliente de Supabase con la service key | Cliente async y claves por servicio con permisos mínimos |
| `backend/app/inspections.py` | El vídeo se descarta y los daños salen del mock al momento | Subir el vídeo a Storage y encolarlo para el servicio 360 de Josep (propuesta en `docs/CONTRATO.md`) |
| `inspection_view` | Resuelto (migración 15): 1 petición por GET con `inspection_bundle`. Queda el polling cada 2 s (con `ETag`/`304`) | Realtime de Supabase o SSE en vez de polling |
| `backend/app/signing.py` | Caché de URLs firmadas en memoria del proceso (por instancia de Cloud Run) | Caché compartida (Redis) o URLs públicas con CDN para lo que no es sensible |
| `tyre_readings` | Las lecturas del worker falso siguen en la tabla; se filtran al leer (`last_tyre_code`) | Borrarlas tras revisarlas y rechazar `worker = "fake"` en `complete_tyre_job` |
| `backend/app/delivery.py` | El webhook a n8n va en un BackgroundTask del proceso de la API, con 3 reintentos en memoria; si la instancia muere, el `sending` caduca a los 10 min y hay que pulsar «Reenviar» | Cola de salida (outbox) en la BD con un worker que reintenta |
| `vehicles.owner_*` | El cliente es una columna del vehículo | Tabla `customers` (un cliente puede tener varios coches) |
| Migraciones | Aplicadas en HackEPS26 por MCP: el historial de Supabase no coincide con los nombres `01_`…`07_` del repo | Supabase CLI (`supabase migration new` + `db push`) desde el principio |
| `frontend/ios/` | App de iPhone con NFC (CoreNFC) escrita sin compilar ni probar: en el equipo no hay Mac ni cuenta de Apple Developer de pago | Compilarla en un Mac con Xcode, firmar con la cuenta de pago (capacidad NFC Tag Reading) y probar con la tarjeta en un iPhone 7+ |
| `ios/App/App/Info.plist` | `NSAllowsArbitraryLoads` para hablar con el backend por http (IP del PC) | Backend en HTTPS y quitar la excepción |
| Bucket `tyre-images` | Miniatura del flanco para el PDF (`…-pdf.jpg`, 1200 px) creada en un BackgroundTask al subir; las inspecciones antiguas usan la foto de 24 MP | Redimensionar en el móvil antes de subir, o Supabase Image Transformations (no está activo en el plan actual) |
| `inspections.conditions.review_mode` | El modo de revisión (`semi_manual` / `automatic`) va dentro del jsonb `conditions` para no necesitar migración; la API lo saca a `review_mode` y lo quita de `conditions` | Columna `inspections.review_mode` con su migración |
| `ai/tyres/tread_video.py` | Profundidad por paralaje probada solo con una banda 3D sintética: la focal (`FOCAL_RATIO`) y el ancho de banda (`TREAD_WIDTH_RATIO`) son valores típicos, y un giro del móvil mezclado con el desplazamiento la hace quedarse corta | Grabar 10–20 ruedas medidas con profundímetro y ajustar con `python -m ai.tyres.tread_video calibrate --write`; con el giroscopio del móvil (DeviceMotion) se podría descontar el giro |
| `POST …/tread-video` | Síncrono dentro de la API (OpenCV, 3–5 s) y el vídeo se descarta tras guardar el mejor fotograma | Subir el vídeo a Storage y medir en el worker de neumáticos, con el resultado por polling como el resto de la rueda |
| Revisión automática | Si el vídeo no ve el lado interior (ruedas traseras con el volante recto) la zona sale de la media de las otras | Protocolo de grabación por rueda (agacharse en las traseras) o pedir un segundo vídeo cuando falte una zona |
| `ai/vehicle360` | La resolución (960 px) y el umbral se eligieron con 370 marcas etiquetadas a ojo en 14 vídeos; las etiquetas y sus scripts están fuera del repo (`data/raw/vehicle360/etiquetes-ratllades-20261128/`) y `benchmark.py` solo compara tipo y ventana de tiempo, con lo que da coincidencias que caen en otra zona del coche | Versionar las etiquetas (sin los vídeos) y un evaluador que compare la zona marcada; etiquetar también las abolladuras de ColCar |
| `ai/vehicle360` | El detector no ve las rayadas de los cinco vídeos del reto (poca luz y baja resolución) a ninguna resolución; ahí dependemos de la revisión manual | Ajustar el modelo con capturas de taller propias, o una pasada de Gemini sobre fotogramas clave como segundo detector |
