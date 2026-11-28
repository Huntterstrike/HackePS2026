-- Permisos para service_role (backend y worker). Este proyecto no concede privilegios
-- por defecto a los roles de la API, así que sin esto da "permission denied".
-- anon y authenticated siguen sin acceso.

grant usage on schema public to service_role;
grant select, insert, update, delete on public.vehicles, public.tyre_readings, public.tyre_jobs to service_role;
grant execute on function public.claim_tyre_job() to service_role;
grant execute on function public.complete_tyre_job(uuid, text, boolean, real, jsonb) to service_role;
grant execute on function public.fail_tyre_job(uuid, text) to service_role;
grant execute on function public.normalize_tyre_code(text) to service_role;
