# Organización de las pruebas

Las carpetas agrupan las pruebas por nivel; los marcadores de pytest permiten filtrar
preocupaciones transversales como seguridad y uso de base de datos.

| Carpeta | Alcance |
|---|---|
| `unit/` | Reglas y componentes aislados del backend |
| `integration/` | Interacción entre componentes, migraciones y flujos con infraestructura |
| `smoke/` | Comprobaciones rápidas de rutas y controles esenciales |
| `acceptance/` | Flujos de usuario completos mediante el cliente HTTP de Flask y SQLite aislado |
| `performance/` | Escenarios de carga de Locust; no forman parte de pytest |

La interfaz se verifica a nivel HTTP/HTML con el cliente de Flask; no hay automatización
de navegador Selenium/Playwright configurada en el proyecto. La aceptación formal de
usuario y su decisión final siguen documentándose en
`Entrega_Viernes/01_Plan_Aceptacion/Plan_Aceptacion.md`.

Comandos habituales desde la raíz:

```powershell
python -m pytest tests/unit -q
python -m pytest tests/integration -m "not database" -q
python -m pytest tests/smoke -q
python -m pytest tests/acceptance -q
python -m pytest tests -m security -q
```

`tests/integration/test_auth_integration.py` escribe en la base configurada; ejecútalo
solo con una base de pruebas exclusiva y preparada. Para Locust, instálalo en el entorno
de desarrollo y apunta únicamente a un sistema propio/autorizado. Los escenarios
administrativos solo se ejecutan si `ONCC_LOAD_SESSION_COOKIE` contiene una cookie de
sesión de prueba autorizada; no guardes cookies en el repositorio. Antes de ejecutar,
acuerda host, concurrencia, duración y límites de carga:

```powershell
$env:ONCC_LOAD_SESSION_COOKIE = "<cookie-de-una-cuenta-de-prueba>"
python -m locust -f tests/performance/locustfile.py --host http://127.0.0.1:5000
```
