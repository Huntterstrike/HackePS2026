-- Revisión antes de la demo: permisos mínimos e índices.

-- Este proyecto deja a anon y authenticated con TRUNCATE, TRIGGER y REFERENCES en las tablas nuevas.
-- La API de datos no los expone, pero nadie salvo service_role debe tocar estas tablas.
revoke all on all tables in schema public from anon, authenticated;
revoke all on all sequences in schema public from anon, authenticated;
revoke execute on all functions in schema public from anon, authenticated;
alter default privileges in schema public revoke all on tables from anon, authenticated;
alter default privileges in schema public revoke all on sequences from anon, authenticated;
alter default privileges in schema public revoke execute on functions from anon, authenticated;

-- Claves foráneas sin índice (aviso unindexed_foreign_keys).
create index if not exists inspections_vehicle_idx on public.inspections (vehicle_id);
create index if not exists tyre_jobs_vehicle_idx on public.tyre_jobs (vehicle_id);

-- Consultas de la API: inspección actual por matrícula y lista de hoy.
create index if not exists inspections_plate_created_idx on public.inspections (plate, created_at desc);
create index if not exists inspections_created_idx on public.inspections (created_at desc);
