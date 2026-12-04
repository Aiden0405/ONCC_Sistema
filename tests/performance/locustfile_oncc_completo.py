import os
from locust import HttpUser, between, task
from sqlalchemy import event
from sqlalchemy.engine import Engine

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SQLALCHEMY_DATABASE_URI", "sqlite:///:memory:")

@event.listens_for(Engine, "connect")
def _stubs_postgis(dbapi_conn, _):
    if dbapi_conn.__class__.__module__.startswith("sqlite3"):
        dbapi_conn.create_function("ST_AsGeoJSON", 1, lambda g: g)
        dbapi_conn.create_function("ST_GeomFromGeoJSON", 1, lambda g: g)

from app import create_app  # noqa: E402

_app_tmp = create_app()
_REGLAS_GET = [
    (rule.rule, rule.endpoint.lower())
    for rule in _app_tmp.url_map.iter_rules()
    if "GET" in rule.methods and "<" not in rule.rule
]


def _buscar_ruta(palabras: tuple, respaldo: str = "/") -> str:
    candidatas = [
        ruta for ruta, ep in _REGLAS_GET
        if any(p in ruta.lower() or p in ep for p in palabras)
    ]
    return sorted(candidatas, key=len)[0] if candidatas else respaldo


RUTAS_MODULOS = {
    "RF01_Portal": "/",
    "RF01_Divulgacion": _buscar_ruta(("divulgacion",), "/"),
    "RF02_Comunidades": _buscar_ruta(("comunidad", "catalogo"), "/"),
    "RF03_04_Mapas_Geomatica": _buscar_ruta(("geomatica", "mapa"), "/"),
    "RF05_Datos_Climaticos": _buscar_ruta(("climatico",), "/"),
    "RF06_Actividades": _buscar_ruta(("actividad", "formacion"), "/"),
    "RF07_Tecnicos": _buscar_ruta(("tecnico",), "/"),
    "RF08_09_Inventario": _buscar_ruta(("inventario",), "/"),
    "RF10_Login": _buscar_ruta(("login",), "/auth/login"),
    "RF11_12_Seguridad_RBAC": _buscar_ruta(("usuario", "rol", "bitacora"), "/"),
}


class UsuarioConcurrenteONCC(HttpUser):
    """Simula usuarios concurrentes operando todos los módulos de ONCC_Sistema."""
    wait_time = between(0.5, 1.5)

    def _consultar_modulo(self, etiqueta: str, ruta: str):
        with self.client.get(ruta, name=etiqueta, catch_response=True, allow_redirects=True) as resp:
            if resp.status_code < 500:
                resp.success()
            else:
                resp.failure(f"Error HTTP {resp.status_code} en {ruta}")

    @task(4)
    def modulo_01_portal_y_divulgacion(self):
        self._consultar_modulo("[RF-01] Portal Ciudadano", RUTAS_MODULOS["RF01_Portal"])
        self._consultar_modulo("[RF-01] Panel Divulgación", RUTAS_MODULOS["RF01_Divulgacion"])

    @task(2)
    def modulo_02_comunidades_territorio(self):
        self._consultar_modulo("[RF-02] Comunidades y Catálogos", RUTAS_MODULOS["RF02_Comunidades"])

    @task(3)
    def modulo_03_04_mapas_y_visor(self):
        self._consultar_modulo("[RF-03/04] Mapas y Visor Leaflet", RUTAS_MODULOS["RF03_04_Mapas_Geomatica"])

    @task(3)
    def modulo_05_datos_climaticos(self):
        self._consultar_modulo("[RF-05] Datos Climáticos", RUTAS_MODULOS["RF05_Datos_Climaticos"])

    @task(2)
    def modulo_06_07_actividades_y_tecnicos(self):
        self._consultar_modulo("[RF-06] Actividades/Formaciones", RUTAS_MODULOS["RF06_Actividades"])
        self._consultar_modulo("[RF-07] Técnicos de Campo", RUTAS_MODULOS["RF07_Tecnicos"])

    @task(2)
    def modulo_08_09_inventario_equipos(self):
        self._consultar_modulo("[RF-08/09] Inventario y Movimientos", RUTAS_MODULOS["RF08_09_Inventario"])

    @task(2)
    def modulo_10_11_12_auth_y_rbac(self):
        self._consultar_modulo("[RF-10] Autenticación / Login", RUTAS_MODULOS["RF10_Login"])
        self._consultar_modulo("[RF-11/12] Usuarios, Roles y Bitácora", RUTAS_MODULOS["RF11_12_Seguridad_RBAC"])
