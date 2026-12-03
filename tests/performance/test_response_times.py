import time
import pytest
from app import create_app


@pytest.mark.performance
def test_rendimiento_rutas_publicas_bajo_umbral_3s():
    """Rendimiento (RNF-03): Verifica que las respuestas HTTP se mantengan por debajo de 3 segundos."""
    app = create_app()
    app.config["TESTING"] = True
    client = app.test_client()

    tiempos = []
    for _ in range(10):
        inicio = time.perf_counter()
        resp = client.get("/auth/login", follow_redirects=False)
        duracion = time.perf_counter() - inicio
        assert resp.status_code < 500
        tiempos.append(duracion)

    promedio = sum(tiempos) / len(tiempos)
    assert promedio < 3.0, f"Tiempo promedio {promedio:.3f}s excede el umbral de 3.0s"
