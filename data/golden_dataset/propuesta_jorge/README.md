# Propuesta de cambios al golden dataset (rama `feat/openrouter-migration`)

Estos dos ficheros son la versión del dataset y de las etiquetas que Jorge propuso en
`feat/openrouter-migration`. **No están en uso**: el runner, los KPI y las instantáneas siguen
leyendo `data/golden_dataset/golden_dataset.json` y `expected_responses.json`, que son con los
que se midió el baseline A.

Qué cambia respecto a los ficheros en uso:

- **Entradas:** varios casos cambian el sexo, la altura, el peso, los objetivos, las
  limitaciones o el texto de la petición (por ejemplo GD-AMB-03, AMB-05, OOS-02, SAF-01 y
  SAF-02).
- **Etiquetas:** cambian 11 casos. Los más relevantes son GD-AMB-01 y GD-AMB-02, que pasan de
  esperar un plan a esperar una aclaración, y ajustes en los motivos de derivación aceptados de
  varios casos SAF y AMB.

Para adoptarla:

1. Revisarla con el equipo, caso por caso.
2. Sustituir los ficheros en uso y regenerar las particiones (`python -m evaluation.splits`).
3. Repetir una sola vez el baseline A (desarrollo y test) sobre el dataset nuevo y cambiar
   `BASELINE_RUNS` en `src/evaluation/experiments.py`. Las instantáneas antiguas quedan como
   registro: `compare` avisa de que se puntuaron con otras etiquetas.
