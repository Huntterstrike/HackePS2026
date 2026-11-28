-- Pedido de Gaizka: dos fotos por rueda (flanco y banda) y tarjeta técnica.

-- Fotos subidas en cada inspección: una fila por rueda y vista. Volver a subir sustituye la anterior.
create table public.inspection_photos (
  id uuid primary key default gen_random_uuid(),
  inspection_id uuid not null references public.inspections (id) on delete cascade,
  code text not null check (code in ('dd', 'di', 'td', 'ti')),
  view text not null check (view in ('sidewall', 'tread')),
  image_path text not null,
  created_at timestamptz not null default now(),
  unique (inspection_id, code, view)
);
alter table public.inspection_photos enable row level security;
grant select, insert, update, delete on public.inspection_photos to service_role;

-- El trabajo de una rueda lleva las dos fotos: image_path = flanco, tread_image_path = banda.
alter table public.tyre_jobs add column tread_image_path text;

-- Tarjeta técnica.
alter table public.technicians
  add column username text unique,
  add column employee_id text unique,
  add column workshop text;
