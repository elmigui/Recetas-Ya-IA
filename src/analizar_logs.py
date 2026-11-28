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
                }
                for t in incorrectos
            ],
        },
        "anomalias": anomalias,
        "patrones": categorias,
        "comparacion": comparacion,
    }


def _markdown(datos: dict) -> str:
    lineas = [f"# Hallazgos del lote `{datos['lote']}`", ""]
    lineas.append("## 1. Cuellos de botella")
    for nodo in datos["cuellos_de_botella"]["nodos"][:5]:
        lineas.append(
            f"- **{nodo['nodo']}**: {nodo['total_ms']} ms totales, "
            f"p95 {nodo['p95_ms']} ms, {nodo['pct_tiempo']}% del tiempo. "
            f"Evidencia: `runs/{datos['lote']}/spans.jsonl`."
        )
    lineas.append(
        f"- Llamadas al LLM por turno: "
        f"{datos['cuellos_de_botella']['llamadas_llm_promedio']}."
    )
    lineas.append("")
    lineas.append("## 2. Puntos críticos de falla")
    lineas.append(
        f"- Errores por herramienta/nodo: "
        f"{datos['fallas']['errores_por_tipo'] or 'sin errores registrados'}."
    )
    lineas.append(
        f"- Turnos replanificados: {datos['fallas']['turnos_con_replanificacion']}; "
        f"turnos en el límite: {datos['fallas']['turnos_en_limite']}; "
        f"turnos incorrectos: {datos['fallas']['turnos_incorrectos']}."
    )
    for incorrecto in datos["fallas"]["detalle_incorrectos"][:8]:
        lineas.append(
            f"  - `{incorrecto['escenario_id']}` turno {incorrecto['turno']}: "
            f"herramientas_ok={incorrecto['herramientas_ok']}, "
            f"contenido_ok={incorrecto['contenido_ok']}, bd_ok={incorrecto['bd_ok']}."
        )
    lineas.append("")
    lineas.append("## 3. Anomalías")
    if datos["anomalias"]:
        for anomalia in datos["anomalias"][:10]:
            lineas.append(f"- {anomalia}")
    else:
        lineas.append("- No se detectaron anomalías con la regla p95/media+2σ.")
    lineas.append("")
    lineas.append("## 4. Patrones por categoría")
    for categoria, patron in datos["patrones"].items():
        lineas.append(
            f"- **{categoria}**: {patron['turnos']} turnos, exactitud "
            f"{patron['exactitud']}%, latencia p50 {patron['latencia_p50_ms']} ms, "
            f"tokens promedio {patron['tokens_promedio']}, "
            f"replanificación {patron['pct_replanificacion']}%."
        )
    lineas.append("")
    if datos["comparacion"]:
        lineas.append("## 5. Comparación entre lotes")
        for clave, valor in datos["comparacion"].items():
            lineas.append(
                f"- **{clave}**: actual {valor['actual']} vs "
                f"{valor['comparado']} (delta {valor['delta']})."
            )
    lineas.append("")
    lineas.append("## Propuestas")
    lineas.append(
        "- Revisar los nodos con mayor `pct_tiempo` y evaluar caché o un modelo "
        "más barato para `planificar`/`guardar_memoria`."
    )
    lineas.append(
        "- Si `guardar_memoria` domina las llamadas, activar `OPTIMIZAR_MEMORIA=1` "
        "y comparar con el lote optimizado."
    )
    lineas.append(
        "- Instrumentar alertas locales por p95 y por tasa de error; exportar "
        "trazas enmascaradas a OpenTelemetry en producción."
    )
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
