-- Fija search_path = '' en las funciones (aviso function_search_path_mutable de Supabase).
-- Con search_path vacío, todo objeto de public va cualificado.

create or replace function public.normalize_tyre_code(code text) returns text
language sql immutable
set search_path = ''
as $$
  select upper(regexp_replace(coalesce(code, ''), '\s+', '', 'g'));
$$;

create or replace function public.claim_tyre_job() returns setof public.tyre_jobs
language sql
set search_path = ''
as $$
  update public.tyre_jobs
     set status = 'processing', claimed_at = now(), attempts = attempts + 1
   where id = (
     select id from public.tyre_jobs
      where status = 'pending'
         or (status = 'processing' and claimed_at < now() - interval '5 minutes')
      order by created_at
      for update skip locked
      limit 1
   )
  returning *;
$$;

create or replace function public.complete_tyre_job(
  p_id uuid,
  p_new_code text,
  p_matches boolean default null,
  p_confidence real default null,
  p_result jsonb default null
) returns setof public.tyre_jobs
language sql
set search_path = ''
as $$
  update public.tyre_jobs
     set status = 'done',
         new_code = p_new_code,
         matches = coalesce(
           p_matches,
           case when previous_code is null then null
                else public.normalize_tyre_code(previous_code) = public.normalize_tyre_code(p_new_code) end
         ),
         confidence = p_confidence,
         result = p_result,
         error = null,
         finished_at = now()
   where id = p_id and status = 'processing'
  returning *;
$$;

create or replace function public.fail_tyre_job(p_id uuid, p_error text) returns setof public.tyre_jobs
language sql
set search_path = ''
as $$
  update public.tyre_jobs
     set status = 'failed', error = p_error, finished_at = now()
   where id = p_id and status = 'processing'
  returning *;
$$;

create or replace function public.tyre_job_done() returns trigger
language plpgsql
set search_path = ''
as $$
begin
  if new.status = 'done' and old.status <> 'done' and new.new_code is not null then
    if new.vehicle_id is null then
      insert into public.vehicles (plate) values (new.plate)
      on conflict (plate) do update set plate = excluded.plate
      returning id into new.vehicle_id;
    end if;
    insert into public.tyre_readings (vehicle_id, position, code, image_path, job_id)
    values (new.vehicle_id, new.position, new.new_code, new.image_path, new.id);
  end if;
  return new;
end;
$$;

-- create or replace conserva los permisos; se repite por si acaso.
revoke execute on function public.claim_tyre_job() from public, anon, authenticated;
revoke execute on function public.complete_tyre_job(uuid, text, boolean, real, jsonb) from public, anon, authenticated;
revoke execute on function public.fail_tyre_job(uuid, text) from public, anon, authenticated;
