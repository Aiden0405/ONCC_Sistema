# Plan maestro de pruebas

## 1. Control del documento

| Campo | Valor |
|---|---|
| Sistema | ONCC / sistema asignado para evaluación |
| Versión o commit evaluado | Completar antes de ejecutar |
| Responsable | Completar |
| Fecha y ambiente | Completar |
| Base de datos | Identificar y confirmar que sea exclusiva de pruebas |

Este plan define el orden de ejecución y cómo registrar resultados. No afirma que los casos manuales, de aceptación, interfaz o rendimiento ya se hayan ejecutado.

## 2. Objetivo y alcance

Comprobar requisitos seleccionados mediante verificaciones repetibles, de menor riesgo a mayor impacto:

1. Validación estática y descubrimiento de pruebas.
2. Pruebas unitarias/de componentes.
3. Pruebas de integración.
4. Pruebas de humo.
5. Pruebas funcionales manuales y de API.
6. Pruebas de interfaz, si existe herramienta y casos configurados.
7. Pruebas de rendimiento, en ambiente autorizado y aislado.
8. Pruebas de aceptación contra los requisitos.
9. Regresión final y cierre de evidencias.

## 3. Tipos de prueba y límites

| Tipo | Qué demuestra | Estado en ONCC | Evidencia |
|---|---|---|---|
| Unitaria / componente | Una función o controlador aislado, generalmente con dependencias simuladas | Automatizada con pytest | Salida pytest / JUnit |
| Integración | Interacción real entre piezas o esquema en una base aislada | Migración con SQLite temporal; login integrado separado y con escritura a BD | Salida pytest y configuración segura del ambiente |
| Humo | La app registra rutas y controles esenciales responden | Automatizada, alcance pequeño | Salida pytest |
| API / backend | Respuesta de endpoints con datos y permisos conocidos | Casos automatizados o manuales según el caso | Código HTTP, respuesta y datos usados |
| Interfaz (UI) | Flujo observado en navegador y presentación | Playwright/Selenium no configurados en este repositorio | Capturas o reporte de navegador, solo si se prepara |
| Rendimiento | Tiempos y comportamiento bajo una carga definida | `tests/performance/locustfile.py` solo consulta `/`; es una muestra, no benchmark ni criterio de aceptación | CSV/reporte de Locust con ambiente y carga |
| Aceptación | Requisito acordado satisfecho por usuario/evaluador | Plan y plantilla disponibles; los resultados deben completarse al ejecutar | Matriz requisito-caso y evidencia |

Una prueba de seguridad puede pertenecer a más de un nivel; por ejemplo, una autorización probada con dependencias simuladas es un componente automatizado, no una prueba de penetración.

## 4. Ambiente y datos

- Separar desarrollo, pruebas y producción.
- Usar cuentas y registros sintéticos; no copiar datos personales reales.
- Las pruebas marcadas `database` pueden crear datos persistentes en la base configurada. Solo ejecutarlas después de confirmar una base de pruebas exclusiva y preparada.
- No usar los archivos SQLite, respaldos ni las bases configuradas para desarrollo/operación como destino de la suite.
- Documentar motores, versiones, configuración y limpieza en `05_Base_Datos/Registro_Base_Pruebas.md`, sin escribir contraseñas ni secretos.
- Para rendimiento, solicitar autorización y acordar host, concurrencia, duración y límites antes de generar tráfico.

## 5. Comandos de referencia para ONCC

Desde PowerShell en la raíz del repositorio:

```powershell
.\venv\Scripts\python.exe -m compileall -q app migrations tests
.\venv\Scripts\python.exe -m pytest --collect-only -q
.\venv\Scripts\python.exe -m pytest tests -m "unit and not integration" -q
.\venv\Scripts\python.exe -m pytest tests -m "integration and not database" -q
.\venv\Scripts\python.exe -m pytest tests -m smoke -q
```

La integración que crea un usuario solo se ejecuta tras aislar la base:

```powershell
.\venv\Scripts\python.exe -m pytest tests\integration\test_auth_integration.py -m database -v
```

Regresión automatizada segura para un entorno sin base dedicada:

```powershell
.\venv\Scripts\python.exe -m pytest tests -m "not database" -q
```

La suite completa (`pytest tests`) incluye las pruebas `database`; no ejecutarla contra una base real, compartida o con datos institucionales.

## 6. Criterios de entrada y salida

### Entrada

- Requisitos y versión identificados.
- Ambiente y base de pruebas confirmados.
- Casos priorizados y datos de prueba disponibles.
- Accesos autorizados.

### Salida

- Resultado de cada caso: Aprobado, Fallido, Bloqueado o No ejecutado.
- Defectos con pasos reproducibles, severidad y evidencia.
- Pruebas bloqueadas/no ejecutadas explicadas.
- Ningún defecto crítico abierto para aceptación, salvo decisión documentada del evaluador.
- Reporte de ejecución asociado al commit o versión evaluada.

## 7. Registro de defectos

| Severidad | Criterio |
|---|---|
| Crítica | Riesgo grave de seguridad/datos o sistema no utilizable |
| Alta | Función principal rota o control importante ausente |
| Media | Función secundaria incorrecta o flujo importante con alternativa |
| Baja | Texto, presentación o inconveniente menor |

## 8. Resultado de cada caso

- **Aprobado:** coincide con el resultado esperado.
- **Fallido:** existe una diferencia reproducible.
- **Bloqueado:** una condición externa impide ejecutarlo.
- **No ejecutado:** todavía no se ha intentado.

La existencia de un test o de un pipeline no equivale a haber completado aceptación ni a haber ejecutado pruebas de rendimiento.
