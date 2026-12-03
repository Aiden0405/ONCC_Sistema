# ONCC_Sistema

Aplicación web Flask del sistema ONCC. Para configurar el entorno y la base de datos,
consulta la [guía de instalación y ejecución](docs/GUIA_LEVANTAR_PROYECTO.md) antes de
iniciar la aplicación.

## Inicio rápido

Con Python y el entorno configurado:

```powershell
python -m pip install -r requirements.txt
python run.py
```

## Pruebas

Ejecuta la regresión segura, que excluye pruebas que escriben en la base configurada:

```powershell
python -m pytest tests -m "not database" -q
```

La organización, los marcadores y los comandos por nivel están en [tests/README.md](tests/README.md).
Ejecuta las pruebas marcadas `database` solo contra una base exclusiva de pruebas.

## Integración continua

El workflow de GitHub Actions está en `.github/workflows/ci.yml`. Se ejecuta al subir
cambios (`push`), abrir o actualizar un pull request, o iniciarlo manualmente desde la
pestaña **Actions** de GitHub con **Run workflow**. Instala las dependencias, valida la
sintaxis y ejecuta las pruebas que no escriben en la base de datos. El reporte JUnit se
guarda como artefacto de la ejecución.

Para ejecutar localmente los mismos pasos de validación:

```powershell
python -m pip install -r requirements.txt
python -m compileall -q app migrations tests
python -m pytest tests -m "not database" -q
```

## Estructura principal

- `app/`: aplicación Flask, controladores, modelos, servicios, plantillas y recursos estáticos.
- `migrations/`: migraciones versionadas de base de datos.
- `tests/`: pruebas unitarias, integración, humo y rendimiento.
- `docs/`: guías técnicas y de operación.
- `Entrega_Viernes/`: documentos y evidencias de evaluación.
- `archive/`: archivos históricos; no son la fuente activa del esquema.

Para más contexto, consulta [la estructura del proyecto](docs/estructura_proyecto.md).
