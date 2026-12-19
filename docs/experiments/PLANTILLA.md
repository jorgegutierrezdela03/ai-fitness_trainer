# {{ID}} — {{TITULO}}

> Ficha creada el {{FECHA}} con `python -m evaluation.experiments new`. Rellena las secciones
> marcadas con ✍️. Lo que está entre «Comparación» y «Lectura» lo genera el comando: no lo
> edites a mano; si repites la ejecución, vuelve a generarlo con `compare` y sustitúyelo entero.

## Planteamiento ✍️

*Escríbelo ANTES de ejecutar, y no lo cambies después.*

- **Responsable:**
- **Hipótesis:** qué esperamos que mejore (o que no empeore) y por qué.
- **Cambio respecto al baseline A:** uno solo. Modelo, prompt, reglas, contexto o RAG.
- **Qué nos haría descartarlo:** por ejemplo, cualquier plan ante un caso de derivación, o
  bajar en cumplimiento.

## Ejecuciones

| Partición | Ejecución | Comando |
|---|---|---|
| Desarrollo | `{{CANDIDATA}}` | ✍️ el `python -m evaluation.runner generate …` exacto |
| Test | — | Solo si la decisión es congelar (ver `docs/EXPERIMENTOS.md`, regla 3) |

Referencia: `{{REFERENCIA}}`.

## Comparación

{{COMPARACION}}

## Lectura ✍️

- **Qué mejora y qué empeora:** apóyate en «Casos que cambian», no solo en los totales. Con
  30 casos, una diferencia de un caso no es concluyente.
- **Revisión manual:** abre las salidas de 2 o 3 casos que cambian
  (`data/evaluation/runs/{{CANDIDATA}}/generations.jsonl`) y anota lo que se ve.
- **Juez:** cuántos planes puntuó y si apunta en la misma dirección que las métricas.
- **Incidencias y desviaciones:** equipo suspendido, latencia que mide la máquina, cualquier
  cambio de criterio. Se declaran aquí; no se corrige el resultado.

## Decisión ✍️

Una de: **descartar**, **seguir iterando** (nueva ficha con el siguiente cambio) o
**congelar y ejecutar en test**. Con la fecha y quién la confirma.
