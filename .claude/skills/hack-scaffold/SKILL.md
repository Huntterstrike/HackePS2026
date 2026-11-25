---
name: hack-scaffold
description: Monta el esqueleto del proyecto de la hackathon (monorepo con ai/, backend/, infra/ y frontend/) para el stack elegido, con mocks del contrato y un comando para arrancarlo todo. Úsala justo después del kickoff o cuando haya que reiniciar la estructura.
---

# Scaffold del proyecto

Lee `docs/PLAN.md` y `docs/CONTRATO.md`. Si no existen, pide el stack en una línea y sigue.

## Estructura
```
ai/          # Rol 1: modelos, notebooks, pipeline de datos y servicio de inferencia
backend/     # Rol 2: API (implementa docs/CONTRATO.md)
frontend/    # Rol 4: app web o móvil
infra/       # Rol 3: Docker, despliegue, scripts
docs/        # PLAN.md, CONTRATO.md, DEUDA.md, DEMO.md
docker-compose.yml
.env.example
README.md
```

## Stacks por defecto (si el reto no impone otro)
- **Backend**: Python + FastAPI (lo más rápido si hay IA) o Node + Express/Fastify si el equipo prefiere TS.
- **IA**: Python; expón el modelo como servicio HTTP pequeño o como módulo importado por el backend. Si se usan LLMs, centraliza las llamadas en un único cliente con reintentos y caché en disco para la demo.
- **Frontend**: Vite + React + TypeScript (Tailwind si hay diseño en Figma). Móvil solo si el reto lo exige.
- **Infra**: `docker-compose.yml` que levante todo; despliegue en el servicio más sencillo que pida el reto (o ninguno si la demo es local).

## Requisitos del esqueleto
1. **Un comando para arrancar todo** (`docker compose up` o un script en `infra/`) y otro para cada parte por separado. Documéntalos en `README.md` y en la sección **Comandos** de `CLAUDE.md`.
2. **Mocks del contrato**: el backend arranca devolviendo los ejemplos de `docs/CONTRATO.md` en todos los endpoints; el front consume la API real (con mocks) desde el principio.
3. Endpoint `GET /health` en cada servicio.
4. `.env.example` con todas las variables; `.gitignore` adecuado (incluye `.env`, `CLAUDE.local.md` y los artefactos pesados de los modelos).
5. Lint y formateo mínimos (ruff / eslint + prettier), sin configuraciones exóticas.
6. **Windows**: el equipo usa Windows. Evita scripts que solo funcionen en bash; usa scripts npm, Python o `docker compose`. Fija los saltos de línea con `.gitattributes` (`* text=auto eol=lf`).

## Cierre
Arranca el proyecto y comprueba que `/health` responde y que el front muestra datos de los mocks. Haz el commit inicial y súbelo a `main`. Termina con un resumen de 5 líneas: comandos y qué carpeta es de cada rol.
