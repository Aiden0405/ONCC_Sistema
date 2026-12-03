# Guía para levantar el proyecto ONCC Sistema

## 1. Requisitos previos

- **Python 3.10+** instalado
- **PostgreSQL 15+** instalado y corriendo en `localhost:5432`
- **Git** (opcional, para clonar)

---

## 2. Clonar e ir al proyecto

```bash
git clone <repo-url> ONCC_Sistema
cd ONCC_Sistema
```

---

## 3. Crear y activar entorno virtual

```bash
# Windows
python -m venv venv
.\venv\Scripts\activate

# Linux/Mac
python3 -m venv venv
source venv/bin/activate
```

---

## 4. Instalar dependencias

```bash
pip install -r requirements.txt
```

---

## 5. Configurar variables de entorno

Crear archivo `.env` (basado en `.env.example`):

```env
APP_ENV=development
DB_ENGINE=postgresql
DB_HOST=localhost
DB_PORT=5432
DB_NAME=oncc_sistema
DB_USER=postgres
DB_PASSWORD=tu_contraseña_postgres
```

Genera una clave aleatoria con:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

En producción, configura `APP_ENV=production` y guarda el resultado como `SECRET_KEY`
en el gestor de secretos o en las variables protegidas del despliegue; no lo copies al
repositorio. El arranque falla si falta la clave o tiene menos de 32 caracteres. En
desarrollo y pruebas, el sistema puede generar una clave temporal si no se configura.
`COOKIE_SECURE=false` solo se permite para desarrollo o pruebas locales sobre HTTP; en
cualquier otro entorno las cookies de sesión y remember-me siempre requieren HTTPS.
En producción también se deben configurar `RECAPTCHA_SITE_KEY` y
`RECAPTCHA_SECRET_KEY` con claves reCAPTCHA propias; el sistema no acepta las claves de
prueba como fallback fuera de desarrollo y pruebas.
Configura `PUBLIC_BASE_URL` con la URL HTTPS canónica del sitio (por ejemplo,
`https://oncc.ejemplo.gob.ve`) para que los enlaces de recuperación no dependan del
encabezado Host recibido en la solicitud. La recuperación de contraseña en producción
no enviará enlaces si falta esa variable.
La bitácora guarda las horas en UTC y las muestra en la zona definida por `APP_TIMEZONE`,
que por defecto es `America/Caracas`.

El login limita a 5 fallos por combinación de IP/correo y 20 fallos por IP durante 15
minutos. Los contadores se guardan en la base de seguridad compartida para que se apliquen
entre workers, y la bitácora almacena huellas HMAC en vez del correo o la IP en claro.

Opcional: predefinir credenciales del admin inicial:

```env
ADMIN_EMAIL=director@oncc.gob.ve
ADMIN_PASSWORD=UnaClaveSegura123
```

---

## 6. Crear la base de datos en PostgreSQL

```bash
# Entrar a psql y ejecutar:
psql -U postgres
CREATE DATABASE oncc_sistema;
\q
```

---

## 7. Aplicar el esquema versionado

Las migraciones de Alembic ya están incluidas en el repositorio. Después de crear la base
de datos, aplica las migraciones existentes. No ejecutes `db init` ni generes migraciones
durante el despliegue. Los cambios de esquema deben generar y revisar una nueva migración
en desarrollo, subirla al repositorio y luego aplicar `db upgrade` en el entorno destino.

```bash
flask --app run.py db upgrade
```

La revisión del catálogo de módulos también crea sus tablas en la base de seguridad
(`SQLALCHEMY_BINDS['seguridad']`); asegúrate de que esa conexión esté configurada.

---

## 8. Poblar datos iniciales (seed)

```bash
flask --app run.py seed
```

Esto crea los roles (Director Regional, Administrador, Técnico), permisos, módulos
funcionales y sus vínculos iniciales, además del usuario administrador.

---

## 9. (Opcional) Cargar respaldo de base de datos

Si existe `respaldo.sql`:

```bash
psql -U postgres -d oncc_sistema -f respaldo.sql
```

---

## 10. Ejecutar el servidor

```bash
python run.py
```

O usando Flask CLI:

```bash
flask run --debug --port 5000
```

El servidor se levanta en `http://127.0.0.1:5000`.

---

## 11. Acceder al sistema

| Ruta | Descripción |
|------|-------------|
| `http://127.0.0.1:5000/` | Página pública principal |
| `http://127.0.0.1:5000/auth/login` | Inicio de sesión |
| `http://127.0.0.1:5000/dashboard` | Dashboard (requiere login) |

---

## 12. Orden recomendado para probar el proyecto (Python)

Ejecuta las pruebas de menor costo a mayor costo. En Windows PowerShell, activa primero el
entorno virtual y confirma que estás usando el Python del proyecto:

```powershell
.\venv\Scripts\Activate.ps1
python --version
python -m pip install -r requirements.txt
```

No ejecutes pruebas de escritura, rendimiento o aceptación contra producción. Usa una base
local/de pruebas con datos no sensibles. Las pruebas de integración que crean usuarios o
registros requieren una base de datos configurada para pruebas.

### 1. Comprobar sintaxis

Detecta errores de sintaxis e importación básica antes de ejecutar la suite:

```powershell
python -m compileall -q app migrations tests
python -m pytest --collect-only -q
```

### 2. Pruebas unitarias y de componentes

Prueban reglas y componentes aislados; varios controladores usan dependencias simuladas:

```powershell
python -m pytest tests -m "unit and not integration" -v
```

### 3. Pruebas de integración

Primero ejecuta la integración de migración, que usa SQLite temporal:

```powershell
python -m pytest tests -m "integration and not database" -v
```

`tests\integration\test_auth_integration.py` crea y confirma un usuario en la base configurada. Está
marcada `database` y solo debe ejecutarse tras aislar una base desechable y preparada:

```powershell
python -m pytest tests\integration\test_auth_integration.py -m database -v
```

### 4. Pruebas de backend y rutas HTTP

Los tests de seguridad ejercitan reglas de autenticación, CSRF y permisos. Muchos aíslan
dependencias; no equivalen a una batería completa contra una API desplegada:

```powershell
python -m pytest tests -m security -v
```

Para comprobar endpoints de una aplicación local que ya esté corriendo:

```powershell
curl.exe -i http://127.0.0.1:5000/
curl.exe -i http://127.0.0.1:5000/auth/login
```

Una ruta protegida puede responder con una redirección al login si no hay sesión; eso es
esperado. Si el proyecto expone una API REST, prueba también respuestas, códigos HTTP,
validación de entradas y autorización de cada endpoint.

### 5. Pruebas de humo

Verifican rápidamente las rutas esenciales y el control básico de CSRF:

```powershell
python -m pytest tests -m smoke -v
```

Como verificación manual adicional, inicia el servidor:

```powershell
python run.py
```

Y comprueba la respuesta HTTP desde la primera terminal:

```powershell
curl.exe -i http://127.0.0.1:5000/
```

### 6. Pruebas de interfaz (UI)

La suite actual no tiene Selenium ni Playwright configurados. Si otro proyecto los usa,
ejecuta los tests de navegador que incluya. Para añadir Playwright a un entorno de prueba:

```powershell
python -m pip install pytest-playwright
python -m playwright install
python -m pytest tests\ui -v
```

Los últimos dos comandos requieren que existan tests de UI y que estén configurados para
Playwright. Revisa las instrucciones propias del proyecto antes de instalar dependencias.

### 7. Pruebas de rendimiento

El repositorio contiene `tests\performance\locustfile.py`, pero Locust no está listado en `requirements.txt`.
Instálalo solo en el entorno de desarrollo/pruebas si vas a ejecutar esta prueba. Primero
inicia la aplicación con `python run.py`; luego, en otra terminal:

```powershell
python -m pip install locust
python -m locust -f tests\performance\locustfile.py --host http://127.0.0.1:5000 --headless -u 10 -r 2 -t 1m
```

Esto simula una carga pequeña durante un minuto contra la página pública. Aumenta usuarios
y duración gradualmente, y nunca hagas una prueba de carga sin autorización contra un
sistema ajeno o de producción.

### 8. Pruebas de aceptación

No tienen un único comando: se ejecutan los casos acordados con quien solicita el sistema
y se registra el resultado. Para este proyecto, revisa el
[Plan de Aceptación](../Entrega_Viernes/01_Plan_Aceptacion/Plan_Aceptacion.md) y completa
cada caso con datos de prueba, resultado esperado/obtenido, estado y evidencia. Si los casos
están automatizados con Pytest o Playwright, ejecútalos además de la validación manual.

### 9. Regresión final antes de entregar

Para CI o una ejecución local sin base dedicada, corre todos los tests que no escriben en la
base configurada:

```powershell
python -m pytest tests -m "not database" -q
```

La suite completa sin filtro incluye la integración de login con escritura a BD; ejecútala
solo con una base exclusiva de pruebas, nunca contra una base real o compartida.

---

## Comandos útiles

| Comando | Descripción |
|---------|-------------|
| `flask --app run.py seed` | Poblar datos iniciales |
| `flask --app run.py db migrate -m "mensaje"` | Generar una migración nueva en desarrollo |
| `flask --app run.py db upgrade` | Aplicar migraciones existentes |
| `flask --app run.py db downgrade` | Revertir última migración |
| `python run.py` | Iniciar servidor |

---

## Estructura del proyecto

```
ONCC_Sistema/
├── app/
│   ├── blueprints/       # Módulos (core, comunitario, logistica, mapas, monitoreo)
│   ├── models/           # Modelos SQLAlchemy
│   ├── services/         # Lógica de negocio (PDF, notificaciones, etc.)
│   ├── templates/        # Plantillas HTML (Jinja2)
│   ├── static/           # CSS, JS, imágenes
│   └── cli.py            # Comandos Flask personalizados
├── migrations/           # Migraciones de base de datos
├── config.py             # Configuración (base de datos, seguridad, etc.)
├── run.py                # Punto de entrada
├── requirements.txt      # Dependencias Python
├── respaldo.sql          # Backup de base de datos
└── opencode.json         # Configuración de opencode (proyecto)
```

---

## Registro de cambios realizados

### Configuración del proyecto
| Cambio | Archivo | Descripción |
|--------|---------|-------------|
| `.env` creado | `.env` | Variables de entorno con parámetros PostgreSQL |
| `config.py` actualizado | `config.py` | `build_database_uri()` ahora lee `DB_ENGINE`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `DB_NAME` desde el `.env` en lugar de tenerlos hardcodeados |
| `opencode.json` creado | `opencode.json` | Configuración `permission: { "*": "ask" }` |
| Contraseña admin reseteada | — | Usuario `director@oncc.gob.ve` con contraseña `admin123` |
| Seed corregido | `app/cli.py` | `Usuario()` ya no usa `rol=` (propiedad de solo lectura), se pasa `id_rol=` directamente |

### Módulo Inventario — Editar equipo
| Cambio | Archivo | Detalle |
|--------|---------|---------|
| Función `editar()` | `app/blueprints/logistica/controllers/inventario.py:63-100` | Ruta POST que actualiza todos los campos del equipo, valida código duplicado (excepto sí mismo) y registra en bitácora |
| Import + ruta | `app/__init__.py:101,156` | `from ... import editar` y `add_url_rule` para `/inventario/<id>/editar` |
| Botón editar por fila | `app/templates/inventario/index.html:234-236` | Icono ✏️ en columna Acciones |
| Modal de edición | `app/templates/inventario/index.html:107-174` | Modal con campos precargados vía JS |
| Función `_serializar()` | `app/blueprints/logistica/controllers/inventario.py:13-23` | Convierte objetos SQLAlchemy a dict para JSON |
| Variable `inventario_json` | `app/blueprints/logistica/controllers/inventario.py:30` | Datos serializados pasados a la plantilla |

### Módulo Inventario — Eliminar equipo
| Cambio | Archivo | Detalle |
|--------|---------|---------|
| Función `eliminar()` | `app/blueprints/logistica/controllers/inventario.py:116-128` | Ruta POST que elimina el registro y lo audita en bitácora |
| Import + ruta | `app/__init__.py:100,157` | `from ... import eliminar` y `add_url_rule` para `/inventario/<id>/eliminar` |
| Botón eliminar por fila | `app/templates/inventario/index.html:237-239` | Icono 🗑️ en columna Acciones |
| Modal de confirmación | `app/templates/inventario/index.html:253-269` | Modal "¿Estás seguro de eliminar este equipo?" con botones Cancelar / Eliminar |
