-- 14 · El código anterior de una rueda ignora las lecturas de trabajos del worker falso.
--
-- El 28/11 una copia antigua de backend/tools/fake_worker.py siguió encendida y completó trabajos con
-- result.worker = 'fake' (código "205/55 R16 91V DOT 3423" siempre). Esas lecturas quedaron en
-- tyre_readings y la siguiente visita las tomaba como `previous_code`. No se borra nada: se filtran al leer.

create or replace function public.last_tyre_code(p_vehicle_id uuid, p_position public.tyre_position)
returns text
language sql
stable
security invoker
set search_path = ''
as $$
  select r.code
  from public.tyre_readings r
  left join public.tyre_jobs j on j.id = r.job_id
  where r.vehicle_id = p_vehicle_id
    and r.position = p_position
    and coalesce(j.result->>'worker', '') <> 'fake'
  order by r.created_at desc
  limit 1
$$;

revoke all on function public.last_tyre_code(uuid, public.tyre_position) from public, anon, authenticated;
grant execute on function public.last_tyre_code(uuid, public.tyre_position) to service_role;

-- Propuesta (NO aplicada, pendiente de acordar con Eric): que la cola rechace resultados simulados.
-- Dentro de public.complete_tyre_job, antes del UPDATE:
--   if p_result->>'worker' = 'fake' then
--     raise exception 'fake worker results are not accepted' using errcode = 'P0001';
--   end if;
-- El worker falso fallaría al completar y el trabajo volvería a la cola a los 5 min para el real.
