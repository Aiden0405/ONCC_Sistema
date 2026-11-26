# Plan maestro de pruebas

## 1. Propósito

Definir cómo se seleccionarán, ejecutarán y registrarán las pruebas del sistema asignado.

## 2. Sistema y versión

- Nombre:
- Tecnología:
- URL o ruta local:
- Versión:
- Base de datos:
- Evaluador:

## 3. Alcance

### Funcional

- Autenticación y autorización.
- Operaciones principales del sistema.
- Validaciones de formularios.
- Persistencia de datos.
- Reportes o exportaciones.
- Navegación y flujo principal.

### No funcional

- Usabilidad básica.
- Rendimiento aceptable.
- Seguridad visible.
- Compatibilidad entre navegador/dispositivo.
- Integridad y recuperación de datos.

## 4. Estrategia

### Pruebas manuales

Se ejecutará un caso a la vez, registrando el resultado y la evidencia.

### Pruebas automatizadas

Solo se automatizarán acciones repetibles y verificables. En el proyecto propio existen actualmente pruebas de:

- Inicio de sesión.
- Validación de contraseñas.
- Rechazo de texto HTML en nombres.
- Validación de números positivos.

## 5. Datos de prueba

- Usuarios válidos:
- Usuarios inválidos:
- Datos válidos:
- Datos inválidos:
- Datos límite:
- Datos que puedan alterar registros:

## 6. Ambientes

| Ambiente | Propósito | Estado |
|---|---|---|
| Desarrollo | Preparar casos | Pendiente |
| Pruebas | Ejecutar evaluación | Pendiente |
| Respaldo | Recuperar datos | Pendiente |

## 7. Clasificación de resultados

- **Aprobado:** el comportamiento coincide con lo esperado.
- **Fallido:** existe una diferencia comprobable.
- **Bloqueado:** una condición impide ejecutar el caso.
- **No ejecutado:** todavía no se realizó.

## 8. Severidad de defectos

- Crítico: impide el uso principal o compromete datos.
- Alto: afecta una función importante.
- Medio: afecta una función secundaria o genera confusión.
- Bajo: problema visual o textual sin bloqueo funcional.
