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
python -m evaluation.splits                  # 1. Partición (ya generada)
scripts/baseline_selection_dev.sh            # 2. Seis ejecuciones de desarrollo, reanudables
PYTHONPATH=src python -m evaluation.baseline_selection \
  data/evaluation/runs/baseline-dev_C{0,1,2,3,4}   # 3. Ranking
# 4. Juez sobre las finalistas (si hace falta desempatar)
# 5. Congelar la ganadora como valor por defecto de OllamaConfig
# 6. Ejecutar la ganadora una sola vez sobre test, con juez → baseline A
```

## 7. Resultados

*Pendiente: se completará cuando terminen las ejecuciones.*
