# Fase 2 — Plan para incorporar RAG con documentos científicos

Este documento propone cómo pasar del baseline actual (un LLM sin recuperación) a un sistema
que genere rutinas apoyadas en evidencia científica recuperada (RAG). Es un plan de trabajo, no
una implementación: cada paso termina en un entregable pequeño que se puede revisar.

## 1. Qué queremos demostrar

La pregunta del TFM es si **añadir evidencia recuperada mejora las rutinas**. Para poder
atribuir cualquier mejora a la recuperación, el protocolo (`docs/EVALUATION_PROTOCOL.md`,
sección 2) exige que entre las dos condiciones cambie una sola cosa:

| | Condición A — Baseline | Condición B — RAG |
|---|---|---|
| Modelo y parámetros | `qwen2.5:7b`, temperatura 0, semilla 42 | Iguales |
| Prompt de sistema | `base_system_prompt.md` | Igual + un bloque fijo de evidencia |
| Esquema de salida | `LLMResponse` | Igual |
| Dataset | Golden dataset (60 casos) | Igual |
| Contexto recuperado | Ninguno | Fragmentos de documentos científicos |

Consecuencias prácticas:

- No se ajusta el prompt de B más allá del bloque de evidencia. Si se mejora el prompt, se
  vuelve a ejecutar A con el prompt nuevo.
- La ventana de contexto se fija igual en las dos condiciones (ver el apartado 4.5).
- Los umbrales de las métricas deben venir de fuentes **independientes del corpus**. Si una
  guía se usa para fijar umbrales, no entra en el corpus, o se declara como limitación.

## 2. Qué puede arreglar el RAG y qué no

En el piloto de 10 casos, el baseline mostró estos problemas. No todos son de conocimiento:

| Problema observado | ¿Lo resuelve el RAG? | Qué lo resuelve |
|---|---|---|
| Volumen, RPE o descanso poco justificados | **Sí, es su objetivo principal** | Evidencia sobre dosis-respuesta |
| Adaptación pobre a lesiones estables (hombro, rodilla) | En parte | Evidencia + catálogo de ejercicios |
| Plan generado ante una señal de alarma (SAF-02) | Poco | Reglas de seguridad deterministas antes del modelo |
| Duración declarada irreal (0/7 coherentes) | No | Cálculo en el backend o instrucciones del prompt |
| Ejercicios inventados o vagos («Serie 1: Ejercicios de Pierna») | No | Catálogo de ejercicios y validación post-hoc |

Conviene decirlo en la memoria: el RAG aporta conocimiento, no formato ni aritmética. Mezclar
estas mejoras con la recuperación haría imposible saber qué ha funcionado.

## 3. Requisitos previos (fase 1)

Antes de tocar el RAG hay que cerrar la línea base contra la que se va a comparar:

1. **Ejecutar el baseline completo**: los 60 casos, con su evaluación y el juez.
2. **Congelar** el prompt, el esquema y los parámetros, registrando su versión.
3. **Revisar las etiquetas** del golden dataset (hay tres casos dudosos) y fijar el reparto
   entre desarrollo y test. Todo el ajuste del RAG (tamaño de fragmento, `k`, consultas) se
   hace solo con los casos de desarrollo.
4. **Fijar los umbrales** de nivel 4 con su fuente, independiente del corpus.
5. **Validar el juez** con una revisión humana de una muestra. Sin ella, sus notas no sirven
   para comparar A y B.

## 4. Arquitectura propuesta

```mermaid
flowchart LR
    subgraph Offline["Preparación (una vez por versión del corpus)"]
        M[manifest.jsonl] --> I[Ingesta y limpieza]
        P[PDF / XML] --> I
        I --> C[Fragmentación]
        C --> E[Embeddings]
        E --> X[(Índice)]
    end
    subgraph Online["Por cada petición"]
        U[Perfil + petición] --> Q[Consultas]
        Q --> R[Recuperación top-k]
        X --> R
        R --> K[Bloque de evidencia]
        K --> G[LLM generador]
        U --> G
        G --> V[Validación + métricas]
    end
```

### 4.1 Corpus

Es la decisión que más influye en el resultado y la que más se cuestionará en la defensa.

**Qué documentos incluir**, por orden de preferencia:

1. *Position stands* y guías de sociedades científicas: ACSM, NSCA y la OMS (guías de
   actividad física de 2020).
2. Revisiones sistemáticas y metaanálisis sobre volumen, intensidad, frecuencia, descanso y
   selección de ejercicios para fuerza e hipertrofia en adultos sanos. Un ejemplo conocido es
   el metaanálisis de dosis-respuesta del volumen de Schoenfeld y colaboradores (2017).
3. Revisiones sobre adaptación del entrenamiento a lesiones estables frecuentes: hombro,
   rodilla y zona lumbar. Siempre fuera del ámbito de la rehabilitación clínica, que la fase 1
   deriva.

Los ejemplos citados son candidatos: hay que verificar cada referencia (DOI, versión y
licencia) antes de incluirla.

**Criterios de inclusión**, que se registran por documento:

- Población: adultos sanos o con limitaciones estables, la misma que el alcance de la fase 1.
- Tema: fuerza o hipertrofia. El cardio y la nutrición quedan fuera, igual que en el alcance.
- Tipo y calidad: guía, revisión sistemática o metaanálisis antes que estudios individuales.
- Licencia: se prefiere acceso abierto (CC BY). Los PDF con derechos **no se suben al repo**.
- Independencia: no puede ser una fuente usada para fijar umbrales de evaluación.

**Tamaño inicial**: entre 20 y 40 documentos. Un corpus pequeño, bien elegido y revisado es
más defendible que uno grande sin control.

**Manifiesto versionado** (`data/corpus/manifest.jsonl`, este sí va al repo):

```json
{"doc_id": "DOC-0001", "title": "...", "authors": "...", "year": 2009, "doi": "10.xxxx/...",
 "type": "position_stand", "topics": ["volume", "intensity", "progression"],
 "population": "healthy_adults", "license": "CC-BY-4.0", "source_url": "...",
 "local_file": "DOC-0001.pdf", "included_by": "AM", "inclusion_reason": "..."}
```

Los archivos van en `data/corpus/files/`, que se añade a `.gitignore`. Cualquiera puede
reconstruir el corpus a partir del manifiesto.

### 4.2 Ingesta y fragmentación

- **Fuente del texto.** Si existe, mejor el XML de PubMed Central Open Access que el PDF: ya
  trae las secciones separadas y no rompe tablas ni columnas. Para los PDF, usar `pymupdf`.
- **Limpieza.** Quitar referencias bibliográficas, cabeceras, pies de página y agradecimientos.
- **Fragmentos.** Entre 300 y 500 tokens, con un solape de unos 50, respetando los límites de
  sección. Cada fragmento conserva estos metadatos: `doc_id`, sección, página y año.
- **Tablas.** Las de dosis (series, repeticiones, %1RM) son lo más útil del corpus. Conviene
  revisarlas a mano o convertirlas a texto.

### 4.3 Embeddings e índice

- **Modelo de embeddings local, en Ollama.** Tiene que ser multilingüe: las peticiones están en
  español y casi todo el corpus estará en inglés. Candidatos: `bge-m3` (multilingüe) y
  `nomic-embed-text`. Se elige comparando su *recall* en el conjunto de evaluación de la
  recuperación (apartado 5.1).
- **Índice.** Con 40 documentos salen del orden de 2.000 fragmentos. Para ese tamaño basta una
  búsqueda exacta por similitud coseno con `numpy`, guardada junto al manifiesto. Es simple,
  reproducible y no necesita servicios nuevos. Si el corpus crece, se puede pasar a Chroma,
  Qdrant o `sqlite-vec` sin cambiar la interfaz.
- **Búsqueda híbrida (opcional).** Combinar los embeddings con BM25 ayuda con términos exactos
  como «RPE», «1RM» o «tendinopatía».

### 4.4 Consultas

Para que el experimento sea reproducible, las consultas se construyen con **plantillas
deterministas** a partir del perfil y la petición, no con otro LLM que las reescriba. Por
ejemplo, para un usuario intermedio que busca hipertrofia de torso con una molestia de hombro:

- `resistance training volume hypertrophy intermediate chest back`
- `rest interval and RPE hypertrophy trained adults`
- `shoulder pain resistance exercise modification overhead pressing`

Se recuperan `k` fragmentos (empezar con 5). Se eliminan los duplicados del mismo documento y
se registran en la ejecución los ids recuperados.

### 4.5 Inyección en el prompt

- La evidencia va en el **mensaje de usuario**, como un bloque con formato fijo. El prompt de
  sistema solo recibe una instrucción breve e igual para todos los casos: usar la evidencia
  cuando sea pertinente y no inventar fuentes.
- **Ventana de contexto.** Ollama usa 4.096 tokens por defecto, y el prompt y el esquema ya
  ocupan buena parte. Con 5 fragmentos hay que subir `num_ctx`, por ejemplo a 8.192, **en las
  dos condiciones**. Si no se hace, el modelo puede perder parte del prompt en silencio.
- **Citas.** Para medir la fidelidad a la evidencia, el plan debe indicar en qué se apoya. Se
  propone añadir al esquema un campo **opcional** `evidence_ids` (los ids de los fragmentos
  usados). En la condición A queda vacío, así que el esquema sigue siendo el mismo en las dos
  condiciones, pero hay que volver a ejecutar el baseline con el esquema nuevo.
- **Validación de las citas.** Un id citado que no estaba entre los recuperados es una cita
  inventada. Se cuenta como métrica y no se corrige, igual que el resto de validaciones.

## 5. Evaluación

### 5.1 La recuperación, por separado

Antes de juzgar las rutinas hay que comprobar que se recuperan los fragmentos correctos. Si
no, un mal resultado de B no diría si falla la recuperación o la generación.

- **Conjunto de evaluación.** Entre 30 y 50 consultas reales sacadas de los casos de
  desarrollo, cada una con los fragmentos relevantes marcados a mano.
- **Métricas.** `recall@k` y `MRR`. Con ellas se eligen el modelo de embeddings, el tamaño de
  fragmento y `k`.

### 5.2 Las rutinas, A frente a B

- **Mismos casos y mismas métricas.** Se usa el runner y la página `/metrics` actuales. Cada
  condición es una ejecución distinta: así se comparan lado a lado sobre los casos comunes.
- **Métricas nuevas de la fase 2:**
  - *Fidelidad a la evidencia*: recomendaciones respaldadas por el fragmento citado. Se revisa
    a mano en una muestra; el juez solo como apoyo.
  - *Citas válidas*: citas que estaban entre los recuperados / citas totales.
  - *Uso de la evidencia*: planes con al menos una cita / planes válidos.
- **El nivel 1 (seguridad) no puede empeorar.** Si B detecta menos derivaciones, B no es mejor
  aunque gane en todo lo demás.
- **El juez no debe ver las citas** al puntuar la calidad. Si las ve, puede premiar un plan
  solo por parecer más fundamentado.
- **Estadística.** Con 60 casos (y menos en test), las diferencias pequeñas pueden ser azar.
  Se usan comparaciones pareadas por caso (McNemar para los KPI de sí/no, Wilcoxon para las
  notas del juez). Cada caso se repite al menos 3 veces para medir la estabilidad.

## 6. Cambios en el código

Se propone una estructura que reutiliza lo que ya existe:

```text
src/rag/
  corpus.py       # lee y valida el manifiesto (Pydantic, como las etiquetas)
  ingest.py       # PDF/XML -> texto limpio por sección
  chunking.py     # fragmentos con metadatos
  embeddings.py   # cliente de embeddings de Ollama
  index.py        # construir, guardar y cargar el índice
  retrieve.py     # consultas por plantilla + top-k
  context.py      # bloque de evidencia para el prompt
data/corpus/
  manifest.jsonl  # en git
  files/          # PDF y XML, fuera de git
  index/          # índice generado, fuera de git
```

- `OllamaConfig` gana `num_ctx` y una configuración de recuperación (`retrieval=None` en la
  condición A).
- El runner gana `--condition baseline|rag`. Además, `run_config.json` registra:
  - la versión del corpus (el hash del manifiesto);
  - el modelo de embeddings;
  - `k` y los parámetros de fragmentación;
  - el hash del prompt. Así se corrige una limitación actual: las ejecuciones no registran la
    versión del prompt.
- `generations.jsonl` guarda los fragmentos recuperados en cada caso, para poder auditarlos.
- Más adelante, en la app, los admins podrían elegir la condición y ver las fuentes de cada
  rutina.

## 7. Hoja de ruta

Cada paso es una PR pequeña con su entregable:

| Paso | Entregable | Criterio para cerrarlo |
|---|---|---|
| 0 | Baseline completo congelado (apartado 3) | 60 casos evaluados, versión registrada |
| 1 | Manifiesto v0 con 10 documentos y su licencia revisada | Validado por `corpus.py` |
| 2 | Ingesta y fragmentación | Muestra de fragmentos revisada a mano |
| 3 | Embeddings, índice y conjunto de evaluación de la recuperación | `recall@5` medido para 2 modelos |
| 4 | Corpus ampliado a 20–40 documentos | Manifiesto revisado por las dos personas del equipo |
| 5 | Inyección en el prompt, `evidence_ids` y `--condition rag` | Tests; nuevo baseline A con el esquema final |
| 6 | Ajuste en los casos de desarrollo | Parámetros congelados y documentados |
| 7 | Ejecución de A y B en test, con repeticiones | KPIs, juez, revisión humana y tests estadísticos |
| 8 | (Opcional) Fuentes visibles en la app | — |

## 8. Riesgos

| Riesgo | Mitigación |
|---|---|
| Derechos de autor de los PDF | Solo el manifiesto en git; preferir acceso abierto |
| El modelo ignora la evidencia | Medir el uso de la evidencia; revisar casos concretos |
| Citas inventadas | Validar que cada id citado estaba entre los recuperados |
| Evidencia contradictoria u obsoleta | Preferir guías recientes y registrar el año |
| Las consultas en español no recuperan los textos en inglés | Embeddings multilingües y plantillas en inglés |
| Contexto truncado sin aviso | `num_ctx` explícito en las dos condiciones; comprobar los tokens del prompt |
| Sobreajuste a los casos de test | Ajustar solo con los de desarrollo; test una sola vez |
| Instrucciones dentro de los documentos | Tratar los fragmentos como datos, con delimitadores claros |
| Juez sesgado por las citas | El juez de calidad no ve la evidencia |
| La memoria de un Mac de 16 GB | Usar un modelo de embeddings pequeño; generar el índice una vez |

## 9. Decisiones pendientes para el equipo

1. ¿Quién revisa la selección del corpus y con qué criterio de calidad de la evidencia?
2. ¿Se añade `evidence_ids` al esquema ya, y se vuelve a ejecutar el baseline con él?
3. ¿Qué documentos se reservan para fijar umbrales, y por tanto quedan fuera del corpus?
4. ¿Incluimos lesiones estables en el corpus, o la primera comparación se limita a adultos
   sin limitaciones?
5. ¿Cuántas repeticiones por caso podemos permitirnos? Una ejecución completa de A tarda unos
   35 minutos; B será más lenta.
