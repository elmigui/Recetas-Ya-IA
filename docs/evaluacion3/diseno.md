# Bocetos de diseño — RecetaYa

Diagramas basados en el código actual:

- `src/db.py`: esquema SQLite y relaciones.
- `src/grafo.py`: nodos, ciclos y flujo del agente.
- `src/herramientas.py`: herramientas y transacción de dispensación.
- `src/evaluar.py`, `src/trazas.py`, `src/metricas.py`, `src/analizar_logs.py` y `dashboard/app.py`: observabilidad.

## 1. Diagrama entidad-relación

Fuente: `src/db.py` (`ESQUEMA`) y `src/cargar_datos.py`.

![Diagrama ER](diseno/01_er.svg)

```mermaid
erDiagram
    PACIENTES ||--o{ RECETAS : "tiene"
    RECETAS ||--o{ RECETA_ITEMS : "contiene"
    RECETAS ||--o{ DISPENSACIONES : "registra"

    PACIENTES {
        TEXT id PK
        TEXT nombre
        TEXT rut UK
    }

    RECETAS {
        TEXT id PK
        TEXT paciente_id FK
        TEXT sucursal
        TEXT estado
        TEXT indicaciones
    }

    RECETA_ITEMS {
        TEXT receta_id PK
        TEXT principio_activo PK
        INTEGER dosis_mg
        INTEGER cada_horas
    }

    INVENTARIO {
        TEXT principio_activo PK
        TEXT sucursal PK
        INTEGER unidades
    }

    DISPENSACIONES {
        INTEGER id PK
        TEXT receta_id FK
        TEXT farmaceutico
        TEXT fecha
    }
```

## 2. Diagrama de secuencia

Fuente: `src/chat.py`, `src/grafo.py`, `src/herramientas.py`, `src/db.py` y `src/rag.py`.

![Diagrama de secuencia](diseno/02_secuencia.svg)

```mermaid
sequenceDiagram
    actor F as Farmacéutico
    participant C as chat.py
    participant G as Grafo LangGraph
    participant T as Herramientas
    participant D as SQLite
    participant R as RAG y JSON

    F->>C: pregunta
    C->>G: invoke(mensaje, user_id)
    G->>G: recuperar_memoria
    G->>G: planificar
    G->>T: consultar_receta / consultar_stock
    T->>D: SELECT
    D-->>T: datos
    T-->>G: ToolMessage
    G->>T: verificar_interacciones
    T->>R: búsqueda semántica
    R-->>T: fichas citadas
    T-->>G: evidencia
    G->>G: revisar, replanificar si hay error
    G->>G: responder y enmascarar RUT/correo
    G-->>C: respuesta final
    C-->>F: respuesta

    Note over F,D: Dispensación: confirmado=False muestra resumen, confirmación humana, confirmado=True ejecuta la transacción.

    F->>C: confirma dispensación
    C->>G: nuevo turno
    G->>T: registrar_dispensacion(confirmado=True)
    T->>D: INSERT dispensación, UPDATE inventario, UPDATE receta
    D-->>T: commit
    T-->>G: dispensación registrada
    G-->>F: confirmación final
```

## 3. Diagrama de estados de la receta

Fuente: `src/db.py` (`CHECK` de estado), `src/cargar_datos.py` y `src/herramientas.py`.

![Diagrama de estados](diseno/03_estados.svg)

```mermaid
stateDiagram-v2
    [*] --> emitida : receta emitida
    emitida --> reservada : inventario reservado (asíncrono)
    reservada --> dispensada : registrar_dispensacion(confirmado=True)
    dispensada --> [*]

    note right of emitida
        Reserva en cola.
    end note
    note right of reservada
        Stock apartado.
        Único estado dispensable.
    end note
```

## 4. Flujo de observabilidad

Fuente: `src/evaluar.py`, `src/trazas.py`, `src/metricas.py`, `src/analizar_logs.py` y `dashboard/app.py`.

![Flujo de observabilidad](diseno/04_observabilidad.svg)

```mermaid
flowchart LR
    A[escenarios.json] --> B[evaluar.py]
    B --> C[Grafo LangGraph + Trazador]
    C --> D[spans.jsonl]
    C --> E[eventos.log]
    C --> F[resumen.json]
    D --> G[analizar_logs.py]
    E --> G
    F --> G
    G --> H[hallazgos.md y hallazgos.json]
    D --> I[dashboard/app.py]
    F --> I
```
