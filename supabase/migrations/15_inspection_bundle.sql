-- 15 · La inspección entera en una sola petición (rendimiento: el front la pide cada 2 s).
--
-- Antes, inspection_view hacía 5–7 peticiones a PostgREST por GET y GET /inspections repetía la vista
-- por cada borrador (N+1). Estas funciones devuelven todo lo que necesita backend/app/inspections.py.
--
-- inspection_bundle(id) → {
--   inspection: fila de inspections,
--   jobs:   último trabajo por rueda (distinct on position) con los campos que lee tyre_view;
--           de result solo spec, sidewall_condition, text_bbox, dot_bbox, depth, wear_map, tread y worker,
--   photos: [{id, code, view}],
--   vehicle: {make, model, color, year, threshold_mm} | null,
--   history: [{date, summary}] por fecha,
--   workshop: taller del técnico de la inspección (para las antiguas sin technician.workshop)
-- }

create index if not exists tyre_jobs_inspection_position_idx
  on public.tyre_jobs (inspection_id, position, created_at desc);

create or replace function public.inspection_bundle(p_inspection_id uuid)
returns jsonb
language sql
stable
security invoker
set search_path = ''
as $$
  select jsonb_build_object(
    'inspection', to_jsonb(i),
    'jobs', coalesce((
      select jsonb_agg(jsonb_build_object(
        'id', j.id, 'position', j.position, 'status', j.status, 'previous_code', j.previous_code,
        'new_code', j.new_code, 'matches', j.matches, 'confidence', j.confidence, 'error', j.error,
        'created_at', j.created_at,
        'result', case when j.result is null then null else jsonb_build_object(
          'spec', j.result->'spec', 'sidewall_condition', j.result->'sidewall_condition',
          'text_bbox', j.result->'text_bbox', 'dot_bbox', j.result->'dot_bbox', 'depth', j.result->'depth',
          'wear_map', j.result->'wear_map', 'tread', j.result->'tread', 'worker', j.result->'worker') end))
      from (
        select distinct on (t.position) t.*
        from public.tyre_jobs t
        where t.inspection_id = i.id
        order by t.position, t.created_at desc
      ) j), '[]'::jsonb),
    'photos', coalesce((
      select jsonb_agg(jsonb_build_object('id', p.id, 'code', p.code, 'view', p.view))
      from public.inspection_photos p where p.inspection_id = i.id), '[]'::jsonb),
    'vehicle', (
      select jsonb_build_object('make', v.make, 'model', v.model, 'color', v.color, 'year', v.year,
                                'threshold_mm', v.threshold_mm)
      from public.vehicles v where v.id = i.vehicle_id),
    'history', coalesce((
      select jsonb_agg(jsonb_build_object('date', h.date, 'summary', h.summary) order by h.date)
      from public.vehicle_history h where h.vehicle_id = i.vehicle_id), '[]'::jsonb),
    'workshop', (
      select t.workshop from public.technicians t where t.id = i.technician->>'id' limit 1)
  )
  from public.inspections i
  where i.id = p_inspection_id
$$;

-- La inspección abierta de la matrícula o, si ya se confirmó, la última confirmada (como current_inspection).
create or replace function public.current_inspection_bundle(p_plate text)
returns jsonb
language sql
stable
security invoker
set search_path = ''
as $$
  select public.inspection_bundle((
    select i.id from public.inspections i
    where i.plate = p_plate and i.status in ('draft', 'confirmed')
    order by i.created_at desc
    limit 1))
$$;

-- Inspecciones de hoy (Europe/Madrid) sin las descartadas, la más reciente primero. Los borradores llevan
-- su bundle para que el backend calcule si ya están listos para revisar sin más peticiones.
create or replace function public.today_inspections(p_technician_id text default null)
returns jsonb
language sql
stable
security invoker
set search_path = ''
as $$
  select coalesce(jsonb_agg(jsonb_build_object(
    'id', i.id, 'plate', i.plate, 'country', i.country, 'status', i.status, 'created_at', i.created_at,
    'report_token', i.report_token, 'make', v.make, 'model', v.model,
    'bundle', case when i.status = 'draft' then public.inspection_bundle(i.id) end
  ) order by i.created_at desc), '[]'::jsonb)
  from public.inspections i
  left join public.vehicles v on v.id = i.vehicle_id
  where i.created_at >= (date_trunc('day', now() at time zone 'Europe/Madrid') at time zone 'Europe/Madrid')
    and i.status <> 'abandoned'
    and (p_technician_id is null or i.technician->>'id' = p_technician_id)
$$;

revoke all on function public.inspection_bundle(uuid) from public, anon, authenticated;
revoke all on function public.current_inspection_bundle(text) from public, anon, authenticated;
revoke all on function public.today_inspections(text) from public, anon, authenticated;
grant execute on function public.inspection_bundle(uuid) to service_role;
grant execute on function public.current_inspection_bundle(text) to service_role;
grant execute on function public.today_inspections(text) to service_role;
