"""
Prueba de rendimiento (load testing) del modulo de Divulgacion ONCC.
Herramienta: Locust (https://locust.io)

Ejecucion:
    locust -f test/locustfile_divulgacion.py --host=http://localhost:5000
    # Web UI: http://localhost:8089
    # Headless:
    locust -f test/locustfile_divulgacion.py --headless -u 100 -r 10 -t 2m --host=http://localhost:5000
"""
import os
import random
import re

from locust import HttpUser, task, between, SequentialTaskSet


USUARIO = os.environ.get("ONCC_USER", "prueba@oncc.gob.ve")
PASSWORD = os.environ.get("ONCC_PASS", "ClaveDePrueba123*")


class FlujoDivulgacion(SequentialTaskSet):
    """Flujo secuencial: autenticacion -> vistas publicas -> panel admin -> reporte."""

    def on_start(self):
        self.login()

    def login(self):
        # Obtener el formulario para extraer el csrf_token (WTF_CSRF activo en produccion).
        pagina = self.client.get("/auth/login", name="/auth/login [GET]")
        token = ""
        match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', pagina.text)
        if match:
            token = match.group(1)
        with self.client.post(
            "/auth/login",
            data={"correo": USUARIO, "password": PASSWORD, "csrf_token": token},
            name="/auth/login [POST]",
            catch_response=True,
            allow_redirects=False,
        ) as respuesta:
            if respuesta.status_code in (301, 302):
                respuesta.success()
            else:
                respuesta.failure(f"Login fallido: {respuesta.status_code}")

    @task(5)
    def home(self):
        self.client.get("/", name="/ [GET]")

    @task(3)
    def listado_admin(self):
        self.client.get("/admin/divulgacion/", name="/admin/divulgacion/ [GET]")

    @task(2)
    def detalle_publico(self):
        pub_id = random.randint(1, 50)
        with self.client.get(
            f"/publicaciones/{pub_id}",
            name="/publicaciones/[id] [GET]",
            catch_response=True,
        ) as respuesta:
            if respuesta.status_code in (200, 404):
                respuesta.success()
            else:
                respuesta.failure(f"Detalle inesperado: {respuesta.status_code}")

    @task(1)
    def paginas_estaticas(self):
        ruta = random.choice(["/acerca", "/servicios", "/contacto"])
        self.client.get(ruta, name=f"{ruta} [GET]")

    @task(1)
    def reporte_pdf(self):
        with self.client.get(
            "/admin/divulgacion/reporte",
            name="/admin/divulgacion/reporte [GET]",
            catch_response=True,
        ) as respuesta:
            tipo = respuesta.headers.get("Content-Type", "")
            if respuesta.status_code == 200 and tipo.startswith("application/pdf"):
                respuesta.success()
            else:
                respuesta.failure("Reporte PDF no devolvio application/pdf")


class UsuarioPublico(HttpUser):
    """Usuario anonimo: solo consume vistas publicas (sin autenticacion)."""
    wait_time = between(1, 3)
    weight = 3

    @task(6)
    def home(self):
        self.client.get("/", name="/ [GET] publico")

    @task(2)
    def detalle(self):
        with self.client.get(
            f"/publicaciones/{random.randint(1, 50)}",
            name="/publicaciones/[id] [GET] publico",
            catch_response=True,
        ) as respuesta:
            if respuesta.status_code in (200, 404):
                respuesta.success()
            else:
                respuesta.failure(f"Detalle inesperado: {respuesta.status_code}")

    @task(1)
    def estatico(self):
        self.client.get(
            random.choice(["/acerca", "/servicios", "/contacto"]),
            name="/estatico [GET] publico",
        )


class UsuarioAdmin(HttpUser):
    """Usuario autenticado: flujo completo del panel de divulgacion."""
    wait_time = between(2, 5)
    weight = 2

    tasks = [FlujoDivulgacion]