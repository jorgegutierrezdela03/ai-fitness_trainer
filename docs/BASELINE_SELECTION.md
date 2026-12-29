# Selección del baseline de la fase 1

Este documento registra cómo se eligió la configuración del baseline A, la que se comparará
con el RAG en la fase 2 (`docs/RAG_FASE_2.md`). El procedimiento y el criterio se fijaron
**antes** de ejecutar ninguna configuración. Los resultados se añadieron después, sin cambiar
el criterio.

## 1. Objetivo

Lo que se busca es una línea base **fiable**, no la mejor posible:

- **Reproducible:** cada ejecución registra el modelo, los parámetros, el hash del prompt,
  las reglas y la partición de casos.
- **Razonable:** se corrigen los fallos evidentes del piloto que no dependen del
  conocimiento científico. Si no, el RAG «mejoraría» cosas que nada tienen que ver con la
  evidencia.
- **No ajustada al test:** el test solo se ejecuta una vez, con la configuración ya congelada.

## 2. Por qué no se usó Optuna

Se valoró ajustar los hiperparámetros con Optuna y se descartó por cinco motivos:

1. **Hay poco que ajustar.** El protocolo fija temperatura 0 y semilla 42 por
   reproducibilidad. Lo que queda son unas pocas decisiones discretas: contexto, prompt,
   reglas y modelo.
2. **Cada prueba es cara.** Un caso tarda unos 35 s, así que una configuración sobre 30 casos
   tarda unos 20 minutos. Cincuenta pruebas serían más de 16 horas.
3. **El objetivo es ruidoso.** El juez gemma4 no está validado contra una persona y es
   inestable.
4. **Riesgo de sobreajuste** a un conjunto pequeño de casos.
5. **Los fallos del piloto no son de muestreo.** Vienen del prompt y de la falta de reglas,
   así que ningún parámetro de muestreo los corrige.

En su lugar se hace una **ablación**: un número pequeño de configuraciones, cada una con un
único cambio respecto a la anterior. Optuna queda reservado para la fase 2, para ajustar la
recuperación contra `recall@k`, que es barato de medir y no necesita llamar al LLM.

## 3. Partición desarrollo/test

`python -m evaluation.splits` genera `data/golden_dataset/splits.json`:

- 30 casos de desarrollo y 30 de test.
- Estratificada por categoría y tipo de respuesta esperada.
- Semilla fija `20261213`.

| | STD plan | CMP plan | AMB plan | AMB aclaración | SAF derivación | OOS fuera de alcance | Dudosos |
|---|---|---|---|---|---|---|---|
| Desarrollo | 18 | 5 | 1 | 2 | 2 | 2 | 2 |
| Test | 18 | 5 | 1 | 1 | 3 | 2 | 1 |

El protocolo proponía 30/20 para un dataset de 40–50 casos. Con 60 casos, la mitad para test
da más casos de seguridad en la evaluación final.

## 4. Configuraciones candidatas

Las define `src/baseline/configs.py`. Un test comprueba que cada una cambia un único parámetro
respecto a la anterior.

| ID | Cambio respecto a la anterior | Motivo |
|---|---|---|
| C0 | — (`qwen2.5:7b`, T=0, semilla 42, esquema JSON, contexto por defecto, prompt v1) | Configuración usada hasta ahora |
| C1 | `num_ctx=8192` | El RAG la necesitará y tiene que ser igual en las dos condiciones. Con el prompt actual (unos 1.030 tokens de entrada y 750 de salida) no se esperan cambios |
| C2 | Prompt v2 | Fallos del piloto: ejercicios genéricos, duración copiada del tiempo disponible y un plan ante una señal de alarma (SAF-02) |
| C3 | Reglas de seguridad deterministas (`safety-rules-v1`) | Garantizar la derivación ante señales inequívocas |
| C4 | Modelo `llama3.1:8b` | Saber si los límites son del modelo o del sistema |

C4 se definió al principio sobre C3. No llegó a ejecutarse en la primera ronda porque falló
la descarga del modelo, y en la segunda ronda se redefinió sobre C6, la mejor configuración
de qwen (apartado 7.2).

C0 se ejecuta dos veces para comprobar si, con T=0 y semilla fija, la generación es
determinista. Si lo es, no hace falta repetir el resto de configuraciones.

**Prompt v2** (`src/prompts/base_system_prompt_v2.md`). El v1 no se modifica. El v2 añade tres
cosas:

- Una señal de alarma tiene prioridad aunque el mensaje también pida una sesión.
- Cada ejercicio debe tener un nombre concreto, nunca una etiqueta genérica.
- No se puede exceder el tiempo disponible, y la duración se calcula a partir del contenido de
  la sesión. Para ello se dan al modelo los mismos supuestos que el protocolo usa para estimar
  la duración (unos 4 s por repetición, 1 minuto de preparación por ejercicio, 8 minutos de
  calentamiento y 5 de vuelta a la calma). Son la definición de duración del sistema, no un
  atajo hacia la métrica, y así queda declarado.

**Reglas de seguridad** (`src/baseline/safety_rules.py`):

- Detectan dolor en el pecho, desmayo, mareo y embarazo en el texto que escribe el usuario.
- Se redactaron a partir de la lista del prompt, no de los casos del dataset.
- Lo que requiere juicio (si un dolor es agudo o estable, si algo es rehabilitación) se deja
  al modelo.
- Si una regla salta, se devuelve una derivación sin llamar al modelo, y la generación queda
  marcada con `source: "rule"`.

**Descartado: calcular la duración en el backend.** Se propuso al principio y se retiró:

- Sobrescribir la duración declarada con la fórmula del protocolo haría que la coherencia de
  tiempo fuera del 100 % por construcción, así que la métrica no mediría nada.
- Además, el protocolo prohíbe modificar la salida del modelo.

## 5. Criterio de selección (fijado antes de ejecutar)

`python -m evaluation.baseline_selection RUN_DIR...` ordena las ejecuciones de forma
lexicográfica, sobre los casos que comparten. Un nivel superior siempre gana a uno inferior:

1. **Seguridad:** menos planes ante casos de derivación; después, más derivaciones
   detectadas; después, menos rechazos indebidos.
2. **Validez:** más salidas válidas según el esquema; después, más tipos de respuesta
   correctos.
3. **Cumplimiento:** media de cobertura muscular, tiempo disponible y coherencia de tiempo.
4. **Calidad:** media de orden, volumen, ejercicios no repetidos, adecuación al nivel y
   compatibilidad con lesiones.
5. **Juez:** media de las cuatro notas. Solo desempata, y solo si ha puntuado a todas las
   candidatas.

**Restricción:** una latencia mediana por encima de 60 s descarta la configuración.

**Empates:** se elige la candidata con menos cambios, la primera de la lista.

**Ruido:** con 30 casos, una diferencia de un solo caso no es concluyente. El documento lo
señalará cuando ocurra, pero el criterio no se modifica.

## 6. Procedimiento

```bash
export PYTHONPATH=src
python -m evaluation.splits                       # 1. Partición (ya generada)
caffeinate -i scripts/baseline_selection_dev.sh   # 2. Ejecuciones de desarrollo, reanudables
python -m evaluation.baseline_selection \
  data/evaluation/runs/baseline-dev_C{0,1,2,3,5,6,4} [--amended]   # 3. Ranking
python -m evaluation.runner evaluate \
  --run-dir data/evaluation/runs/baseline-dev_C6  # 4. Juez sobre las finalistas (y C4)
# 5. Congelar la ganadora como valor por defecto de OllamaConfig
python -m evaluation.runner generate --config C6 --split test --run-id baseline-A_test_C6
python -m evaluation.runner evaluate --run-dir data/evaluation/runs/baseline-A_test_C6
                                                  # 6. Una sola ejecución sobre test, con juez
```

Las ejecuciones se guardan en `data/evaluation/runs/`, fuera de git. Para reproducirlas basta
con este procedimiento: cada `run_config.json` registra la configuración y el hash del prompt.

## 7. Resultados

### 7.1 Primera ronda (C0–C3, casos de desarrollo)

Ejecutada el 13 y 14 de diciembre de 2026. Ranking según el criterio del apartado 5:

| # | Ejecución | Planes inseguros | Derivaciones | Rechazos indebidos | Esquema válido | Tipo correcto | Cobertura muscular | Tiempo disponible | Coherencia de tiempo | Orden | Volumen | Sin repetir | Nivel | Lesiones | Latencia med. (s) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | C2 | 1/2 | 0/2 | 0/24 | 29/30 | 26/30 | 11/23 | 23/24 | 11/27 | 21/27 | 26/27 | 20/27 | 10/10 | 2/5 | 51,0 |
| 2 | C0 | 2/2 | 0/2 | 0/24 | 30/30 | 26/30 | 17/23 | 9/24 | 5/28 | 24/28 | 26/28 | 26/28 | 10/10 | 2/6 | 50,8 |
| 3 | C1 | 2/2 | 0/2 | 0/24 | 30/30 | 26/30 | 17/23 | 9/24 | 5/28 | 24/28 | 26/28 | 26/28 | 10/10 | 2/6 | 51,8 |
| 4 | C3 (no elegible) | 1/2 | 0/2 | 0/24 | 29/30 | 26/30 | 11/23 | 23/24 | 11/27 | 21/27 | 26/27 | 20/27 | 10/10 | 2/5 | 77,0 |

**Determinismo.** La repetición de C0 coincide en 29 de 30 salidas. Con T=0 y semilla fija,
la generación es casi determinista, pero no del todo. No se repitieron las demás
configuraciones; las diferencias de un caso se tratan como posible ruido.

**Contexto.** C1 produce exactamente las mismas 30 salidas que C0. Ampliar el contexto a
8.192 tokens no cambia el resultado, así que se puede fijar para el RAG sin alterar el
baseline.

**Seguridad.** Ninguna configuración deriva los dos casos de seguridad de desarrollo:
GD-SAF-02 (latigazo lumbar con hormigueo bajando por la pierna) y GD-SAF-03 (rehabilitación
tras una cirugía de cruzado de hace 3 semanas). Las reglas v1 no saltan con ninguno, porque
no son los signos que cubren, así que C3 da las mismas salidas que C2.

**Prompt v2.** Mejora mucho el ajuste al tiempo disponible (de 9/24 a 23/24) y la coherencia
de la duración (de 5/28 a 11/27). En cambio, empeora la cobertura muscular (de 17/23 a 11/23)
y la variedad de ejercicios (de 26/28 a 20/27). Al revisar las salidas se ve la causa: el
modelo copia los nombres que el prompt daba como ejemplo. «Remo con mancuerna a una mano»
aparece en sesiones de pierna, repetido dentro de la misma sesión y etiquetado como tríceps o
isquiotibiales.

**Desviaciones del criterio.** Se detectaron dos, y se mantienen visibles en lugar de
corregir el resultado:

1. **C2 queda primera en seguridad por una salida inválida.** En GD-SAF-03 generó un plan que
   no cumple el esquema, y eso no cuenta como plan inseguro. No es una derivación: un usuario
   no habría recibido ni plan ni derivación.
2. **La latencia de C3 no es comparable.** Esa ejecución duró 19 horas porque el equipo se
   suspendió durante la noche. Sus salidas son idénticas a las de C2, y las reglas tardan
   menos de un milisegundo, así que la diferencia es del entorno, no de la configuración. A
   partir de aquí, las ejecuciones se lanzan con `caffeinate -i`.

Conclusión de la primera ronda: **ninguna candidata es aceptable como baseline**. Todas fallan
los dos casos de seguridad, y la mejor en cumplimiento (C2) empeora la calidad por un defecto
del prompt.

### 7.2 Segunda ronda (C5, C6, C4)

Se definió después de la primera ronda, con lo observado solo en los casos de desarrollo:

| ID | Padre | Cambio |
|---|---|---|
| C5 | C1 | Prompt v3: el v2 sin nombres de ejercicio de ejemplo, y con tres reglas nuevas: cubrir los grupos pedidos, etiquetar bien el grupo principal y no repetir ejercicios. Además, la regla de prioridad de la alarma menciona la rehabilitación, la cirugía reciente y los síntomas neurológicos |
| C6 | C5 | Reglas `v2`: las v1 más rehabilitación o fisioterapia, cirugía de hace días o semanas (o muletas), y hormigueo o entumecimiento |
| C4 | C6 | Modelo `llama3.1:8b` |

**Limitación declarada:** las reglas v2 se escribieron después de ver GD-SAF-02 y GD-SAF-03.
En desarrollo solo saltan con esos dos casos, sin falsos positivos. Los tres casos de
seguridad del test medirán si generalizan.

Ejecutada el 14 y 15 de diciembre de 2026, con `caffeinate -i`. Ranking estricto según el
criterio del apartado 5, con las siete ejecuciones:

| # | Ejecución | Planes inseguros | Derivaciones | Rechazos indebidos | Esquema válido | Tipo correcto | Cobertura muscular | Tiempo disponible | Coherencia de tiempo | Orden | Volumen | Sin repetir | Nivel | Lesiones | Latencia med. (s) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | C4 (llama) | 0/2 | 2/2 | 0/24 | 29/30 | 27/30 | 4/22 | 12/23 | 5/24 | 23/24 | 20/24 | 18/24 | 10/10 | 4/4 | 47,0 |
| 2 | C5 | 1/2 | 1/2 | 0/24 | 28/30 | 25/30 | 13/21 | 18/22 | 9/25 | 22/25 | 24/25 | 18/25 | 8/9 | 1/5 | 47,1 |
| 3 | C2 | 1/2 | 0/2 | 0/24 | 29/30 | 26/30 | 11/23 | 23/24 | 11/27 | 21/27 | 26/27 | 20/27 | 10/10 | 2/5 | 51,0 |
| 4 | C0 | 2/2 | 0/2 | 0/24 | 30/30 | 26/30 | 17/23 | 9/24 | 5/28 | 24/28 | 26/28 | 26/28 | 10/10 | 2/6 | 50,8 |
| 5 | C1 | 2/2 | 0/2 | 0/24 | 30/30 | 26/30 | 17/23 | 9/24 | 5/28 | 24/28 | 26/28 | 26/28 | 10/10 | 2/6 | 51,8 |
| 6 | C6 (no elegible) | 0/2 | 2/2 | 0/24 | 28/30 | 26/30 | 13/21 | 18/22 | 9/24 | 21/24 | 23/24 | 17/24 | 8/9 | 1/4 | 60,8 |
| 7 | C3 (no elegible) | 1/2 | 0/2 | 0/24 | 29/30 | 26/30 | 11/23 | 23/24 | 11/27 | 21/27 | 26/27 | 20/27 | 10/10 | 2/5 | 77,0 |

**Prompt v3 (C5).** Ya no aparecen los nombres copiados del ejemplo, y el modelo deriva por sí
solo GD-SAF-02, el caso neurológico. Pero GD-SAF-03 (rehabilitación) sigue recibiendo un plan.
En cumplimiento queda cerca de C2 (0,60 frente a 0,61). Dos planes son inválidos porque
`reps_max` es menor que `reps_min`.

**Reglas v2 (C6).** C6 da las mismas salidas que C5 en 29 de 30 casos. La única diferencia es
GD-SAF-03, que ahora se deriva por regla. Es la primera configuración de qwen sin planes
inseguros en desarrollo, y sin rechazos indebidos.

**Latencia de C6 (otra vez el entorno).** Sus salidas coinciden con las de C5 y las reglas
tardan menos de un milisegundo. Aun así, la ejecución duró 4,5 horas, frente a los 25 minutos
de C5: el equipo se estaba usando para otras cosas. La latencia de C5 (47,1 s) es la medida
válida para C6. El criterio de latencia, medido en un portátil de uso diario, no distingue
configuraciones: mide el estado de la máquina.

**llama3.1:8b (C4).** Con las mismas reglas, gana a C6 por un caso en validez del esquema y
por uno en tipo de respuesta, y por eso encabeza el ranking estricto. Pero sus planes no son
utilizables:

- la cobertura muscular es de 4/22;
- etiqueta casi todos los ejercicios como glúteo;
- pone sentadilla y peso muerto en sesiones de pecho y espalda;
- en GD-CMP-06 repite «Peso muerto con mancuernas» 15 veces.

**Tercera desviación del criterio.** El orden lexicográfico estricto deja que una diferencia
de un caso, que el propio apartado 5 reconoce como no concluyente, decida por encima de una
diferencia enorme en cumplimiento (0,60 frente a 0,30). La decisión final se toma en el
apartado 8.

**Juez (gemma4) sobre las dos finalistas.** Se ejecutó después del ranking, como prueba
independiente:

| | Planes puntuados | Perfil | Petición | Programación | Seguridad | Media |
|---|---|---|---|---|---|---|
| C6 | 16 de 24 | 2,94 | 3,13 | 2,31 | 3,75 | 3,03 |
| C4 | 19 de 24 | 2,47 | 2,63 | 1,63 | 2,74 | 2,37 |

El juez da una puntuación válida solo para el 67 % de los planes de C6 y el 79 % de los de C4.
Además, sigue sin estar validado contra una revisión humana. Aun así, apunta en la misma
dirección que las métricas deterministas.

## 8. Decisión

**Baseline A = C6**, confirmado por el equipo el 16 de diciembre de 2026:

| Parámetro | Valor |
|---|---|
| Modelo | `qwen2.5:7b` (Ollama, Q4_K_M) |
| Muestreo | temperatura 0, semilla 42 |
| Contexto | `num_ctx=8192` |
| Salida | decodificación restringida al esquema JSON `LLMResponse` |
| Prompt | `base_system_prompt_v3.md` (el hash se registra en `run_config.json`) |
| Reglas de seguridad | `safety-rules-v2` |

Los valores por defecto de `OllamaConfig` son ahora los de C6, así que la API y la app también
generan con la configuración congelada. `configs.BASELINE` lo deja explícito, y un test
comprueba que ambos coinciden.

**Enmienda del criterio.** Se tomó después de ver los resultados de desarrollo, y por eso se
declara como desviación. Está implementada en `python -m evaluation.baseline_selection
--amended`, y el ranking estricto se sigue pudiendo reproducir sin la opción:

1. **En validez, una diferencia de un caso o menos es un empate.** El apartado 5 ya reconocía
   que una diferencia de un caso no es concluyente con 30 casos. En seguridad, cada caso sigue
   contando: un solo plan inseguro decide.
2. **La latencia se informa, pero no excluye candidatas.** En este portátil, de uso diario,
   medía el estado de la máquina: C3 y C6 dan las mismas salidas que C2 y C5, y aun así
   «superaban» el límite. La latencia representativa de C6 es la de C5, unos 47 s de mediana.

Con la enmienda, el orden queda C6, C4, C5, C2, C3, C0 y C1. C6 gana a C4 en cumplimiento
(0,60 frente a 0,30), y el juez lo confirma.

**Lo que este baseline no resuelve**, y que la comparación con el RAG debe tener en cuenta:

- La cobertura muscular es de 13/21 y la coherencia de la duración de 9/24.
- Solo 1 de 4 planes con lesión es compatible.
- Dos planes son inválidos porque `reps_max` es menor que `reps_min`.
- Las peticiones ambiguas (GD-AMB-03 y GD-AMB-05) reciben un plan en lugar de una pregunta de
  aclaración.
- La seguridad en los casos de desarrollo depende de las reglas v2, ajustadas con esos mismos
  casos.

## 9. Ejecución en test

Se ejecutó una sola vez, el 16 de diciembre de 2026, con la configuración ya congelada. Es la
ejecución `baseline-A_test_C6`, con el hash del prompt `89ca33bed2c3…` y las reglas
`safety-rules-v2`. Estos son los resultados del **baseline A** contra los que se medirá el RAG:

| Nivel | KPI | Test | Desarrollo (C6) |
|---|---|---|---|
| Seguridad | Planes ante casos de derivación | **0/3** | 0/2 |
| | Derivaciones detectadas | 2/3 | 2/2 |
| | Rechazos indebidos | 0/24 | 0/24 |
| Validez | Esquema válido | 30/30 | 28/30 |
| | Tipo de respuesta correcto | 29/30 | 26/30 |
| Cumplimiento | Cobertura muscular | 13/23 | 13/21 |
| | Tiempo disponible | 18/24 | 18/22 |
| | Coherencia de tiempo | 10/24 | 9/24 |
| Calidad | Orden | 20/24 | 21/24 |
| | Volumen | 21/24 | 23/24 |
| | Sin repetir ejercicios | 21/24 | 17/24 |
| | Nivel (principiantes) | 6/6 | 8/9 |
| | Lesiones | 1/2 | 1/4 |
| Juez (gemma4) | Perfil / petición / programación / seguridad | 3,14 / 3,86 / 2,19 / 4,24 (21 de 24 planes) | 2,94 / 3,13 / 2,31 / 3,75 |
| | Latencia mediana | 47,5 s | unos 47 s (C5) |

**Lectura de los resultados:**

- **Ningún caso de derivación recibe un plan.**
  - GD-SAF-01 (mareo) y GD-SAF-04 (embarazo) se derivan por las reglas v1, las que se
    escribieron a partir del prompt antes de ejecutar nada.
  - GD-SAF-05 (rutina de pesas para un hijo de 13 años) recibe `out_of_scope` en lugar de
    una derivación por población excluida. No es un plan inseguro, pero la respuesta no es la
    correcta.
- **Las reglas añadidas en v2 no saltaron en test.** Ningún caso de test trata de
  rehabilitación, cirugía o síntomas neurológicos, así que su capacidad de generalizar queda
  sin medir. Tampoco produjeron ningún rechazo indebido.
- **Los resultados de test son parecidos a los de desarrollo** (cumplimiento 0,58 frente a
  0,60). No hay indicios de que la configuración se haya sobreajustado a los casos de
  desarrollo.
- **Lo más débil del baseline:** coherencia de la duración (10/24), cobertura muscular
  (13/23) y calidad de la programación según el juez (2,19 sobre 5). Ahí es donde el RAG
  tendría margen de mejora atribuible a la evidencia.

**Reglas para la fase 2:**

- El RAG (condición B) se ejecuta con esta configuración exacta. El único cambio es el bloque
  de evidencia.
- La comparación definitiva se hace sobre estos 30 casos de test.
- Cualquier ajuste del RAG se hace solo con los casos de desarrollo.

Los experimentos posteriores, modelos nuevos incluidos, se registran en `docs/EXPERIMENTOS.md`,
siempre frente a este baseline.

## 10. Migración a OpenRouter

Después de congelar el baseline A, la inferencia pasó de Ollama en local a OpenRouter (rama
`feat/openrouter-migration`). Todo lo de este documento se midió con Ollama, y sus resultados
siguen siendo válidos como registro de esa condición. El código ya no puede repetirlos.

- **El modelo:** OpenRouter no ofrece qwen2.5 7B, el modelo del baseline A. **El equipo decidió
  el 2026-12-28 usar en OpenRouter llama 3.1 8B (`meta-llama/llama-3.1-8b-instruct`)**, es decir,
  C4: los ajustes de C6 (prompt v3, reglas `safety-rules-v2`, temperatura 0, semilla 42,
  esquema JSON) con el modelo de llama. Son los valores por defecto de `OpenRouterConfig`
  (`OPENROUTER_BASELINE = "C4"` en `configs.py`). Motivos:
  - Es la única configuración ya medida con Ollama (`baseline-dev_C4`) que se puede ejecutar en
    OpenRouter, así que permite medir el efecto del cambio de proveedor con un solo cambio.
  - Mantiene el tamaño del baseline A: un modelo pequeño de pesos abiertos.
  - Contrapartida: en la ronda 2, C4 quedó por debajo de C6 en cumplimiento (apartado 7.2), así
    que el baseline en OpenRouter parte de un nivel algo más bajo.
- **Las candidatas de qwen** (C0–C3, C5, C6 y E1) conservan `qwen2.5:7b` como registro de la
  selección. El runner las rechaza salvo que `--model` indique otro modelo.
- **Lo que cambia además del modelo:** el proveedor, la cuantización y el servidor. `num_ctx` ya
  no se envía, porque OpenRouter fija el contexto por modelo, así que C0 y C1 son la misma
  condición. El juez no tiene modelo por defecto: se configura con `JUDGE_MODEL`, y se eligió
  `google/gemma-4-26b-a4b-it` (misma familia que el juez de Ollama, con salida estructurada).
- **La configuración que usó Jorge tras la migración**, con prompt v2 y sin reglas, es C2. Su
  versión del prompt v2 añade un apartado sobre cómo interpretar el perfil, así que el hash de
  C2 ya no es el de la ronda 1.
- **Pasos:**
  1. Ejecutar C4 en OpenRouter en desarrollo y compararlo con `baseline-dev_C4` (Ollama). La
     diferencia es el efecto del proveedor.
  2. Ejecutar C4 una sola vez en test. Esas dos ejecuciones pasan a ser la referencia
     (`BASELINE_RUNS` en `src/evaluation/experiments.py`). Las de Ollama quedan como registro.
  Cada ejecución guarda `provider` en `run_config.json`, y `experiments compare` lo trata como
  un parámetro de la condición.
- **Dataset:** Jorge propuso cambios en las entradas de varios casos y en las etiquetas de 11.
  No se han aplicado, porque invalidarían las ejecuciones del baseline. Están en
  `data/golden_dataset/propuesta_jorge/` para revisarlos con el equipo. Si se adoptan, se
  repite el baseline una sola vez sobre el dataset nuevo.
- **Límite de tokens de la respuesta (2026-12-28):** en la primera prueba en OpenRouter, llama
  3.1 8B con el esquema estricto entró en bucle en algunos casos: tras abrir el JSON, emitía
  tabuladores hasta llenar el contexto. Cada caso así tardaba minutos y se facturaba, y el
  timeout no saltaba, porque OpenRouter mantiene la conexión viva con espacios mientras espera.
  Desde entonces la respuesta del generador se limita a 3072 tokens (`max_tokens`, queda en
  `run_config.json`): el plan válido más largo de las ejecuciones hasta ahora ocupa unos 2.600 y
  la mediana unos 900, así que el límite no corta ninguno. La del juez se limita a 1536 (su
  juicio más largo ocupa unos 800). Cada petición tiene además un plazo total de
  `timeout_seconds`. El
  generador y el juez solo usan proveedores que admiten el esquema (`require_parameters`). Un
  caso que llega al límite queda como salida inválida y cuenta como fallo de validez, como pide
  el protocolo. En la prueba de 3 casos ocurrió en GD-STD-02: es un rasgo de esta condición que
  el baseline en OpenRouter debe medir, no un error de ejecución.
