# HackEPS — kit del equipo

Plantilla de repo preparada para trabajar con Claude Code en la hackathon.

## Uso (la persona de Infra lo hace una vez)
1. Crea el repo del equipo en GitHub y copia aquí todo el contenido de este kit (incluidas las carpetas ocultas `.claude/` y `.github/`).
2. `git add . && git commit -m "kit inicial" && git push`
3. Cada miembro: `git clone`, copia `CLAUDE.local.md.example` como `CLAUDE.local.md`, deja solo su rol y abre `claude` en la raíz.
4. La primera vez, Claude Code pregunta si confías en el proyecto y en el servidor MCP de Figma de `.mcp.json`: acepta y autentícate con `/mcp` → figma.

## Qué incluye
- `CLAUDE.md`: reglas del equipo, roles 1-2-1 y convenciones.
- `.claude/skills/`: `/hack-kickoff`, `/hack-scaffold`, `/hack-sync` y `/hack-demo`.
- `.claude/settings.json`: permisos (lo rutinario no pregunta; push, PRs e issues sí; `.env` bloqueado).
- `.mcp.json`: servidor MCP remoto de Figma.
- `docs/`: plantillas de PLAN, CONTRATO y DEUDA.
- `.github/pull_request_template.md`, `.gitignore` y `.gitattributes` (saltos de línea LF en Windows).

## Skills de terceros incluidas
- `frontend-design` y `webapp-testing`, de [anthropics/skills](https://github.com/anthropics/skills) (Apache 2.0).
- `webapp-testing` necesita Playwright (una vez por máquina): `pip install playwright` y `python -m playwright install chromium`.
