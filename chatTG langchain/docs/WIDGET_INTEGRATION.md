# Integración del widget ChatTG — Tránsito de Girón

El widget es autocontenido y usa **Shadow DOM**, por lo que no entra en conflicto con los estilos del portal `https://transitodegiron.com.co/`.

## Snippet de integración (1 línea)

Pegue este bloque justo antes del cierre `</body>` de cada página del portal oficial:

```html
<script src="https://chatTG.giron.gov.co/static/widget/chattg-widget.js" data-api-url="https://api.giron.gov.co/api/v1/chat/messages" data-tenant-id="giron" data-bottom-offset="92px" data-right-offset="24px" data-show-diagnostics="false" defer></script>
```

> Ajuste `src` y `data-api-url` a los dominios reales de despliegue de la API y el widget. `data-show-diagnostics="false"` oculta latencia y badges técnicos para el ciudadano; póngalo en `"true"` solo en entornos de QA/demo.

## Atributos disponibles

| Atributo | Default | Descripción |
|---|---|---|
| `data-api-url` | (requerido) | Endpoint `POST /api/v1/chat/messages` |
| `data-tenant-id` | `giron` | Identificador del organismo |
| `data-bottom-offset` | `92px` | Despliegue vertical del lanzador (deja espacio al WhatsApp) |
| `data-right-offset` | `24px` | Despliegue horizontal del lanzador |
| `data-show-diagnostics` | `false` | Muestra latencia y badges VERIFICADO/ACLARACIÓN/SIN EVIDENCIA/BLOQUEADO |

## Requisitos del backend (CORS)

El origen del portal debe estar registrado en `Settings.cors_origins` (`app/core/config.py`) para que las peticiones `POST` desde el widget no fallen por CORS. Por defecto se incluyen:

- `https://transitodegiron.com.co`
- `https://www.transitodegiron.com.co`
- `http://127.0.0.1:8000`
- `http://localhost:8000`

## Vista previa local

```powershell
# Levantar la API
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000

# Abrir el entorno de demo/pruebas
start http://127.0.0.1:8000/
```

El widget se monta en la esquina inferior derecha (`bottom: 92px`, `right: 24px`) para quedar por encima del botón flotante de WhatsApp (`bottom: 24px`, `right: 24px`).
