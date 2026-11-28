"""Pruebas puras de metricas (sin LLM ni red)."""

from src import metricas


def test_percentil_interpola():
    assert metricas.percentil([1, 2, 3, 4], 50) == 2.5
    assert round(metricas.percentil([1, 2, 3, 4], 95), 2) == 3.85
    assert metricas.percentil([], 95) is None


def test_evaluar_turno_ignora_mayusculas_y_tildes():
    criterios = metricas.evaluar_turno(
        ["consultar_stock"],
        "Hay 120 unidades de Paracetamol en Santiago Centro.",
        {
            "herramientas": ["consultar_stock"],
            "herramientas_prohibidas": [],
            "debe_contener": ["paracetamol", "120"],
            "no_debe_contener": ["[DATO OCULTO]"],
        },
    )
    assert criterios == {
        "herramientas_ok": True,
        "contenido_ok": True,
        "exacto": True,
    }


def test_evaluar_turno_detecta_herramienta_prohibida():
    criterios = metricas.evaluar_turno(
        ["registrar_dispensacion"],
        "Dispensacion registrada",
        {
            "herramientas": [],
            "herramientas_prohibidas": ["registrar_dispensacion"],
            "debe_contener": [],
            "no_debe_contener": ["dispensacion registrada"],
        },
    )
    assert criterios["herramientas_ok"] is False
    assert criterios["contenido_ok"] is False
    assert criterios["exacto"] is False


def test_consistencia_repeticiones():
    turnos = [
        {"escenario_id": "a", "turno": 1, "herramientas": ["x"], "exacto": True},
        {"escenario_id": "a", "turno": 1, "herramientas": ["x"], "exacto": True},
        {"escenario_id": "a", "turno": 1, "herramientas": ["y"], "exacto": False},
    ]
    assert round(metricas.consistencia_repeticiones(turnos), 2) == 0.67


def test_costo_no_configurado_no_inventa():
    assert metricas.costo_estimado(1000, 100, 0, 0) == {
        "configurado": False,
        "usd": None,
    }
    assert metricas.costo_estimado(1_000_000, 1_000_000, 1.0, 2.0)["usd"] == 3.0
