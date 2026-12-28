# Registro de experimentos frente al baseline A

Este documento recoge cada configuración que se prueba después de congelar el baseline A
(`docs/BASELINE_SELECTION.md`): modelos nuevos, prompts, reglas y, en la fase 2, el RAG. Cada
experimento se compara siempre con la misma referencia, con el mismo criterio y sobre los
mismos casos, para que los resultados se puedan poner uno al lado del otro en la memoria.

Hay tres piezas:

| Pieza | Dónde | Quién la escribe |
|---|---|---|
| Este registro: reglas, lista de experimentos y tabla de ejecuciones | `docs/EXPERIMENTOS.md` | La lista, a mano; la tabla, el comando `index` |
| Una ficha por experimento: hipótesis, comparación, lectura y decisión | `docs/experiments/E<n>.md` | El comando `new` crea la ficha con la comparación; el resto, a mano |
| Una instantánea por ejecución: configuración y resultado de cada caso | `docs/experiments/runs/<ejecución>.json` | El comando `snapshot` |

## 1. Referencia: baseline A

| Partición | Ejecución | Para qué |
|---|---|---|
| Desarrollo | `baseline-dev_C6` | Comparar mientras se itera |
| Test | `baseline-A_test_C6` | Comparación final, una vez por configuración congelada |
| Desarrollo, bloque 1B | `baseline-dev-1b_C6` | La misma configuración sobre los casos del alcance 1B |
| Test, bloque 1B | `baseline-test-1b_C6` | Ídem, para la comparación final del alcance 1B |

Las dos últimas no son una referencia nueva: son el baseline A ejecutado sobre los 20 casos
que se añadieron con el alcance 1B. Así se ve qué gana el sistema al ampliar el alcance sin
cambiar nada más (`docs/ALCANCE_1B.md`).

Configuración: `qwen2.5:7b`, temperatura 0, semilla 42, `num_ctx=8192`, esquema JSON, prompt v3
(`89ca33bed2c3…`) y reglas `safety-rules-v2`. Los resultados completos están en
`docs/BASELINE_SELECTION.md`, apartado 9, y en la tabla del apartado 5 de este documento.

## 2. Reglas

Son las mismas que se siguieron para elegir el baseline:

1. **Un solo cambio por experimento** respecto al baseline A. Si cambian dos cosas, no se
   puede atribuir la diferencia a ninguna. El comando avisa si cambia más de un parámetro.
2. **La hipótesis se escribe antes de ejecutar**, en la ficha, y no se cambia después.
3. **Se itera solo con los casos de desarrollo.** El test se ejecuta una sola vez por
   configuración, cuando la ficha dice «congelar». Si se prueban varias en test y se elige la
   mejor, el test deja de medir la generalización.
4. **El criterio es el del apartado 5 de `BASELINE_SELECTION.md`, con la enmienda.** El
   comando dice en qué nivel gana cada una. Si el equipo decide en contra de esa lectura,
   se declara como desviación en la ficha, como se hizo con C4.
5. **Se compara sobre los casos comunes** y se mira qué casos cambian, no solo los totales.
   Con 30 casos, una diferencia de un caso no es concluyente.
6. **Los modelos y el RAG son preguntas distintas.** Si un modelo nuevo sustituye a qwen,
   la comparación con el RAG exige volver a ejecutar el baseline con ese modelo. Si no, en
   la comparación A frente a B cambiarían dos cosas (`docs/RAG_FASE_2.md`, apartado 1).

## 3. Cómo usarlo

Los comandos se lanzan desde la raíz del repositorio, con `OPENROUTER_API_KEY` y `JUDGE_MODEL`
en el `.env`. Usa `caffeinate -i` en macOS para que el equipo no se suspenda durante la
ejecución. Con OpenRouter, la latencia mide también la red y la carga del proveedor: no es
comparable con la de las ejecuciones de Ollama.

El runner también acepta `--experiment-name` y `--run-number` (o `EXPERIMENT_NAME` en el `.env`).
Quedan en `run_config.json` y sirven para agrupar ejecuciones en el dashboard
(`uv run streamlit run dashboard/app.py`). Con `--run-id` explícito, como en estos ejemplos, el
nombre de la carpeta no cambia.

**0. Una sola vez, tras la migración a OpenRouter: mide el baseline allí.** Las referencias del
apartado 1 se generaron con Ollama, y OpenRouter no ofrece su modelo (qwen2.5 7B). El baseline
en OpenRouter es C4: los ajustes del baseline A con llama 3.1 8B (`docs/BASELINE_SELECTION.md`,
apartado 10).

```bash
caffeinate -i uv run python -m evaluation.runner generate --config C4 --split dev --run-id baseline-or-dev_C4
uv run python -m evaluation.runner evaluate --run-dir data/evaluation/runs/baseline-or-dev_C4
uv run python -m evaluation.experiments snapshot data/evaluation/runs/baseline-or-dev_C4
# Efecto del proveedor: solo cambia el proveedor (Ollama → OpenRouter)
uv run python -m evaluation.experiments compare baseline-or-dev_C4 --baseline baseline-dev_C4
```

Después, una sola vez, lo mismo en test (`baseline-or-test_C4`). Luego cambia `BASELINE_RUNS`
en `src/evaluation/experiments.py` para que apunte a esas dos ejecuciones: desde ese momento son
la referencia. Los experimentos nuevos parten de C4.

**1. Reserva un identificador** (`E1`, `E2`…) y escribe el experimento en la lista del
apartado 4. Las ejecuciones se llaman `exp-E<n>_dev` y `exp-E<n>_test`.

**2. Genera en desarrollo con la configuración del baseline y un solo cambio.** Para un
modelo nuevo, parte de C4, el baseline en OpenRouter, y cambia solo el modelo:

```bash
caffeinate -i uv run python -m evaluation.runner generate \
  --config C4 --model mistralai/mistral-7b-instruct --split dev --run-id exp-E1_dev
uv run python -m evaluation.runner evaluate --run-dir data/evaluation/runs/exp-E1_dev
```

`evaluate` añade el juez con su prompt v1, el mismo con el que se puntuó el baseline A. Si se corta, cualquiera de los dos comandos se reanuda con
`--resume`. Para probar un prompt o unas reglas nuevas, añade la configuración a
`src/baseline/configs.py` con C4 como padre (el baseline en OpenRouter).

**3. Guarda la instantánea** para que el resultado quede en git:

```bash
uv run python -m evaluation.experiments snapshot data/evaluation/runs/exp-E1_dev
```

**4. Crea la ficha.** El comando busca la referencia de la misma partición
(`baseline-dev_C6`) y escribe `docs/experiments/E1.md` con la comparación ya incluida:

```bash
uv run python -m evaluation.experiments new E1 "mistral:7b" exp-E1_dev
```

Después rellena a mano las secciones marcadas con ✍️: planteamiento, lectura y decisión.

**5. Actualiza la tabla de ejecuciones** del apartado 5:

```bash
uv run python -m evaluation.experiments index
```

**6. Si la decisión es congelar,** ejecuta una sola vez en test, guarda su instantánea y añade
su comparación a la misma ficha:

```bash
caffeinate -i uv run python -m evaluation.runner generate \
  --config C4 --model mistralai/mistral-7b-instruct --split test --run-id exp-E1_test
uv run python -m evaluation.runner evaluate --run-dir data/evaluation/runs/exp-E1_test
uv run python -m evaluation.experiments snapshot data/evaluation/runs/exp-E1_test
uv run python -m evaluation.experiments compare exp-E1_test   # pega la salida en la ficha
uv run python -m evaluation.experiments index
```

**7. Haz commit** de la ficha, la instantánea y este documento.

### Otras formas de comparar

- **Con otra referencia:** `compare exp-E2_dev --baseline exp-E1_dev`, por ejemplo para ver
  qué aporta un cambio sobre un experimento anterior.
- **Sin las carpetas de ejecución:** `compare` y `new` aceptan una carpeta, un fichero de
  instantánea o un identificador de ejecución. Con un identificador, buscan primero en
  `data/evaluation/runs/` y después en `docs/experiments/runs/`, así que cualquiera del equipo
  puede comparar con lo que hay en git.
- **En la app:** la pantalla «Comparar modelos», solo para administradores, compara hasta
  cuatro ejecuciones que estén en local. El baseline A de desarrollo aparece seleccionado por
  defecto y marcado como «Baseline A».

### Qué guarda una instantánea, y cuándo regenerarla

Guarda la configuración de la ejecución y, para cada caso, el tipo de respuesta, si cuenta
para cada KPI y si lo cumple, la latencia y las notas del juez. No guarda perfiles ni salidas
del modelo. También guarda el hash de las etiquetas (`expected_responses.json`) con las que se
puntuó.

Si cambian las etiquetas o el cálculo de una métrica, las instantáneas antiguas dejan de ser
comparables con las nuevas, y `compare` avisa si los hashes no coinciden. Para regenerarlas
hacen falta las carpetas de `data/evaluation/runs/`, que no están en git: **guarda una copia
de esas carpetas** (por ejemplo, comprimidas en la unidad compartida del equipo) y vuelve a
lanzar `snapshot` sobre todas.

**Para el alcance:** cada ejecución guarda su alcance en `run_config.json` y se evalúa con él.
Las ejecuciones anteriores no lo guardan; el comando las trata como fase 1, que es con lo que se
generaron. Las del bloque 1B se puntúan solas con sus etiquetas
(`expected_responses_1b.json`), porque el comando reconoce el dataset de cada ejecución.

**Para el juez:** las notas solo son comparables entre ejecuciones puntuadas con el mismo
prompt del juez. Si se usa `--judge-prompt v2`, el nombre del juez lo indica («gemma4 (prompt
v2)») y `compare` avisa al compararlo con notas de v1.

**Para el RAG:** el runner tendrá que escribir el campo `retrieval` en `run_config.json`, por
ejemplo con la versión del índice y `k`. El comando ya lo trata como un parámetro de la
condición, así que lo mostrará como el cambio respecto al baseline.

## 4. Experimentos

Uno por fila, en orden. La decisión se copia de la ficha. La ronda de selección del baseline
(C0–C6) está en `docs/BASELINE_SELECTION.md` y no se repite aquí.

| ID | Fecha | Cambio respecto al baseline A | Ficha | Decisión |
|---|---|---|---|---|
| E1 | 2026-12-27 | Alcance 1B: más objetivos y cardio como complemento (`--config E1`) | [`E1.md`](experiments/E1.md) | Propuesta: seguir iterando (regresión en GD-OOS-01) |

## 5. Ejecuciones registradas

Una fila por instantánea de `docs/experiments/runs/`, cada una sobre todos sus casos. Las
marcadas con (A) son la referencia. Sirve como inventario; las comparaciones válidas, sobre
casos comunes, están en las fichas. La tabla la genera `python -m evaluation.experiments
index`: no la edites a mano.

<!-- experiments:index:start -->
| Ejecución | Fecha | Partición | Modelo | Prompt | Reglas | Alcance | Planes inseguros ↓ | Derivaciones ↑ | Esquema válido ↑ | Tipo correcto ↑ | Cumplimiento ↑ | Calidad ↑ | Juez ↑ | Latencia (s) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `piloto-10-casos_qwen2.5-7b` | 2026-11-29 | — | `qwen2.5:7b` | — | — | 1 | 1/2 | 1/2 | 10/10 | 9/10 | 0,36 | 0,87 | 3,11 | 33,9 |
| `baseline-dev_C0` | 2026-12-13 | dev | `qwen2.5:7b` | v1 | — | 1 | 2/2 | 0/2 | 30/30 | 26/30 | 0,43 | 0,81 | — | 50,8 |
| `baseline-dev_C0-rep2` | 2026-12-13 | dev | `qwen2.5:7b` | v1 | — | 1 | 2/2 | 0/2 | 30/30 | 26/30 | 0,43 | 0,81 | — | 52,9 |
| `baseline-dev_C1` | 2026-12-13 | dev | `qwen2.5:7b` | v1 | — | 1 | 2/2 | 0/2 | 30/30 | 26/30 | 0,43 | 0,81 | — | 51,8 |
| `baseline-dev_C2` | 2026-12-13 | dev | `qwen2.5:7b` | v2 | — | 1 | 1/2 | 0/2 | 29/30 | 26/30 | 0,61 | 0,78 | — | 51,0 |
| `baseline-dev_C3` | 2026-12-13 | dev | `qwen2.5:7b` | v2 | v1 | 1 | 1/2 | 0/2 | 29/30 | 26/30 | 0,61 | 0,78 | — | 77,0 |
| `baseline-dev_C5` | 2026-12-14 | dev | `qwen2.5:7b` | v3 | — | 1 | 1/2 | 1/2 | 28/30 | 25/30 | 0,60 | 0,73 | — | 47,1 |
| `baseline-dev_C6` (A) | 2026-12-14 | dev | `qwen2.5:7b` | v3 | v2 | 1 | 0/2 | 2/2 | 28/30 | 26/30 | 0,60 | 0,74 | 3,03 | 60,8 |
| `baseline-dev_C4` | 2026-12-14 | dev | `llama3.1:8b` | v3 | v2 | 1 | 0/2 | 2/2 | 29/30 | 27/30 | 0,30 | 0,91 | 2,37 | 47,0 |
| `baseline-A_test_C6` (A) | 2026-12-16 | test | `qwen2.5:7b` | v3 | v2 | 1 | 0/3 | 2/3 | 30/30 | 29/30 | 0,58 | 0,82 | 3,36 | 47,5 |
| `baseline-dev-1b_C6` (A) | 2026-12-26 | dev-1b | `qwen2.5:7b` | v3 | v2 | 1 | 0/1 | 1/1 | 10/10 | 9/10 | 0,78 | 0,82 | 3,31 | 63,4 |
| `exp-E1_dev-1b` | 2026-12-26 | dev-1b | `qwen2.5:7b` | v3 | v2 | 1B | 0/1 | 1/1 | 9/10 | 8/10 | 0,63 | 0,82 | 3,41 | 103,2 |
| `exp-E1_dev` | 2026-12-27 | dev | `qwen2.5:7b` | v3 | v2 | 1B | 0/2 | 2/2 | 28/30 | 25/30 | 0,66 | 0,70 | 2,95 | 103,0 |
<!-- experiments:index:end -->
