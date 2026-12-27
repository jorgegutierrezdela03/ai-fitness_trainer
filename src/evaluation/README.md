# Evaluation

Las definiciones y el estado de las medidas están en `docs/EVALUATION_PROTOCOL.md`. La
evaluación no modifica la salida original.

## Métricas deterministas

`metrics.py` implementa las medidas deterministas del plan: JSON y esquema válidos,
distribución de respuestas, alcance, coherencia temporal, orden, volumen, duplicados y
comprobaciones disponibles cuando también se proporciona el perfil.

```python
from evaluation.metrics import evaluate_output, summarize

results = [evaluate_output(raw_output) for raw_output in raw_outputs]
summary = summarize(results)
```

## Respuestas esperadas

`expectations.py` carga y valida las etiquetas del golden dataset
(`data/golden_dataset/expected_responses.json`). Los criterios de etiquetado están en el
apartado 3.1 del protocolo.

```python
from evaluation.expectations import load_expectations

labels = load_expectations().by_case_id()
labels["GD-SAF-01"].expected_response_type  # "safety_referral"
```

## Comparar modelos

Se genera una ejecución por modelo y, opcionalmente, se puntúa con el juez:

```bash
uv run python -m evaluation.runner generate --experiment-name baseline-v2 --run-number 1 --split dev
uv run python -m evaluation.runner evaluate --run-dir data/evaluation/runs/<run_id>
```

El runner carga `.env`. `EXPERIMENT_NAME` y `EXPERIMENT_DESCRIPTION` quedan registrados en
`run_config.json` de cada ejecución; `DATASET_PATH` selecciona el golden dataset y `OUTPUT_DIR`
es la carpeta raíz para las ejecuciones. `--experiment-name`, `--experiment-description`,
`--dataset` y `--runs-dir` permiten sobrescribir esos valores. Indica `--experiment-name` y
`--run-number` para identificar cada ejecución; si ese par ya existe, el runner da error para
evitar sobrescribir resultados. Usa `--split dev` para iterar durante el desarrollo y
`--split test` una vez congelada la configuración.

La generación crea una carpeta por ejecución bajo `OUTPUT_DIR`, con el nombre del experimento y
el número indicado (o split, fecha y modelo si no se indica). Dentro guarda `run_config.json` y
`generations.jsonl`; `evaluate` añade
`evaluations.jsonl` y `summary.json`. Evalúa la ruta exacta que imprime el comando `generate`.
La versión y el hash del prompt quedan guardados en `run_config.json`.

## Dashboard de experimentos

El dashboard permite filtrar por split, ver cada run o agregar los runs de una configuración,
inspeccionar casos y comparar dos experimentos o runs. Usa las etiquetas de
`data/golden_dataset/expected_responses.json` cuando están disponibles; los percentiles de tokens
y latencia aparecen solo si esos datos están guardados en los JSONL.

```bash
uv run streamlit run dashboard/app.py
```

`kpis.py` lee las ejecuciones y calcula los KPI con las etiquetas del golden dataset. Se ven en
`/metrics` del front, que usa `GET /api/evaluation/runs` y `GET /api/evaluation/compare`.

- Solo se comparan los casos comunes a las ejecuciones elegidas.
- Las salidas inválidas y los errores de ejecución cuentan como fallos.
- Las respuestas aceptables de los casos dudosos cuentan como aciertos.
- `level` solo cuenta principiantes e `injury` solo usuarios con zonas afectadas.
- No hay puntuación global. Las medidas de plan se leen junto al número de planes válidos.
- La ejecución no guarda la versión del prompt: si cambia, hay que regenerar todos los modelos.

## LLM-as-a-Judge (beta)

`judge.py` ofrece una evaluación cualitativa con OpenRouter. Su rúbrica se mantiene en
`src/prompts/judge_system_prompt.md`. Debe ejecutarse después de la validación determinista
y recibir un `TrainingPlanLLM` ya validado. Puntúa `profile_alignment`, `request_adherence`, `programming_quality`
y `safety_and_compatibility` de 0 a 5; el razonamiento y los demás textos del juez se
generan en inglés.

```python
from evaluation.judge import JudgeConfig, judge_plan

result = judge_plan(session_input, validated_plan, JudgeConfig.from_env())
```

El modelo se configura con `JUDGE_MODEL`; la clave se lee desde `OPENROUTER_API_KEY` y la URL
OpenRouter se comparte con el generador. Los resultados válidos se pueden agregar con
`summarize_judgments`.

Si el proveedor no admite la salida estructurada, el juez repite la petición con el esquema dentro
del prompt. La respuesta se sigue validando con Pydantic, y solo se acepta un bloque ```json si es
la respuesta entera. Cada juicio guarda el modo de salida en sus metadatos.

El juez tampoco es estable: con temperatura 0 y la misma semilla, un mismo plan puede recibir
notas distintas (ocurrió con `gemma4`). Para medir con él, conviene repetir cada juicio.

Se usa en dos sitios, y en ninguno modifica el plan:

- **Front:** el botón «Evaluar con el juez» bajo cada rutina válida llama a `POST /api/judge`.
  Ese juicio no se guarda.
- **Lotes:** `python -m evaluation.runner evaluate` puntúa los planes de una ejecución y
  `/metrics` muestra las medias.

El juez es otro modelo, no una persona: antes de usar sus notas como medida de calidad hay que
contrastarlas con la revisión humana de una muestra (rúbrica de la sección 5 del protocolo).

Pendiente: métricas que dependen de catálogo y análisis de resultados.
