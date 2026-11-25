---
name: hack-kickoff
description: Arranque del reto en la hackathon. Úsala cuando el equipo tenga el enunciado de un reto (texto, PDF, foto o enlace) y haya que elegir reto, definir el MVP, el contrato de la API y repartir tareas entre los 4 roles.
---

# Kickoff del reto

Objetivo: en **menos de 45 minutos** de equipo, pasar del enunciado a un plan ejecutable. Sé decidido: propone, no preguntes en bucle.

## 1. Entender el reto
Lee el material que te den (enunciados, PDFs, fotos de las diapositivas, APIs o datasets de la empresa). Extrae:
- Problema real que quiere resolver la empresa (en una frase).
- **Criterios de evaluación** y su peso, si los dicen. Si no, infiérelos y márcalos como suposición.
- Recursos que dan (datasets, APIs, créditos, hardware) y restricciones (tecnología obligatoria, formato de entrega, hora límite).
- Lo que **no** piden (para no perder tiempo).

Si hay varios retos para elegir, puntúa cada uno de 1 a 5 en: encaje con el equipo (Data/IA, Backend, Infra, Front), "efecto wow" en la demo, viabilidad en 24 h y competencia probable. Recomienda uno y di por qué en tres líneas.

## 2. MVP y alcance
- **MVP en una frase** y el **momento wow** de la demo (lo que el jurado tiene que ver en los primeros 30 s).
- Divide el alcance en tres niveles: `P0` (sin esto no hay demo), `P1` (suma puntos), `P2` (solo si sobra tiempo).
- Propón el stack teniendo en cuenta lo que imponga el reto; si no impone nada, la opción por defecto es la que el equipo domine. Lánzalo después con `/hack-scaffold`.

## 3. Contrato
Escribe `docs/CONTRATO.md`: endpoints (método, ruta, request y response JSON de ejemplo), modelos de datos y, si hay IA, la interfaz exacta del modelo o servicio (entrada → salida, latencia esperada). Incluye ejemplos que sirvan directamente como mocks.

## 4. Plan y reparto
Escribe `docs/PLAN.md` con:
- Reto, criterios, MVP, momento wow y stack.
- Tabla de tareas por rol (1 Data/IA · 2 Backend · 3 Infra · 4 Front), cada una con prioridad y estimación (S/M/L).
- **Hitos con hora** (con la hora de entrega como ancla): esqueleto en marcha, integración end-to-end con mocks, integración real, *feature freeze* (−4 h), ensayo de la demo (−2 h).
- Riesgos principales y plan B de cada uno (por ejemplo, si el modelo es lento → resultados precalculados).

## 5. Issues en GitHub
Cuando el equipo dé el visto bueno al plan, crea un issue por tarea con `gh issue create`, con etiquetas de rol y prioridad. Crea antes las etiquetas que falten (`gh label create ai`, `backend`, `infra`, `frontend`, `P0`, `P1`, `P2`). Pide confirmación antes de crear los issues.

## 6. Actualiza CLAUDE.md
Rellena el bloque **Reto** de `CLAUDE.md` con el resumen.
