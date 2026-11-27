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

## 3. Comandos para practicar en el proyecto ONCC

Abre PowerShell en la raíz del proyecto:

```powershell
Set-Location 'C:\Users\aiden\Documents\Project ONCC\ONCC_Sistema'
```

Confirma Python y pytest:

```powershell
.\venv\Scripts\python.exe --version
.\venv\Scripts\python.exe -m pytest --version
```

Lista los tests que pytest detecta, sin ejecutarlos:

```powershell
.\venv\Scripts\python.exe -m pytest --collect-only -q
```

Ejecuta solo las pruebas unitarias de validación:

```powershell
.\venv\Scripts\python.exe -m pytest .\tests\test_input_validation.py -v
```

Ejecuta un caso por nombre:

```powershell
.\venv\Scripts\python.exe -m pytest .\tests\test_input_validation.py -k password -v
```

Cuando hayas confirmado que la base es exclusiva para pruebas, ejecuta la suite completa:

```powershell
.\venv\Scripts\python.exe -m pytest .\tests\ -v
```

Un resultado verde solo indica que esos tests pasaron en ese entorno; no demuestra que todos los requisitos del sistema estén cubiertos.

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

## 6. Probar interfaz o aceptación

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

Las pruebas de aceptación no son una biblioteca específica: son la comprobación de criterios acordados con quien evalúa. Se pueden ejecutar manualmente o automatizar, según el alcance.

## 7. Herramientas ya disponibles: carga y seguridad

### Locust

El proyecto tiene un ejemplo básico en `locustfile.py`. Solo ejecútalo contra un entorno propio o autorizado y con una carga pequeña:

```powershell
.\venv\Scripts\python.exe -m locust -f .\locustfile.py --host http://127.0.0.1:5000
```

La prueba actual solicita la página `/`. Para evaluar otro sistema, primero confirma autorización, host, rutas y límites con el responsable. No ejecutes pruebas de carga sobre una web ajena sin permiso explícito.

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

- Pruebas existentes: `tests/test_auth_integration.py` y `tests/test_input_validation.py`.
- Guía de arranque: `docs/GUIA_LEVANTAR_PROYECTO.md`.
- Resultado previo de la suite completa: 5 pruebas aprobadas; la prueba de autenticación pudo crear un usuario en la base configurada, por lo que hay que revisar el ambiente antes de repetirla.
