-- Varios centros RODI: cada centro tiene su cuenta de Auth0 (la del dispositivo), sus técnicos y sus inspecciones.
-- Clientes, vehículos e historial se comparten en toda la red.

create table public.workshops (
  id text primary key,          -- 'lleida', 'tarragona'
  name text not null unique,    -- lo que se enseña y lo que va en technicians.workshop / el PDF
  auth0_sub text unique         -- cuenta de Auth0 del centro (la activan sus dispositivos); null = sin vincular
);
alter table public.workshops enable row level security;
grant select, insert, update, delete on public.workshops to service_role; -- el proyecto no da permisos por defecto (03)
insert into public.workshops (id, name) values ('lleida', 'RODI Lleida'), ('tarragona', 'RODI Tarragona')
on conflict (id) do nothing;

-- Técnicos e inspecciones de cada centro; lo existente es de Lleida.
alter table public.technicians add column workshop_id text references public.workshops (id);
update public.technicians set workshop_id = 'lleida' where workshop_id is null;
alter table public.technicians alter column workshop_id set not null;

alter table public.inspections add column workshop_id text references public.workshops (id);
update public.inspections set workshop_id = 'lleida' where workshop_id is null;
create index inspections_workshop_created_idx on public.inspections (workshop_id, created_at desc);

-- Personal de demo de Tarragona.
insert into public.technicians (id, name, role, pin, username, employee_id, workshop, workshop_id) values
  ('rec_tgn', 'Laura (recepción)', 'recepcion', '6789', 'laura', 'RV-0200', 'RODI Tarragona', 'tarragona'),
  ('tec_tgn', 'Jordi Vidal', 'tecnico', '4321', 'jordi', 'RV-0201', 'RODI Tarragona', 'tarragona'),
  ('tec_tgn2', 'Núria Puig', 'tecnico', '4322', 'nuria', 'RV-0202', 'RODI Tarragona', 'tarragona'),
  ('tec_tgn3', 'Sergi Ferrer', 'tecnico', '4323', 'sergi', 'RV-0203', 'RODI Tarragona', 'tarragona')
on conflict (id) do nothing;

-- Lista de hoy de un centro (y, si se pide, de un técnico).
drop function if exists public.today_inspections(text);
create function public.today_inspections(p_technician_id text default null, p_workshop_id text default null)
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
    and (p_workshop_id is null or i.workshop_id = p_workshop_id)
$$;
revoke all on function public.today_inspections(text, text) from public, anon, authenticated;
grant execute on function public.today_inspections(text, text) to service_role;
