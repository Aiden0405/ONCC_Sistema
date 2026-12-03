# Registro de base de datos de pruebas

## 1. Propósito y advertencia

Este documento identifica qué base puede usarse para una ejecución y registra su aislamiento. Los archivos SQLite y respaldos que ya existen en el repositorio **no se consideran bases de prueba** por el hecho de estar disponibles.

La prueba `tests/integration/test_auth_integration.py` crea y confirma un usuario. Su fixture utiliza la configuración de base de datos cargada por la aplicación y no elimina ese usuario. Solo ejecutarla contra una base temporal/exclusiva para pruebas, con autorización y datos sintéticos.

## 2. Inventario observado del proyecto

| Recurso | Ubicación indicada | Uso en pruebas | Estado |
|---|---|---|---|
| SQLite de aplicación | `instance/oncc_sistema.db` | No usar sin confirmar aislamiento y contenido | No verificado como BD de pruebas |
| SQLite local | `oncc_sistema.db` | No usar sin confirmar aislamiento y contenido | No verificado como BD de pruebas |
| Respaldo PostgreSQL | `database/oncc_oficial.backup` | No restaurar sobre una BD existente; usar solo copia aislada y autorizada | Pendiente |
| Respaldo de seguridad | `oncc_seguridad.backup` | No restaurar sobre una BD existente; contiene potencialmente datos sensibles | Pendiente |
| Respaldo principal | `oncc_sistema.backup` | No restaurar sobre una BD existente; contiene potencialmente datos sensibles | Pendiente |
| Ambiente de pruebas PostgreSQL | Nombre/host: completar fuera del repositorio | Destino de pruebas integradas tras verificar aislamiento | Pendiente |

No añadir credenciales, cadenas de conexión completas, datos personales ni volcados a este registro.

## 3. Preparación de una BD exclusiva

Antes de ejecutar una prueba marcada `database`, completar y verificar:

| Verificación | Valor / evidencia |
|---|---|
| Nombre de base de negocio de pruebas | Pendiente |
| Nombre de base de seguridad de pruebas | Pendiente |
| Host/instancia autorizada (sin secretos) | Pendiente |
| Responsable que confirmó el aislamiento | Pendiente |
| Esquema y migraciones preparados | Pendiente |
| Datos sintéticos cargados | Pendiente |
| Método de limpieza o recreación | Pendiente |
| Respaldo previo de la BD de pruebas | Pendiente |

Configuración local típica mediante variables de entorno (ajustar a la infraestructura aprobada):

```powershell
$env:DB_NAME = 'oncc_test'
$env:DB_NAME_SEGURIDAD = 'oncc_seguridad_test'
```

No continuar si esos nombres apuntan a una base de producción, compartida o desconocida. Las variables no crean ni validan por sí solas el esquema.

## 4. Pruebas según dependencia de base de datos

| Ejecución | Comando | Requisito de base |
|---|---|---|
| Unitarias/componentes | `.\venv\Scripts\python.exe -m pytest tests -m "unit and not integration" -q` | No requiere BD institucional; tests pueden crear estructuras SQLite aisladas |
| Integración aislada | `.\venv\Scripts\python.exe -m pytest tests -m "integration and not database" -q` | La migración usa SQLite temporal |
| Login integrado con escritura | `.\venv\Scripts\python.exe -m pytest tests\integration\test_auth_integration.py -m database -v` | Requiere BD de pruebas exclusiva, preparada y con esquema/datos mínimos |
| Regresión sin pruebas de BD | `.\venv\Scripts\python.exe -m pytest tests -m "not database" -q` | Recomendado para CI cuando no se provisiona BD desechable |

La regresión completa `pytest tests` incluye la prueba de login que escribe datos. No ejecutarla sin verificar la configuración efectiva.

## 5. Registro de ejecución

| Campo | Completar al ejecutar |
|---|---|
| Fecha/hora y zona horaria |  |
| Commit o versión del sistema |  |
| Tipo de prueba | Unitaria / Integración / Humo / API / UI / Rendimiento / Aceptación |
| Ambiente |  |
| Base usada (solo nombre lógico) |  |
| Comando/caso ejecutado |  |
| Resultado y conteo |  |
| Evidencia / ruta del reporte |  |
| Incidencias |  |
| Responsable |  |

## 6. Lista de control

- [ ] Se confirmó que la base es exclusiva y desechable.
- [ ] Se verificaron ambas bases si la configuración usa un bind de seguridad.
- [ ] Los datos son sintéticos o están anonimizados con autorización.
- [ ] Se aplicó el esquema requerido sin modificar una BD de operación.
- [ ] Se guardó la salida de pruebas y el identificador de versión.
- [ ] Se documentaron limpieza, respaldo y restauración en la base de pruebas.
