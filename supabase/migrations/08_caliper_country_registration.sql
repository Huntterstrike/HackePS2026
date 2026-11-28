-- Pie de rey, país de la matrícula y alta de técnicos (docs/CONTRATO.md).

-- País de la matrícula (ISO, España por defecto) y fotos del pie de rey bajo el umbral:
-- tyre_evidence = {di: [{zone, photo_id, image_path}], ...}.
alter table public.inspections
  add column country text not null default 'ES' check (country ~ '^[A-Z]{2}$'),
  add column tyre_evidence jsonb not null default '{}';

-- Umbral de cambio de la ficha del cliente (p. ej. una flota que cambia a 3 mm); null = 1,6 mm legal.
alter table public.vehicles
  add column threshold_mm numeric check (threshold_mm > 0 and threshold_mm < 30);

-- Técnicos dados de alta desde la app: el usuario de Auth0 que lo hizo, si lo había.
alter table public.technicians
  add column auth0_sub text unique;
