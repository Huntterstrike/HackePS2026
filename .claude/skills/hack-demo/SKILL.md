---
name: hack-demo
description: Prepara el cierre de la hackathon: guion de la demo, pitch para el jurado, README final, plan B de la demo y checklist de entrega. Úsala en las últimas horas o cuando se hable de presentación, pitch, jurado, vídeo o entrega.
---

# Demo, pitch y entrega

Lee `docs/PLAN.md` (criterios de evaluación, MVP y momento wow), el `README.md` y el estado real del código. **No prometas en el pitch nada que la demo no enseñe.**

## 1. Guion de la demo (`docs/DEMO.md`)
- Duración objetivo: la que indique la organización (si no, 3 min de pitch + 2 de demo).
- Paso a paso con los clics exactos, los datos de entrada preparados y lo que debe aparecer en pantalla.
- El **momento wow** en los primeros 30–45 s de demo.
- **Plan B**: datos precargados o caché si falla la red o la IA, y un vídeo de 60–90 s grabado de la demo funcionando. Grábalo como mucho 1 h después del *feature freeze*.

## 2. Pitch
Estructura: problema (con un dato o caso concreto de la empresa) → solución en una frase → demo → cómo funciona (un diagrama sencillo: datos/IA → API → front, con la infra) → **mapeo explícito a cada criterio de evaluación** → siguientes pasos → equipo (1-2-1).
Escribe el texto que dirá cada persona y el tiempo de cada bloque. Prepara respuestas a las 5 preguntas más probables del jurado (escalabilidad, datos, precisión del modelo, coste y qué es real y qué está simulado).
Si el equipo quiere diapositivas, ofrece montar el deck a partir de este guion.

## 3. README final
Qué es, captura o GIF, cómo arrancarlo (los comandos que funcionan de verdad), arquitectura, stack, qué es real y qué está mockeado, equipo y roles.

## 4. Checklist de entrega
- [ ] `main` arranca desde cero siguiendo el README (pruébalo en un clon limpio).
- [ ] Sin secretos en el repo (busca claves en el historial con `git log -p` y revisa `.env.example`).
- [ ] Repo público o acceso dado al jurado, si lo piden.
- [ ] Formulario o plataforma de entrega completado antes de la hora límite (no en el último minuto).
- [ ] Vídeo de plan B accesible sin conexión.
- [ ] Portátil de la demo cargado, con la resolución probada en el proyector y las notificaciones desactivadas.
