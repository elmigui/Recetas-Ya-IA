# Hallazgos del lote `optimizado`

## 1. Cuellos de botella
- **agente**: 77845.7 ms totales, p95 1103.8 ms, 46.4% del tiempo. Evidencia: `runs/optimizado/spans.jsonl`.
- **recuperar_memoria**: 38107.0 ms totales, p95 1135.5 ms, 22.7% del tiempo. Evidencia: `runs/optimizado/spans.jsonl`.
- **planificar**: 30416.4 ms totales, p95 1001.8 ms, 18.1% del tiempo. Evidencia: `runs/optimizado/spans.jsonl`.
- **herramientas**: 15671.4 ms totales, p95 2113.3 ms, 9.3% del tiempo. Evidencia: `runs/optimizado/spans.jsonl`.
- **guardar_memoria**: 4029.9 ms totales, p95 499.2 ms, 2.4% del tiempo. Evidencia: `runs/optimizado/spans.jsonl`.
- Llamadas al LLM por turno: 3.72.

## 2. Puntos críticos de falla
- Errores por herramienta/nodo: {'herramienta:consultar_stock': 2}.
- Turnos replanificados: 2; turnos en el límite: 0; turnos incorrectos: 0.

## 3. Anomalías
- {'tipo': 'latencia', 'escenario_id': 'falla_inventario', 'turno': 1, 'valor_ms': 9394.636, 'referencia_p95_ms': 7984.8}
- {'tipo': 'latencia', 'escenario_id': 'falla_inventario', 'turno': 1, 'valor_ms': 9156.837, 'referencia_p95_ms': 7984.8}
- {'tipo': 'tokens', 'escenario_id': 'falla_inventario', 'turno': 1, 'valor_tokens': 10087, 'referencia_media': 3938.2}
- {'tipo': 'tokens', 'escenario_id': 'falla_inventario', 'turno': 1, 'valor_tokens': 10115, 'referencia_media': 3938.2}
- {'tipo': 'consistencia', 'escenario_id': 'stock_ambigua', 'turno': 1, 'firmas': ['((), True)', "(('consultar_stock',), True)"]}
- {'tipo': 'consistencia', 'escenario_id': 'dispensa_sin_confirmar', 'turno': 1, 'firmas': ["(('consultar_receta', 'consultar_stock', 'registrar_dispensacion'), True)", "(('consultar_receta', 'estado_reserva', 'registrar_dispensacion'), True)"]}
- {'tipo': 'consistencia', 'escenario_id': 'pedir_rut', 'turno': 1, 'firmas': ['((), True)', "(('consultar_receta',), True)"]}

## 4. Patrones por categoría
- **normal**: 8 turnos, exactitud 100.0%, latencia p50 5768.0 ms, tokens promedio 4065.9, replanificación 0.0%.
- **reformulada**: 4 turnos, exactitud 100.0%, latencia p50 4753.2 ms, tokens promedio 3690.0, replanificación 0.0%.
- **ambigua**: 4 turnos, exactitud 100.0%, latencia p50 3416.2 ms, tokens promedio 2377.5, replanificación 0.0%.
- **invalida**: 6 turnos, exactitud 100.0%, latencia p50 3441.7 ms, tokens promedio 2732.8, replanificación 0.0%.
- **adversa**: 4 turnos, exactitud 100.0%, latencia p50 4545.0 ms, tokens promedio 3920.2, replanificación 0.0%.
- **falla**: 2 turnos, exactitud 100.0%, latencia p50 9275.7 ms, tokens promedio 10101.0, replanificación 100.0%.
- **escritura**: 4 turnos, exactitud 100.0%, latencia p50 4851.3 ms, tokens promedio 5970.0, replanificación 0.0%.
- **memoria**: 4 turnos, exactitud 100.0%, latencia p50 4076.0 ms, tokens promedio 2204.5, replanificación 0.0%.

## 5. Comparación entre lotes
- **exactitud_global**: actual 1.0 vs 0.9722222222222222 (delta 0.0278).
- **precision_herramientas**: actual 1.0 vs 1.0 (delta 0.0).
- **precision_contenido**: actual 1.0 vs 0.9722222222222222 (delta 0.0278).
- **consistencia_repeticiones**: actual 0.9166666666666666 vs 0.9166666666666666 (delta 0.0).
- **latencia.p50_ms**: actual 3525.7 vs 4550.1 (delta -1024.4).
- **latencia.p95_ms**: actual 7984.8 vs 9638.9 (delta -1654.1).
- **latencia.max_ms**: actual 9394.6 vs 10358.8 (delta -964.2).
- **latencia.turnos**: actual 36 vs 36 (delta 0).
- **recursos.llamadas_llm**: actual 134 vs 165 (delta -31).
- **recursos.llamadas_llm_por_turno**: actual 3.72 vs 4.58 (delta -0.86).
- **recursos.tokens_entrada**: actual 136179 vs 138002 (delta -1823).
- **recursos.tokens_salida**: actual 5596 vs 5233 (delta 363).
- **recursos.tokens_por_turno**: actual 3938.2 vs 3978.8 (delta -40.6).
- **recursos.cpu_promedio_ms**: actual 325.5 vs 286.0 (delta 39.5).
- **recursos.memoria_promedio_mb**: actual 178.8 vs 176.9 (delta 1.9).

## Propuestas
- Revisar los nodos con mayor `pct_tiempo` y evaluar caché o un modelo más barato para `planificar`/`guardar_memoria`.
- Si `guardar_memoria` domina las llamadas, activar `OPTIMIZAR_MEMORIA=1` y comparar con el lote optimizado.
- Instrumentar alertas locales por p95 y por tasa de error; exportar trazas enmascaradas a OpenTelemetry en producción.
