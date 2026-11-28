-- Color (código: white, black, grey…; la app lo traduce) y año del coche, pedidos al dar de alta una matrícula nueva.
alter table public.vehicles
  add column color text check (color ~ '^[a-z]{3,10}$'),
  add column year smallint check (year between 1950 and 2100);
