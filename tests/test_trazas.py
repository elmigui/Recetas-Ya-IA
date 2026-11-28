"""Pruebas de trazas y spans sin LLM real ni internet."""

import json
import logging
import uuid
from pathlib import Path

from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, LLMResult

from src import cargar_datos, config, db
from src.grafo import crear_grafo
from src.trazas import Trazador


class ModeloFalso(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


def _mensajes_falsos(cantidad: int = 20):
    return iter(
        [
            AIMessage(
                content="respuesta de prueba",
                usage_metadata={
                    "input_tokens": 10,
                    "output_tokens": 5,
                    "total_tokens": 15,
                },
            )
            for _ in range(cantidad)
        ]
    )


def _spans(ruta: Path) -> list[dict]:
    return [
        json.loads(linea)
        for linea in (ruta / "spans.jsonl").read_text(encoding="utf-8").splitlines()
        if linea.strip()
    ]


def test_spans_de_nodos_llm_y_tokens(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "RUTA_DB", tmp_path / "db.sqlite")
    monkeypatch.setattr(config, "DIR_CHROMA", tmp_path / "chroma")
    monkeypatch.setattr(config, "crear_llm", lambda: ModeloFalso(messages=_mensajes_falsos()))
    monkeypatch.setattr(
        config, "crear_embeddings", lambda: DeterministicFakeEmbedding(size=768)
    )
    cargar_datos.cargar_datos()

    trazador = Trazador("test", ruta_base=tmp_path)
    app = crear_grafo()
    with trazador.turno("s1", 1, 1, "h1"):
        app.invoke(
            {
                "messages": [HumanMessage(content="hola, RUT 11.111.111-1")],
                "user_id": "test",
            },
            {"configurable": {"thread_id": "h1"}, "callbacks": [trazador]},
        )
    trazador.cerrar()

    spans = _spans(trazador.ruta)
    nombres = {span["nombre"] for span in spans if span["tipo"] == "nodo"}
    assert {"recuperar_memoria", "planificar", "agente", "revisar", "responder"} <= nombres
    assert any(
        span["tipo"] == "llm" and span["tokens_entrada"] == 10 for span in spans
    )
    assert any(span["tipo"] == "turno" for span in spans)
    texto = (trazador.ruta / "spans.jsonl").read_text(encoding="utf-8")
    assert "11.111.111-1" not in texto
    assert "11.111.111-1" not in (trazador.ruta / "eventos.log").read_text(
        encoding="utf-8"
    )


def test_stream_genera_los_mismos_spans(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "RUTA_DB", tmp_path / "db2.sqlite")
    monkeypatch.setattr(config, "DIR_CHROMA", tmp_path / "chroma2")
    monkeypatch.setattr(config, "crear_llm", lambda: ModeloFalso(messages=_mensajes_falsos()))
    monkeypatch.setattr(
        config, "crear_embeddings", lambda: DeterministicFakeEmbedding(size=768)
    )
    cargar_datos.cargar_datos()

    trazador = Trazador("stream", ruta_base=tmp_path)
    app = crear_grafo()
    with trazador.turno("s2", 1, 1, "h2"):
        for _ in app.stream(
            {"messages": [HumanMessage(content="hola")], "user_id": "test"},
            {"configurable": {"thread_id": "h2"}, "callbacks": [trazador]},
            stream_mode="updates",
        ):
            pass
    trazador.cerrar()

    nombres = {
        span["nombre"] for span in _spans(trazador.ruta) if span["tipo"] == "nodo"
    }
    assert "agente" in nombres
    assert "planificar" in nombres


def test_error_de_herramienta_y_evento_seguridad(tmp_path):
    trazador = Trazador("errores", ruta_base=tmp_path)
    with trazador.turno("s3", 1, 1, "h3"):
        run_id = uuid.uuid4()
        trazador.on_tool_start(
            {"name": "consultar_stock"},
            "{}",
            run_id=run_id,
            metadata={"langgraph_node": "herramientas"},
        )
        trazador.on_tool_error(
            RuntimeError("fallo con RUT 11.111.111-1"), run_id=run_id
        )
        logging.getLogger("recetaya").info(
            "lineas_filtradas",
            extra={"evento": "inyeccion_filtrada", "cantidad": 1},
        )
    trazador.cerrar()

    spans = _spans(trazador.ruta)
    herramienta = next(span for span in spans if span["tipo"] == "herramienta")
    assert herramienta["estado"] == "error"
    assert "[DATO OCULTO]" in herramienta["error"]
    texto = (trazador.ruta / "spans.jsonl").read_text(encoding="utf-8")
    assert "11.111.111-1" not in texto
    turno = next(span for span in spans if span["tipo"] == "turno")
    assert turno["eventos_seguridad"]["inyeccion_filtrada"] == 1


def test_tokens_none_si_no_hay_usage_metadata(tmp_path):
    trazador = Trazador("tokens", ruta_base=tmp_path)
    with trazador.turno("s4", 1, 1, "h4"):
        run_id = uuid.uuid4()
        trazador.on_chat_model_start(
            {"name": "fake"}, [], run_id=run_id, metadata={"langgraph_node": "agente"}
        )
        response = LLMResult(
            generations=[[ChatGeneration(message=AIMessage(content="sin uso"))]]
        )
        trazador.on_llm_end(response, run_id=run_id)
    trazador.cerrar()

    span = next(
        span for span in _spans(trazador.ruta) if span["tipo"] == "llm"
    )
    assert span["tokens_entrada"] is None
    assert span["tokens_salida"] is None
