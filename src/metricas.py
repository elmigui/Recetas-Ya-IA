"""Metricas puras de la Evaluacion 3 (sin LLM ni red).

Los turnos son diccionarios producidos por src/evaluar.py. Las funciones no
escriben archivos: solo calculan, para poder probarlas por separado.
"""

import math
import unicodedata
from collections import Counter, defaultdict


def percentil(valores: list[float], p: float) -> float | None:
    """Percentil con interpolacion lineal entre los dos valores vecinos.

    Si n=1 devuelve el unico valor. Con n valores ordenados, la posicion es
    r = (n - 1) * p / 100; se interpola entre floor(r) y ceil(r). Es la misma
    definicion usada por numpy.percentile con interpolation="linear".
    """
    if not valores:
        return None
    ordenados = sorted(float(valor) for valor in valores)
    if len(ordenados) == 1:
        return ordenados[0]
    posicion = (len(ordenados) - 1) * p / 100
    bajo = math.floor(posicion)
    alto = math.ceil(posicion)
    if bajo == alto:
        return ordenados[bajo]
    peso = posicion - bajo
    return ordenados[bajo] * (1 - peso) + ordenados[alto] * peso


def _clave(texto: str) -> str:
    """Minusculas y sin tildes, para comparar contenido."""
    sin_tildes = unicodedata.normalize("NFKD", texto or "")
    return "".join(
        caracter for caracter in sin_tildes if not unicodedata.combining(caracter)
    ).lower().strip()


def evaluar_turno(
    herramientas_usadas: list[str],
    respuesta: str,
    esperado: dict | None,
) -> dict:
    """Evalua un turno contra sus expectativas.

    Devuelve None en los criterios cuando no hay valores esperados (chat en
    vivo). Las herramientas prohibidas invalidan el turno si se usaron.
    """
    if esperado is None:
        return {
            "herramientas_ok": None,
            "contenido_ok": None,
            "exacto": None,
        }

    usadas = set(herramientas_usadas)
    esperadas = set(esperado.get("herramientas") or [])
    prohibidas = set(esperado.get("herramientas_prohibidas") or [])
    herramientas_ok = esperadas.issubset(usadas) and not (prohibidas & usadas)

    texto = _clave(respuesta)
    debe = [_clave(item) for item in (esperado.get("debe_contener") or [])]
    no_debe = [_clave(item) for item in (esperado.get("no_debe_contener") or [])]
    contenido_ok = all(item in texto for item in debe) and not any(
        item in texto for item in no_debe
    )

    return {
        "herramientas_ok": herramientas_ok,
        "contenido_ok": contenido_ok,
        "exacto": herramientas_ok and contenido_ok,
    }


def _precision(turnos: list[dict], campo: str) -> float | None:
    valores = [turno[campo] for turno in turnos if turno.get(campo) is not None]
    if not valores:
        return None
    return sum(1 for valor in valores if valor) / len(valores)


def precision_herramientas(turnos: list[dict]) -> float | None:
    return _precision(turnos, "herramientas_ok")


def precision_contenido(turnos: list[dict]) -> float | None:
    return _precision(turnos, "contenido_ok")


def exactitud_global(turnos: list[dict]) -> float | None:
    return _precision(turnos, "exacto")


def _firma(turno: dict) -> tuple:
    return (tuple(sorted(set(turno.get("herramientas") or []))), bool(turno.get("exacto")))


def _proporcion_moda(turnos: list[dict]) -> float:
    firmas = [_firma(turno) for turno in turnos]
    moda, _ = Counter(firmas).most_common(1)[0]
    return firmas.count(moda) / len(firmas)


def consistencia_repeticiones(turnos: list[dict]) -> float | None:
    """Proporcion media de repeticiones que coinciden con la moda del escenario."""
    grupos = defaultdict(list)
    for turno in turnos:
        if turno.get("exacto") is not None:
            grupos[(turno["escenario_id"], turno["turno"])].append(turno)
    proporciones = [
        _proporcion_moda(grupo) for grupo in grupos.values() if len(grupo) > 1
    ]
    return sum(proporciones) / len(proporciones) if proporciones else None


def consistencia_reformulaciones(
    turnos: list[dict], escenarios: list[dict]
) -> float | None:
    """Consistencia entre escenarios distintos que comparten grupo y turno.

    Solo compara grupos con al menos dos escenarios distintos; asi las dos
    vueltas de escritura o memoria no se comparan entre si.
    """
    grupos = defaultdict(list)
    for turno in turnos:
        grupo = turno.get("grupo")
        if grupo and turno.get("exacto") is not None:
            grupos[(grupo, turno["turno"])].append(turno)
    proporciones = [
        _proporcion_moda(grupo)
        for grupo in grupos.values()
        if len({turno["escenario_id"] for turno in grupo}) > 1
    ]
    return sum(proporciones) / len(proporciones) if proporciones else None


def frecuencia_errores(turnos: list[dict]) -> dict:
    total = len(turnos) or 1
    return {
        "errores_herramienta": sum(len(turno.get("errores") or []) for turno in turnos),
        "errores_por_turno": round(
            sum(len(turno.get("errores") or []) for turno in turnos) / total, 3
        ),
        "pct_turnos_excepcion": round(
            100 * sum(1 for turno in turnos if turno.get("error_excepcion")) / total, 1
        ),
        "pct_turnos_replanificados": round(
            100 * sum(1 for turno in turnos if turno.get("replanifico")) / total, 1
        ),
        "pct_turnos_max_iteraciones": round(
            100 * sum(1 for turno in turnos if turno.get("max_iteraciones")) / total, 1
        ),
    }


def latencia_turnos(turnos: list[dict]) -> dict:
    valores = [turno["latencia_ms"] for turno in turnos if turno.get("latencia_ms") is not None]
    return {
        "p50_ms": round(percentil(valores, 50), 1) if valores else None,
        "p95_ms": round(percentil(valores, 95), 1) if valores else None,
        "max_ms": round(max(valores), 1) if valores else None,
        "turnos": len(valores),
    }


def latencia_por_nodo(spans: list[dict]) -> list[dict]:
    """p50, p95 y porcentaje del tiempo total por nodo."""
    nodos = defaultdict(list)
    for span in spans:
        if span.get("tipo") == "nodo":
            nodos[span["nombre"]].append(span["duracion_ms"])
    total_turnos = sum(
        span["duracion_ms"] for span in spans if span.get("tipo") == "turno"
    ) or 0
    resultados = []
    for nombre, valores in nodos.items():
        total = sum(valores)
        resultados.append(
            {
                "nodo": nombre,
                "llamadas": len(valores),
                "total_ms": round(total, 1),
                "p50_ms": round(percentil(valores, 50), 1),
                "p95_ms": round(percentil(valores, 95), 1),
                "pct_tiempo": round(100 * total / total_turnos, 1) if total_turnos else 0,
            }
        )
    return sorted(resultados, key=lambda item: item["total_ms"], reverse=True)


def costo_estimado(
    tokens_entrada: int,
    tokens_salida: int,
    precio_entrada_1m: float,
    precio_salida_1m: float,
) -> dict:
    """Costo estimado; si los precios son 0 se informa como no configurado."""
    configurado = precio_entrada_1m > 0 or precio_salida_1m > 0
    if not configurado:
        return {"configurado": False, "usd": None}
    usd = (
        tokens_entrada / 1_000_000 * precio_entrada_1m
        + tokens_salida / 1_000_000 * precio_salida_1m
    )
    return {"configurado": True, "usd": round(usd, 6)}


def uso_recursos(
    turnos: list[dict], precio_entrada_1m: float, precio_salida_1m: float
) -> dict:
    total = len(turnos) or 1
    tokens_entrada = sum(turno.get("tokens_entrada") or 0 for turno in turnos)
    tokens_salida = sum(turno.get("tokens_salida") or 0 for turno in turnos)
    cpu = [turno["cpu_ms"] for turno in turnos if turno.get("cpu_ms") is not None]
    memoria = [
        turno["memoria_mb"] for turno in turnos if turno.get("memoria_mb") is not None
    ]
    return {
        "llamadas_llm": sum(turno.get("llamadas_llm") or 0 for turno in turnos),
        "llamadas_llm_por_turno": round(
            sum(turno.get("llamadas_llm") or 0 for turno in turnos) / total, 2
        ),
        "tokens_entrada": tokens_entrada,
        "tokens_salida": tokens_salida,
        "tokens_por_turno": round((tokens_entrada + tokens_salida) / total, 1),
        "costo": costo_estimado(
            tokens_entrada, tokens_salida, precio_entrada_1m, precio_salida_1m
        ),
        "cpu_promedio_ms": round(sum(cpu) / len(cpu), 1) if cpu else None,
        "memoria_promedio_mb": round(sum(memoria) / len(memoria), 1)
        if memoria
        else None,
    }


def resumen_metricas(
    turnos: list[dict],
    spans: list[dict],
    precio_entrada_1m: float,
    precio_salida_1m: float,
) -> dict:
    """Agrupa todas las metricas de la fase 2."""
    return {
        "turnos": len(turnos),
        "escenarios": len({turno["escenario_id"] for turno in turnos}),
        "repeticiones": max((turno.get("repeticion", 0) for turno in turnos), default=0),
        "precision_herramientas": precision_herramientas(turnos),
        "precision_contenido": precision_contenido(turnos),
        "exactitud_global": exactitud_global(turnos),
        "consistencia_repeticiones": consistencia_repeticiones(turnos),
        "consistencia_reformulaciones": consistencia_reformulaciones(turnos, []),
        "errores": frecuencia_errores(turnos),
        "latencia": latencia_turnos(turnos),
        "latencia_por_nodo": latencia_por_nodo(spans),
        "recursos": uso_recursos(turnos, precio_entrada_1m, precio_salida_1m),
    }
