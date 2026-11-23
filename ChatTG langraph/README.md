# ChatTG — Asistente Virtual de Tránsito de Girón

Asistente inteligente y conversacional llamado **ChatTG**, especializado en trámites, requisitos oficiales (Resolución 12379 de 2012 del Ministerio de Transporte), tarifas de derechos municipales y orientación al ciudadano para la **Secretaría de Tránsito y Transporte de San Juan de Girón (Santander)**.

---

## Capacidades

- **Atención al Ciudadano:** Información sobre horarios de atención, sedes, canales de radicación y asesoría general.
- **Consultas Normativas (RAG):** Recuperación de requisitos oficiales para traspasos, licencias de conducción, duplicados, prendas y cancelaciones basadas en la Resolución 12379 de 2012 y el Código Nacional de Tránsito (Ley 769 de 2002).
- **Liquidación de Tarifas:** Cálculo exacto de derechos de tránsito para automóviles, motocicletas, servicio público y maquinaria según la tabla oficial de Girón.
- **Reportes Estructurados:** Generación de resúmenes de liquidación y verificación de requisitos previos (SIMIT paz y salvo, RUNT activo, SOAT y RTM vigentes).
- **Ruteo Inteligente (LangGraph):** Clasificación automática en:
  - `atencion_cliente`: Saludos y preguntas institucionales.
  - `documentos`: Requisitos y normatividad legal.
  - `analisis`: Liquidaciones, comparación de costos y tarifas.
  - `reporte`: Salida estructurada Pydantic con liquidación formal.

---

## Estructura del Proyecto

```
ChatTG/
├── core/
│   ├── agent_core.py          # Servicio singleton del agente y manejo de memoria
│   ├── atencion_cliente.py    # Sub-grafo multiagente de atención al ciudadano
│   ├── transito_specs.py      # Catálogo de trámites, tarifas oficiales y requisitos
│   ├── graph.py               # Grafo coordinador LangGraph (4 nodos)
│   ├── rag.py                 # Motor RAG híbrido sobre documentos oficiales
│   ├── responses.py           # Filtro y limpieza de respuestas
│   ├── structured.py          # Modelos Pydantic para reportes estructurados
│   └── tools.py               # Herramientas (liquidar, requisitos, clima, calculadora)
├── data/
│   └── documentos/
│       ├── 01_tramites_tarifas_giron.txt  # Tabla oficial de tarifas y trámites
│       └── Resolucion_12379_2012.pdf      # Resolución oficial MinTransporte
├── frontend/
│   └── index.html             # Interfaz web de chat para atención ciudadana
├── models/
│   └── schemas.py             # Modelos Pydantic para la API REST (FastAPI)
├── routes/
│   ├── chat.py                # POST /chat (conversación con memoria)
│   ├── agent.py               # POST /agent (tareas específicas)
│   └── health.py              # GET /health y GET /health/detail
├── tests/
│   ├── test_transito_specs.py # Pruebas unitarias de tarifas y requisitos
│   ├── test_transito_tools.py # Pruebas unitarias de herramientas de liquidación
│   ├── test_transito_rag.py   # Pruebas del motor RAG sobre normas de tránsito
│   ├── test_graph_routing.py  # Pruebas de enrutamiento del coordinador LangGraph
│   └── test_responses.py      # Pruebas de limpieza de respuestas
├── main.py                    # Servidor FastAPI principal
├── iniciar_ChatTG.bat          # Script de inicio en Windows
├── .env                       # Variables de entorno activas
└── .env.example               # Plantilla de variables de entorno
```

---

## Trámites y Tarifas de Referencia (Girón)

| Trámite | Vehículo / Categoría | Tarifa (COP) | Base Legal |
|---------|---------------------|--------------|------------|
| Traspaso de propiedad | Automóvil / Camioneta | $285.000 | Res. 12379/2012 Art. 12 |
| Traspaso de propiedad | Motocicleta | $198.000 | Res. 12379/2012 Art. 12 |
| Traspaso de propiedad | Servicio Público | $310.000 | Res. 12379/2012 Art. 12 |
| Expedición de licencia | Automóvil (B1 / C1) | $165.000 | Res. 12379/2012 Art. 19 |
| Expedición de licencia | Motocicleta (A1 / A2) | $140.000 | Res. 12379/2012 Art. 19 |
| Renovación de licencia | Todas las categorías | $110.000 | Res. 12379/2012 Art. 21 |
| Duplicado de tarjeta de propiedad | Vehículo / Moto | $120.000 | Res. 12379/2012 Art. 24 |
| Duplicado de licencia | Conducción | $95.000 | Res. 12379/2012 Art. 24 |
| Levantamiento de prenda | Automotor | $135.000 | Res. 12379/2012 Art. 33 |
| Cancelación de matrícula | Vehículo / Moto | $85.000 | Res. 12379/2012 Art. 40 |
| Certificado de tradición y libertad | Vehículo matriculado | $38.000 | Tránsito de Girón |

---

## Ejecución

En Windows, ejecuta el lanzador:
```powershell
iniciar_ChatTG.bat
```

O manualmente con uvicorn:
```powershell
uvicorn main:app --reload --port 8000
```

- **Interfaz de Chat:** `http://localhost:8000/`
- **Documentación Swagger:** `http://localhost:8000/docs`
- **Monitoreo:** `http://localhost:8000/health`
