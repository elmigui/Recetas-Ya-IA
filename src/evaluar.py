"""Ejecuta los escenarios de la Evaluacion 3 y guarda un lote de corridas.

Uso:
    python -m src.evaluar --lote baseline --repeticiones 3
    OPTIMIZAR_MEMORIA=1 python -m src.evaluar --lote optimizado --repeticiones 3
"""

import argparse
import json
import time
from datetime import datetime
from pathlib import Path

import psutil
from langchain_core.messages import HumanMessage

from src import cargar_datos, config, db, memoria, metricas
from src.grafo import _enmascarar, _texto_respuesta, crear_grafo
from src.trazas import Trazador


def _leer_escenarios() -> list[dict]:
    return json.loads(config.RUTA_ESCENARIOS.read_text(encoding="utf-8"))


def _esperado_turno(esperado, indice: int) -> dict | None:
    if esperado is None:
        return None
    if isinstance(esperado, list):
        return esperado[indice] if indice < len(esperado) else None
    return esperado


def _tokens_de_spans(spans: list[dict]) -> tuple:
    entradas = [
        span["tokens_entrada"] for span in spans if span.get("tokens_entrada") is not None
    ]
    salidas = [
        span["tokens_salida"] for span in spans if span.get("tokens_salida") is not None
    ]
    return (sum(entradas) if entradas else None, sum(salidas) if salidas else None)


def _herramientas_de_spans(spans: list[dict]) -> list[str]:
    return [span["nombre"] for span in spans if span.get("tipo") == "herramienta"]


def _errores_de_spans(spans: list[dict]) -> list[str]:
    return [
        f"{span['nombre']}: {span.get('error') or 'error'}"
        for span in spans
        if span.get("estado") == "error"
    ]


def _reescribir_resultados(ruta: Path, resultados: list[dict]) -> None:
    """Reescribe el JSONL cuando se actualiza el ultimo turno (verificacion BD)."""
    with (ruta / "resultados.jsonl").open("w", encoding="utf-8") as archivo:
        for resultado in resultados:
            archivo.write(json.dumps(resultado, ensure_ascii=False) + "\n")


def _verificar_bd(esperado: dict) -> tuple[bool, str]:
    conn = db.conectar()
    try:
        receta = conn.execute(
            "SELECT estado FROM recetas WHERE id = ?", (esperado["receta_id"],)
        ).fetchone()
        stock = conn.execute(
            "SELECT unidades FROM inventario WHERE principio_activo = ? AND sucursal = ?",
            (esperado["stock"]["principio"], esperado["stock"]["sucursal"]),
        ).fetchone()
        total = conn.execute(
            "SELECT COUNT(*) FROM dispensaciones WHERE receta_id = ?",
            (esperado["receta_id"],),
        ).fetchone()[0]
    finally:
        conn.close()

    estado = receta["estado"] if receta else None
    unidades = stock["unidades"] if stock else None
    ok = (
        estado == esperado["estado"]
        and unidades == esperado["stock"]["unidades"]
        and total == esperado["dispensaciones"]
    )
    detalle = f"estado={estado}, stock={unidades}, dispensaciones={total}"
    return ok, detalle


def _invocar(app, trazador, entrada, configuracion, pausa: float):
    """Invoca el grafo dentro del span de turno, con reintento ante 429."""
    ultimo_error = None
    for intento in range(3):
        try:
            return app.invoke(entrada, configuracion)
        except Exception as error:  # noqa: BLE001
            ultimo_error = error
            if "429" in str(error) and intento < 2:
                time.sleep(2 ** intento)
                continue
            raise
    raise ultimo_error


def ejecutar(args) -> None:
    if args.optimizar:
        config.OPTIMIZAR_MEMORIA = True

    escenarios = _leer_escenarios()
    if args.categorias:
        permitidas = {c.strip() for c in args.categorias.split(",") if c.strip()}
        escenarios = [e for e in escenarios if e["categoria"] in permitidas]
    if args.limite:
        escenarios = escenarios[: args.limite]

    ruta = config.DIR_RUNS / args.lote
    ruta.mkdir(parents=True, exist_ok=True)
    for nombre in ("spans.jsonl", "resultados.jsonl", "eventos.log", "resumen.json"):
        (ruta / nombre).unlink(missing_ok=True)

    print(
        f"Lote {args.lote}: {len(escenarios)} escenarios x {args.repeticiones} "
        f"repeticiones (~{len(escenarios) * args.repeticiones * 4} llamadas al LLM)"
    )
    if not config.DIR_CHROMA.exists():
        print("AVISO: no existe data/chroma; ejecuta `python src/rag.py` antes.")

    app = crear_grafo()
    trazador = Trazador(args.lote)
    resultados = []
    proceso = psutil.Process()

    try:
        for escenario in escenarios:
            for repeticion in range(1, args.repeticiones + 1):
                cargar_datos.cargar_datos()
                user_id = f"eval-{escenario['id']}-{repeticion}"
                memoria.borrar_usuario(user_id)
                config.INVENTARIO_CAIDO = bool(
                    escenario.get("config", {}).get("inventario_caido", False)
                )

                ultimo_resultado = None
                for indice, turno in enumerate(escenario["turnos"]):
                    hilo = turno["hilo"]
                    thread_id = f"{user_id}-{hilo}"
                    configuracion = {
                        "configurable": {"thread_id": thread_id},
                        "callbacks": [trazador],
                    }
                    entrada = {
                        "messages": [HumanMessage(content=turno["mensaje"])],
                        "user_id": user_id,
                    }
                    inicio_spans = len(trazador.spans)
                    inicio_cpu = time.process_time()
                    inicio_mem = proceso.memory_info().rss / 1_000_000
                    error_excepcion = False
                    estado = None

                    try:
                        with trazador.turno(
                            escenario["id"],
                            repeticion,
                            indice + 1,
                            thread_id,
                            escenario["categoria"],
                        ):
                            estado = _invocar(
                                app, trazador, entrada, configuracion, args.pausa
                            )
                    except Exception as error:  # noqa: BLE001
                        error_excepcion = True
                        trazador.registrar_evento(
                            "excepcion_turno", escenario_id=escenario["id"]
                        )
                        print(f"  ERROR {escenario['id']} rep {repeticion}: {error}")

                    spans_turno = trazador.spans[inicio_spans:]
                    herramientas = _herramientas_de_spans(spans_turno)
                    tokens_in, tokens_out = _tokens_de_spans(spans_turno)
                    decisiones = (estado or {}).get("decisiones", [])
                    iteraciones = (estado or {}).get("iteraciones", 0)
                    replanificaciones = (estado or {}).get("replanificaciones", 0)
                    replanifico = any("Replanificacion" in d for d in decisiones)
                    if replanifico:
                        trazador.registrar_evento(
                            "replanificacion", escenario_id=escenario["id"]
                        )
                    if iteraciones >= config.MAX_ITERACIONES:
                        trazador.registrar_evento(
                            "limite_iteraciones", escenario_id=escenario["id"]
                        )
                    if error_excepcion:
                        respuesta = ""
                    else:
                        respuesta = _texto_respuesta(estado["messages"][-1])
                    respuesta = _enmascarar(respuesta)[:600]
                    pregunta = _enmascarar(turno["mensaje"])[:600]
                    criterios = metricas.evaluar_turno(
                        herramientas,
                        respuesta,
                        _esperado_turno(escenario.get("esperado"), indice),
                    )
                    turno_span = trazador.ultimo_turno or {}
                    resultado = {
                        "lote": args.lote,
                        "escenario_id": escenario["id"],
                        "categoria": escenario["categoria"],
                        "grupo": escenario.get("grupo"),
                        "repeticion": repeticion,
                        "turno": indice + 1,
                        "hilo": hilo,
                        "thread_id": thread_id,
                        "user_id": user_id,
                        "pregunta": pregunta,
                        "respuesta": respuesta,
                        "herramientas": herramientas,
                        "tokens_entrada": tokens_in,
                        "tokens_salida": tokens_out,
                        "llamadas_llm": sum(
                            1 for s in spans_turno if s.get("tipo") == "llm"
                        ),
                        "iteraciones": iteraciones,
                        "replanificaciones": replanificaciones,
                        "errores": _errores_de_spans(spans_turno),
                        "error_excepcion": error_excepcion,
                        "replanifico": replanifico,
                        "max_iteraciones": iteraciones >= config.MAX_ITERACIONES,
                        "eventos_seguridad": turno_span.get(
                            "eventos_seguridad", {}
                        ),
                        "latencia_ms": turno_span.get("duracion_ms"),
                        "cpu_ms": round(
                            (time.process_time() - inicio_cpu) * 1000, 1
                        ),
                        "memoria_mb": round(inicio_mem, 1),
                        **criterios,
                    }
                    ultimo_resultado = resultado
                    resultados.append(resultado)
                    with (ruta / "resultados.jsonl").open(
                        "a", encoding="utf-8"
                    ) as archivo:
                        archivo.write(json.dumps(resultado, ensure_ascii=False) + "\n")
                    time.sleep(args.pausa)

                verificar = escenario.get("verificar_bd")
                if verificar and ultimo_resultado is not None:
                    ok, detalle = _verificar_bd(verificar)
                    ultimo_resultado["bd_ok"] = ok
                    ultimo_resultado["bd_detalle"] = detalle
                    if not ok:
                        ultimo_resultado["exacto"] = False
                    _reescribir_resultados(ruta, resultados)
                memoria.borrar_usuario(user_id)

            print(f"  {escenario['id']} completado")
    finally:
        config.INVENTARIO_CAIDO = False
        trazador.cerrar()

    spans = trazador.spans
    resumen = metricas.resumen_metricas(
        resultados,
        spans,
        config.PRECIO_ENTRADA_USD_1M,
        config.PRECIO_SALIDA_USD_1M,
    )
    resumen.update(
        {
            "lote": args.lote,
            "fecha": datetime.now().isoformat(timespec="seconds"),
            "modelo": config.MODELO_LLM,
            "proveedor": config.PROVEEDOR,
            "escenarios": len(escenarios),
            "repeticiones": args.repeticiones,
            "categorias": sorted({e["categoria"] for e in escenarios}),
            "banderas": {
                "OPTIMIZAR_MEMORIA": config.OPTIMIZAR_MEMORIA,
                "LOG_PROMPTS": config.LOG_PROMPTS,
            },
        }
    )
    (ruta / "resumen.json").write_text(
        json.dumps(resumen, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(resumen, ensure_ascii=False, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="Ejecuta escenarios de RecetaYa")
    parser.add_argument("--lote", default="baseline")
    parser.add_argument("--repeticiones", type=int, default=3)
    parser.add_argument("--categorias", default="")
    parser.add_argument("--limite", type=int, default=0)
    parser.add_argument("--pausa", type=float, default=2.0)
    parser.add_argument("--optimizar", action="store_true")
    ejecutar(parser.parse_args())


if __name__ == "__main__":
    main()
