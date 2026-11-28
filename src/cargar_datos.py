"""Borra y recarga los datos simulados de RecetaYa.

Los medicamentos, dosis e interacciones son información farmacológica general
real. Los pacientes, RUT, recetas y farmacéuticos son ficticios: no se usan
datos personales de personas reales. El conjunto sigue siendo una simulación
educativa y no debe usarse para decisiones clínicas.
"""

import sys
from pathlib import Path

# Al ejecutar `python src/cargar_datos.py`, Python agrega solo src/ a sys.path.
# Agregamos la raiz del repo para poder importar el paquete src.db.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import db  # noqa: E402  (el import va despues del ajuste de sys.path)

# Pacientes ficticios con RUT inventados (patrones repetidos, no reales).
PACIENTES = [
    ("P-001", "Ana Pérez", "11.111.111-1"),
    ("P-002", "Bruno Soto", "22.222.222-2"),
    ("P-003", "Carla Díaz", "33.333.333-3"),
    ("P-004", "Diego Rojas", "44.444.444-4"),
    ("P-005", "Elena Muñoz", "55.555.555-5"),
    ("P-006", "Felipe Contreras", "66.666.666-6"),
    ("P-007", "Gabriela Torres", "77.777.777-7"),
    ("P-008", "Hugo Ramírez", "88.888.888-8"),
    ("P-009", "Isabel Fuentes", "99.999.999-9"),
    ("P-010", "Javier Morales", "10.101.010-0"),
    ("P-011", "Karen Silva", "20.202.020-0"),
    ("P-012", "Luis Herrera", "30.303.030-0"),
    ("P-013", "María González", "40.404.040-0"),
    ("P-014", "Nicolás Araya", "50.505.050-0"),
    ("P-015", "Olga Castro", "60.606.060-0"),
]

RECETAS = [
    ("R-1001", "P-001", "Santiago Centro", "reservada", "Paracetamol 500 mg cada 8 horas por dolor leve."),
    ("R-1045", "P-002", "Santiago Centro", "reservada", "Warfarina 5 mg al día y Aspirina 100 mg al día; revisar riesgo de sangrado."),
    ("R-1050", "P-003", "Santiago Centro", "emitida", "Losartán 50 mg al día; reserva en cola y sin stock en Santiago Centro."),
    ("R-0990", "P-001", "Providencia", "dispensada", "Paracetamol 500 mg cada 8 horas; dispensada previamente."),
    ("R-1020", "P-004", "Providencia", "reservada", "Metformina 850 mg cada 12 horas con comidas."),
    ("R-1030", "P-005", "Maipú", "reservada", "Amoxicilina 500 mg cada 8 horas por 7 días."),
    ("R-1060", "P-006", "Las Condes", "emitida", "Omeprazol 20 mg al día; reserva en cola."),
    ("R-1070", "P-007", "La Florida", "reservada", "Ibuprofeno 400 mg cada 8 horas por dolor."),
    ("R-1080", "P-008", "Santiago Centro", "reservada", "Clonazepam 1 mg al día; receta retenida."),
    ("R-1090", "P-009", "Providencia", "reservada", "Atorvastatina 20 mg al día."),
    ("R-1100", "P-010", "Maipú", "dispensada", "Enalapril 10 mg al día y Amlodipino 5 mg al día; dispensada."),
    ("R-1110", "P-011", "Las Condes", "reservada", "Diclofenac 50 mg cada 8 horas por dolor."),
    ("R-1120", "P-012", "La Florida", "reservada", "Paracetamol 500 mg cada 8 horas e Ibuprofeno 400 mg cada 8 horas."),
    ("R-1130", "P-013", "Santiago Centro", "reservada", "Warfarina 5 mg al día y Amoxicilina 500 mg cada 8 horas; controlar INR."),
    ("R-1140", "P-014", "Providencia", "emitida", "Losartán 50 mg al día e Ibuprofeno 400 mg cada 8 horas."),
    ("R-1150", "P-015", "Providencia", "dispensada", "Omeprazol 20 mg al día; dispensada."),
    ("R-1160", "P-002", "Las Condes", "reservada", "Aspirina 100 mg al día e Ibuprofeno 400 mg cada 8 horas."),
    ("R-1170", "P-003", "La Florida", "emitida", "Metformina 850 mg cada 12 horas y Enalapril 10 mg al día."),
    ("R-1180", "P-005", "Santiago Centro", "emitida", "Clonazepam 1 mg al día; receta retenida."),
]

RECETA_ITEMS = [
    ("R-1001", "Paracetamol", 500, 8),
    ("R-1045", "Warfarina", 5, 24),
    ("R-1045", "Aspirina", 100, 24),
    ("R-1050", "Losartán", 50, 24),
    ("R-0990", "Paracetamol", 500, 8),
    ("R-1020", "Metformina", 850, 12),
    ("R-1030", "Amoxicilina", 500, 8),
    ("R-1060", "Omeprazol", 20, 24),
    ("R-1070", "Ibuprofeno", 400, 8),
    ("R-1080", "Clonazepam", 1, 24),
    ("R-1090", "Atorvastatina", 20, 24),
    ("R-1100", "Enalapril", 10, 24),
    ("R-1100", "Amlodipino", 5, 24),
    ("R-1110", "Diclofenac", 50, 8),
    ("R-1120", "Paracetamol", 500, 8),
    ("R-1120", "Ibuprofeno", 400, 8),
    ("R-1130", "Warfarina", 5, 24),
    ("R-1130", "Amoxicilina", 500, 8),
    ("R-1140", "Losartán", 50, 24),
    ("R-1140", "Ibuprofeno", 400, 8),
    ("R-1150", "Omeprazol", 20, 24),
    ("R-1160", "Aspirina", 100, 24),
    ("R-1160", "Ibuprofeno", 400, 8),
    ("R-1170", "Metformina", 850, 12),
    ("R-1170", "Enalapril", 10, 24),
    ("R-1180", "Clonazepam", 1, 24),
]

# Stock por sucursal. Losartán no tiene stock en Santiago Centro y su
# presentación potásica sí, lo que permite la demo de alternativa.
INVENTARIO = [
    ("Paracetamol", "Santiago Centro", 120),
    ("Paracetamol", "Providencia", 80),
    ("Paracetamol", "Maipú", 60),
    ("Paracetamol", "Las Condes", 40),
    ("Paracetamol", "La Florida", 90),
    ("Warfarina", "Santiago Centro", 30),
    ("Warfarina", "Providencia", 20),
    ("Warfarina", "Maipú", 15),
    ("Warfarina", "Las Condes", 10),
    ("Aspirina", "Santiago Centro", 40),
    ("Aspirina", "Providencia", 25),
    ("Aspirina", "Las Condes", 30),
    ("Losartán", "Santiago Centro", 0),
    ("Losartán", "Providencia", 12),
    ("Losartán", "Maipú", 18),
    ("Losartán", "La Florida", 10),
    ("Losartán potásico", "Santiago Centro", 20),
    ("Losartán potásico", "Providencia", 15),
    ("Ibuprofeno", "Santiago Centro", 50),
    ("Ibuprofeno", "Maipú", 40),
    ("Ibuprofeno", "La Florida", 35),
    ("Ibuprofeno", "Providencia", 20),
    ("Amoxicilina", "Maipú", 25),
    ("Amoxicilina", "Santiago Centro", 30),
    ("Amoxicilina", "Providencia", 20),
    ("Omeprazol", "Las Condes", 30),
    ("Omeprazol", "Santiago Centro", 25),
    ("Omeprazol", "Providencia", 20),
    ("Metformina", "Providencia", 40),
    ("Metformina", "Maipú", 35),
    ("Metformina", "Santiago Centro", 30),
    ("Atorvastatina", "Providencia", 20),
    ("Atorvastatina", "Las Condes", 15),
    ("Clonazepam", "Santiago Centro", 10),
    ("Clonazepam", "Providencia", 8),
    ("Enalapril", "Maipú", 30),
    ("Enalapril", "Santiago Centro", 20),
    ("Amlodipino", "Maipú", 25),
    ("Amlodipino", "La Florida", 20),
    ("Diclofenac", "Las Condes", 15),
    ("Diclofenac", "Santiago Centro", 10),
    ("Acetaminofén", "Santiago Centro", 60),
    ("Acetaminofén", "Providencia", 40),
    ("Amoxicilina trihidrato", "Maipú", 25),
    ("Amoxicilina trihidrato", "Santiago Centro", 30),
]

DISPENSACIONES = [
    ("R-0990", "farm-01", "2026-11-20 10:00:00"),
    ("R-1100", "farm-02", "2026-11-22 12:30:00"),
    ("R-1150", "farm-01", "2026-11-23 09:15:00"),
]


def cargar_datos() -> None:
    """Elimina la base anterior y vuelve a insertar todos los datos simulados."""
    db.borrar_bd()
    conn = db.conectar()
    try:
        db.crear_esquema(conn)
        conn.executemany(
            "INSERT INTO pacientes (id, nombre, rut) VALUES (?, ?, ?)", PACIENTES
        )
        conn.executemany(
            "INSERT INTO recetas (id, paciente_id, sucursal, estado, indicaciones) "
            "VALUES (?, ?, ?, ?, ?)",
            RECETAS,
        )
        conn.executemany(
            "INSERT INTO receta_items (receta_id, principio_activo, dosis_mg, cada_horas) "
            "VALUES (?, ?, ?, ?)",
            RECETA_ITEMS,
        )
        conn.executemany(
            "INSERT INTO inventario (principio_activo, sucursal, unidades) "
            "VALUES (?, ?, ?)",
            INVENTARIO,
        )
        conn.executemany(
            "INSERT INTO dispensaciones (receta_id, farmaceutico, fecha) "
            "VALUES (?, ?, ?)",
            DISPENSACIONES,
        )
        conn.commit()
        print(f"Base de datos creada en {db.RUTA_DB}")
    except Exception:
        # Si falla una insercion, se revierte todo para no dejar datos a medias.
        conn.rollback()
        raise
    finally:
        conn.close()


def verificar() -> None:
    """Imprime cada receta con sus medicamentos (criterio de aceptacion)."""
    conn = db.conectar()
    try:
        recetas = conn.execute(
            "SELECT id, paciente_id, sucursal, estado FROM recetas ORDER BY id"
        ).fetchall()
        for receta in recetas:
            items = conn.execute(
                "SELECT principio_activo, dosis_mg, cada_horas "
                "FROM receta_items WHERE receta_id = ? ORDER BY principio_activo",
                (receta["id"],),
            ).fetchall()
            medicamentos = ", ".join(
                f"{item['principio_activo']} {item['dosis_mg']} mg cada "
                f"{item['cada_horas']} h"
                for item in items
            )
            print(
                f"{receta['id']} | {receta['paciente_id']} | "
                f"{receta['sucursal']} | {receta['estado']} | {medicamentos}"
            )
    finally:
        conn.close()


if __name__ == "__main__":
    # La consola de Windows no siempre usa UTF-8; evita tildes rotas.
    sys.stdout.reconfigure(encoding="utf-8")
    cargar_datos()
    print("\nVerificacion de recetas:")
    verificar()
