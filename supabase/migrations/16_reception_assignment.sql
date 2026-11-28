-- Recepción y mecánico: recepción da de alta la entrada (matrícula y ficha del cliente) y la asigna a un
-- mecánico, que solo hace la revisión. `technician` pasa a ser el mecánico asignado; aquí, quién la registró.
alter table public.inspections add column received_by jsonb; -- {id, name} de recepción, o null si la abrió el mecánico

-- Usuario de recepción de la demo (rol `recepcion`; los mecánicos son `tecnico`).
insert into public.technicians (id, name, role, pin, username, employee_id, workshop)
values ('rec_1', 'Marta (recepción)', 'recepcion', '5678', 'marta', 'RV-0100', 'RODI Lleida')
on conflict (id) do nothing;

-- La lista de hoy lleva el mecánico asignado y quién registró la entrada (pantalla de recepción).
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
    'technician', i.technician, 'received_by', i.received_by,
    'bundle', case when i.status = 'draft' then public.inspection_bundle(i.id) end
  ) order by i.created_at desc), '[]'::jsonb)
  from public.inspections i
  left join public.vehicles v on v.id = i.vehicle_id
  where i.created_at >= (date_trunc('day', now() at time zone 'Europe/Madrid') at time zone 'Europe/Madrid')
    and i.status <> 'abandoned'
    and (p_technician_id is null or i.technician->>'id' = p_technician_id)
$$;
