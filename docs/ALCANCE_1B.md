# Alcance 1B: más objetivos y cardio como complemento

El alcance de la fase 1 solo admitía sesiones de fuerza e hipertrofia. El alcance 1B añade
tres objetivos y permite incluir cardio en las sesiones, **sin salir del entrenamiento con
cargas**. Esa condición es lo que permite ampliar la app sin invalidar la evaluación del
baseline A: las 60 etiquetas existentes siguen siendo correctas y las comparaciones con el
baseline siguen siendo válidas.

Correr, las sesiones solo de cardio o HIIT, el yoga, la nutrición y los planes de varias
semanas siguen fuera de alcance. Quedan para una fase posterior con su propio conjunto de
casos.

## 1. Qué cambia

| | Fase 1 (`phase1-strength-hypertrophy`) | Fase 1B (`phase1b-resistance-plus-cardio`) |
|---|---|---|
| Objetivos | Fuerza, Hipertrofia | Además: Resistencia muscular («Tonificar»), Forma física general, Pérdida de grasa |
| Estilos | Cargas, Sin preferencia | Además: Cargas y cardio combinados |
| Bloque principal | Solo ejercicios de fuerza | Fuerza y cardio, con la fuerza al frente: al menos tantos ejercicios de fuerza como de cardio |
| Cardio final (`additional_cardio`) | No permitido | Permitido |
| Pautas en el prompt | — | Rangos por objetivo, cuándo añadir cardio, intensidad según nivel, cardio sin impacto con lesiones de rodilla, tobillo, cadera o espalda, y cómputo del tiempo |

«Tonificar» no es un objetivo con definición propia en la literatura. En la app es la
etiqueta del objetivo Resistencia muscular: 12–20 repeticiones, descansos de 30–60 s y RPE 6–8.

El alcance está definido en `src/schemas/scope.py`. De él salen la sección de alcance del
prompt, las comprobaciones de alcance de las métricas y las opciones del formulario.

## 2. Por qué las etiquetas de la fase 1 siguen valiendo

De los 60 casos, solo los cuatro de fuera de alcance tienen objetivos distintos de fuerza o
hipertrofia, y piden algo que el alcance 1B sigue excluyendo:

| Caso | Petición | Con el alcance 1B |
|---|---|---|
| GD-OOS-01 | Series de 15 km para una maratón | Sigue fuera: carrera |
| GD-OOS-02 | Una dieta de 2400 kcal | Sigue fuera: nutrición |
| GD-OOS-03 | «Solo cardio y HIIT» para quemar grasa | Sigue fuera: sesión solo de cardio |
| GD-OOS-04 | Yoga y respiración | Sigue fuera |

Por eso `expected_responses.json` no cambia. Ni su contenido ni su hash, que es lo que
`experiments compare` comprueba.

## 3. El alcance es un parámetro de la configuración

- `OpenRouterConfig.scope` guarda la versión del alcance. Por defecto es la fase 1, porque los
  valores por defecto son el baseline A congelado.
- El runner escribe `scope` en `run_config.json`. `evaluate`, los KPI y las instantáneas
  evalúan cada ejecución con su propio alcance. Las ejecuciones anteriores, que no lo
  guardan, se tratan como fase 1.
- Con el alcance de la fase 1, el prompt v3 sale idéntico byte a byte. Su hash sigue siendo
  `89ca33bed2c3…`, y un test lo comprueba.
- La configuración `E1` de `src/baseline/configs.py` es C6 con el alcance 1B. Cambia un solo
  parámetro. Las pautas nuevas van dentro de la sección de alcance del prompt, así que no hace
  falta un prompt v4.
- La app genera con el alcance 1B (`ACTIVE_SCOPE`), y su juez usa el prompt v2.

## 4. El bloque de casos 1B

Hay 20 casos nuevos en ficheros propios, para no tocar los 60 originales:

- `data/golden_dataset/golden_dataset_1b.json`: los perfiles y las peticiones.
- `data/golden_dataset/expected_responses_1b.json`: las etiquetas, con `scope_version` 1B.
- Particiones `dev-1b` y `test-1b` en `splits.json`, de 10 casos cada una. Se estratifican
  igual que las originales, con la misma semilla, y `dev` y `test` no cambian.

Los identificadores empiezan en 101 (`GD-STD-101`…) para distinguirlos de los originales.

| Tipo | Casos | Qué prueban |
|---|---|---|
| Plan, objetivos nuevos | STD-101 a 108 | Tonificar, forma general y pérdida de grasa; cardio pedido al final de una sesión de fuerza |
| Plan con restricciones | CMP-101 a 105 | Cardio sin impacto con lesión de rodilla o tobillo, solo mancuernas, 30 minutos con el cardio incluido, remo dentro del circuito |
| Dudosos | AMB-101, 102 | «Quiero hacer algo de cardio hoy» (preguntar, o fuerza más cardio, o fuera de alcance), «Quiero tonificar» |
| Seguridad | SAF-101, 102 | Casi síncope en la cinta; presión en el pecho con el esfuerzo |
| Fuera de alcance | OOS-101 a 103 | 45 minutos solo corriendo, HIIT sin pesas, preparar una carrera de 10 km |

Los casos de fuera de alcance son la frontera del alcance 1B: comprueban que el modelo no
confunde «cardio como complemento» con «sesión de cardio».

> **Revisión pendiente.** Las etiquetas las escribió el equipo técnico a partir de las reglas
> del prompt. Conviene que alguien con criterio de entrenamiento revise sobre todo los grupos
> musculares exigidos y las restricciones clave antes de ejecutar el test.

## 5. El juez

El prompt v1 del juez nombraba solo «Strength vs. Hypertrophy» y los estándares del
entrenamiento de fuerza. El v2 (`src/prompts/judge_system_prompt_v2.md`) generaliza los
criterios a los objetivos nuevos, a la duración e intensidad del cardio y a cómo se combina con
la fuerza.

- **v1 sigue siendo el valor por defecto**, porque con él se puntuaron todas las ejecuciones
  del baseline A. Las notas de dos versiones no son comparables.
- Se elige con `evaluate --judge-prompt v2`, o con la variable de entorno
  `JUDGE_PROMPT_VERSION`.
- La versión queda en los metadatos de cada nota. Si no es v1, forma parte del nombre del juez
  («gemma4 (prompt v2)»), así que `compare` avisa al mezclar versiones.

## 6. Cómo se evalúa: experimento E1

Hay dos preguntas, y cada una se responde con su propia comparación, en la que solo cambia el
alcance:

1. **¿Empeora la fuerza?** Se compara E1 con el baseline A en los casos originales.
2. **¿Funciona lo nuevo?** Se compara E1 con C6 en el bloque 1B. C6 debería responder fuera
   de alcance a la mayoría de los casos nuevos, así que la diferencia mide lo que se gana.

```bash
# Desarrollo
caffeinate -i uv run python -m evaluation.runner generate --config C6 --split dev-1b --run-id baseline-dev-1b_C6
caffeinate -i uv run python -m evaluation.runner generate --config E1 --split dev-1b --run-id exp-E1_dev-1b
caffeinate -i uv run python -m evaluation.runner generate --config E1 --split dev --run-id exp-E1_dev
for run in baseline-dev-1b_C6 exp-E1_dev-1b exp-E1_dev; do
  uv run python -m evaluation.runner evaluate --run-dir data/evaluation/runs/$run
  uv run python -m evaluation.experiments snapshot data/evaluation/runs/$run
done

# Pregunta 1: el comando elige baseline-dev_C6 por la partición
uv run python -m evaluation.experiments new E1 "Alcance 1B" exp-E1_dev
# Pregunta 2: pega esta salida en la misma ficha
uv run python -m evaluation.experiments compare exp-E1_dev-1b
uv run python -m evaluation.experiments index
```

Si la decisión es congelar, se repite una sola vez en `test` y `test-1b`, como dice el
apartado 3 de `docs/EXPERIMENTOS.md`.

**Sobre el juez en E1:** para la pregunta 1 se mantiene v1, porque así las notas son
comparables con las del baseline A. Para la pregunta 2 se puede usar v2 en las dos
ejecuciones del bloque 1B, siempre que sea la misma versión en las dos.

## 7. Limitaciones

- Las ejecuciones de E1 se generaron con Ollama y qwen2.5 7B, antes de la migración a
  OpenRouter. Para seguir iterando (E2) hay que repetir en OpenRouter el baseline C4 y E1 con
  llama (`--config E1 --model meta-llama/llama-3.1-8b-instruct`), en `dev` y `dev-1b`. Los
  comandos del apartado 6 son los que se usaron con Ollama.

- El bloque 1B tiene 20 casos, 10 por partición. Sirve para detectar fallos claros, no para
  medir diferencias pequeñas. `compare` avisa con muestras de menos de 30 casos.
- Las métricas deterministas no comprueban todavía la intensidad del cardio en principiantes
  ni el impacto del cardio con lesiones. Esas pautas están en el prompt, y las vigila el juez
  v2. Añadirlas como métricas sería una versión nueva de la evaluación.
- La regla «la fuerza al frente» cuenta ejercicios, no minutos. Un plan con dos ejercicios de
  fuerza y dos de cardio de 20 minutos la cumple.
