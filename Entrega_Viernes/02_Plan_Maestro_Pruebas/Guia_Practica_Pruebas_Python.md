# Guía práctica: probar un sistema Python

Guía de preparación para practicar con ONCC y después evaluar otro sistema Python. Los ejemplos asumen Windows PowerShell.

## 1. Herramientas que ya tienes en ONCC

Usa el entorno virtual del proyecto, no instales paquetes globalmente.

| Herramienta | Estado en `venv` | Para qué sirve |
|---|---|---|
| Python 3.12 | Instalado | Ejecutar el proyecto y las pruebas |
| pytest 8.3 | Instalado | Pruebas unitarias e integración |
| requests 2.34 | Instalado | Probar endpoints HTTP desde Python |
| Locust 2.44 | Instalado | Pruebas de carga autorizadas |
| Bandit 1.9 | Instalado | Revisión estática básica de seguridad |
| Playwright | No instalado | Automatización de navegador |
| Selenium | No instalado | Automatización de navegador |
| pytest-cov | No instalado | Medir cobertura de código |

No necesitas instalar PHPUnit ni Guzzle: son herramientas del ecosistema PHP. Postman también es opcional; para automatizar peticiones HTTP ya está instalado `requests`.

## 2. Regla importante: usa una base de datos de pruebas

La prueba actual de inicio de sesión crea y confirma un usuario `pytest_auth_...`. Su fixture no cambia `SQLALCHEMY_DATABASE_URI` ni elimina ese usuario. **No ejecutes esa prueba contra la base de datos real o compartida.**

Antes de ejecutar la prueba de integración:

- Configura una base de datos separada y desechable para pruebas.
- Asegúrate de que tenga las tablas y datos mínimos requeridos.
- Configura `DB_NAME` y, si aplica, `DB_NAME_SEGURIDAD` para que apunten a las bases de prueba.
- No copies datos personales reales a la base de pruebas.

La prueba de validación de entradas no necesita conectarse a la base y es segura para practicar por separado.

## 3. Orden profesional de ejecución en ONCC

Abre PowerShell en la raíz del proyecto:

```powershell
Set-Location 'C:\Users\aiden\Documents\Project ONCC\ONCC_Sistema'
```

Confirma Python y pytest:

```powershell
.\venv\Scripts\python.exe --version
.\venv\Scripts\python.exe -m pytest --version
```

### Paso 1: comprobar sintaxis y descubrir los casos

```powershell
.\venv\Scripts\python.exe -m compileall -q app migrations tests
.\venv\Scripts\python.exe -m pytest --collect-only -q
```

La primera orden detecta errores de sintaxis; la segunda lista los tests sin ejecutarlos.

### Paso 2: pruebas unitarias y de componentes

Comprueban reglas y componentes aislados; muchos controladores se prueban con dependencias simuladas.

```powershell
.\venv\Scripts\python.exe -m pytest tests -m "unit and not integration" -v
```

Para concentrarse en validaciones de entrada:

```powershell
.\venv\Scripts\python.exe -m pytest .\tests\unit\test_input_validation.py -k password -v
```

### Paso 3: pruebas de integración seguras

La prueba de migración usa SQLite temporal y no necesita conectarse a una base institucional:

```powershell
.\venv\Scripts\python.exe -m pytest tests -m "integration and not database" -v
```

La prueba de login integrada se marca `database` porque escribe datos. **No la ejecutes** hasta confirmar una base exclusiva, desechable y preparada; pasos en `05_Base_Datos/Registro_Base_Pruebas.md`.

```powershell
.\venv\Scripts\python.exe -m pytest .\tests\integration\test_auth_integration.py -m database -v
```

### Paso 4: prueba de humo

Verifica rápidamente que rutas clave estén registradas y controles básicos respondan:

```powershell
.\venv\Scripts\python.exe -m pytest tests -m smoke -v
```

Una prueba de humo no reemplaza recorrer todos los flujos funcionales.

### Paso 5: pruebas funcionales y de API

Ejecuta los casos asociados a requisitos, con datos de prueba conocidos. La sección 5 muestra cómo probar un endpoint con `requests`. Registra método, ruta, datos, respuesta esperada/obtenida y evidencia.

### Paso 6: pruebas de interfaz (UI), si están configuradas

El repositorio no incluye una suite `tests/ui` configurada ni Playwright/Selenium. No ejecutes el comando sugerido más abajo hasta crear casos y preparar el navegador; si no está en el alcance, marca UI como No ejecutado.

### Paso 7: pruebas de rendimiento, si están autorizadas

Ejecuta Locust solo contra desarrollo/pruebas propios, con carga y duración acordadas (ver sección 7). El `tests/performance/locustfile.py` actual solo consulta `/`; no valida umbrales de rendimiento ni representa una carga realista.

### Paso 8: aceptación

Compara los resultados con criterios acordados y completa la matriz en `01_Plan_Aceptacion/Plan_Aceptacion.md`. Las pruebas de aceptación requieren resultados y evidencia reales; tener la plantilla no significa que estén aprobadas.

### Paso 9: regresión automatizada

Comando rutinario recomendado cuando no existe base de datos desechable configurada:

```powershell
.\venv\Scripts\python.exe -m pytest tests -m "not database" -q
```

Para correr la suite completa (incluida la integración que escribe en la base configurada), confirma y registra primero el aislamiento de ambas bases de datos.

Un resultado verde solo indica que esos tests pasaron en ese entorno; no demuestra por sí mismo el cumplimiento de todos los requisitos.

## 4. Cómo crear un caso de prueba

Por cada comportamiento que vas a probar, escribe:

1. **ID y objetivo:** por ejemplo, `CP-LOGIN-01 - acceso con credenciales válidas`.
2. **Precondiciones:** sistema disponible y usuario preparado.
3. **Datos:** qué entrada usarás.
4. **Pasos:** acciones concretas, en orden.
5. **Resultado esperado:** qué debe mostrar o guardar el sistema.
6. **Resultado obtenido:** qué ocurrió realmente.
7. **Estado:** aprobado, fallido, bloqueado o no ejecutado.
8. **Evidencia:** captura, respuesta HTTP o salida del test.

Ejemplo:

| Campo | Ejemplo |
|---|---|
| ID | CP-AUTH-01 |
| Objetivo | Iniciar sesión con un usuario de prueba válido |
| Precondición | Existe un usuario activo en la base de pruebas |
| Datos | Correo y contraseña de prueba |
| Resultado esperado | El sistema permite el acceso y muestra la página inicial privada |
| Resultado obtenido | Se completa después de ejecutar la prueba |
| Evidencia | Captura sin mostrar la contraseña |

También prepara casos negativos: contraseña incorrecta, campos vacíos, datos con formato inválido, usuario sin permiso y valores límite. No ataques sistemas ni intentes evadir controles fuera del alcance autorizado.

## 5. Probar una API con pytest y requests

Esto sirve para un sistema Python o PHP si te dan permiso y una URL de pruebas. `requests` ya está instalado en tu entorno actual.

Crea un archivo `tests/test_api.py` dentro del proyecto que estés evaluando:

```python
import requests


BASE_URL = "http://127.0.0.1:5000"


def test_pagina_principal_responde():
    response = requests.get(f"{BASE_URL}/", timeout=5)

    assert response.status_code == 200
```

Adapta la URL y el resultado esperado al proyecto asignado. No asumas que todos usan el puerto 5000 ni que la ruta `/` existe.

Ejecuta ese archivo desde el entorno virtual del sistema asignado:

```powershell
.\.venv\Scripts\python.exe -m pytest .\tests\test_api.py -v
```

Para una API, registra como mínimo método, ruta, datos enviados, código HTTP esperado y campos relevantes de la respuesta. Usa usuarios y registros de prueba; evita enviar operaciones que borren o alteren datos reales.

## 6. Probar interfaz (UI)

Para empezar, no necesitas automatizar el navegador:

1. Inicia el sistema según su guía.
2. Prueba manualmente los flujos principales.
3. Compara cada resultado con los requisitos.
4. Registra pasos, resultado y evidencia.

Instala Playwright solo si te solicitan pruebas automatizadas de navegador:

```powershell
.\.venv\Scripts\python.exe -m pip install pytest-playwright
.\.venv\Scripts\python.exe -m playwright install chromium
```

La descarga del navegador ocupa espacio. No la hagas hasta saber que la evaluación requiere interfaz automatizada. Selenium también requiere preparar un navegador y su controlador; no hace falta instalar ambos frameworks.

La aceptación se gestiona por separado en `01_Plan_Aceptacion/Plan_Aceptacion.md`: confirma requisitos y criterios acordados, no solo que las pantallas se vean bien.

## 7. Herramientas ya disponibles: carga y seguridad

### Locust

El proyecto tiene un ejemplo básico en `tests/performance/locustfile.py`. Solo ejecútalo contra un entorno propio o autorizado y con una carga pequeña:

```powershell
New-Item -ItemType Directory -Force .\reports | Out-Null
.\venv\Scripts\python.exe -m locust -f .\tests\performance\locustfile.py --host http://127.0.0.1:5000 --headless -u 5 -r 1 -t 1m --csv .\reports\locust
```

La muestra solicita la página `/` con una carga pequeña durante un minuto; no tiene umbral de aprobación ni mide los flujos autenticados. Revisa los archivos CSV generados. Para evaluar otro sistema, confirma autorización, host, rutas y límites con el responsable. No ejecutes pruebas de carga sobre una web ajena sin permiso explícito.

### Bandit

Ejecuta el análisis estático básico:

```powershell
.\venv\Scripts\python.exe -m bandit -r .\app
```

Bandit puede señalar patrones que requieren revisión; un hallazgo no confirma por sí solo que exista una vulnerabilidad, y una salida limpia tampoco certifica el sistema.

## 8. Instalar dependencias cuando te den otro proyecto Python

Trabaja dentro de la carpeta del sistema asignado y crea su propio entorno virtual. No uses el `venv` de ONCC para instalar dependencias de otro proyecto.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
```

Si existe `requirements.txt`:

```powershell
.\.venv\Scripts\python.exe -m pip install -r .\requirements.txt
```

Si el proyecto no declara sus herramientas de prueba, consulta primero su README o al responsable. Añade solo lo necesario, por ejemplo:

```powershell
.\.venv\Scripts\python.exe -m pip install pytest requests
```

No instales paquetes dentro de la carpeta de otra persona sin autorización y no cambies sus dependencias solo para ejecutar una prueba externa.

## 9. Flujo de evaluación para un sistema ajeno

1. **Recibir instrucciones:** sistema, alcance, credenciales de prueba y permiso.
2. **Preparar ambiente:** leer README, crear entorno virtual y seguir el arranque oficial.
3. **Reconocer el sistema:** módulos, roles, flujos principales y API documentada.
4. **Elegir requisitos:** convertirlos en casos concretos y comprobables.
5. **Probar primero manualmente:** validar que entiendes el comportamiento esperado.
6. **Automatizar lo repetible:** pytest para lógica/API; Playwright si requieren navegador.
7. **Registrar fallos:** pasos para reproducir, resultado esperado/obtenido y evidencia.
8. **Cerrar la ejecución:** resultados, defectos abiertos y limitaciones.

No afirmes que se probó una función si no la ejecutaste. Separa fallos del sistema de problemas del ambiente o de los datos.

## 10. Qué estudiar para explicarlo individualmente

- Diferencia entre pruebas unitarias, integración, API, humo, interfaz, carga y aceptación.
- Cómo elegir datos válidos, inválidos y de límite.
- Cómo se interpreta un `assert` y un código HTTP.
- Qué significan aprobado, fallido, bloqueado y no ejecutado.
- Cómo documentar y reproducir un defecto.
- Por qué se necesita una base aislada y datos de prueba.
- Qué hace `pytest`; qué hace `requests`; qué hace Locust.
- Qué evidencia respalda tus conclusiones.

## 11. Referencia del proyecto actual

- Marcas y significados: `pytest.ini`.
- Inventario de tests: `tests/`; conteo actualizable con `pytest --collect-only`.
- La suite incluye tests de componentes/controladores, una integración de esquema con SQLite temporal, una integración de login que escribe en la BD configurada y pruebas de humo limitadas.
- Rendimiento: `tests/performance/locustfile.py` es una comprobación básica de la página pública; no hay umbrales definidos.
- UI: no hay suite automatizada de Selenium/Playwright configurada.
- Aceptación: plantilla en `01_Plan_Aceptacion/Plan_Aceptacion.md`; debe completarse con ejecución real.
- Guía de arranque: `docs/GUIA_LEVANTAR_PROYECTO.md`.
- **Seguridad:** evita ejecutar pruebas marcadas `database` contra bases reales o compartidas.
