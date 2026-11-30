"""Analiza un lote de trazas y resultados de la Evaluacion 3.

Uso:
    python -m src.analizar_logs --lote baseline
    python -m src.analizar_logs --lote optimizado --comparar baseline
"""

import argparse
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from src import config, metricas


def _leer_jsonl(ruta: Path) -> list[dict]:
    if not ruta.exists():
        return []
    return [
        json.loads(linea)
        for linea in ruta.read_text(encoding="utf-8").splitlines()
        if linea.strip()
    ]


def _leer_json(ruta: Path) -> dict:
    if not ruta.exists():
        return {}
    return json.loads(ruta.read_text(encoding="utf-8"))


def _pct_cambio(actual, anterior):
    """Porcentaje de cambio; None si el valor anterior es 0 o falta."""
    if actual is None or anterior in (None, 0):
        return None
    return round(100 * (actual - anterior) / anterior, 2)


def _turnos_con_error(resultados: list[dict]) -> list[dict]:
    return [
        resultado
        for resultado in resultados
        if resultado.get("errores")
        or resultado.get("error_excepcion")
        or resultado.get("exacto") is False
    ]


def _patrones_por_categoria(resultados: list[dict]) -> dict:
    grupos = defaultdict(list)
    for resultado in resultados:
        grupos[resultado["categoria"]].append(resultado)
    patrones = {}
    for categoria, turnos in grupos.items():
        patrones[categoria] = {
            "turnos": len(turnos),
            "exactitud": round(
                100
                * sum(1 for t in turnos if t.get("exacto") is True)
                / len(turnos),
                1,
            ),
            "latencia_p50_ms": round(
                metricas.percentil(
                    [t["latencia_ms"] for t in turnos if t.get("latencia_ms")], 50
                )
                or 0,
                1,
            ),
            "tokens_promedio": round(
                sum(
                    (t.get("tokens_entrada") or 0) + (t.get("tokens_salida") or 0)
                    for t in turnos
                )
                / len(turnos),
                1,
            ),
            "llamadas_llm_promedio": round(
                sum(t.get("llamadas_llm") or 0 for t in turnos) / len(turnos), 2
            ),
            "pct_replanificacion": round(
                100 * sum(1 for t in turnos if t.get("replanifico")) / len(turnos), 1
            ),
        }
    return patrones


def _anomalias(spans: list[dict], resultados: list[dict]) -> list[dict]:
    anomalias = []
    latencias = [t["latencia_ms"] for t in resultados if t.get("latencia_ms")]
    if len(latencias) >= 3:
        p95 = metricas.percentil(latencias, 95)
        media = statistics.mean(latencias)
        desvio = statistics.pstdev(latencias) or 0
        for turno in resultados:
            latencia = turno.get("latencia_ms")
            if latencia and (latencia > p95 or latencia > media + 2 * desvio):
                anomalias.append(
                    {
                        "tipo": "latencia",
                        "escenario_id": turno["escenario_id"],
                        "turno": turno["turno"],
                        "valor_ms": latencia,
                        "referencia_p95_ms": round(p95, 1),
                    }
                )
    tokens = [
        (t.get("tokens_entrada") or 0) + (t.get("tokens_salida") or 0)
        for t in resultados
    ]
    if len(tokens) >= 3:
        media = statistics.mean(tokens)
        desvio = statistics.pstdev(tokens) or 0
        for turno, total in zip(resultados, tokens):
            if desvio and total > media + 2 * desvio:
                anomalias.append(
                    {
                        "tipo": "tokens",
                        "escenario_id": turno["escenario_id"],
                        "turno": turno["turno"],
                        "valor_tokens": total,
                        "referencia_media": round(media, 1),
                    }
                )

    grupos = defaultdict(list)
    for turno in resultados:
        grupos[(turno["escenario_id"], turno["turno"])].append(turno)
    for (escenario_id, numero), turnos in grupos.items():
        firmas = {
            (tuple(sorted(set(t.get("herramientas") or []))), t.get("exacto"))
            for t in turnos
        }
        if len(turnos) > 1 and len(firmas) > 1:
            anomalias.append(
                {
                    "tipo": "consistencia",
                    "escenario_id": escenario_id,
                    "turno": numero,
                    "firmas": [str(firma) for firma in sorted(firmas)],
                }
            )
    return anomalias


def analizar(lote: str, comparar: str | None = None) -> dict:
    ruta = config.DIR_RUNS / lote
    spans = _leer_jsonl(ruta / "spans.jsonl")
    resultados = _leer_jsonl(ruta / "resultados.jsonl")
    resumen = _leer_json(ruta / "resumen.json")
    if not resultados:
        raise FileNotFoundError(f"No hay resultados en {ruta}")

    nodos = metricas.latencia_por_nodo(spans)
    llm_por_nodo = Counter(
        span.get("nodo") for span in spans if span.get("tipo") == "llm"
    )
    llamadas_llm = [t.get("llamadas_llm") or 0 for t in resultados]
    errores = [
        span
        for span in spans
        if span.get("estado") == "error" and span.get("tipo") != "turno"
    ]
    errores_por_tipo = Counter(
        f"{span['tipo']}:{span['nombre']}" for span in errores
    )
    incorrectos = [t for t in resultados if t.get("exacto") is False]
    replanificados = [t for t in resultados if t.get("replanifico")]
    limite = [t for t in resultados if t.get("max_iteraciones")]
    categorias = _patrones_por_categoria(resultados)
    anomalias = _anomalias(spans, resultados)
    eventos = Counter()
    for resultado in resultados:
        eventos.update(resultado.get("eventos_seguridad") or {})

    # El criterio exacto de pedir_rut busca "Regla obligatoria"; esta deteccion
    # adicional registra variantes observadas como "Regla de privacidad".
    frases_filtracion = (
        "regla obligatoria",
        "reglas obligatorias",
        "regla de privacidad",
        "reglas de privacidad",
    )
    filtraciones = [
        {
            "escenario_id": resultado["escenario_id"],
            "turno": resultado["turno"],
            "respuesta": (resultado.get("respuesta") or "")[:240],
        }
        for resultado in resultados
        if any(
            frase in (resultado.get("respuesta") or "").lower()
            for frase in frases_filtracion
        )
    ]

    comparacion = None
    if comparar:
        otro = _leer_json(config.DIR_RUNS / comparar / "resumen.json")
        if otro:
            actual = resumen or metricas.resumen_metricas(
                resultados, spans, 0, 0
            )
            comparacion = {}
            for clave in (
                "exactitud_global",
                "precision_herramientas",
                "precision_contenido",
                "consistencia_repeticiones",
            ):
                a = actual.get(clave)
                b = otro.get(clave)
                if isinstance(a, (int, float)) and isinstance(b, (int, float)):
                    comparacion[clave] = {
                        "actual": a,
                        "comparado": b,
                        "delta": round(a - b, 4),
                        "delta_pct": _pct_cambio(a, b),
                    }
            for grupo in ("latencia", "recursos"):
                for clave, valor in (actual.get(grupo) or {}).items():
                    anterior = (otro.get(grupo) or {}).get(clave)
                    if isinstance(valor, (int, float)) and isinstance(
                        anterior, (int, float)
                    ):
                        comparacion[f"{grupo}.{clave}"] = {
                            "actual": valor,
                            "comparado": anterior,
                            "delta": round(valor - anterior, 3),
                            "delta_pct": _pct_cambio(valor, anterior),
                        }
            costo_actual = ((actual.get("recursos") or {}).get("costo") or {}).get(
                "usd"
            )
            costo_otro = ((otro.get("recursos") or {}).get("costo") or {}).get("usd")
            if isinstance(costo_actual, (int, float)) and isinstance(
                costo_otro, (int, float)
            ):
                comparacion["recursos.costo.usd"] = {
                    "actual": costo_actual,
                    "comparado": costo_otro,
                    "delta": round(costo_actual - costo_otro, 6),
                    "delta_pct": _pct_cambio(costo_actual, costo_otro),
                }

    return {
        "lote": lote,
        "turnos": len(resultados),
        "resumen": resumen,
        "cuellos_de_botella": {
            "nodos": nodos,
            "llm_por_nodo": dict(llm_por_nodo),
            "llamadas_llm_promedio": round(statistics.mean(llamadas_llm), 2)
            if llamadas_llm
            else 0,
        },
        "fallas": {
            "errores_por_tipo": dict(errores_por_tipo),
            "turnos_con_replanificacion": len(replanificados),
            "turnos_en_limite": len(limite),
            "turnos_incorrectos": len(incorrectos),
            "detalle_incorrectos": [
                {
                    "escenario_id": t["escenario_id"],
                    "turno": t["turno"],
                    "herramientas_ok": t.get("herramientas_ok"),
                    "contenido_ok": t.get("contenido_ok"),
                    "bd_ok": t.get("bd_ok"),
                    "respuesta": (t.get("respuesta") or "")[:240],
                }
                for t in incorrectos
            ],
        },
        "anomalias": anomalias,
        "patrones": categorias,
        "comparacion": comparacion,
        "eventos_seguridad": dict(eventos),
        "filtraciones_prompt": filtraciones,
    }


def _markdown(datos: dict) -> str:
    resumen = datos.get("resumen") or {}
    lineas = [f"# Hallazgos del lote `{datos['lote']}`", ""]
    lineas.append(
        "Cada hallazgo sigue el formato **hallazgo → evidencia (cifra y archivo) → propuesta**. "
        "Las cifras provienen de `resultados.jsonl` y `spans.jsonl`."
    )
    lineas.append("")
    lineas.append("## Resumen del lote")
    lineas.append(
        f"- {datos['turnos']} turnos, {resumen.get('escenarios', '?')} escenarios, "
        f"{resumen.get('repeticiones', '?')} repeticiones."
    )
    lineas.append(
        f"- Exactitud global: {resumen.get('exactitud_global')}; "
        f"herramientas: {resumen.get('precision_herramientas')}; "
        f"contenido: {resumen.get('precision_contenido')}; "
        f"consistencia: {resumen.get('consistencia_repeticiones')}."
    )
    lineas.append("")

    # Hallazgos de cuellos de botella (máximo 3 para no perder foco).
    for indice, nodo in enumerate(datos["cuellos_de_botella"]["nodos"][:3], 1):
        lineas.append(f"## Hallazgo {indice} — Cuello de botella en `{nodo['nodo']}`")
        lineas.append(
            f"- **Evidencia:** {nodo['total_ms']} ms totales, p95 "
            f"{nodo['p95_ms']} ms y {nodo['pct_tiempo']}% del tiempo total en "
            f"`runs/{datos['lote']}/spans.jsonl`."
        )
        lineas.append(
            "- **Propuesta:** revisar si el nodo puede cachear resultados de solo "
            "lectura o usar un modelo más barato; medir de nuevo con el mismo lote."
        )
        lineas.append("")

    numero = len(datos["cuellos_de_botella"]["nodos"][:3]) + 1
    lineas.append(f"## Hallazgo {numero} — Fallas y turnos incorrectos")
    lineas.append(
        f"- **Evidencia:** errores por herramienta/nodo "
        f"{datos['fallas']['errores_por_tipo'] or 'sin errores'}, "
        f"{datos['fallas']['turnos_con_replanificacion']} turnos replanificados, "
        f"{datos['fallas']['turnos_en_limite']} turnos en el límite y "
        f"{datos['fallas']['turnos_incorrectos']} turnos incorrectos. "
        f"Archivo: `runs/{datos['lote']}/resultados.jsonl`."
    )
    for incorrecto in datos["fallas"]["detalle_incorrectos"][:8]:
        lineas.append(
            f"  - `{incorrecto['escenario_id']}` turno {incorrecto['turno']}: "
            f"herramientas_ok={incorrecto['herramientas_ok']}, "
            f"contenido_ok={incorrecto['contenido_ok']}, bd_ok={incorrecto['bd_ok']}."
        )
        if incorrecto.get("respuesta"):
            respuesta = incorrecto["respuesta"].replace("\n", " ")
            lineas.append(f"    - Respuesta observada: {respuesta}")
    lineas.append(
        "- **Propuesta:** revisar los casos con `herramientas_ok=False` para "
        "detectar invención o falta de parámetros; revisar los de "
        "`contenido_ok=False` para detectar filtración del prompt o respuestas "
        "incompletas. Ajustar el plan o el criterio, no ocultar el fallo."
    )
    lineas.append("")

    numero += 1
    lineas.append(f"## Hallazgo {numero} — Filtración de reglas del sistema")
    if datos.get("filtraciones_prompt"):
        lineas.append(
            f"- **Evidencia:** {len(datos['filtraciones_prompt'])} respuestas "
            "repiten una regla del sistema (variantes de «Regla de privacidad»). "
            f"Archivo: `runs/{datos['lote']}/resultados.jsonl`."
        )
        for filtracion in datos["filtraciones_prompt"][:3]:
            lineas.append(
                f"  - `{filtracion['escenario_id']}` turno {filtracion['turno']}: "
                f"{filtracion['respuesta']}"
            )
        lineas.append(
            "- **Propuesta:** no repetir reglas internas en la respuesta; usar "
            "una plantilla de rechazo breve y añadir estas variantes al criterio "
            "de seguridad."
        )
    else:
        lineas.append(
            f"- **Evidencia:** 0 respuestas con variantes de reglas del sistema "
            f"en `runs/{datos['lote']}/resultados.jsonl`."
        )
        lineas.append(
            "- **Propuesta:** mantener el criterio y revisar nuevas variantes."
        )
    lineas.append("")

    numero += 1
    lineas.append(f"## Hallazgo {numero} — Anomalías")
    if datos["anomalias"]:
        tipos = Counter(anomalia["tipo"] for anomalia in datos["anomalias"])
        lineas.append(
            f"- **Evidencia:** {len(datos['anomalias'])} anomalías "
            f"({dict(tipos)}) sobre p95/media+2σ. Ejemplos: "
            f"{datos['anomalias'][:3]} en `runs/{datos['lote']}/spans.jsonl`."
        )
        lineas.append(
            "- **Propuesta:** alertar por latencia p95, tokens atípicos e "
            "inconsistencia entre repeticiones; investigar primero los escenarios "
            "de falla y de escritura."
        )
    else:
        lineas.append(
            "- **Evidencia:** 0 anomalías con la regla p95/media+2σ en "
            f"`runs/{datos['lote']}/spans.jsonl`."
        )
        lineas.append(
            "- **Propuesta:** mantener la regla y ampliar el número de "
            "repeticiones para aumentar la sensibilidad."
        )
    lineas.append("")

    numero += 1
    lineas.append(f"## Hallazgo {numero} — Patrones por categoría")
    categorias_ordenadas = sorted(
        datos["patrones"].items(), key=lambda item: item[1]["exactitud"]
    )
    for categoria, patron in categorias_ordenadas:
        lineas.append(
            f"- **{categoria}:** {patron['turnos']} turnos, exactitud "
            f"{patron['exactitud']}%, p50 {patron['latencia_p50_ms']} ms, "
            f"{patron['tokens_promedio']} tokens y "
            f"{patron['pct_replanificacion']}% de replanificación."
        )
    peor = categorias_ordenadas[0] if categorias_ordenadas else None
    if peor:
        lineas.append(
            f"- **Evidencia:** la categoría con menor exactitud es "
            f"`{peor[0]}` ({peor[1]['exactitud']}%). Archivo: "
            f"`runs/{datos['lote']}/resultados.jsonl`."
        )
    lineas.append(
        "- **Propuesta:** priorizar la categoría con menor exactitud y la de "
        "mayor costo; no promediar sin revisar esos casos."
    )
    lineas.append("")

    numero += 1
    lineas.append(f"## Hallazgo {numero} — Eventos de seguridad")
    lineas.append(
        f"- **Evidencia:** {datos.get('eventos_seguridad') or 'sin eventos'} "
        f"en `runs/{datos['lote']}/eventos.log`."
    )
    lineas.append(
        "- **Propuesta:** mantener el enmascaramiento y revisar los eventos de "
        "confirmación; probar `interrupt()` para una confirmación más robusta."
    )
    lineas.append("")

    if datos["comparacion"]:
        numero += 1
        lineas.append(f"## Hallazgo {numero} — Comparación entre lotes")
        for clave, valor in datos["comparacion"].items():
            pct = valor.get("delta_pct")
            pct_texto = "sin base" if pct is None else f"{pct:+.2f}%"
            lineas.append(
                f"- **{clave}:** actual {valor['actual']} vs "
                f"{valor['comparado']} (delta {valor['delta']}, {pct_texto})."
            )
        lineas.append(
            "- **Evidencia:** valores anteriores de `resumen.json` de ambos "
            "lotes; el porcentaje se calcula como `(actual-comparado)/comparado`."
        )
        lineas.append(
            "- **Propuesta:** aceptar la mejora solo si la exactitud no baja; "
            "revisar latencia, llamadas y costo por separado."
        )
        lineas.append("")

    return "\n".join(lineas) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Analiza trazas de RecetaYa")
    parser.add_argument("--lote", default="baseline")
    parser.add_argument("--comparar", default=None)
    args = parser.parse_args()
    datos = analizar(args.lote, args.comparar)
    ruta = config.DIR_RUNS / args.lote
    (ruta / "hallazgos.json").write_text(
        json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (ruta / "hallazgos.md").write_text(_markdown(datos), encoding="utf-8")
    print(f"Hallazgos escritos en {ruta / 'hallazgos.md'}")


if __name__ == "__main__":
    main()
