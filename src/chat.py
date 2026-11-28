"""Chat interactivo con el agente RecetaYa.

Uso:
    python src/chat.py                  # usa la base y el indice existentes
    python src/chat.py --preparar       # recarga datos y reindexa
    python src/chat.py --trazar         # trazas en runs/chat-en-vivo
    python src/chat.py --trazar mi-lote # trazas en runs/mi-lote

Comandos dentro del chat:
    /salir     termina
    /nuevo     abre un hilo nuevo (mantiene la memoria larga)
    /caido     activa o desactiva Inventario caido
    /usuario X cambia el farmaceutico (user_id)
"""

import json
import sys
import uuid
import warnings
from datetime import datetime
from pathlib import Path

# Permite ejecutar `python src/chat.py` desde la raiz del repo.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage  # noqa: E402

from src import cargar_datos, config, db, memoria, metricas, rag  # noqa: E402
from src.grafo import _enmascarar, _texto_respuesta, crear_grafo  # noqa: E402
from src.trazas import Trazador  # noqa: E402


def preparar() -> None:
    """Recarga los datos simulados y reindexa las fichas."""
    cargar_datos.cargar_datos()
    print(f"Fragmentos indexados: {rag.indexar()}")


def nuevo_hilo() -> str:
    """Genera un thread_id unico para una conversacion nueva."""
    return f"chat-{uuid.uuid4().hex[:8]}"


def _lote_trazar() -> str | None:
    """Devuelve el nombre del lote si se paso --trazar."""
    if "--trazar" not in sys.argv:
        return None
    indice = sys.argv.index("--trazar")
    if indice + 1 < len(sys.argv) and not sys.argv[indice + 1].startswith("-"):
        return sys.argv[indice + 1]
    return "chat-en-vivo"


def mostrar_paso(nodo: str, cambios: dict) -> None:
    """Imprime lo que hizo un nodo apenas termina (tiempo real)."""
    for decision in cambios.get("decisiones", []) or []:
        lineas = decision.splitlines()
        print(f"  [{nodo}] {lineas[0]}")
        for linea in lineas[1:]:
            print(f"           {linea}")

    for mensaje in cambios.get("messages", []) or []:
        if isinstance(mensaje, AIMessage) and mensaje.tool_calls:
            for llamada in mensaje.tool_calls:
                print(f"  [{nodo}] llama {llamada['name']} {llamada['args']}")
        elif isinstance(mensaje, ToolMessage):
            estado = "ERROR" if mensaje.status == "error" else "ok"
            texto = _texto_respuesta(mensaje).replace("\n", " | ")
            print(f"  [{nodo}] {mensaje.name} ({estado}): {texto[:160]}")


def _leer_jsonl(ruta: Path) -> list[dict]:
    if not ruta.exists():
        return []
    return [
        json.loads(linea)
        for linea in ruta.read_text(encoding="utf-8").splitlines()
        if linea.strip()
    ]


def _guardar_turno_chat(
    trazador: Trazador,
    user_id: str,
    hilo: str,
    numero_turno: int,
    pregunta: str,
    estado: dict | None,
    inicio_spans: int,
    error_excepcion: bool = False,
) -> None:
    """Escribe el resultado del turno y actualiza el resumen del lote."""
    spans = trazador.spans[inicio_spans:]
    ultimo = trazador.ultimo_turno or {}
    herramientas = [s["nombre"] for s in spans if s.get("tipo") == "herramienta"]
    entradas = [s["tokens_entrada"] for s in spans if s.get("tokens_entrada") is not None]
    salidas = [s["tokens_salida"] for s in spans if s.get("tokens_salida") is not None]
    respuesta = ""
    if estado and not error_excepcion:
        respuesta = _texto_respuesta(estado["messages"][-1])
    resultado = {
        "lote": trazador.lote,
        "escenario_id": "chat",
        "categoria": "en_vivo",
        "grupo": "chat",
        "repeticion": 0,
        "turno": numero_turno,
        "hilo": hilo,
        "thread_id": hilo,
        "user_id": user_id,
        "pregunta": _enmascarar(pregunta)[:600],
        "respuesta": _enmascarar(respuesta)[:600],
        "herramientas": herramientas,
        "tokens_entrada": sum(entradas) if entradas else None,
        "tokens_salida": sum(salidas) if salidas else None,
        "llamadas_llm": sum(1 for s in spans if s.get("tipo") == "llm"),
        "iteraciones": (estado or {}).get("iteraciones", 0),
        "replanificaciones": (estado or {}).get("replanificaciones", 0),
        "errores": [
            f"{s['nombre']}: {s.get('error') or 'error'}"
            for s in spans
            if s.get("estado") == "error"
        ],
        "error_excepcion": error_excepcion,
        "replanifico": any(
            "Replanificacion" in d for d in (estado or {}).get("decisiones", [])
        ),
        "max_iteraciones": (estado or {}).get("iteraciones", 0)
        >= config.MAX_ITERACIONES,
        "eventos_seguridad": ultimo.get("eventos_seguridad", {}),
        "latencia_ms": ultimo.get("duracion_ms"),
        "cpu_ms": None,
        "memoria_mb": None,
        "herramientas_ok": None,
        "contenido_ok": None,
        "exacto": None,
    }
    with (trazador.ruta / "resultados.jsonl").open("a", encoding="utf-8") as archivo:
        archivo.write(json.dumps(resultado, ensure_ascii=False) + "\n")

    todos = _leer_jsonl(trazador.ruta / "resultados.jsonl")
    resumen = metricas.resumen_metricas(
        todos,
        trazador.spans,
        config.PRECIO_ENTRADA_USD_1M,
        config.PRECIO_SALIDA_USD_1M,
    )
    resumen.update(
        {
            "lote": trazador.lote,
            "fecha": datetime.now().isoformat(timespec="seconds"),
            "modelo": config.MODELO_LLM,
            "proveedor": config.PROVEEDOR,
            "escenarios": 1,
            "repeticiones": 0,
            "categorias": ["en_vivo"],
            "banderas": {"OPTIMIZAR_MEMORIA": config.OPTIMIZAR_MEMORIA},
        }
    )
    (trazador.ruta / "resumen.json").write_text(
        json.dumps(resumen, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def main() -> None:
    warnings.filterwarnings("ignore", message=".*fixed sampling defaults.*")

    if "--preparar" in sys.argv or not db.RUTA_DB.exists():
        preparar()

    lote = _lote_trazar()
    trazador = Trazador(lote) if lote else None
    if trazador:
        print(f"Trazas en {trazador.ruta}")

    app = crear_grafo()
    user_id = "farm-01"
    hilo = nuevo_hilo()
    numero_turno = 0

    print("\nChat RecetaYa. Escribe tu consulta o /salir.")
    print(f"Usuario: {user_id} | hilo: {hilo}\n")

    try:
        while True:
            try:
                pregunta = input("Farmaceutico> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break

            if not pregunta:
                continue
            if pregunta == "/salir":
                break
            if pregunta == "/nuevo":
                hilo = nuevo_hilo()
                print(f"Hilo nuevo: {hilo}\n")
                continue
            if pregunta == "/caido":
                config.INVENTARIO_CAIDO = not config.INVENTARIO_CAIDO
                estado = "CAIDO" if config.INVENTARIO_CAIDO else "operativo"
                print(f"Inventario: {estado}\n")
                continue
            if pregunta.startswith("/usuario "):
                user_id = pregunta.split(maxsplit=1)[1].strip()
                print(f"Usuario: {user_id}\n")
                continue

            numero_turno += 1
            configuracion = {"configurable": {"thread_id": hilo}}
            if trazador:
                configuracion["callbacks"] = [trazador]
            entrada = {
                "messages": [HumanMessage(content=pregunta)],
                "user_id": user_id,
            }
            inicio_spans = len(trazador.spans) if trazador else 0
            estado = None

            try:
                if trazador:
                    with trazador.turno(
                        "chat", 0, numero_turno, hilo, "en_vivo"
                    ):
                        for paso in app.stream(
                            entrada, configuracion, stream_mode="updates"
                        ):
                            for nodo, cambios in paso.items():
                                if cambios:
                                    mostrar_paso(nodo, cambios)
                else:
                    for paso in app.stream(
                        entrada, configuracion, stream_mode="updates"
                    ):
                        for nodo, cambios in paso.items():
                            if cambios:
                                mostrar_paso(nodo, cambios)
            except Exception as error:  # noqa: BLE001
                print(f"\nError al ejecutar el agente: {error}\n")
                if trazador:
                    _guardar_turno_chat(
                        trazador, user_id, hilo, numero_turno, pregunta, None,
                        inicio_spans, True,
                    )
                continue

            estado = app.get_state(configuracion).values
            print(f"\nAgente> {_texto_respuesta(estado['messages'][-1])}\n")
            if trazador:
                _guardar_turno_chat(
                    trazador, user_id, hilo, numero_turno, pregunta, estado,
                    inicio_spans,
                )
    finally:
        if trazador:
            trazador.cerrar()


if __name__ == "__main__":
    # La consola de Windows no siempre usa UTF-8; esto evita acentos rotos.
    sys.stdout.reconfigure(encoding="utf-8")
    main()
