---
name: hack-sync
description: Sincronización rápida del equipo durante la hackathon. Úsala para ver el estado (issues, PRs, ramas), detectar bloqueos o riesgos de integración y decidir la siguiente tarea de mi rol, o cuando pregunte "qué hago ahora" o "cómo vamos".
---

# Sync del equipo

Hazlo rápido: el resultado debe leerse en menos de un minuto.

1. Recoge el estado con `gh`:
   - `gh issue list --state open --limit 50 --json number,title,labels,assignees`
   - `gh pr list --json number,title,author,isDraft,reviewDecision,statusCheckRollup`
   - `git fetch --all` y las ramas con commits recientes.
2. Lee `docs/PLAN.md` (hitos y horas) y mira la hora actual.
3. Informe:
   - **Hito actual** y si vamos en verde, ámbar o rojo respecto a la hora.
   - **P0 abiertos** por rol.
   - **PRs esperando review** (prioriza las que desbloquean a otro rol).
   - **Riesgos de integración**: cambios en `docs/CONTRATO.md` sin reflejar en front o IA, ramas muy desfasadas de `main` y servicios sin `/health`.
   - **Siguiente tarea para mí**: según el rol de mi `CLAUDE.local.md`, la tarea P0 más valiosa y sin dueño, o la review que más desbloquea.
4. Si quedan menos de 4 h para la entrega, recomienda recortar alcance: lista qué P1/P2 cerrar y qué atajos tomar.

No crees ni cierres issues sin pedir confirmación.
