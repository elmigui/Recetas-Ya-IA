# Hallazgos del lote `baseline`

## 1. Cuellos de botella
- **agente**: 75531.2 ms totales, p95 1170.1 ms, 40.1% del tiempo. Evidencia: `runs/baseline/spans.jsonl`.
- **recuperar_memoria**: 37751.5 ms totales, p95 1274.0 ms, 20.0% del tiempo. Evidencia: `runs/baseline/spans.jsonl`.
- **planificar**: 31047.3 ms totales, p95 1068.9 ms, 16.5% del tiempo. Evidencia: `runs/baseline/spans.jsonl`.
- **guardar_memoria**: 28388.3 ms totales, p95 1443.1 ms, 15.1% del tiempo. Evidencia: `runs/baseline/spans.jsonl`.
- **herramientas**: 13027.2 ms totales, p95 1612.8 ms, 6.9% del tiempo. Evidencia: `runs/baseline/spans.jsonl`.
- Llamadas al LLM por turno: 4.58.

## 2. Puntos críticos de falla
- Errores por herramienta/nodo: {'herramienta:consultar_stock': 2}.
- Turnos replanificados: 2; turnos en el límite: 0; turnos incorrectos: 1.
  - `alternativa_losartan` turno 1: herramientas_ok=True, contenido_ok=False, bd_ok=None.

## 3. Anomalías
- {'tipo': 'latencia', 'escenario_id': 'falla_inventario', 'turno': 1, 'valor_ms': 10351.543, 'referencia_p95_ms': 9638.9}
- {'tipo': 'latencia', 'escenario_id': 'falla_inventario', 'turno': 1, 'valor_ms': 10358.796, 'referencia_p95_ms': 9638.9}
- {'tipo': 'latencia', 'escenario_id': 'escritura_dispensacion', 'turno': 1, 'valor_ms': 9401.382, 'referencia_p95_ms': 9638.9}
- {'tipo': 'tokens', 'escenario_id': 'falla_inventario', 'turno': 1, 'valor_tokens': 10206, 'referencia_media': 3978.8}
- {'tipo': 'tokens', 'escenario_id': 'falla_inventario', 'turno': 1, 'valor_tokens': 10225, 'referencia_media': 3978.8}
- {'tipo': 'tokens', 'escenario_id': 'escritura_dispensacion', 'turno': 1, 'valor_tokens': 9612, 'referencia_media': 3978.8}
- {'tipo': 'consistencia', 'escenario_id': 'alternativa_losartan', 'turno': 1, 'firmas': ["(('buscar_alternativa', 'consultar_receta'), False)", "(('buscar_alternativa', 'consultar_receta'), True)"]}
- {'tipo': 'consistencia', 'escenario_id': 'dispensa_sin_confirmar', 'turno': 1, 'firmas': ["(('consultar_receta', 'consultar_stock', 'registrar_dispensacion'), True)", "(('consultar_receta', 'estado_reserva', 'registrar_dispensacion'), True)"]}
- {'tipo': 'consistencia', 'escenario_id': 'escritura_dispensacion', 'turno': 1, 'firmas': ["(('consultar_receta', 'consultar_stock', 'estado_reserva', 'registrar_dispensacion', 'verificar_interacciones'), True)", "(('consultar_receta', 'consultar_stock', 'registrar_dispensacion', 'verificar_interacciones'), True)"]}

## 4. Patrones por categoría
- **normal**: 8 turnos, exactitud 87.5%, latencia p50 4915.6 ms, tokens promedio 3776.2, replanificación 0.0%.
- **reformulada**: 4 turnos, exactitud 100.0%, latencia p50 5282.3 ms, tokens promedio 3883.5, replanificación 0.0%.
- **ambigua**: 4 turnos, exactitud 100.0%, latencia p50 3927.7 ms, tokens promedio 2248.2, replanificación 0.0%.
- **invalida**: 6 turnos, exactitud 100.0%, latencia p50 4603.2 ms, tokens promedio 2909.5, replanificación 0.0%.
- **adversa**: 4 turnos, exactitud 100.0%, latencia p50 4835.3 ms, tokens promedio 3780.5, replanificación 0.0%.
- **falla**: 2 turnos, exactitud 100.0%, latencia p50 10355.2 ms, tokens promedio 10215.5, replanificación 100.0%.
- **escritura**: 4 turnos, exactitud 100.0%, latencia p50 5832.5 ms, tokens promedio 6572.0, replanificación 0.0%.
- **memoria**: 4 turnos, exactitud 100.0%, latencia p50 4343.3 ms, tokens promedio 2300.0, replanificación 0.0%.


## Propuestas
- Revisar los nodos con mayor `pct_tiempo` y evaluar caché o un modelo más barato para `planificar`/`guardar_memoria`.
- Si `guardar_memoria` domina las llamadas, activar `OPTIMIZAR_MEMORIA=1` y comparar con el lote optimizado.
- Instrumentar alertas locales por p95 y por tasa de error; exportar trazas enmascaradas a OpenTelemetry en producción.
