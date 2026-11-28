# n8n · envío del informe al cliente

`rodi-report.workflow.json` recibe el aviso del backend al confirmar una inspección, envía el correo al cliente y avisa al backend del resultado.

```
Webhook informe ──▶ Preparar correo ──▶ Enviar correo ──ok──▶ Avisar backend: enviado
 (X-Rodi-Secret)     (HTML + asunto)      (SMTP)       └fallo─▶ Avisar backend: fallo
```

Contrato del payload y del callback: [`docs/CONTRATO.md`](../../docs/CONTRATO.md), sección "Envío del informe por n8n".

## Puesta en marcha

1. **n8n.** n8n Cloud o en local:

   ```powershell
   npx n8n
   ```

   Se abre en [localhost:5678](http://localhost:5678).
2. **Importar.** Workflows → Import from File → `rodi-report.workflow.json`.
3. **Credencial `Rodi X-Rodi-Secret`** (tipo *Header Auth*): Name `X-Rodi-Secret`, Value = el mismo valor que `N8N_SECRET` en el `.env` del backend. La usan el webhook (para aceptar solo al backend) y los dos nodos de aviso.
4. **Credencial `SMTP Rodi`** (tipo *SMTP*). Por ejemplo Gmail: host `smtp.gmail.com`, puerto `465`, SSL, usuario la cuenta y contraseña una *contraseña de aplicación* de Google. Cambia `fromEmail` del nodo "Enviar correo" para que coincida con la cuenta.
5. **Activar** el workflow (interruptor *Active*). La URL de producción del webhook es `{n8n}/webhook/rodi-report`.
6. **Backend.** En el `.env` de la raíz:

   ```env
   N8N_WEBHOOK_URL=http://localhost:5678/webhook/rodi-report
   N8N_SECRET=<un valor largo aleatorio>
   PUBLIC_BASE_URL=http://localhost:5173
   ```

   Reinicia la API.

## Probar

1. Pon tu email en el cliente del coche de prueba (SQL Editor de Supabase):

   ```sql
   update vehicles set owner_email = '<tu email>' where plate = '1234ABC';
   ```

2. Haz una inspección de `1234ABC` hasta el final y confirma con `{send: true}`. Desde `/docs` también puedes usar `POST /vehicles/1234ABC/send` sobre una inspección ya confirmada.
3. Comprueba el correo y `GET /vehicles/1234ABC/inspection` → `delivery.status = "sent"`.

## Qué tiene que ser accesible para quién

- **n8n → backend (callback):** `PUBLIC_BASE_URL` tiene que ser alcanzable desde n8n. Si n8n corre en tu portátil, `http://localhost:5173` vale, porque Vite hace de proxy de `/api`. Con n8n Cloud hace falta un túnel HTTPS (cloudflared o ngrok) y poner su URL en `PUBLIC_BASE_URL`.
- **Cliente → informe:** el enlace del correo es `PUBLIC_BASE_URL/r/{token}`. Para que el cliente lo abra desde su móvil, `PUBLIC_BASE_URL` tiene que ser el túnel público.

## Sin probar todavía

El workflow no se ha importado en un n8n real: el código del nodo "Preparar correo" se ha probado aparte con Node y el backend contra un webhook falso. Si al importar algún nodo sale en rojo, revisa sus credenciales y su `typeVersion`.
