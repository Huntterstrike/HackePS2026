-- Contrato v2: inspección por matrícula, técnicos (NFC/PIN) e histórico del vehículo.
-- El estado de cada rueda no se guarda aquí: se deriva del último tyre_job de la inspección.

create table public.technicians (
  id text primary key,
  name text not null,
  role text not null default 'tecnico',
  nfc_uid text unique,          -- serie de la tarjeta, hex en minúsculas separado por ':'
  pin text unique               -- atajo de demo: PIN en claro
);

create table public.vehicle_history (
  id uuid primary key default gen_random_uuid(),
  vehicle_id uuid not null references public.vehicles (id) on delete cascade,
  date date not null,
  summary text not null
);
create index vehicle_history_vehicle_idx on public.vehicle_history (vehicle_id, date);

create table public.inspections (
  id uuid primary key default gen_random_uuid(),
  plate text not null,
  vehicle_id uuid references public.vehicles (id) on delete set null,
  status text not null default 'draft' check (status in ('draft', 'confirmed', 'abandoned')),
  technician jsonb,                         -- {id, name}
  depth_manual jsonb not null default '{}', -- {dd: {inner_mm, center_mm, outer_mm}, ...}
  video jsonb,                              -- {id, analysis_status}
  damages jsonb not null default '[]',
  report_token text unique,
  report jsonb,                             -- informe congelado al confirmar
  created_at timestamptz not null default now(),
  confirmed_at timestamptz
);
-- Una sola inspección abierta por matrícula.
create unique index inspections_open_plate_idx on public.inspections (plate) where status = 'draft';

alter table public.tyre_jobs add column inspection_id uuid references public.inspections (id) on delete set null;
create index tyre_jobs_inspection_idx on public.tyre_jobs (inspection_id, created_at desc);

alter table public.technicians enable row level security;
alter table public.vehicle_history enable row level security;
alter table public.inspections enable row level security;

grant select, insert, update, delete on public.technicians, public.vehicle_history, public.inspections to service_role;
