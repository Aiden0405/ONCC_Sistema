import os

from locust import HttpUser, between, task

class ONCCPerformanceTest(HttpUser):
    wait_time = between(1, 3)

    @task
    def public_services(self):
        self.client.get('/servicios', name='/servicios')

    @task
    def public_about(self):
        self.client.get('/acerca', name='/acerca')

    @task(2)
    def administrative_modules(self):
        cookie = os.environ.get('ONCC_LOAD_SESSION_COOKIE')
        if not cookie:
            return

        self.client.cookies.set(
            os.environ.get('ONCC_LOAD_SESSION_COOKIE_NAME', 'session'),
            cookie,
        )
        for path in (
            '/admin/usuarios/',
            '/admin/roles/',
            '/admin/permisos/',
            '/admin/divulgacion/',
        ):
            with self.client.get(path, name=path, catch_response=True) as response:
                if response.status_code != 200:
                    response.failure(
                        f'{path} devolvió HTTP {response.status_code}; '
                        'verifique que la cookie corresponda a un usuario autorizado'
                    )