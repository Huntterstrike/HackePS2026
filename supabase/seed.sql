-- Datos de prueba: dos coches conocidos con su último código por rueda.
insert into vehicles (plate, make, model) values
  ('1234ABC', 'SEAT', 'Ibiza'),
  ('5678DEF', 'Renault', 'Clio')
on conflict (plate) do nothing;

insert into tyre_readings (vehicle_id, position, code, created_at)
select v.id, p.position::tyre_position, p.code, now() - interval '180 days'
from vehicles v
join (values
  ('1234ABC', 'front_left',  '205/55 R16 91V DOT 3423'),
  ('1234ABC', 'front_right', '205/55 R16 91V DOT 3423'),
  ('1234ABC', 'rear_left',   '205/55 R16 91V DOT 1222'),
  ('1234ABC', 'rear_right',  '205/55 R16 91V DOT 1222'),
  ('5678DEF', 'front_left',  '185/65 R15 88H DOT 0524'),
  ('5678DEF', 'front_right', '185/65 R15 88H DOT 0524')
) as p (plate, position, code) on p.plate = v.plate;

-- v2: técnicos de la demo (mismos datos que frontend/src/mock.js) e histórico de visitas.
insert into technicians (id, name, role, nfc_uid, pin, username, employee_id, workshop) values
  ('tec_1', 'Gaizka', 'tecnico', '04:60:50:b0:8f:61:80', '1234', 'gaizka', 'RV-0427', 'RODI Lleida')
on conflict (id) do nothing;

-- Cliente de prueba para el envío del informe por n8n. Cambia el email por uno tuyo para probar.
update vehicles set owner_name = 'Laura P.', owner_email = 'cliente@example.com', owner_phone = '+34600000000'
where plate = '1234ABC';

insert into vehicle_history (vehicle_id, date, summary)
select id, '2026-05-12', 'Cambio de neumáticos delanteros' from vehicles where plate = '1234ABC';
