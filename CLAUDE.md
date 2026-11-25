# HackEPS — Instrucciones del equipo para Claude

Estamos en una hackathon de ~24 h. El objetivo es **ganar un premio**, no escribir código perfecto.
Lo que se evalúa es una **demo que funciona** y un **pitch claro** frente a los criterios del reto.

## Reto
<!-- Rellenar en el kickoff con /hack-kickoff. Hasta entonces, este bloque está vacío. -->
- Reto elegido: _pendiente_
- Empresa / jurado: _pendiente_
- Criterios de evaluación: _pendiente_
- MVP (una frase): _pendiente_
- Plan completo: `docs/PLAN.md`

## Equipo (formación 1-2-1)
| # | Rol | Carpeta de la que es dueño | Rama base |
|---|-----|----------------------------|-----------|
| 1 | Data / IA | `ai/` | `feat/ai-*` |
| 2 | Backend API y lógica | `backend/` | `feat/api-*` |
| 3 | Infra y lógica | `infra/`, `docker-compose.yml`, CI | `feat/infra-*` |
| 4 | Frontend | `frontend/` | `feat/front-*` |

Cada persona indica su rol en su `CLAUDE.local.md` (no se sube al repo), por ejemplo:
`Soy el rol 2 (Backend). Trabajo solo dentro de backend/ salvo que te diga lo contrario.`

## Reglas de trabajo
1. **Demo primero.** Ante la duda entre "bien hecho" y "funciona para la demo", gana lo segundo. Apunta el atajo en `docs/DEUDA.md`.
2. **No toques carpetas de otro rol** sin avisar. Si hace falta, propón el cambio en el issue o en la PR.
3. **El contrato manda.** La API entre front, backend e IA se define en `docs/CONTRATO.md` (endpoints, payloads, ejemplos). Si cambia, se actualiza ese archivo en la misma PR.
4. **Mocks desde el minuto 1.** El frontend y la IA trabajan contra mocks del contrato hasta que el backend real esté listo.
5. **Commits pequeños y PRs cortas** contra `main`. `main` tiene que arrancar siempre.
6. **Nada de secretos en el repo.** Las claves van en `.env` (ignorado); los nombres de las variables, en `.env.example`.
7. Antes de dar algo por terminado: ejecuta y comprueba que arranca. No digas "debería funcionar".

## Coordinación (GitHub)
- Las tareas son **issues** con la etiqueta del rol (`ai`, `backend`, `infra`, `frontend`) y una prioridad (`P0` = imprescindible para la demo).
- Usa `gh` para leer y actualizar issues y PRs (`gh issue list`, `gh pr create --fill`).
- Una PR por issue; enlázala con `Closes #N`.

## Diseño (Figma)
- El diseño vive en Figma. Para implementar una pantalla, pásale a Claude el enlace del frame; el servidor MCP de Figma da el contexto.
- Reutiliza los componentes existentes antes de crear otros nuevos.

## Comandos
<!-- Rellenar tras el scaffold (/hack-scaffold). -->
- Arrancar todo: _pendiente_
- Tests / lint: _pendiente_

## Skills del equipo
- `/hack-kickoff`: analiza el reto y genera el plan, el contrato y los issues.
- `/hack-scaffold`: monta el esqueleto del proyecto según el stack elegido.
- `/hack-sync`: estado del equipo, bloqueos y siguiente tarea.
- `/hack-demo`: guion de la demo, pitch, README y checklist de entrega.
