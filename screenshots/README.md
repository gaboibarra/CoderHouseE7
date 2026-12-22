# Evidencias pendientes de ejecución real

Esta carpeta **no contiene capturas inventadas**. Las imágenes se tomarán tras ejecutar
las cinco peticiones concurrentes y el flujo HITL.

Guardar aquí:

- `01_langsmith_trazas.png`: lista de 5 trazas del mismo `batch_id`.
- `02_langsmith_costo_por_ejecucion.png`: costo de cada ejecución con token usage.
- `03_langsmith_latencia_p95.png`: dashboard filtrado a la corrida, p95 del servidor.
- `04_hitl_pausa.png`: estado WAITING_APPROVAL en la API.
- `05_hitl_aprobacion.png`: aprobación y transición a DONE (o REJECTED si se rechaza).
- `06_tests.png`: pytest con pruebas aprobadas.

**No subir claves, headers X-Approval-Key ni datos personales.**
