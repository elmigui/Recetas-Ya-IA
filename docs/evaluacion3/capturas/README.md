# Capturas del dashboard

Abrir el dashboard:

```powershell
streamlit run dashboard/app.py
```

Seleccionar el lote `optimizado` y comparar con `baseline`. Guardar aquí:

- `01_resumen.png`
- `02_calidad.png`
- `03_latencia.png`
- `04_trazas.png`
- `05_errores.png`
- `06_recursos.png`
- `07_antes_despues.png`

Las capturas deben mostrar el lote optimizado y, cuando corresponda, el delta
contra baseline. El dashboard solo lee `runs/`; no llama al LLM.
