# Atajos tomados para la demo

| Dónde | Atajo | Cómo se haría bien |
|-------|-------|--------------------|
| `tyre_jobs` | Cola por polling de una tabla con `FOR UPDATE SKIP LOCKED` | Supabase Queues (pgmq) o Realtime para no hacer polling |
| `backend/app/tyres.py` | Endpoints síncronos con el cliente de Supabase con la service key | Cliente async y claves por servicio con permisos mínimos |
| `backend/app/auth.py` | El técnico viaja en `X-Technician-Id` sin firmar y el JWT de Auth0 no se valida | Validar el JWT (issuer + audience) y cruzar `app_metadata.nfc_uid` |
| `technicians.pin` | PIN guardado en claro | Hash (bcrypt/argon2) y límite de intentos |
| `backend/app/inspections.py` | El vídeo se descarta y los daños salen del mock al momento | Subir el vídeo a Storage y encolarlo para el servicio 360 de Josep |
| `backend/app/delivery.py` | El webhook a n8n va en un BackgroundTask del proceso de la API, sin reintentos | Cola de salida (outbox) con reintentos |
| `vehicles.owner_*` | El cliente es una columna del vehículo | Tabla `customers` (un cliente puede tener varios coches) |
| `inspection_view` | Cada GET hace 4 consultas a Supabase (el front lo llama cada 2 s) | Una vista o RPC en la BD que devuelva la inspección entera |
