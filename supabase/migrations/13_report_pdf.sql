-- Informe PDF (docs/INFORME-PDF.md): kilómetros, condiciones, nº de orden y bucket de informes.
-- El color y el año de la ficha están en 12_vehicle_color_year.sql (si ya existe la columna, no se toca).

-- Nº de orden RV-AAAAMMDD-NNNN (contador global), kilómetros y condiciones de la inspección.
create sequence if not exists public.inspection_order_seq;
alter table public.inspections
  add column if not exists order_number text unique
    default 'RV-' || to_char(now() at time zone 'Europe/Madrid', 'YYYYMMDD') || '-'
            || lpad(nextval('public.inspection_order_seq')::text, 4, '0'),
  add column if not exists odometer_km integer check (odometer_km between 0 and 2000000),
  add column if not exists conditions jsonb not null default '{}';

-- Las inspecciones anteriores toman la fecha de su creación en el nº de orden.
update public.inspections
   set order_number = 'RV-' || to_char(created_at at time zone 'Europe/Madrid', 'YYYYMMDD') || '-'
                      || split_part(order_number, '-', 3)
 where order_number is not null
   and split_part(order_number, '-', 2) <> to_char(created_at at time zone 'Europe/Madrid', 'YYYYMMDD');

-- Bucket privado para los PDF: solo el backend (service_role) los lee y firma las URL.
insert into storage.buckets (id, name, public)
values ('reports', 'reports', false)
on conflict (id) do nothing;

-- El backend (service_role) inserta inspecciones: necesita la secuencia del nº de orden.
grant usage, select on sequence public.inspection_order_seq to service_role;
