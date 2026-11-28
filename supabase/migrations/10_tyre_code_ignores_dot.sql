-- La rueda es "la misma" si coincide la medida, sin contar el DOT (fecha de fabricación).
-- El worker real (ai/tyres) guarda new_code sin DOT ("205/55R16 91V"); el histórico antiguo lo lleva
-- ("205/55 R16 91V DOT 3423"). Sin esto, toda rueda salía como cambiada.
create or replace function public.normalize_tyre_code(code text) returns text
language sql
immutable
set search_path = ''
as $$
  select upper(regexp_replace(regexp_replace(coalesce(code, ''), '\s*DOT.*$', '', 'i'), '\s+', '', 'g'));
$$;

-- Recalcula matches de los trabajos ya terminados con la regla nueva.
update public.tyre_jobs
   set matches = public.normalize_tyre_code(previous_code) = public.normalize_tyre_code(new_code)
 where status = 'done' and previous_code is not null and new_code is not null;
