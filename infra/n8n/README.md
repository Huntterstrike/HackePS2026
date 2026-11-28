# n8n · envío del informe al cliente (correo + Telegram)

`rodi-report.workflow.json` recibe el aviso del backend al confirmar una inspección, envía el informe al cliente por **correo** y por **Telegram** (los canales que tengan dato) y avisa al backend del resultado con un solo callback.

```
                                ┌─ ¿Tiene email? ──sí─▶ Enviar correo ──▶ Resultado correo ──┐
Webhook informe ─▶ Preparar ────┤                └no─▶ Correo omitido ──────────────────────┤
 (X-Rodi-Secret)   mensajes     │                                                           ├─▶ Juntar ─▶ Resumen ─▶ Avisar backend
                                └─ ¿Tiene Telegram? ─sí─▶ Enviar Telegram ─▶ Resultado Tg. ──┤    canales   entrega
                                                  └no─▶ Telegram omitido ───────────────────┘
```

Si el backend manda el informe PDF (`pdf_base64`), "Preparar mensajes" lo convierte en el fichero `pdf`: va **adjunto en el correo** y por Telegram se envía **como documento** ("Enviar PDF por Telegram", con un pie corto); sin PDF, Telegram recibe el resumen en texto como antes. Un canal que falla no tumba el otro: los nodos de envío siguen con el error y el resumen marca ese canal como `failed`. Contrato del payload y del callback: [`docs/CONTRATO.md`](../../docs/CONTRATO.md), sección "Envío del informe por n8n".

**Ya está creado** en n8n Cloud (`hackepsrodi.app.n8n.cloud`) como *Rodi Vision · Enviar informe al cliente*, todavía **sin credenciales y sin activar**. Este JSON es la copia en el repo: si cambias el workflow en n8n, vuelve a exportarlo aquí (Workflow → Download).

## Qué tiene que poder llegar a dónde

| Quién | Llama a | Necesita |
| --- | --- | --- |
| Backend | Webhook de n8n (`N8N_WEBHOOK_URL`) | Salida a internet (n8n Cloud) o `localhost:5678` (n8n local) |
| n8n | `callback_url` = `PUBLIC_BASE_URL/api/v1/inspections/{id}/delivery` | Con **n8n Cloud**, una URL pública HTTPS hacia tu portátil: túnel |
| Cliente | Enlace del correo / Telegram = `PUBLIC_BASE_URL/r/{token}` | Abrirlo desde su móvil: la misma URL pública |

Con n8n Cloud, `PUBLIC_BASE_URL` tiene que ser la URL del túnel que apunta al front (Vite, `:5173`), que hace de proxy de `/api` hacia el backend. Un solo túnel sirve para las dos cosas.

## Puesta en marcha (n8n Cloud)

1. **Abrir el workflow** en n8n (o, en otra instancia, Workflows → Import from File → `rodi-report.workflow.json`).
2. **Credencial `Rodi X-Rodi-Secret`** (tipo *Header Auth*): Name `X-Rodi-Secret`, Value = un valor largo aleatorio. Asígnala en "Webhook informe" y en "Avisar backend". Para generarlo:

   ```powershell
   [Convert]::ToBase64String((1..32 | ForEach-Object { Get-Random -Maximum 256 }))
   ```

3. **Credencial `SMTP Rodi`** (tipo *SMTP*) en "Enviar correo". Con Gmail: host `smtp.gmail.com`, puerto `465`, SSL activado, usuario la cuenta y como contraseña una *contraseña de aplicación* de Google (no la normal). Cambia `From Email` del nodo por esa cuenta.
4. **Credencial `Telegram Rodi Bot`** (tipo *Telegram API*) en "Enviar Telegram":
   1. En Telegram, habla con **@BotFather** → `/newbot` → te da el *token* del bot. Pégalo en la credencial.
   2. Abre tu bot y mándale cualquier mensaje (un bot no puede escribir a quien no le ha escrito antes).
   3. Saca tu `chat_id`: abre `https://api.telegram.org/bot<TOKEN>/getUpdates` y copia `message.chat.id`.
5. **Activar** el workflow (interruptor *Active*). Production URL: `https://hackepsrodi.app.n8n.cloud/webhook/rodi-report`. La *Test URL* (`/webhook-test/...`) solo funciona mientras el editor está escuchando.
6. **Túnel hacia el front** (otra terminal, con el front arrancado):

   ```powershell
   winget install Cloudflare.cloudflared
   ```

   ```powershell
   cloudflared tunnel --url http://localhost:5173
   ```

   Da una URL `https://xxxx.trycloudflare.com` que cambia cada vez que lo arrancas. Vite rechaza hosts desconocidos: `frontend/vite.config.js` necesita `allowedHosts: ['.trycloudflare.com']` dentro de `server` (carpeta de Gaizka: pídeselo o proponlo en su PR).
7. **Backend.** En el `.env` de la raíz, y reinicia la API:

   ```env
   N8N_WEBHOOK_URL=https://hackepsrodi.app.n8n.cloud/webhook/rodi-report
   N8N_SECRET=<el mismo valor que la credencial Rodi X-Rodi-Secret>
   PUBLIC_BASE_URL=https://xxxx.trycloudflare.com
   # Opcional: chat al que va el Telegram si el cliente no tiene owner_telegram_chat_id (demo)
   TELEGRAM_DEFAULT_CHAT_ID=<tu chat_id>
   ```

8. **Migración** `supabase/migrations/09_telegram_delivery.sql` (añade `vehicles.owner_telegram_chat_id`).

Con n8n en local (`npx n8n`, [localhost:5678](http://localhost:5678)) no hace falta túnel para el callback: `N8N_WEBHOOK_URL=http://localhost:5678/webhook/rodi-report` y `PUBLIC_BASE_URL=http://localhost:5173`. Los enlaces solo abrirán en tu portátil.

## Probar

1. Pon tus datos en el cliente del coche de prueba (SQL Editor de Supabase):

   ```sql
   update vehicles set owner_email = '<tu email>', owner_telegram_chat_id = '<tu chat_id>' where plate = '1234ABC';
   ```

2. Haz una inspección de `1234ABC` hasta confirmarla desde la app. Si el front confirma con `send: false`, lanza el envío desde [localhost:8000/docs](http://localhost:8000/docs) con `POST /api/v1/vehicles/1234ABC/send`.
3. Comprueba el correo y el Telegram, y `GET /api/v1/vehicles/1234ABC/inspection` → `delivery.status = "sent"`, `delivery.channel = "email,telegram"`.

Si se queda en `sending`, n8n no ha llegado al callback: mira la ejecución en n8n (Executions) y que `PUBLIC_BASE_URL` sea la URL actual del túnel. Si queda en `send_failed`, `delivery.error` dice por qué; `delivery.channels` da el detalle por canal.

## Seguridad

Con el túnel abierto, **toda la API queda en internet sin autenticación** (la lista de hoy, las inspecciones, subir fotos...). Ábrelo solo mientras pruebas o haces la demo y ciérralo después. Los datos de contacto del cliente no salen por la API, solo en el webhook hacia n8n.

## Estado de las pruebas

- Workflow ejecutado en n8n Cloud con datos simulados en el webhook y los envíos: el resumen genera el callback esperado (`status: sent`, `channel: "email,telegram"`).
- Callback del backend probado con la BD simulada (200 con secreto, 401 sin él) y payload con `telegram_chat_id`.
- **Sin probar todavía:** envío real por SMTP y Telegram (faltan las credenciales) y el callback real a través del túnel.

## Envío desde la aplicación

En la pantalla de confirmación, «Enviar informe por correo» encola el PDF para el email de la ficha. El técnico puede volver a esta pantalla desde sus inspecciones confirmadas. La pantalla consulta el estado hasta que n8n devuelve el resultado. Para activar la entrega en Cloud Run, configura la URL de producción del webhook y monta el valor de la credencial Header Auth como `N8N_SECRET` desde Secret Manager.
