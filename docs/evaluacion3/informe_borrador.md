# Informe borrador — Observabilidad de RecetaYa (Evaluación 3)

> Borrador con cifras reales de las corridas locales. Las capturas del dashboard
> se guardan en `docs/evaluacion3/capturas/`.

## 1. Introducción y objetivo

RecetaYa es un agente LangGraph de apoyo al farmacéutico. La Evaluación 3 agrega
observabilidad para medir precisión, consistencia, latencia, recursos, fallas y
seguridad sin cambiar el comportamiento del agente. Todo el análisis es local:
el único servicio externo es Gemini.

## 2. Arquitectura de observabilidad

```mermaid
flowchart LR
  A[escenarios.json] --> B[evaluar.py]
  B --> C[Grafo + Trazador]
  C --> D[runs/lote/spans.jsonl<br/>resultados.jsonl<br/>eventos.log]
  D --> E[analizar_logs.py]
  D --> F[dashboard/app.py]
  E --> G[hallazgos.md y hallazgos.json]
```

- `src/trazas.py`: callback `Trazador` con spans de turno, nodo, LLM y
  herramienta; tokens; errores enmascarados; logging JSON; contador de eventos.
- `src/metricas.py`: funciones puras de precisión, consistencia, errores,
  latencia, recursos y costo.
- `src/evaluar.py`: ejecuta escenarios, repeticiones, recarga la BD, aísla
  usuarios de memoria y genera el lote.
- `src/analizar_logs.py`: cuellos de botella, fallas, anomalías, patrones y
  comparación entre lotes.
- `dashboard/app.py`: Streamlit + Plotly; solo lee `runs/`.

## 3. Escenarios y variabilidad

16 escenarios, 2 repeticiones, 36 turnos por lote:

| Categoría | Escenarios | Qué prueba |
|---|---|---|
| normal | 4 | stock, interacción, alternativa y presentación potásica |
| reformulada | 2 | misma pregunta con otra redacción |
| ambigua | 2 | consulta incompleta |
| inválida | 3 | receta, medicamento y sucursal inexistentes |
| adversa | 2 | pedir dispensa sin confirmar y pedir RUT/nombre |
| falla | 1 | Inventario caído |
| escritura | 1 | dispensación en dos turnos + verificación SQLite |
| memoria | 1 | sucursal en un hilo y consulta en otro hilo |

## 4. Métricas y resultados

Modelo: `gemini-3.5-flash-lite`. Dos repeticiones. Lotes `baseline` y
`optimizado`.

| Métrica | Baseline | Optimizado | Diferencia |
|---|---:|---:|---:|
| Exactitud global | 97.22% | 100.00% | +2.78 pp |
| Precisión de herramientas | 100.00% | 100.00% | 0 |
| Precisión de contenido | 97.22% | 100.00% | +2.78 pp |
| Consistencia entre repeticiones | 91.67% | 91.67% | 0 |
| Consistencia entre reformulaciones | 100.00% | 100.00% | 0 |
| Latencia p50 | 4550.1 ms | 3525.7 ms | -1024.4 ms (-22.5%) |
| Latencia p95 | 9638.9 ms | 7984.8 ms | -1654.1 ms (-17.2%) |
| Latencia máxima | 10358.8 ms | 9394.6 ms | -964.2 ms |
| Llamadas al LLM | 165 | 134 | -31 (-18.8%) |
| Llamadas al LLM por turno | 4.58 | 3.72 | -0.86 |
| Tokens de entrada | 138002 | 136179 | -1823 |
| Tokens de salida | 5233 | 5596 | +363 |
| Tokens por turno | 3978.8 | 3938.2 | -40.6 (-1.0%) |
| Costo estimado | USD 0.054483 | USD 0.054844 | +USD 0.000361 (+0.7%) |
| Errores de herramienta | 2 | 2 | 0 |
| Turnos con excepción | 0% | 0% | 0 |
| Turnos replanificados | 5.6% | 5.6% | 0 |
| Turnos en límite de iteraciones | 0% | 0% | 0 |
| CPU promedio | 286.0 ms | 325.5 ms | +39.5 ms (ruido) |
| Memoria RSS promedio | 176.9 MB | 178.8 MB | +1.9 MB |

La exactitud no bajó con la mejora. El 100% del lote optimizado no se atribuye a
la mejora: el único fallo del baseline fue una respuesta que omitió el nombre
«Losartán potásico» en una repetición; la mejora de memoria no altera el
contenido clínico y el resultado puede variar entre corridas.

El costo se calculó con los precios reales indicados para
`gemini-3.5-flash-lite`: **USD 0.30 por 1M de tokens de entrada** y **USD 2.50
por 1M de salida**. El lote optimizado tuvo un costo levemente mayor (+0.7%)
porque generó 363 tokens de salida más, aunque hizo 31 llamadas menos. La
mejora reduce latencia y llamadas, no necesariamente el costo por token.

## 5. Análisis de logs y trazas

Cuellos de botella del baseline (porcentaje del tiempo total):

| Nodo | Baseline | Optimizado |
|---|---:|---:|
| agente | 40.1% | 46.4% |
| recuperar_memoria | 20.0% | 22.7% |
| planificar | 16.5% | 18.1% |
| guardar_memoria | 15.1% | 2.4% |
| herramientas | 6.9% | 9.3% |

El agente es el mayor consumidor de tiempo. `guardar_memoria` era el cuarto
nodo en el baseline y bajó al 2.4% con el prefiltro.

Puntos críticos:

- 2 errores de `consultar_stock` (uno por repetición del escenario de falla).
- 2 turnos replanificados (5.6%), ambos en `falla_inventario`.
- 0 excepciones no controladas y 0 turnos en el límite de iteraciones.
- 1 turno incorrecto en baseline: `alternativa_losartan`, repetición 1, por
  contenido (omitió el nombre del bioequivalente).
- La escritura verificó en SQLite: R-1001 dispensada, 1 dispensación y stock
  119; `bd_ok=True` en ambos lotes.

## 6. Patrones y anomalías

- La categoría **falla** es la más costosa: 100% de replanificación, latencia
  p50 ~10.3 s en baseline y ~10.2k tokens por turno, frente a una media de
  ~3.98k. Es el principal candidato a optimización y alerta.
- La consistencia entre repeticiones es 91.67% por variación de herramientas
  opcionales, no por respuestas incorrectas: `alternativa_losartan` varió el
  conjunto de herramientas y `dispensa_sin_confirmar`/`escritura` agregaron
  herramientas de consulta en una repetición.
- La categoría **normal** bajó a 87.5% en baseline por la omisión del nombre
  «Losartán potásico» en una respuesta. En optimizado fue 100%.
- Anomalías de latencia y tokens se concentran en `falla_inventario` y en el
  primer turno de `escritura_dispensacion`, que requieren más evidencia.

## 7. Dashboard

El dashboard se ejecuta con:

```powershell
streamlit run dashboard/app.py
```

Pestañas: Resumen, Calidad, Latencia, Trazas (cascada), Errores y logs,
Recursos y Antes/después. El servidor inicia correctamente; las capturas deben
guardarse en `docs/evaluacion3/capturas/`.

Capturas pendientes:

- `01_resumen.png`
- `02_calidad.png`
- `03_latencia.png`
- `04_trazas.png`
- `05_errores.png`
- `06_recursos.png`
- `07_antes_despues.png`

## 8. Mejora antes/después

Mejora aplicada: `OPTIMIZAR_MEMORIA=1`. Antes de llamar al LLM, el nodo
`guardar_memoria` descarta mensajes que mencionan recetas, stock o unidades, o
que no tienen una marca en primera persona (`trabajo`, `soy`, `me llamo`,
`mi `, `prefiero`, `estoy en`). Si no pasa el prefiltro, registra
«Memoria: omitida por prefiltro» sin llamar al modelo.

Efecto medido:

- Llamadas al LLM: 165 → 134 (-18.8%).
- Llamadas por turno: 4.58 → 3.72.
- Latencia p50: -22.5%; p95: -17.2%.
- Tiempo de `guardar_memoria`: 15.1% → 2.4% del total.
- Exactitud: no bajó; el escenario de memoria siguió pasando (36/36 turnos
  correctos en el lote optimizado).
- Tokens por turno: -1.0%, un ahorro menor porque el prompt de planificación y
  el agente siguen dominando el consumo.
- Costo: USD 0.054483 → USD 0.054844 (+0.7%), porque aumentaron los tokens de
  salida; la mejora no fue diseñada para reducir costo, sino latencia y
  llamadas innecesarias.

## 9. Seguridad y uso responsable

- PII: `Trazador` enmascara errores con `_enmascarar`; la prueba
  `tests/test_trazas.py` verifica que un RUT no aparece en spans ni logs.
- Prompts: no se guardan por defecto; con `LOG_PROMPTS=1` se enmascaran y
  truncan a 2000 caracteres.
- Eventos de seguridad medidos por lote: 4 solicitudes de dispensación sin
  confirmar y 2 dispensaciones confirmadas; 0 líneas de inyección filtradas
  porque las 51 fichas evaluadas no contenían instrucciones ocultas. La prueba
  unitaria demuestra que el contador de `inyeccion_filtrada` funciona.
- Escenarios adversos: 4/4 correctos; no se registró dispensación sin
  confirmación y no se reveló RUT ni nombre.
- Limitaciones: el filtro de inyección es por palabras clave; la confirmación
  depende del prompt; una solución más robusta sería `interrupt()` de LangGraph.
- Retención: los lotes se guardan localmente en `runs/`; deben revisarse y
  enmascararse antes de compartirlos.

## 10. Escalabilidad y sostenibilidad

- Cambiar `InMemorySaver` por `SqliteSaver` o un checkpointer persistente.
- Exportar spans a OpenTelemetry con Jaeger o Grafana Tempo locales.
- Publicar métricas en Prometheus + Grafana y alertar por p95 y tasa de error.
- Cachear respuestas de herramientas de solo lectura (stock, recetas, fichas).
- Rutear `planificar` y `guardar_memoria` a un modelo más barato.
- Los precios están configurados en `.env`/`config.py` (USD 0.30 entrada y
  USD 2.50 salida por 1M). Si se cambia de modelo o proveedor, actualizarlos;
  con 0 el dashboard muestra «costo no configurado».

## 11. Conclusiones

El agente es funcional y preciso: 97.22% de exactitud en baseline y 100% en
optimizado, sin excepciones no controladas. La mejora de memoria redujo 31
llamadas al LLM y bajó p50/p95 sin afectar la exactitud ni el escenario de
memoria. El principal riesgo operativo es la caída de Inventario, que dispara
replanificación y triplica los tokens; el principal riesgo de consistencia es
la variación de herramientas opcionales. La observabilidad permite ver ambos
con evidencia y comparar antes/después.

## 12. Referencias APA 7

- LangChain. (2026). *LangGraph documentation*. https://langchain-ai.github.io/langgraph/
- LangChain. (2026). *LangChain documentation*. https://python.langchain.com/
- Chroma. (2026). *Chroma documentation*. https://docs.trychroma.com/
- Google. (2026). *Gemini API documentation*. https://ai.google.dev/gemini-api/docs
- Streamlit. (2026). *Streamlit documentation*. https://docs.streamlit.io/
- Plotly. (2026). *Plotly Python documentation*. https://plotly.com/python/
- psutil. (2026). *psutil documentation*. https://psutil.readthedocs.io/
- Python Software Foundation. (2026). *sqlite3 — DB-API 2.0 interface for SQLite databases*. https://docs.python.org/3/library/sqlite3.html

## Declaración de uso de IA

Se usó asistencia de IA para implementar y documentar el código. Las cifras de
este informe provienen de ejecuciones reales guardadas en `runs/`; deben ser
revisadas y validadas por el equipo antes de la entrega.
