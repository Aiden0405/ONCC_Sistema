# Plan de aceptación

## 1. Datos generales

- Sistema evaluado:
- Equipo responsable:
- Entorno de evaluación:
- Fecha:
- Evaluador externo:

## 2. Objetivo

Confirmar si el sistema evaluado cumple los requisitos seleccionados y si puede considerarse aceptado para la operación prevista.

## 3. Alcance

### Dentro del alcance

- Requisitos funcionales seleccionados:
- Requisitos no funcionales seleccionados:
- Navegadores o dispositivos:
- Usuarios y roles:
- Datos de prueba:

### Fuera del alcance

-
-

## 4. Participantes

| Rol | Persona | Responsabilidad |
|---|---|---|
| Líder del plan |  | Coordina y registra |
| Usuario evaluador |  | Ejecuta pruebas funcionales |
| Técnico |  | Prepara ambiente y datos |
| Observador |  | Registra incidencias |

## 5. Criterios de entrada

- [ ] Sistema instalado.
- [ ] Requisitos y versión/commit evaluado identificados.
- [ ] Usuarios y datos sintéticos preparados.
- [ ] Base de pruebas exclusiva confirmada (si aplica).
- [ ] Casos de prueba aprobados.
- [ ] Accesos autorizados y evidencia disponible.

## 6. Orden de ejecución

| Orden | Nivel | Propósito | Ejecutado / evidencia |
|---:|---|---|---|
| 1 | Unitaria / componente | Verificar funciones y reglas aisladas |  |
| 2 | Integración | Verificar colaboración entre componentes con datos controlados |  |
| 3 | Humo | Confirmar rutas y flujos mínimos después de desplegar |  |
| 4 | Funcional / API | Comparar operaciones y respuestas con requisitos |  |
| 5 | Interfaz (UI), si aplica | Comprobar navegación y presentación en navegador |  |
| 6 | Rendimiento, si está dentro del alcance | Medir bajo carga acordada y autorizada |  |
| 7 | Aceptación | Usuario/evaluador confirma criterios de aceptación |  |
| 8 | Regresión final | Repetir pruebas automatizadas pertinentes y registrar versión |  |

No usar una prueba de carga como prueba de humo, ni declarar aceptado el sistema porque pase pytest. Completar solo los niveles que están dentro del alcance y marcar el resto como No ejecutado.

## 7. Criterios de aceptación

- Ningún defecto crítico o bloqueante permanece abierto, salvo decisión formal documentada.
- El porcentaje exigido por el evaluador fue alcanzado: ______.
- Los casos críticos fueron aprobados.
- Los resultados están asociados a evidencia y a una versión del sistema.
- La implantación pudo completarse según el manual.

## 8. Matriz de aceptación

| Requisito | Caso | Resultado esperado | Resultado obtenido | Estado | Evidencia |
|---|---|---|---|---|---|
| RF-001 | CP-001 |  |  | Pendiente |  |

## 9. Incidencias

| ID | Caso | Severidad | Descripción | Evidencia | Responsable | Estado |
|---|---|---|---|---|---|---|

## 10. Decisión

- [ ] Aceptado
- [ ] Aceptado con observaciones
- [ ] Rechazado

Responsable de aprobación:

Firma:

Fecha:
