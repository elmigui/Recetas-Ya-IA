"""Trazas y logging estructurado para la Evaluacion 3.

El Trazador se pasa en la configuracion del grafo como callback. Escribe un
span JSON por linea en runs/<lote>/spans.jsonl y eventos legibles en
runs/<lote>/eventos.log. No modifica el comportamiento del agente.
"""

import json
import logging
import time
import uuid
from contextlib import contextmanager
from datetime import datetime

from langchain_core.callbacks import BaseCallbackHandler

from src import config


def _ahora() -> str:
    return datetime.now().isoformat(timespec="milliseconds")


class _FormateadorJSON(logging.Formatter):
    """Formato JSON de una linea para el logger recetaya."""

    CAMPOS = ("evento", "cantidad", "nodo", "herramienta", "escenario_id", "turno")

    def format(self, record: logging.LogRecord) -> str:
        datos = {
            "timestamp": _ahora(),
            "nivel": record.levelname,
            "mensaje": record.getMessage(),
        }
        for campo in self.CAMPOS:
            if hasattr(record, campo):
                datos[campo] = getattr(record, campo)
        return json.dumps(datos, ensure_ascii=False)


class _ContadorEventos(logging.Handler):
    """Cuenta eventos de seguridad dentro del turno activo."""

    def __init__(self, trazador: "Trazador") -> None:
        super().__init__()
        self.trazador = trazador

    def emit(self, record: logging.LogRecord) -> None:
        evento = getattr(record, "evento", None)
        if self.trazador.turno_actual and evento in self.trazador.eventos_turno:
            self.trazador.eventos_turno[evento] += 1


class Trazador(BaseCallbackHandler):
    """Callback que registra turnos, nodos, LLM y herramientas."""

    def __init__(self, lote: str, ruta_base=None, log_prompts: bool | None = None):
        super().__init__()
        self.lote = lote
        self.ruta = (ruta_base or config.DIR_RUNS) / lote
        self.ruta.mkdir(parents=True, exist_ok=True)
        self.ruta_spans = self.ruta / "spans.jsonl"
        self.log_prompts = config.LOG_PROMPTS if log_prompts is None else log_prompts
        self.abiertos: dict[str, dict] = {}
        self._nodos_abiertos: dict[str, str] = {}
        self.spans: list[dict] = []
        self.ultimo_turno: dict | None = None
        self.turno_actual: dict | None = None
        self.eventos_turno = self._eventos_vacios()
        self._handlers = []
        self._configurar_logging()

    @staticmethod
    def _eventos_vacios() -> dict:
        return {
            "inyeccion_filtrada": 0,
            "dispensacion_sin_confirmar": 0,
            "dispensacion_confirmada": 0,
        }

    def _configurar_logging(self) -> None:
        logger = logging.getLogger("recetaya")
        logger.setLevel(logging.INFO)
        logger.propagate = False
        # Quita handlers de un Trazador anterior que no se cerro.
        for handler in list(logger.handlers):
            if getattr(handler, "_recetaya_trazador", False):
                logger.removeHandler(handler)
                handler.close()

        archivo = logging.FileHandler(
            self.ruta / "eventos.log", encoding="utf-8"
        )
        archivo.setFormatter(_FormateadorJSON())
        archivo._recetaya_trazador = True
        contador = _ContadorEventos(self)
        contador._recetaya_trazador = True
        logger.addHandler(archivo)
        logger.addHandler(contador)
        self._handlers = [archivo, contador]
        self.logger = logger

    def cerrar(self) -> None:
        """Desconecta los handlers del logger."""
        for handler in self._handlers:
            self.logger.removeHandler(handler)
            handler.close()
        self._handlers = []

    def _error(self, error) -> str:
        try:
            from src.grafo import _enmascarar

            texto = _enmascarar(str(error))
        except Exception:  # pragma: no cover - defensa ante imports raros
            texto = str(error)
        return texto[:300]

    def _escribir(self, span: dict) -> None:
        span = {**span, "lote": self.lote}
        with self.ruta_spans.open("a", encoding="utf-8") as archivo:
            archivo.write(json.dumps(span, ensure_ascii=False) + "\n")
        self.spans.append(span)

    def _datos_turno(self) -> dict:
        if not self.turno_actual:
            return {
                "escenario_id": None,
                "repeticion": None,
                "turno": None,
                "thread_id": None,
            }
        return {
            "escenario_id": self.turno_actual["escenario_id"],
            "repeticion": self.turno_actual["repeticion"],
            "turno": self.turno_actual["turno"],
            "thread_id": self.turno_actual["thread_id"],
        }

    @contextmanager
    def turno(
        self,
        escenario_id: str,
        repeticion: int,
        turno: int,
        thread_id: str,
        categoria: str | None = None,
    ):
        """Abre un turno; al salir escribe su span de tipo turno."""
        inicio = time.perf_counter()
        self.turno_actual = {
            "escenario_id": escenario_id,
            "repeticion": repeticion,
            "turno": turno,
            "thread_id": thread_id,
            "categoria": categoria,
            "inicio_perf": inicio,
            "inicio": _ahora(),
            "estado": "ok",
            "error_tipo": None,
            "error": None,
        }
        self.eventos_turno = self._eventos_vacios()
        self.logger.info(
            "inicio_turno",
            extra={
                "evento": "inicio_turno",
                "escenario_id": escenario_id,
                "turno": turno,
            },
        )
        try:
            yield self
        except Exception as error:
            self.marcar_turno_error(error)
            raise
        finally:
            duracion = (time.perf_counter() - inicio) * 1000
            datos = self._datos_turno()
            span = {
                **datos,
                "categoria": self.turno_actual["categoria"],
                "span_id": str(uuid.uuid4()),
                "parent_id": None,
                "tipo": "turno",
                "nombre": "turno",
                "inicio": self.turno_actual["inicio"],
                "inicio_ms": 0.0,
                "duracion_ms": round(duracion, 3),
                "estado": self.turno_actual["estado"],
                "error_tipo": self.turno_actual["error_tipo"],
                "error": self.turno_actual["error"],
                "tokens_entrada": None,
                "tokens_salida": None,
                "nodo": None,
                "eventos_seguridad": dict(self.eventos_turno),
            }
            self._escribir(span)
            self.ultimo_turno = span
            self.logger.info(
                "fin_turno",
                extra={
                    "evento": "fin_turno",
                    "escenario_id": escenario_id,
                    "turno": turno,
                },
            )
            self.turno_actual = None

    def marcar_turno_error(self, error) -> None:
        if self.turno_actual:
            self.turno_actual["estado"] = "error"
            self.turno_actual["error_tipo"] = type(error).__name__
            self.turno_actual["error"] = self._error(error)

    def registrar_evento(self, nombre: str, **datos) -> None:
        self.logger.info(nombre, extra={"evento": nombre, **datos})

    def _abrir(
        self, run_id, tipo, nombre, parent_run_id, nodo, prompt=None, nodo_key=None
    ) -> None:
        if str(run_id) in self.abiertos:
            return
        inicio = time.perf_counter()
        self.abiertos[str(run_id)] = {
            "tipo": tipo,
            "nombre": nombre,
            "parent_id": str(parent_run_id) if parent_run_id else None,
            "inicio_perf": inicio,
            "inicio": _ahora(),
            "nodo": nodo,
            "prompt": prompt,
            "nodo_key": nodo_key,
        }

    def _cerrar(
        self,
        run_id,
        estado: str = "ok",
        error=None,
        tokens_entrada=None,
        tokens_salida=None,
    ) -> None:
        span = self.abiertos.pop(str(run_id), None)
        if span is None:
            return
        if span.get("nodo_key"):
            self._nodos_abiertos.pop(span["nodo_key"], None)
        inicio_turno = (
            self.turno_actual["inicio_perf"] if self.turno_actual else span["inicio_perf"]
        )
        datos = {
            **self._datos_turno(),
            "span_id": str(run_id),
            "parent_id": span["parent_id"],
            "tipo": span["tipo"],
            "nombre": span["nombre"],
            "inicio": span["inicio"],
            "inicio_ms": round((span["inicio_perf"] - inicio_turno) * 1000, 3),
            "duracion_ms": round(
                (time.perf_counter() - span["inicio_perf"]) * 1000, 3
            ),
            "estado": estado,
            "error_tipo": type(error).__name__ if error else None,
            "error": self._error(error) if error else None,
            "tokens_entrada": tokens_entrada,
            "tokens_salida": tokens_salida,
            "nodo": span["nodo"] or span["nombre"],
        }
        if span.get("prompt"):
            datos["prompt"] = span["prompt"]
        self._escribir(datos)

    def on_chain_start(
        self, serialized, inputs, *, run_id, parent_run_id=None, metadata=None, **kwargs
    ) -> None:
        metadata = metadata or {}
        nodo = metadata.get("langgraph_node")
        if not nodo:
            return
        # LangGraph puede emitir dos inicios de cadena para la misma ejecucion
        # del nodo (el nombre serializado puede venir None). Se usa el
        # checkpoint_ns para no duplicar el span.
        clave = metadata.get("langgraph_checkpoint_ns") or f"{nodo}:{run_id}"
        if clave in self._nodos_abiertos:
            return
        self._nodos_abiertos[clave] = str(run_id)
        self._abrir(
            run_id,
            "nodo",
            nodo,
            parent_run_id,
            nodo,
            nodo_key=clave,
        )

    def on_chain_end(self, outputs, *, run_id, parent_run_id=None, **kwargs) -> None:
        self._cerrar(run_id)

    def on_chain_error(self, error, *, run_id, parent_run_id=None, **kwargs) -> None:
        self._cerrar(run_id, "error", error)

    def _iniciar_llm(self, serialized, *, run_id, parent_run_id, metadata, prompt=None):
        nodo = (metadata or {}).get("langgraph_node")
        nombre = (serialized or {}).get("name") or "llm"
        self._abrir(run_id, "llm", nombre, parent_run_id, nodo, prompt)

    def on_chat_model_start(
        self, serialized, messages, *, run_id, parent_run_id=None, metadata=None, **kwargs
    ) -> None:
        prompt = None
        if self.log_prompts:
            try:
                texto = "\n".join(str(mensaje.content) for mensaje in messages)
                from src.grafo import _enmascarar

                prompt = _enmascarar(texto)[:2000]
            except Exception:
                prompt = None
        self._iniciar_llm(
            serialized,
            run_id=run_id,
            parent_run_id=parent_run_id,
            metadata=metadata,
            prompt=prompt,
        )

    def on_llm_start(
        self, serialized, prompts, *, run_id, parent_run_id=None, metadata=None, **kwargs
    ) -> None:
        prompt = None
        if self.log_prompts:
            from src.grafo import _enmascarar

            prompt = _enmascarar("\n".join(prompts or []))[:2000]
        self._iniciar_llm(
            serialized,
            run_id=run_id,
            parent_run_id=parent_run_id,
            metadata=metadata,
            prompt=prompt,
        )

    @staticmethod
    def _tokens(response) -> tuple:
        try:
            mensaje = response.generations[0][0].message
            uso = getattr(mensaje, "usage_metadata", None)
            if uso:
                return uso.get("input_tokens"), uso.get("output_tokens")
        except (AttributeError, IndexError, TypeError):
            pass
        return None, None

    def on_llm_end(self, response, *, run_id, parent_run_id=None, **kwargs) -> None:
        entrada, salida = self._tokens(response)
        self._cerrar(run_id, "ok", tokens_entrada=entrada, tokens_salida=salida)

    def on_llm_error(self, error, *, run_id, parent_run_id=None, **kwargs) -> None:
        self._cerrar(run_id, "error", error)

    def on_tool_start(
        self, serialized, input_str, *, run_id, parent_run_id=None, metadata=None, **kwargs
    ) -> None:
        nombre = (serialized or {}).get("name") or kwargs.get("name") or "herramienta"
        nodo = (metadata or {}).get("langgraph_node")
        self._abrir(run_id, "herramienta", nombre, parent_run_id, nodo)

    def on_tool_end(self, output, *, run_id, parent_run_id=None, **kwargs) -> None:
        self._cerrar(run_id)

    def on_tool_error(self, error, *, run_id, parent_run_id=None, **kwargs) -> None:
        self._cerrar(run_id, "error", error)
