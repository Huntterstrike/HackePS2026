# n8n · envío del informe al cliente

`rodi-report.workflow.json` recibe el aviso del backend al confirmar una inspección, envía el correo al cliente y avisa al backend del resultado.

```
Webhook informe ──▶ Preparar correo ──▶ Enviar correo ──ok──▶ Avisar backend: enviado
 (X-Rodi-Secret)     (HTML + asunto)      (SMTP)       └fallo─▶ Avisar backend: fallo
```

Contrato del payload y del callback: [`docs/CONTRATO.md`](../../docs/CONTRATO.md), sección "Envío del informe por n8n".

## Qué tiene que poder llegar a dónde

| Quién | Llama a | Necesita |
| --- | --- | --- |
| Backend | Webhook de n8n (`N8N_WEBHOOK_URL`) | Salida a internet (n8n Cloud) o `localhost:5678` (n8n local) |
| n8n | `callback_url` = `PUBLIC_BASE_URL/api/v1/inspections/{id}/delivery` | Con **n8n Cloud**, una URL pública HTTPS hacia tu portátil: túnel |
| Cliente | Enlace del correo = `PUBLIC_BASE_URL/r/{token}` | Abrirlo desde su móvil: la misma URL pública |

Con n8n Cloud, `PUBLIC_BASE_URL` tiene que ser la URL del túnel que apunta al front (Vite, `:5173`), que hace de proxy de `/api` hacia el backend. Un solo túnel sirve para las dos cosas.

## Puesta en marcha (n8n Cloud)

1. **Importar.** En n8n: Workflows → Import from File → `rodi-report.workflow.json`.
2. **Credencial `Rodi X-Rodi-Secret`** (tipo *Header Auth*): Name `X-Rodi-Secret`, Value = un valor largo aleatorio. La usan el webhook (para aceptar solo al backend) y los dos nodos "Avisar backend". Para generarlo:

   ```powershell
   [Convert]::ToBase64String((1..32 | ForEach-Object { Get-Random -Maximum 256 }))
   ```

3. **Credencial `SMTP Rodi`** (tipo *SMTP*). Con Gmail: host `smtp.gmail.com`, puerto `465`, SSL activado, usuario la cuenta y como contraseña una *contraseña de aplicación* de Google (no la normal). Cambia `fromEmail` del nodo "Enviar correo" por esa cuenta.
4. **Activar** el workflow (interruptor *Active*) y copiar la **Production URL** del nodo "Webhook informe": `https://<tu-espacio>.app.n8n.cloud/webhook/rodi-report`. La *Test URL* (`/webhook-test/...`) solo funciona mientras el editor está escuchando.
5. **Túnel hacia el front** (otra terminal, con el front arrancado):

   ```powershell
   winget install Cloudflare.cloudflared
   ```

   ```powershell
   cloudflared tunnel --url http://localhost:5173
   ```

   Da una URL `https://xxxx.trycloudflare.com` que cambia cada vez que lo arrancas. Vite rechaza hosts desconocidos: `frontend/vite.config.js` necesita `allowedHosts: ['.trycloudflare.com']` dentro de `server` (carpeta de Gaizka: pídeselo o proponlo en su PR).
6. **Backend.** En el `.env` de la raíz, y reinicia la API:

   ```env
   N8N_WEBHOOK_URL=https://<tu-espacio>.app.n8n.cloud/webhook/rodi-report
   N8N_SECRET=<el mismo valor que la credencial Rodi X-Rodi-Secret>
   PUBLIC_BASE_URL=https://xxxx.trycloudflare.com
   ```

Con n8n en local (`npx n8n`, [localhost:5678](http://localhost:5678)) no hace falta túnel para el callback: `N8N_WEBHOOK_URL=http://localhost:5678/webhook/rodi-report` y `PUBLIC_BASE_URL=http://localhost:5173`. El enlace del correo solo abrirá en tu portátil.

## Probar

1. Pon tu email en el cliente del coche de prueba (SQL Editor de Supabase):

   ```sql
   update vehicles set owner_email = '<tu email>' where plate = '1234ABC';
   ```

2. Haz una inspección de `1234ABC` hasta confirmarla desde la app. El front todavía confirma con `send: false`, así que lanza el envío desde [localhost:8000/docs](http://localhost:8000/docs) con `POST /api/v1/vehicles/1234ABC/send`.
3. Comprueba el correo y `GET /api/v1/vehicles/1234ABC/inspection` → `delivery.status = "sent"`.

Si se queda en `sending`, n8n no ha llegado al callback: mira la ejecución en n8n (Executions) y que `PUBLIC_BASE_URL` sea la URL actual del túnel. Si queda en `send_failed`, `delivery.error` dice por qué.

## Seguridad

Con el túnel abierto, **toda la API queda en internet sin autenticación** (la lista de hoy, las inspecciones, subir fotos...). Ábrelo solo mientras pruebas o haces la demo y ciérralo después. Los datos de contacto del cliente no salen por la API, solo en el webhook hacia n8n.

## Sin probar todavía

El workflow no se ha importado en un n8n real: el código del nodo "Preparar correo" se ha probado aparte con Node y el backend contra un webhook falso. Si al importar algún nodo sale en rojo, revisa sus credenciales y su `typeVersion`.
