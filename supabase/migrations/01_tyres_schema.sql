-- Rodi Vision · neumáticos: vehículos, histórico de lecturas y cola de trabajos.
-- Aplicar en Supabase → SQL Editor, en orden 01 → 07 y después seed.sql.
-- HackEPS26 ya las tiene aplicadas (por MCP, con otros números de versión): no uses `supabase db push` ahí.

create type tyre_position as enum ('front_left', 'front_right', 'rear_left', 'rear_right');
create type tyre_job_status as enum ('pending', 'processing', 'done', 'failed');

-- Vehículos: la matrícula se guarda normalizada (mayúsculas, sin espacios ni guiones).
create table vehicles (
  id uuid primary key default gen_random_uuid(),
  plate text not null unique,              -- unique => índice para la búsqueda por matrícula
  make text,
  model text,
  created_at timestamptz not null default now()
);

-- Histórico: una fila por lectura de código de una rueda.
create table tyre_readings (
  id uuid primary key default gen_random_uuid(),
  vehicle_id uuid not null references vehicles (id) on delete cascade,
  position tyre_position not null,
  code text not null,
  image_path text,
  job_id uuid,
  created_at timestamptz not null default now()
);
create index tyre_readings_last_idx on tyre_readings (vehicle_id, position, created_at desc);

-- Cola: el backend inserta 'pending'; el worker de visión reclama, procesa y completa.
create table tyre_jobs (
  id uuid primary key default gen_random_uuid(),
  plate text not null,
  vehicle_id uuid references vehicles (id) on delete set null,
  position tyre_position not null,
  image_path text not null,                -- ruta dentro del bucket tyre-images
  previous_code text,                      -- último código conocido para esa rueda (o null)
  status tyre_job_status not null default 'pending',
  new_code text,                           -- código leído por el modelo
  matches boolean,                         -- new_code == previous_code (null si no había anterior)
  confidence real,
  result jsonb,                            -- salida libre del modelo (spec, bbox, warnings...)
  error text,
  attempts int not null default 0,
  created_at timestamptz not null default now(),
  claimed_at timestamptz,
  finished_at timestamptz
);
create index tyre_jobs_pending_idx on tyre_jobs (created_at) where status in ('pending', 'processing');

-- Solo el backend y el worker (service_role) acceden: RLS activo y sin políticas.
alter table vehicles enable row level security;
alter table tyre_readings enable row level security;
alter table tyre_jobs enable row level security;

-- Bucket privado para las fotos.
insert into storage.buckets (id, name, public)
values ('tyre-images', 'tyre-images', false)
on conflict (id) do nothing;

-- Normaliza un código para compararlo (sin espacios, mayúsculas).
create or replace function normalize_tyre_code(code text) returns text
language sql immutable as $$
  select upper(regexp_replace(coalesce(code, ''), '\s+', '', 'g'));
$$;

-- Reclama el siguiente trabajo de forma atómica. Recupera trabajos 'processing'
-- abandonados hace más de 5 minutos (worker caído).
create or replace function claim_tyre_job() returns setof tyre_jobs
language sql as $$
  update tyre_jobs
     set status = 'processing', claimed_at = now(), attempts = attempts + 1
   where id = (
     select id from tyre_jobs
      where status = 'pending'
         or (status = 'processing' and claimed_at < now() - interval '5 minutes')
      order by created_at
      for update skip locked
      limit 1
   )
  returning *;
$$;

-- Marca un trabajo como hecho. Si p_matches es null, lo calcula comparando con previous_code.
create or replace function complete_tyre_job(
  p_id uuid,
  p_new_code text,
  p_matches boolean default null,
  p_confidence real default null,
  p_result jsonb default null
) returns setof tyre_jobs
language sql as $$
  update tyre_jobs
     set status = 'done',
         new_code = p_new_code,
         matches = coalesce(
           p_matches,
           case when previous_code is null then null
                else normalize_tyre_code(previous_code) = normalize_tyre_code(p_new_code) end
         ),
         confidence = p_confidence,
         result = p_result,
         error = null,
         finished_at = now()
   where id = p_id and status = 'processing'
  returning *;
$$;

create or replace function fail_tyre_job(p_id uuid, p_error text) returns setof tyre_jobs
language sql as $$
  update tyre_jobs
     set status = 'failed', error = p_error, finished_at = now()
   where id = p_id and status = 'processing'
  returning *;
$$;

-- Al completarse un trabajo: crea el vehículo si no existía y guarda la lectura en el histórico.
create or replace function tyre_job_done() returns trigger
language plpgsql as $$
begin
  if new.status = 'done' and old.status <> 'done' and new.new_code is not null then
    if new.vehicle_id is null then
      insert into vehicles (plate) values (new.plate)
      on conflict (plate) do update set plate = excluded.plate
      returning id into new.vehicle_id;
    end if;
    insert into tyre_readings (vehicle_id, position, code, image_path, job_id)
    values (new.vehicle_id, new.position, new.new_code, new.image_path, new.id);
  end if;
  return new;
end;
$$;

create trigger tyre_jobs_done
before update of status on tyre_jobs
for each row execute function tyre_job_done();

-- Las funciones solo las ejecuta service_role.
revoke execute on function claim_tyre_job() from public, anon, authenticated;
revoke execute on function complete_tyre_job(uuid, text, boolean, real, jsonb) from public, anon, authenticated;
revoke execute on function fail_tyre_job(uuid, text) from public, anon, authenticated;
