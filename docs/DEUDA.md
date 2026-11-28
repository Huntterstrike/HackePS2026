# Atajos tomados para la demo

| Dónde | Atajo | Cómo se haría bien |
|-------|-------|--------------------|
| `tyre_jobs` | Cola por polling de una tabla con `FOR UPDATE SKIP LOCKED` | Supabase Queues (pgmq) o Realtime para no hacer polling |
| `backend/app/tyres.py` | Endpoints síncronos con el cliente de Supabase con la service key | Cliente async y claves por servicio con permisos mínimos |
