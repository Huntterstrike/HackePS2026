-- DNI/NIE (o documento extranjero) del cliente, pedido al dar de alta una matrícula nueva desde la app.
-- Solo lo escribe el backend y la API no lo devuelve nunca.
alter table public.vehicles add column owner_dni text;
