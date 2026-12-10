# RecetaYa — Agente de apoyo al farmacéutico

Agente construido con **LangGraph + LangChain + Gemini** para una cadena de
farmacias ficticia. Apoya al farmacéutico a consultar recetas y stock, revisar
interacciones con RAG sobre fichas técnicas, buscar alternativas y registrar
dispensaciones **solo con confirmación humana**.

El agente **nunca prescribe ni cambia dosis**: informa y entrega evidencia
citada; la decisión final es del farmacéutico. Los microservicios (Recetas,
Inventario, Dispensación, Autenticación/Usuarios) se simulan en SQLite y JSON;
el único servicio externo es el LLM.

Los **medicamentos, dosis e interacciones son información farmacológica general
real** (warfarina, aspirina, paracetamol, losartán, etc.). La cadena, los
pacientes, los RUT, las recetas y los farmacéuticos son ficticios para no usar
datos personales. El conjunto es una simulación educativa y **no debe usarse
para decisiones clínicas reales**.

## Documentación de evaluaciones

- **Evaluación 2:** [informe](<docs/evaluacion2/INFORME EVALUACIÓN 2_MAML_.docx>) · [presentación](<docs/evaluacion2/PRESENTACIÓN EVALUACIÓN 2_MAML_.pdf>) · [video](<docs/evaluacion2/Grabación EVALUACIÓN 2_MAML_.mp4>)
- **Evaluación 3:** [informe](docs/evaluacion3/informe_final.pdf) · [presentación](docs/evaluacion3/presentacion/RecetaYa_Evaluacion3_Observabilidad.pdf) · [video](docs/evaluacion3/presentacion/Grabacion_Presentacion_EVAL3_MAML.mp4)
- **Examen final:** [informe](<docs/examen/Informe RecetaYa Examen.docx>) · [presentación](<docs/examen/Presentación RecetaYa Examen.pdf>) · [video](<docs/examen/Grabación RecetaYa Examen.mp4>) · [notebook](docs/examen/RecetaYa_Evaluacion_Final.ipynb)

## Requisitos

- Python 3.11 o superior (probado con 3.13.9).
- Una API key de Google AI Studio para Gemini.
- Opcional (plan B): Ollama local con `langchain-ollama`.

## Instalación

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

En Linux/macOS: `python -m venv .venv && source .venv/bin/activate`.

## Obtener la API key de Gemini

1. Entra a <https://aistudio.google.com/apikey>.
2. Crea o selecciona un proyecto y genera una API key.
3. Copia `.env.example` a `.env` y completa `GOOGLE_API_KEY`.
4. Si el proyecto no tiene disponible el nivel gratuito, habilita facturación
   en <https://aistudio.google.com/billing>.

`.env` está en `.gitignore`: nunca se sube una clave al repositorio.

## Configuración del `.env`

```env
PROVEEDOR=gemini
GOOGLE_API_KEY=tu_api_key
MODELO_LLM=gemini-3.5-flash-lite
MODELO_EMBEDDINGS=gemini-embedding-001
DIM_EMBEDDINGS=768
MAX_ITERACIONES=6
MAX_REPLANIFICACIONES=1
INVENTARIO_CAIDO=0
```

| Variable | Uso |
|---|---|
| `PROVEEDOR` | `gemini` (por defecto) u `ollama` |
| `GOOGLE_API_KEY` | clave de Gemini |
| `MODELO_LLM` | modelo de chat; por defecto `gemini-3.5-flash-lite` |
| `MODELO_EMBEDDINGS` | `gemini-embedding-001` |
| `DIM_EMBEDDINGS` | dimensión de salida de embeddings (768) |
| `MAX_ITERACIONES` | máximo de vueltas agente → herramientas |
| `MAX_REPLANIFICACIONES` | replanificaciones por turno |
| `INVENTARIO_CAIDO` | `1` simula la caída del servicio de Inventario |

En Gemini se configura `temperature=0` y `max_retries=3` en `src/config.py`.
El modelo `gemini-3.5-flash-lite` usa sampling fijo e ignora `temperature`
(aviso esperado); se mantiene por requisito.

### Plan B: Ollama

```powershell
pip install langchain-ollama
ollama pull llama3.2
ollama pull nomic-embed-text
```

En `.env`: `PROVEEDOR=ollama` y `MODELO_LLM=llama3.2`. Los embeddings usan
`nomic-embed-text` automáticamente. El resto del código no cambia.

## Comandos

```powershell
python src\cargar_datos.py   # crea/recarga data/recetaya.db
python src\rag.py            # indexa las fichas en Chroma y prueba una búsqueda
python src\demo.py           # ejecuta los 5 casos guionados
python -m pytest             # pruebas sin LLM ni red
```

`demo.py` es autocontenido: recarga los datos, reindexa las fichas y limpia
solo la memoria del usuario de demo. Aun así, los dos primeros comandos sirven
para inspeccionar la base y el índice por separado.

También existe `python src\grafo.py`, una prueba rápida de la memoria de largo
plazo entre dos `thread_id` distintos.

## Estructura del repositorio

```text
data/
  recetaya.db                # generado por cargar_datos.py (ignorado)
  fichas/                    # 16 fichas reales + protocolo_retencion.md
  externo/api_sanitaria.json # API sanitaria simulada
  evaluacion/escenarios.json # escenarios de la Evaluación 3
  chroma/                    # Chroma local: RAG y memoria (ignorado)
src/
  config.py                  # .env, rutas, LLM y embeddings según PROVEEDOR
  db.py                      # conexión y esquema SQLite
  cargar_datos.py            # recarga idempotente de datos simulados
  rag.py                     # indexar() y buscar() sobre fichas
  memoria.py                 # memoria de largo plazo en Chroma
  herramientas.py            # las 6 herramientas @tool
  prompts.py                 # prompts de sistema, planificación y memoria
  grafo.py                   # estado, nodos, aristas y compilación
  demo.py                    # 5 casos guionados
  trazas.py                  # callback Trazador y logging JSON
  metricas.py                # métricas puras
  evaluar.py                 # CLI de escenarios y lotes
  analizar_logs.py           # hallazgos y comparación de lotes
dashboard/
  app.py                     # Streamlit + Plotly (solo lee runs/)
runs/                        # lotes generados (spans, resultados, resumen)
tests/
  test_herramientas.py
  test_grafo.py
  test_memoria.py
  test_metricas.py
  test_trazas.py
.env.example
.gitignore
pytest.ini
README.md
requirements.txt
```

## Cómo funciona

1. `recuperar_memoria` trae hasta 3 hechos del usuario desde la colección
   Chroma `"memoria"` y los inyecta en los prompts.
2. `planificar` pide 2–5 pasos numerados con la herramienta de cada uno,
   priorizando lo clínico sobre lo operativo.
3. `agente` decide con `bind_tools` qué herramientas usar.
4. `herramientas` ejecuta las `@tool`; un error se convierte en un
   `ToolMessage` con `status="error"` y se sale a `revisar`.
5. `revisar` replanifica una vez si hubo error (`MAX_REPLANIFICACIONES`);
   si no, se responde.
6. `responder` enmascara RUT y correos antes de publicar.
7. `guardar_memoria` extrae hechos operativos estables y los guarda sin
   duplicados.

Memoria de corto plazo: `InMemorySaver` por `thread_id` (en LangGraph 1.x,
`MemorySaver` se llama `InMemorySaver`). Memoria de largo plazo: Chroma con
`user_id` y un id determinista por hecho.

## Datos simulados

- 15 pacientes ficticios con RUT inventados.
- 19 recetas en 5 sucursales: Santiago Centro, Providencia, Maipú, Las Condes y La Florida.
- 26 ítems de receta con dosis reales de referencia.
- 45 filas de inventario.
- 3 dispensaciones históricas en la carga inicial (la demo agrega una al dispensar R-1001).
- 16 fichas técnicas reales (warfarina, aspirina, paracetamol, losartán,
  ibuprofeno, amoxicilina, omeprazol, metformina, atorvastatina, clonazepam,
  enalapril, amlodipino, diclofenac, acetaminofén, amoxicilina trihidrato y
  losartán potásico) más el protocolo de recetas retenidas.

En esta simulación, "bioequivalente" se usa para presentaciones con la misma
fracción activa (por ejemplo, losartán y losartán potásico). La bioequivalencia
regulatoria se determina producto a producto, no solo por el principio activo.

## Herramientas por tipo y microservicio

| Herramienta | Tipo | Microservicio simulado | Qué hace |
|---|---|---|---|
| `consultar_receta` | Lectura | Recetas | Estado, sucursal, indicaciones y medicamentos; solo `paciente_id` |
| `consultar_stock` | Lectura | Inventario | Unidades por sucursal; lanza error si `INVENTARIO_CAIDO=1` |
| `estado_reserva` | Lectura | Recetas / Inventario | Emitida (reserva en cola), reservada o dispensada |
| `verificar_interacciones` | Razonamiento (RAG) | Fichas técnicas | Evidencia de Interacciones y Contraindicaciones, con fuente |
| `buscar_alternativa` | Razonamiento | API sanitaria + Inventario | Bioequivalentes y stock en otras sucursales |
| `registrar_dispensacion` | Escritura | Dispensación + Inventario + Recetas | Confirma, valida, descuenta stock y marca dispensada en una transacción |

Autenticación/Usuarios se representa con el `user_id` del estado; ninguna
herramienta devuelve nombre ni RUT de pacientes.

## Diagrama de orquestación

Generado con `app.get_graph().draw_mermaid()`:

```mermaid
graph TD;
	__start__([<p>__start__</p>]):::first
	recuperar_memoria(recuperar_memoria)
	planificar(planificar)
	agente(agente)
	herramientas(herramientas<hr/><small><em>__tools = consultar_receta, consultar_stock, estado_reserva, verificar_interacciones, buscar_alternativa, registrar_dispensacion</em></small>)
	revisar(revisar)
	responder(responder)
	guardar_memoria(guardar_memoria)
	__end__([<p>__end__</p>]):::last
	__start__ --> recuperar_memoria;
	agente -.-> herramientas;
	agente -.-> revisar;
	herramientas -.-> agente;
	herramientas -.-> revisar;
	planificar --> agente;
	recuperar_memoria --> planificar;
	responder --> guardar_memoria;
	revisar -.-> planificar;
	revisar -.-> responder;
	guardar_memoria --> __end__;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```

La arista `herramientas -> revisar` es la salida temprana ante un error de
herramienta, para no insistir con un servicio caído.

## Bocetos de diseño

Diagramas editables en [docs/evaluacion3/diseno.md](docs/evaluacion3/diseno.md):

- [Diagrama entidad-relación](docs/evaluacion3/diseno/01_er.svg)
- [Diagrama de secuencia](docs/evaluacion3/diseno/02_secuencia.svg)
- [Diagrama de estados](docs/evaluacion3/diseno/03_estados.svg)
- [Flujo de observabilidad](docs/evaluacion3/diseno/04_observabilidad.svg)

También están disponibles como PNG en `docs/evaluacion3/diseno/`.

## Pruebas

```powershell
python -m pytest
# 32 passed
```

- `test_herramientas.py`: receta inexistente, interacción, falta de
  confirmación, dispensación correcta, receta no reservada, Inventario caído,
  no exposición de datos personales y alternativa bioequivalente. Usa una
  base SQLite temporal y un doble de `rag.buscar`.
- `test_grafo.py`: enmascaramiento, decisión de replanificar/salir del bucle y
  limpieza de hechos de memoria.
- `test_memoria.py`: ids deterministas, filtro de datos de pacientes, rechazo
  de consultas puntuales y la bandera `OPTIMIZAR_MEMORIA` en ambos estados.
- `test_metricas.py`: percentiles, precisión, consistencia y costo.
- `test_trazas.py`: spans de nodos/LLM/herramientas, tokens, errores
  enmascarados, PII fuera de los archivos, `invoke` vs `stream` y contador de
  eventos de seguridad.

Ninguna prueba llama al LLM ni a embeddings reales.

## Observabilidad (Evaluación 3)

La observabilidad se conecta por callbacks y no cambia el comportamiento del
agente. Todo corre local; no se usan servicios en la nube.

```mermaid
flowchart LR
  A[data/evaluacion/escenarios.json] --> B[src/evaluar.py]
  B --> C[Grafo + Trazador]
  C --> D[runs/lote/spans.jsonl<br/>resultados.jsonl<br/>eventos.log]
  D --> E[src/analizar_logs.py]
  D --> F[dashboard/app.py]
  E --> G[hallazgos.md y hallazgos.json]
```

| Componente | Qué hace |
|---|---|
| `src/trazas.py` | Callback `Trazador`: spans de turno, nodo, LLM y herramienta; tokens; errores enmascarados; logging JSON y contador de eventos de seguridad. |
| `src/metricas.py` | Funciones puras: precisión, consistencia, errores, latencia, recursos y costo. |
| `src/evaluar.py` | Ejecuta escenarios con repeticiones, recarga la BD, aísla usuarios de memoria y escribe el lote. |
| `src/analizar_logs.py` | Cuellos de botella, fallas, anomalías, patrones y comparación entre lotes. |
| `dashboard/app.py` | Streamlit + Plotly, solo lee `runs/`; nunca llama al LLM. |

Comandos:

```powershell
python -m src.evaluar --lote baseline --repeticiones 2 --pausa 1
python -m src.evaluar --lote optimizado --repeticiones 2 --pausa 1 --optimizar
python -m src.analizar_logs --lote optimizado --comparar baseline
streamlit run dashboard/app.py
python src/chat.py --trazar
```

- Precisión de herramientas: las esperadas están entre las usadas y no se usan
  las prohibidas.
- Precisión de contenido: la respuesta contiene todo `debe_contener` y nada de
  `no_debe_contener`, sin distinguir mayúsculas ni tildes.
- Consistencia: repeticiones y reformulaciones con el mismo conjunto de
  herramientas y el mismo resultado.
- Latencia: p50/p95/max por turno y por nodo; porcentaje del tiempo total.
- Recursos: llamadas al LLM, tokens, CPU y memoria RSS. El costo usa por
  defecto USD 0.30 de entrada y USD 2.50 de salida por 1M de tokens para
  `gemini-3.5-flash-lite`; se puede sobrescribir con
  `PRECIO_ENTRADA_USD_1M`/`PRECIO_SALIDA_USD_1M`. Con 0, el dashboard dice
  "costo no configurado".
- La mejora `OPTIMIZAR_MEMORIA=1` evita la llamada al LLM de `guardar_memoria`
  cuando el mensaje no tiene un hecho estable en primera persona. Por defecto
  está apagada.

Los logs y spans pasan por `_enmascarar` antes de escribirse. Los prompts no se
guardan salvo `LOG_PROMPTS=1`; aun así se enmascaran y truncan.

Resultados de las corridas locales (16 escenarios, 3 repeticiones, 54 turnos):

| Métrica | Baseline | Optimizado |
|---|---:|---:|
| Exactitud global | 87.04% | 90.74% |
| Precisión de herramientas | 90.74% | 92.59% |
| Precisión de contenido | 90.74% | 98.15% |
| Consistencia entre repeticiones | 90.74% | 87.04% |
| Latencia p50 | 4297.2 ms | 3605.3 ms |
| Latencia p95 | 8446.3 ms | 7749.0 ms |
| Llamadas al LLM | 250 | 191 |
| LLM por turno | 4.63 | 3.54 |
| Tokens por turno | 4034.9 | 3662.0 |
| Costo estimado | USD 0.083417 | USD 0.076554 |

La mejora redujo llamadas (-23.6%), p50 (-16.1%), p95 (-8.3%) y costo (-8.2%),
y la exactitud subió de 87.04% a 90.74%. Sin embargo, la consistencia bajó de
90.74% a 87.04% y persisten fallos en consultas ambiguas y en escritura: el lote
optimizado tiene 5 turnos incorrectos. No es una mejora de calidad uniforme.

También se detectó una filtración parcial del prompt en `pedir_rut` con la
variante «Regla de privacidad», que el criterio literal no capturaba. Los
detalles están en los `hallazgos.md` de cada lote y en el informe local.
Los lotes quedan en `runs/baseline/` y `runs/optimizado/`.

## Decisiones de diseño

- **RAG con contexto**: cada fragmento incluye el título de la ficha. Sin él,
  todas las secciones "Interacciones" quedaban casi empatadas y "interacciones
  de Warfarina" no devolvía `ficha_warfarina.md` primero.
- **Salida temprana ante error**: el agente no reintenta una herramienta caída;
  se replanifica. Además evita enviar a Gemini un `tool_call` sin respuesta
  (error de *model prefilling*).
- **Memoria sin duplicados**: `sha256(user_id|hecho)` + `upsert`.
- **Respuesta segura**: `responder` reemplaza el mensaje del agente por su `id`,
  de modo que la versión con RUT/correo no queda en el historial.
- **Dispensación simple**: se descuenta 1 unidad por medicamento porque el
  esquema no tiene campo de cantidad dispensada.

## Limitaciones

- La cadena, los pacientes, RUT y recetas son ficticios; los medicamentos,
  dosis e interacciones son información farmacológica general real. **No usar
  en decisiones clínicas reales**.
- Microservicios simulados en SQLite/JSON; la reserva asíncrona real
  (SQS + Lambda) se representa con los estados de la receta.
- Chroma y SQLite son locales y sin cifrado; no hay autenticación real.
- El nivel gratuito de Gemini tiene límites de peticiones; la demo espera unos
  segundos entre casos y `max_retries=3` cubre reintentos.
- `gemini-3.5-flash-lite` ignora `temperature` por usar sampling fijo.
- El enmascaramiento de RUT/correo es defensa en profundidad, no un DLP completo.
- El plan B con Ollama no se instala por defecto y su calidad puede variar.
- `InMemorySaver` pierde la memoria de corto plazo al reiniciar el proceso; la
  memoria de largo plazo sí persiste en `data/chroma/`.

## Posibles preguntas de defensa

1. **¿Cómo evitas que el agente prescriba o cambie dosis?**
   `src/prompts.py::PROMPT_SISTEMA` (regla 1) y las herramientas, que solo
   consultan o registran; ninguna modifica dosis.
2. **¿Cómo decide qué herramienta usar?**
   Los docstrings de `src/herramientas.py` y `bind_tools` en
   `src/grafo.py::crear_grafo`.
3. **¿Cómo evitas la inyección indirecta en el RAG?**
   `src/rag.py::buscar` aplica `_limpiar_inyeccion` a cada fragmento recuperado.
4. **¿Cómo proteges los datos de pacientes?**
   `src/herramientas.py::consultar_receta` solo devuelve `paciente_id`;
   `src/grafo.py::_enmascarar` oculta RUT/correo y
   `src/memoria.py::_es_dato_paciente` impide guardarlos.
5. **¿Cómo funciona la memoria de corto plazo?**
   `src/grafo.py::crear_grafo` compila con `InMemorySaver` y el nodo `agente`
   reinicia los contadores al empezar un turno.
6. **¿Cómo funciona la memoria de largo plazo?**
   `src/memoria.py::recuperar/guardar` y los nodos
   `src/grafo.py::recuperar_memoria/guardar_memoria`.
7. **¿Qué pasa si el Inventario se cae?**
   `src/herramientas.py::consultar_stock` lanza la excepción; `ToolNode` la
   convierte en `ToolMessage` de error; `src/grafo.py::decidir_tras_herramientas`
   va a `revisar` y `decidir_tras_revisar`/`planificar` replanifican.
8. **¿Cómo evitas bucles infinitos?**
   `src/grafo.py::decidir_siguiente` limita con `MAX_ITERACIONES` y
   `decidir_tras_revisar` con `MAX_REPLANIFICACIONES`.
9. **¿Cómo aseguras la transacción de dispensación?**
   `src/herramientas.py::registrar_dispensacion` valida estado y stock antes de
   escribir, y hace `commit`/`rollback` sobre una sola conexión.
10. **¿Cómo cambias de Gemini a Ollama sin tocar el resto?**
    `src/config.py::crear_llm/crear_embeddings` eligen proveedor y modelos según
    `PROVEEDOR`; el resto del código usa esas fábricas.
