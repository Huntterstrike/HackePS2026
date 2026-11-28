-- Envío del informe también por Telegram: chat_id del cliente (lo da el bot cuando el cliente le escribe).
alter table public.vehicles add column if not exists owner_telegram_chat_id text;
