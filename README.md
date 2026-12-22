# Pre-entrega 7 — API de producción y monitoreo activo

**FastAPI · LangGraph · Redis Stack · Redis Streams · LangSmith · Human-in-the-loop · Python 3.12**

> **Prototipo académico** basado en el orquestador multiagente de la Pre-entrega 6. Los documentos y las métricas de la API de pagos son **ficticios**. La solución incorpora patrones de producción, pero no pretende ser un servicio listo para exponerse públicamente sin controles adicionales.

## 1. Descripción del proyecto

Esta entrega expone el orquestador de la E6 mediante una **API REST asíncrona**. El cliente envía una consulta, recibe inmediatamente un `job_id` y consulta el estado mientras un worker independiente ejecuta el grafo de LangGraph.

El sistema incorpora:

- **FastAPI:** endpoints asíncronos para crear trabajos, consultar su estado y aprobar/rechazar una acción crítica.
- **Redis Stack:** cola de mensajes con Redis Streams, estado de trabajos en hashes y checkpoints de LangGraph con `AsyncRedisSaver`.
- **Orquestación multiagente:** Supervisor, Investigador, Analista, Validación y Síntesis.
- **Human-in-the-loop (HITL):** interrupción obligatoria antes de una publicación ficticia en Redis.
- **LangSmith:** trazas de cada ejecución, llamadas al LLM, herramientas, tokens, costo y latencia.
- **Prueba concurrente:** cinco solicitudes HTTP simultáneas, identificadas en LangSmith con la etiqueta `load-test`.

### Resultados verificados — 21 y 22 de diciembre de 2026

| Indicador | Resultado |
|---|---:|
| Solicitudes de la prueba de carga | **5** |
| Trazas exitosas filtradas como `load-test` | **5 de 5** |
| Latencia P95 del dashboard LangSmith | **25,3 s** |
| Costo total estimado de las cinco ejecuciones | **USD 0,0084** |
| Costo promedio estimado por ejecución | **USD 0,00168** |
| Flujo de rechazo HITL | **`REJECTED` · sin publicación** |
| Flujo de aprobación HITL | **`DONE` · `published`** |
| API y Redis | **`/health` → `ok` / `connected`** |

Los costos se transcribieron de los detalles de las cinco trazas de LangSmith, redondeados a cuatro decimales. El valor **P95 = 25,3 s** proviene del gráfico personalizado de LangSmith configurado con `Percentile → 95`, filtrado por `tags:"load-test"` y trazas raíz.

---

## 2. Arquitectura

### Infraestructura y procesamiento asíncrono

```mermaid
flowchart TB
    CLIENTE["Cliente HTTP"] --> API["FastAPI · POST /tasks"]
    API -->|"202 Accepted + job_id"| CLIENTE
    API --> REDIS[("Redis Stack · estados y Streams")]
    REDIS --> WORKER["Worker asíncrono · hasta 5 consumidores"]
    WORKER --> GRAFO["Orquestador LangGraph · AsyncRedisSaver"]
    GRAFO -. "Trazas y uso de LLM" .-> SMITH["LangSmith"]
    CLIENTE -->|"GET /tasks/{job_id}"| API
    CLIENTE -->|"POST /tasks/{job_id}/approve"| API
```

El endpoint `POST /tasks` **no ejecuta el LLM**: registra el trabajo en Redis y lo encola. Un proceso `worker` independiente realiza la investigación, el análisis y la síntesis. Redis almacena tanto el estado observable del trabajo como los checkpoints necesarios para reanudar LangGraph después de una pausa.

### Flujo multiagente y aprobación humana

```mermaid
flowchart TB
    INICIO([Inicio]) --> SUP{Supervisor}
    SUP -->|"Delegar"| RES["Investigador · búsqueda documental"]
    SUP -->|"Delegar"| ANA["Analista · cálculos de KPI"]
    RES --> VAL["Validación · evidencia y procedencia"]
    ANA --> VAL
    VAL --> SUP
    SUP -->|"Información suficiente"| SIN["Síntesis del informe"]
    SIN --> ACCION{Tipo de acción}
    ACCION -->|"analyze"| DONE([DONE])
    ACCION -->|"publish_report"| PAUSA["interrupt · WAITING_APPROVAL"]
    PAUSA --> HUM{Decisión humana}
    HUM -->|"Aprobar"| PUB["Publicación ficticia en Redis"]
    HUM -->|"Rechazar"| REJ([REJECTED])
    PUB --> DONE
```

La condición de criticidad depende de la operación solicitada (`publish_report`), no de detectar una palabra dentro del texto de la consulta. El informe solo se escribe en Redis **después de la aprobación**; una decisión negativa evita la escritura. El callback de publicación utiliza `SET NX` para prevenir duplicados.

### Persistencia y estados del trabajo

| Estado | Significado |
|---|---|
| `PENDING` | Trabajo recibido y encolado. |
| `RUNNING` | El worker está ejecutando el grafo. |
| `WAITING_APPROVAL` | El grafo se interrumpió antes de una operación crítica. |
| `QUEUED_RESUME` | Se recibió la decisión humana y se encoló la reanudación. |
| `DONE` | Trabajo finalizado correctamente. |
| `REJECTED` | La persona rechazó la operación crítica. |
| `FAILED` | Se capturó una excepción y se persistió el error. |

Cada trabajo tiene un `job_id` único, utilizado además como `thread_id` de LangGraph. La cola usa **Redis Streams**; los checkpoints se guardan mediante **`AsyncRedisSaver`**.

---

## 3. Estructura del repositorio

```text
pre-entrega-7-api-produccion/
├── app/
│   ├── main.py                 # Endpoints FastAPI
│   ├── worker.py               # Consumidores asíncronos de Redis Streams
│   ├── graph.py                # Orquestador E6 + interrupt HITL
│   ├── jobs.py                 # JobStore, estados y cola
│   ├── schemas.py              # Modelos Pydantic de requests/responses
│   ├── config.py               # Configuración y validaciones
│   ├── policy.py               # Política de aprobación y percentiles
│   ├── observability.py        # Exportación de trazas auditables
│   └── orchestrator/
│       ├── state.py
│       ├── services.py
│       └── agents/
│           ├── research_agent.py
│           └── analyst_agent.py
├── data/knowledge_base.json    # Documentos ficticios de la E6
├── scripts/
│   ├── demo_hitl.py            # Prueba de aprobación y rechazo
│   └── load_test.py            # Cinco peticiones concurrentes
├── tests/
├── screenshots/                # Evidencias reales de esta entrega
├── requirements.txt
├── docker-compose.yml
├── Dockerfile
├── .env.example
├── .gitignore
└── README.md
```

## 4. Instalación y configuración

### Requisitos

- Python **3.12+**, VS Code o terminal de Windows PowerShell.
- Docker Desktop en ejecución.
- API key de **OpenAI** para las llamadas al modelo.
- Cuenta y API key de **LangSmith** para observar las ejecuciones.

### Preparar el proyecto

Desde la carpeta raíz:

```powershell
py -3.12 -m venv .venv
```

<img width="886" height="66" alt="image" src="https://github.com/user-attachments/assets/0de76a8f-63a9-4638-bfa5-08ff4b5f311c" />

```powershell
.\.venv\Scripts\Activate.ps1
```
<img width="886" height="81" alt="image" src="https://github.com/user-attachments/assets/79b0f4f2-d72c-4e25-a782-983e673230b6" />

```powershell
python -m pip install -r requirements.txt
```
<img width="886" height="471" alt="image" src="https://github.com/user-attachments/assets/19aa2f4c-9ace-4332-95d7-b5b1a8c46064" />

```powershell
Copy-Item .env.example .env
```
<img width="886" height="93" alt="image" src="https://github.com/user-attachments/assets/2d1f3d24-db9e-4028-8e40-d853f6d98f44" />

En `.env` configurá tus valores privados. Este es un ejemplo **sin credenciales reales**:

```dotenv
OPENAI_API_KEY=REEMPLAZAR_OPENAI
OPENAI_MODEL=gpt-4o-mini
ADMIN_APPROVAL_KEY=REEMPLAZAR_POR_SECRETO_LARGO
REDIS_URL=redis://localhost:6379/0
WORKER_CONCURRENCY=5
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=REEMPLAZAR_LANGSMITH
LANGSMITH_PROJECT=CoderHouseE7
```

**Configuración de la sesión verificada:** se utilizó el agente `CoderHouse E7` en el entorno `Local` de LangSmith. Si nuestra cuenta opera en la región AWS correspondiente, configurar también el endpoint de esa región (por ejemplo `LANGSMITH_ENDPOINT=https://aws.api.smith.langchain.com`) y mantener la configuración de conexión al agente que ya funcione en nuestro workspace. Las variables de identificación del agente y del proyecto dependen de esa configuración; **no se debe reemplazar una configuración de trazas que ya esté funcionando solo para copiar el ejemplo**.

Para generar una clave de aprobación privada:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

**Nunca subir `.env` al repositorio ni incluir sus valores en capturas.**

### Iniciar Redis Stack, FastAPI y worker

```powershell
docker compose up -d --build
```

<img width="886" height="309" alt="image" src="https://github.com/user-attachments/assets/7b177b6b-10eb-4004-a780-14ab8b651bac" />

```powershell
docker compose ps
```
<img width="886" height="108" alt="image" src="https://github.com/user-attachments/assets/ef32cd23-1a03-4f49-a1de-0420fd1ca39c" />

Si modificaste el `.env` después de crear los contenedores:

```powershell
docker compose up -d --force-recreate api worker
```

Verificar la API:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

<img width="886" height="147" alt="image" src="https://github.com/user-attachments/assets/d9eac303-06f6-4ecc-835e-b61f37b4c134" />

**Resultado observado:** `status = ok`, `redis = connected`; los servicios `api`, `worker` y `redis` estaban levantados y Redis figuraba `healthy`.

La documentación interactiva está disponible en **http://127.0.0.1:8000/docs** mientras la API se ejecuta localmente.

<img width="824" height="494" alt="image" src="https://github.com/user-attachments/assets/eb2d44c9-ecee-4bb2-b027-a97985f78ef8" />

---

## 5. Pruebas funcionales de la API

### Crear una tarea asíncrona

El contrato del endpoint es `POST /tasks`, con los campos `question`, `action` (`analyze` o `publish_report`) y, opcionalmente, `batch_id`.

Ejemplo para PowerShell (con caracteres ASCII para evitar diferencias de codificación entre versiones de Windows PowerShell):

```powershell
$body = @{
    question = "Compara octubre y noviembre de 2026 de la API de pagos: tasa de errores 5xx, latencia p95 y politica de calidad."
    action = "analyze"
} | ConvertTo-Json -Compress

$bodyBytes = [System.Text.Encoding]::UTF8.GetBytes($body)

$job = Invoke-RestMethod `
    -Method Post `
    -Uri "http://127.0.0.1:8000/tasks" `
    -ContentType "application/json; charset=utf-8" `
    -Body $bodyBytes

$job | Format-List
```

**Resultado observado:** HTTP `202`, `job_id` generado y `status=PENDING`, sin esperar a que termine el análisis.

### Consultar el estado

```powershell
$result = Invoke-RestMethod "http://127.0.0.1:8000/tasks/$($job.job_id)"
$result | Format-List
```

La prueba real recorrió **`PENDING → RUNNING → DONE`**. En `DONE`, la API devolvió la síntesis del análisis, sin error, con información de validación y trazabilidad.

Para depurar fallos del worker:

```powershell
docker compose logs worker --tail=80
```

> Nota de codificación: una prueba realizada desde Windows PowerShell mostró acentos mal decodificados (`ComparÃ¡`). No afectó la ejecución; para solicitudes con caracteres no ASCII es preferible enviar bytes UTF-8 correctamente generados o usar un cliente JSON como `httpx`, que ya utiliza el script de carga.

---

## 6. Human-in-the-loop (HITL)

La operación `publish_report` requiere aprobación externa obligatoria. La pausa se implementa con `interrupt()` y la continuación con `Command(resume=...)`, conservando el checkpoint en Redis.

Ejecutar la demostración interactiva:

```powershell
python scripts/demo_hitl.py
```

El script espera `WAITING_APPROVAL`, muestra la vista previa y pregunta si se autoriza la publicación ficticia. Luego llama a `POST /tasks/{job_id}/approve`, enviando el encabezado privado `X-Approval-Key` y un cuerpo JSON `{"approved": true|false}`.

### Resultado real: rechazo

Al responder **`n`** (o dejar el valor predeterminado), se observó:

```text
Decisión enviada: approved=False
Estado final: REJECTED
Publicación: None
```

![Rechazo de la publicación crítica](screenshots/04_hitl_rechazo.png)

### Resultado real: aprobación

Al responder **`s`**, se observó:

```text
Decisión enviada: approved=True
Estado final: DONE
Publicación: published
```

![Aprobación y publicación ficticia](screenshots/05_hitl_aprobacion.png)

Ambos caminos fueron probados mediante la API y el worker reales. La publicación del ejemplo únicamente escribe el informe en Redis; **no ejecuta pagos ni publica en sistemas externos**.

---

## 7. Observabilidad con LangSmith

El worker adjunta a las trazas `job_id`, `action` y `batch_id`, además de etiquetas como `coderhouse-e7` y `load-test`. LangSmith permite inspeccionar las llamadas al Supervisor, los especialistas, herramientas y LLM.

La sesión verificada se encuentra en **CoderHouse E7 → Local → Tracing**. Las trazas incluyen `E7_orquestador`, llamadas a `ChatOpenAI` con `gpt-4o-mini` y herramientas como `search_internal_documents` y `calculate_kpi_comparison`.

### Prueba de cinco peticiones concurrentes

Con Docker y las API keys configuradas:

```powershell
python -m scripts.load_test
```

El script usa `asyncio.gather()` para enviar **cinco POST concurrentes**, asigna un `job_id` a cada trabajo, los agrupa mediante `batch_id` y consulta sus estados hasta completarlos. Genera un reporte local en `results/` (excluido de Git).

En LangSmith se aplicó el filtro **`tag:"load-test"`**, bajo `Tracing → Traces`, y se verificaron **cinco trazas raíz exitosas**.

![Cinco ejecuciones exitosas en LangSmith](screenshots/01_langsmith_5_trazas.webp)

### Costos individuales medidos por LangSmith

Los siguientes importes se leyeron de los detalles de las cinco ejecuciones. Los valores de pantalla están redondeados a cuatro decimales:

| Ejecución | Latencia registrada | Costo estimado (USD) |
|---|---:|---:|
| 1 | 22,92 s | 0,0017 |
| 2 | 25,04 s | 0,0016 |
| 3 | 22,09 s | 0,0018 |
| 4 | 24,53 s | 0,0016 |
| 5 | 27,61 s | 0,0017 |
| **Total / resumen** | **5 ejecuciones exitosas** | **0,0084** |

**Costo promedio estimado:** USD **0,00168** por ejecución. Es el costo registrado por LangSmith para las llamadas del modelo, **no** el costo integral de infraestructura, Docker o Redis.

La captura siguiente muestra el desglose de **una** traza (ejecución 1), con su duración, tokens y costo. Los importes de las otras cuatro trazas fueron transcritos desde la misma interfaz, pero **no contamos con capturas individuales de ellas en este paquete**.

![Detalle de una traza: tokens y costo en LangSmith](screenshots/02_langsmith_costo_una_traza.webp)

### Latencia P95 — medida del dashboard

Se creó un gráfico personalizado en **Dashboards → CoderHouse E7 - Prueba de carga**, con esta configuración:

| Parámetro | Valor |
|---|---|
| Agent | `CoderHouse E7` |
| Environment | `Local` |
| Métrica | `P95 latency` |
| Aggregation | `Percentile` |
| Percentil | `95` |
| Alcance | `Traces` · `in root run` |
| Filtro | `tags:"load-test"` |
| Trazas visibles en vista previa | **5** |

**Resultado mostrado directamente por LangSmith: P95 = 25,3 segundos.**

![Dashboard personalizado con latencia P95](screenshots/03_langsmith_p95_dashboard.webp)

La siguiente captura confirma que el gráfico utiliza el percentil **95**, con el filtro `load-test` aplicado sobre trazas raíz:

![Configuración del gráfico P95 en LangSmith](screenshots/03b_langsmith_p95_configuracion.webp)

**Aclaración metodológica:** si se aplica *nearest-rank* sobre las cinco duraciones individuales visibles, el P95 calculado localmente es **27,61 s**. Ese resultado no coincide con los **25,3 s** que muestra el dashboard. Para la evidencia exigida se reporta explícitamente **25,3 s como valor de LangSmith**; no atribuimos la diferencia a una fórmula específica de la plataforma que no hayamos comprobado. El script de carga también calcula latencias desde el cliente, que son métricas distintas de la latencia de trazas.

### Interpretación de observabilidad

Las trazas permiten distinguir el tiempo dedicado a la orquestación, investigación, análisis, validación y síntesis, así como las invocaciones a modelos y herramientas. Las cinco solicitudes de la prueba de carga terminaron sin error y tuvieron latencias de aproximadamente 22 a 28 segundos en LangSmith. Las capturas generales de Monitoring sirven como contexto, pero las evidencias principales de la entrega son las cinco trazas filtradas, los costos individuales y el P95 del dashboard personalizado.

---

## 8. Pruebas automatizadas

Ejecutar desde la raíz del proyecto:

```powershell
python -m pytest -v
```

El repositorio incluye pruebas del servicio de consulta, cálculos de KPI, validez de fuentes, estados, políticas de aprobación, percentiles y comportamiento HITL del grafo. Las pruebas unitarias con modelos simulados **no sustituyen** las verificaciones reales de FastAPI, Redis y LangSmith descritas arriba.

**Nota:** este README no declara una cantidad de tests aprobados para E7 porque todavía no se incorporó la salida real de `pytest` ejecutada en el entorno de entrega. Agregá ese resultado solo después de verificarlo.

## 9. Seguridad y limitaciones

- No subir `.env`, `.venv/`, dumps de Redis, claves privadas ni archivos con credenciales.
- Las trazas pueden incluir preguntas y resultados: no enviar datos sensibles o personales no autorizados a LangSmith.
- `ADMIN_APPROVAL_KEY` protege el endpoint de aprobación como mecanismo didáctico. Un despliegue real requeriría autenticación de usuarios, autorización por rol, TLS, auditoría, rate limiting y protección contra abuso.
- Redis Stack se usa para la cola, el estado del trabajo y los checkpoints. Un entorno de producción necesitaría backups y políticas de recuperación adicionales.
- Se registra `FAILED` cuando un error del agente es capturado por el worker. Redis Streams y la recuperación de mensajes pendientes permiten manejar determinadas interrupciones de los consumidores.
- La publicación crítica es ficticia: una escritura idempotente en Redis. No hay operaciones financieras reales.
- Los resultados de costo y latencia pertenecen a **cinco ejecuciones de laboratorio**, no a un benchmark representativo de producción.

## 10. Referencias técnicas

- [FastAPI — funciones asíncronas](https://fastapi.tiangolo.com/async/)
- [LangGraph — interrupciones y reanudación](https://docs.langchain.com/oss/python/langgraph/interrupts)
- [Redis — integración con LangGraph](https://redis.io/docs/latest/integrate/langgraph/)
- [Redis Streams](https://redis.io/docs/latest/develop/data-types/streams/)
- [LangSmith — seguimiento de costos](https://docs.langchain.com/langsmith/cost-tracking)
