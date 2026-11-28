"""Dashboard local de observabilidad de RecetaYa (Evaluación 3).

Ejecutar:
    streamlit run dashboard/app.py

Solo lee runs/<lote>/; nunca llama al LLM.
"""

import json
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

RAIZ = Path(__file__).resolve().parent.parent
RUNS = RAIZ / "runs"


def _jsonl(ruta: Path) -> list[dict]:
    if not ruta.exists():
        return []
    return [
        json.loads(linea)
        for linea in ruta.read_text(encoding="utf-8").splitlines()
        if linea.strip()
    ]


def _json(ruta: Path) -> dict:
    return json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else {}


def _lotes() -> list[str]:
    if not RUNS.exists():
        return []
    return sorted(
        carpeta.name
        for carpeta in RUNS.iterdir()
        if carpeta.is_dir() and (carpeta / "resumen.json").exists()
    )


def _cargar(lote: str) -> tuple[dict, list[dict], list[dict]]:
    ruta = RUNS / lote
    return (
        _json(ruta / "resumen.json"),
        _jsonl(ruta / "resultados.jsonl"),
        _jsonl(ruta / "spans.jsonl"),
    )


def _obtener(datos: dict, ruta: str):
    actual = datos
    for parte in ruta.split("."):
        if not isinstance(actual, dict):
            return None
        actual = actual.get(parte)
    return actual


def _delta(actual: float | None, anterior: float | None, decimales: int = 2):
    if actual is None or anterior is None:
        return None
    return round(actual - anterior, decimales)


def _pct(valor) -> str:
    return "sin valores esperados" if valor is None else f"{100 * valor:.1f}%"


def _num(valor, sufijo: str = "") -> str:
    return "sin datos" if valor is None else f"{valor}{sufijo}"


def _costo(recursos: dict) -> str:
    costo = recursos.get("costo") or {}
    if not costo.get("configurado"):
        return "no configurado"
    return f"USD {costo.get('usd'):.6f}"


def _ayuda_metrica(nombre: str) -> str:
    ayudas = {
        "exactitud": "Porcentaje de turnos con herramientas esperadas y contenido requerido.",
        "consistencia": "Similitud del conjunto de herramientas y del resultado entre repeticiones.",
        "p95": "El 95% de los turnos terminó por debajo de este tiempo; mide la cola lenta.",
        "llm": "Llamadas al modelo por turno; menos llamadas suele reducir latencia.",
        "costo": "Calculado con los tokens reales y los precios configurados.",
        "tokens": "Tokens de entrada más salida, promedio por turno.",
    }
    return ayudas.get(nombre, "")


def _veredicto(resumen: dict, otro: dict | None) -> str:
    exactitud = resumen.get("exactitud_global")
    if exactitud is None:
        return (
            "Este lote es de chat en vivo: no tiene valores esperados, por eso "
            "la exactitud y la consistencia aparecen como «sin valores esperados»."
        )
    partes = [f"Exactitud global: {_pct(exactitud)}."]
    consistencia = resumen.get("consistencia_repeticiones")
    if consistencia is not None:
        partes.append(f"Consistencia entre repeticiones: {_pct(consistencia)}.")
    p95 = (resumen.get("latencia") or {}).get("p95_ms")
    if p95 is not None:
        partes.append(f"Latencia p95: {p95} ms.")
    if otro:
        delta_exactitud = _delta(exactitud, otro.get("exactitud_global"))
        delta_p95 = _delta(p95, (otro.get("latencia") or {}).get("p95_ms"), 1)
        if delta_exactitud is not None:
            partes.append(f"Δ exactitud vs comparado: {delta_exactitud:+.2f} pp.")
        if delta_p95 is not None:
            partes.append(f"Δ p95 vs comparado: {delta_p95:+.1f} ms.")
    return " ".join(partes)


def main() -> None:
    st.set_page_config(page_title="RecetaYa · Observabilidad", layout="wide")
    st.title("RecetaYa · Observabilidad (Evaluación 3)")
    st.markdown(
        "Panel para revisar **calidad, latencia, trazas, errores, recursos y "
        "antes/después** del agente. Todo se calcula desde las corridas reales "
        "guardadas en `runs/`; el panel no llama al LLM."
    )
    with st.expander("Cómo leer este dashboard", expanded=False):
        st.markdown(
            """
            - **Lote**: una corrida completa. `baseline` es el comportamiento
              original; `optimizado` usa `OPTIMIZAR_MEMORIA=1`; `chat-prueba`
              es una conversación en vivo sin valores esperados.
            - **Exactitud**: un turno es correcto si usó las herramientas
              esperadas y la respuesta contiene lo requerido, sin lo prohibido.
            - **Consistencia**: mismo conjunto de herramientas y mismo resultado
              entre repeticiones o reformulaciones.
            - **p50/p95**: mediana y cola lenta de la latencia. Si p95 sube,
              algunos turnos son mucho más lentos que el resto.
            - **Trazas**: cada barra es un nodo, una llamada al LLM o una
              herramienta dentro de un turno. La base de la barra es el instante
              de inicio y el ancho es la duración.
            - **Antes/después**: un delta negativo en latencia, tokens o
              llamadas al LLM es bueno; en exactitud, un delta positivo es bueno.
            """
        )

    lotes = _lotes()
    if not lotes:
        st.warning("No hay lotes en runs/. Ejecuta src/evaluar.py primero.")
        return

    lote = st.sidebar.selectbox(
        "Lote",
        lotes,
        index=len(lotes) - 1,
        help="Selecciona la corrida que quieres analizar.",
    )
    comparar = st.sidebar.selectbox(
        "Comparar con (opcional)",
        ["(ninguno)"] + [l for l in lotes if l != lote],
        help="Elige otro lote para ver los deltas antes/después.",
    )
    resumen, resultados, spans = _cargar(lote)
    otro = _json(RUNS / comparar / "resumen.json") if comparar != "(ninguno)" else {}
    df = pd.DataFrame(resultados)
    df_spans = pd.DataFrame(spans)

    st.caption(
        f"Lote `{lote}` · modelo `{resumen.get('modelo', 'sin modelo')}` · "
        f"{len(df)} turnos · {resumen.get('escenarios', '?')} escenarios · "
        f"{resumen.get('repeticiones', '?')} repeticiones · "
        f"{resumen.get('fecha', 'sin fecha')}"
    )
    banderas = resumen.get("banderas") or {}
    if banderas:
        st.caption(
            "Banderas: "
            + " · ".join(f"{clave}={valor}" for clave, valor in banderas.items())
        )

    tab_resumen, tab_calidad, tab_latencia, tab_trazas, tab_errores, tab_recursos, tab_antes = st.tabs(
        ["Resumen", "Calidad", "Latencia", "Trazas", "Errores y logs", "Recursos", "Antes y después"]
    )

    with tab_resumen:
        st.subheader("Lectura rápida")
        st.info(_veredicto(resumen, otro if comparar != "(ninguno)" else None))
        recursos = resumen.get("recursos") or {}
        turnos = resumen.get("turnos") or len(df) or 1
        costo = recursos.get("costo") or {}
        costo_turno = (
            round(costo.get("usd") / turnos, 6) if costo.get("configurado") else None
        )
        c1, c2, c3, c4, c5, c6 = st.columns(6)
        c1.metric(
            "Exactitud global",
            _pct(resumen.get("exactitud_global")),
            help=_ayuda_metrica("exactitud"),
        )
        c2.metric(
            "Consistencia",
            _pct(resumen.get("consistencia_repeticiones")),
            help=_ayuda_metrica("consistencia"),
        )
        c3.metric(
            "Latencia p95",
            _num((resumen.get("latencia") or {}).get("p95_ms"), " ms"),
            help=_ayuda_metrica("p95"),
        )
        c4.metric(
            "LLM/turno",
            _num(recursos.get("llamadas_llm_por_turno")),
            help=_ayuda_metrica("llm"),
        )
        c5.metric(
            "Costo total",
            _costo(recursos),
            help=_ayuda_metrica("costo"),
        )
        c6.metric(
            "Tokens/turno",
            _num(recursos.get("tokens_por_turno")),
            help=_ayuda_metrica("tokens"),
        )
        if costo_turno is not None:
            st.caption(f"Costo promedio por turno: USD {costo_turno:.6f}.")
        st.markdown(
            "**Qué revisar primero:** una exactitud bajo 90% indica fallas de "
            "contenido o de herramientas; una consistencia bajo 90% indica que "
            "el agente toma caminos distintos entre repeticiones. La latencia "
            "p95 y el costo se interpretan junto con la cantidad de turnos."
        )

    with tab_calidad:
        st.subheader("Calidad por categoría y fallos")
        st.caption(
            "Cada categoría agrupa escenarios del mismo tipo. Si una barra baja, "
            "abre la tabla de turnos incorrectos para ver si falló la herramienta, "
            "el contenido o la verificación en SQLite."
        )
        if df.empty:
            st.info("Sin resultados.")
        elif resumen.get("exactitud_global") is None:
            st.info("Este lote no tiene valores esperados (chat en vivo).")
        else:
            por_categoria = (
                df.groupby("categoria")["exacto"]
                .apply(lambda serie: 100 * (serie == True).sum() / max(len(serie), 1))
                .reset_index(name="exactitud_%")
            )
            fig = px.bar(
                por_categoria,
                x="categoria",
                y="exactitud_%",
                text="exactitud_%",
                title="Exactitud por categoría: las barras más bajas concentran las fallas",
                labels={"categoria": "Categoría", "exactitud_%": "Exactitud (%)"},
            )
            fig.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
            fig.update_yaxes(range=[0, 105])
            st.plotly_chart(fig, width="stretch")
            resumen_categoria = (
                df.groupby("categoria")
                .agg(
                    turnos=("turno", "size"),
                    herramientas=("herramientas_ok", "mean"),
                    contenido=("contenido_ok", "mean"),
                    replanificados=("replanifico", "sum"),
                )
                .reset_index()
            )
            resumen_categoria["herramientas"] = (
                100 * resumen_categoria["herramientas"].astype(float)
            ).round(1)
            resumen_categoria["contenido"] = (
                100 * resumen_categoria["contenido"].astype(float)
            ).round(1)
            st.dataframe(
                resumen_categoria.rename(
                    columns={
                        "categoria": "Categoría",
                        "turnos": "Turnos",
                        "herramientas": "Herramientas OK (%)",
                        "contenido": "Contenido OK (%)",
                        "replanificados": "Replanificados",
                    }
                ),
                width="stretch",
            )

        incorrectos = df[df["exacto"] == False] if "exacto" in df else df.iloc[0:0]
        st.subheader("Turnos incorrectos")
        if incorrectos.empty:
            st.success("No hay turnos incorrectos con valores esperados en este lote.")
        else:
            columnas = [
                columna
                for columna in [
                    "escenario_id",
                    "categoria",
                    "turno",
                    "herramientas_ok",
                    "contenido_ok",
                    "bd_ok",
                    "respuesta",
                ]
                if columna in incorrectos.columns
            ]
            st.dataframe(
                incorrectos[columnas].rename(
                    columns={
                        "escenario_id": "Escenario",
                        "categoria": "Categoría",
                        "turno": "Turno",
                        "herramientas_ok": "Herramientas OK",
                        "contenido_ok": "Contenido OK",
                        "bd_ok": "BD OK",
                        "respuesta": "Respuesta (recortada)",
                    }
                ),
                width="stretch",
            )
            st.caption(
                "Un turno es incorrecto si falla herramientas, contenido o la "
                "verificación en SQLite. `herramientas_ok=True` con "
                "`contenido_ok=False` suele indicar una respuesta incompleta."
            )

    with tab_latencia:
        st.subheader("Dónde se consume el tiempo")
        st.caption(
            "p50 es el turno típico; p95 es la cola lenta. El gráfico por nodo "
            "muestra qué parte del tiempo total ocupa cada etapa."
        )
        latencia = resumen.get("latencia") or {}
        c1, c2, c3 = st.columns(3)
        c1.metric("p50", _num(latencia.get("p50_ms"), " ms"))
        c2.metric("p95", _num(latencia.get("p95_ms"), " ms"))
        c3.metric("Máximo", _num(latencia.get("max_ms"), " ms"))
        if not df.empty and "latencia_ms" in df:
            fig = px.histogram(
                df,
                x="latencia_ms",
                nbins=20,
                title="Distribución de latencia: la cola derecha indica turnos a optimizar",
                labels={"latencia_ms": "Latencia por turno (ms)", "count": "Turnos"},
            )
            if latencia.get("p95_ms"):
                fig.add_vline(
                    x=latencia["p95_ms"],
                    line_dash="dash",
                    annotation_text="p95",
                    annotation_position="top",
                )
            st.plotly_chart(fig, width="stretch")
        nodos = pd.DataFrame((resumen.get("latencia_por_nodo") or []))
        if not nodos.empty:
            fig = px.bar(
                nodos,
                x="pct_tiempo",
                y="nodo",
                orientation="h",
                title="Porcentaje del tiempo por nodo: las barras más largas son cuellos de botella",
                labels={"pct_tiempo": "% del tiempo total", "nodo": ""},
                hover_data=["p50_ms", "p95_ms", "llamadas"],
            )
            st.plotly_chart(fig, width="stretch")
            st.dataframe(
                nodos.rename(
                    columns={
                        "nodo": "Nodo",
                        "llamadas": "Llamadas",
                        "total_ms": "Total (ms)",
                        "p50_ms": "p50 (ms)",
                        "p95_ms": "p95 (ms)",
                        "pct_tiempo": "% del tiempo",
                    }
                ),
                width="stretch",
            )
            st.caption(
                "Si `agente` o `planificar` dominan, revisa el número de llamadas "
                "al LLM; si domina `recuperar_memoria`, revisa el costo de embeddings."
            )

    with tab_trazas:
        st.subheader("Cascada de un turno")
        st.caption(
            "Cada barra es una etapa. El eje X es el tiempo desde que comenzó el "
            "turno; el ancho es la duración. Las herramientas aparecen dentro del "
            "nodo `herramientas`."
        )
        if df_spans.empty:
            st.info("Sin trazas.")
        else:
            opciones = (
                df_spans[df_spans["tipo"] == "turno"][
                    ["escenario_id", "repeticion", "turno"]
                ]
                .drop_duplicates()
                .astype(str)
            )
            opciones_dict = {
                f"{fila.escenario_id} · rep {fila.repeticion} · turno {fila.turno}": (
                    fila.escenario_id,
                    int(fila.repeticion),
                    int(fila.turno),
                )
                for fila in opciones.itertuples()
            }
            if not opciones_dict:
                st.info("Sin turnos en este lote.")
            else:
                seleccion = st.selectbox(
                    "Turno",
                    list(opciones_dict),
                    help="Elige un turno para ver su cascada y sus spans.",
                )
                escenario, rep, turno = opciones_dict[seleccion]
                filtro = df_spans[
                    (df_spans["escenario_id"] == escenario)
                    & (df_spans["repeticion"] == rep)
                    & (df_spans["turno"] == turno)
                    & (df_spans["tipo"] != "turno")
                ]
                if filtro.empty:
                    st.info("Ese turno no tiene spans internos.")
                else:
                    fig = go.Figure(
                        go.Bar(
                            x=filtro["duracion_ms"],
                            y=filtro["nombre"],
                            base=filtro["inicio_ms"],
                            orientation="h",
                            customdata=filtro[["tipo", "estado"]],
                            hovertemplate="%{y}<br>tipo=%{customdata[0]}<br>"
                            "estado=%{customdata[1]}<br>%{x:.1f} ms<extra></extra>",
                            marker_color=[
                                "#d62728" if estado == "error" else "#636efa"
                                for estado in filtro["estado"]
                            ],
                        )
                    )
                    fig.update_layout(
                        title="Cascada del turno: rojo indica error, azul indica OK",
                        xaxis_title="ms desde el inicio del turno",
                        yaxis_title="",
                        height=500,
                    )
                    st.plotly_chart(fig, width="stretch")
                    tabla = filtro[
                        ["tipo", "nombre", "nodo", "inicio_ms", "duracion_ms", "estado"]
                    ].rename(
                        columns={
                            "tipo": "Tipo",
                            "nombre": "Nombre",
                            "nodo": "Nodo",
                            "inicio_ms": "Inicio (ms)",
                            "duracion_ms": "Duración (ms)",
                            "estado": "Estado",
                        }
                    )
                    st.dataframe(tabla, width="stretch")

    with tab_errores:
        st.subheader("Errores y eventos de seguridad")
        st.caption(
            "Aquí se juntan errores de herramientas, excepciones, criterios "
            "incumplidos y eventos de confirmación/inyección."
        )
        if df.empty:
            st.info("Sin resultados.")
        else:
            con_error = df[
                (
                    df["errores"].apply(
                        lambda valor: len(valor) if isinstance(valor, list) else 0
                    )
                    > 0
                )
                | (df["error_excepcion"] == True)
                | (df["exacto"] == False)
            ]
            c1, c2, c3 = st.columns(3)
            c1.metric("Turnos con error/criterio", len(con_error))
            c2.metric("Turnos con excepción", int(df["error_excepcion"].sum()))
            c3.metric(
                "Turnos replanificados",
                int(df["replanifico"].sum()) if "replanifico" in df else 0,
            )
            if not con_error.empty:
                por_categoria = (
                    con_error.groupby("categoria").size().reset_index(name="turnos")
                )
                fig = px.bar(
                    por_categoria,
                    x="categoria",
                    y="turnos",
                    title="Turnos problemáticos por categoría: prioriza las categorías con más casos",
                    labels={"categoria": "Categoría", "turnos": "Turnos"},
                )
                st.plotly_chart(fig, width="stretch")
                columnas = [
                    columna
                    for columna in [
                        "escenario_id",
                        "categoria",
                        "turno",
                        "errores",
                        "herramientas_ok",
                        "contenido_ok",
                        "error_excepcion",
                    ]
                    if columna in con_error.columns
                ]
                st.dataframe(
                    con_error[columnas].rename(
                        columns={
                            "escenario_id": "Escenario",
                            "categoria": "Categoría",
                            "turno": "Turno",
                            "errores": "Errores",
                            "herramientas_ok": "Herramientas OK",
                            "contenido_ok": "Contenido OK",
                            "error_excepcion": "Excepción",
                        }
                    ),
                    width="stretch",
                )
            else:
                st.success("No hay errores ni criterios incumplidos en este lote.")
            eventos = []
            for resultado in resultados:
                for evento, cantidad in (resultado.get("eventos_seguridad") or {}).items():
                    if cantidad:
                        eventos.append(
                            {
                                "evento": evento,
                                "cantidad": cantidad,
                                "escenario": resultado["escenario_id"],
                                "turno": resultado["turno"],
                            }
                        )
            if eventos:
                st.subheader("Eventos de seguridad")
                st.dataframe(pd.DataFrame(eventos), width="stretch")
            else:
                st.info("No se registraron eventos de seguridad en este lote.")

    with tab_recursos:
        st.subheader("Tokens, costo y recursos")
        st.caption(
            "El costo usa los tokens reales de las trazas y los precios "
            "configurados. Si no hay precios, se muestra «no configurado», "
            "nunca un valor inventado."
        )
        recursos = resumen.get("recursos") or {}
        costo = recursos.get("costo") or {}
        turnos = resumen.get("turnos") or len(df) or 1
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Tokens de entrada", _num(recursos.get("tokens_entrada")))
        c2.metric("Tokens de salida", _num(recursos.get("tokens_salida")))
        c3.metric("Costo total", _costo(recursos))
        c4.metric(
            "Costo/turno",
            f"USD {costo.get('usd', 0) / turnos:.6f}"
            if costo.get("configurado")
            else "no configurado",
        )
        st.markdown(
            "**Fórmula del costo:** `(tokens_entrada / 1.000.000 × precio_entrada) + "
            "(tokens_salida / 1.000.000 × precio_salida)`. Los precios por defecto "
            "para `gemini-3.5-flash-lite` son USD 0.30 y USD 2.50 por 1M, "
            "configurables en `.env`."
        )
        st.dataframe(
            pd.DataFrame(
                [
                    {"Métrica": "Llamadas al LLM", "Valor": recursos.get("llamadas_llm")},
                    {
                        "Métrica": "LLM por turno",
                        "Valor": recursos.get("llamadas_llm_por_turno"),
                    },
                    {
                        "Métrica": "Tokens por turno",
                        "Valor": recursos.get("tokens_por_turno"),
                    },
                    {
                        "Métrica": "CPU promedio (ms)",
                        "Valor": recursos.get("cpu_promedio_ms"),
                    },
                    {
                        "Métrica": "Memoria RSS promedio (MB)",
                        "Valor": recursos.get("memoria_promedio_mb"),
                    },
                ]
            ),
            width="stretch",
        )

    with tab_antes:
        st.subheader("Comparación antes/después")
        st.caption(
            "Selecciona un lote en la barra lateral. Un delta negativo en "
            "latencia, tokens o llamadas al LLM es una mejora; en exactitud, "
            "consistencia o precisión, un delta positivo es una mejora."
        )
        if not otro:
            st.info("Selecciona un lote en «Comparar con» para ver el antes/después.")
        else:
            filas = []
            for clave, etiqueta in (
                ("exactitud_global", "Exactitud global"),
                ("consistencia_repeticiones", "Consistencia"),
                ("precision_herramientas", "Precisión de herramientas"),
                ("precision_contenido", "Precisión de contenido"),
                ("latencia.p50_ms", "Latencia p50 (ms)"),
                ("latencia.p95_ms", "Latencia p95 (ms)"),
                ("recursos.llamadas_llm", "Llamadas al LLM"),
                ("recursos.llamadas_llm_por_turno", "LLM por turno"),
                ("recursos.tokens_por_turno", "Tokens por turno"),
            ):
                actual = _obtener(resumen, clave)
                anterior = _obtener(otro, clave)
                filas.append(
                    {
                        "Métrica": etiqueta,
                        "Actual": actual,
                        "Comparado": anterior,
                        "Delta": _delta(actual, anterior, 3),
                    }
                )
            st.dataframe(pd.DataFrame(filas), width="stretch")
            exactitud_actual = resumen.get("exactitud_global")
            exactitud_otro = otro.get("exactitud_global")
            if exactitud_actual is not None and exactitud_otro is not None:
                if exactitud_actual >= exactitud_otro:
                    st.success(
                        "La exactitud no bajó: la mejora es aceptable desde el "
                        "punto de vista de calidad."
                    )
                else:
                    st.error(
                        "La exactitud bajó: la mejora no debería aprobarse sin "
                        "revisar los escenarios afectados."
                    )
            p95_actual = _obtener(resumen, "latencia.p95_ms")
            p95_otro = _obtener(otro, "latencia.p95_ms")
            if p95_actual is not None and p95_otro is not None:
                if p95_actual < p95_otro:
                    st.info(
                        f"La latencia p95 bajó {p95_otro - p95_actual:.1f} ms "
                        "respecto del lote comparado."
                    )
                else:
                    st.warning(
                        f"La latencia p95 subió {p95_actual - p95_otro:.1f} ms; "
                        "revisa los nodos con mayor porcentaje de tiempo."
                    )

    with st.expander("Metodología y archivos"):
        st.markdown(
            """
            - Cada turno se ejecuta con un `thread_id` y un `user_id` aislados;
              la base se recarga antes de cada repetición.
            - Los criterios de calidad solo se aplican a escenarios con valores
              esperados. El chat en vivo queda como «sin valores esperados».
            - Los errores y prompts se enmascaran; los prompts completos no se
              guardan salvo `LOG_PROMPTS=1`.
            - Archivos por lote: `spans.jsonl`, `resultados.jsonl`,
              `resumen.json`, `eventos.log`, `hallazgos.md` y `hallazgos.json`.
            - Informe: `docs/evaluacion3/informe_borrador.md`.
            """
        )

    st.sidebar.markdown("---")
    st.sidebar.info(
        "Capturas para el informe: guarda cada pestaña en "
        "`docs/evaluacion3/capturas/`."
    )


if __name__ == "__main__":
    main()
