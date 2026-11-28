-- Envío del informe por n8n: datos de contacto del cliente y estado de la entrega.

alter table public.vehicles
  add column owner_name text,
  add column owner_email text,
  add column owner_phone text;

-- {status: sending | sent | send_failed, channel, message_id, error, updated_at}
alter table public.inspections add column delivery jsonb;
