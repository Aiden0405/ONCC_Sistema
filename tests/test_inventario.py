import os
import urllib.error
import urllib.request

import pytest

selenium = pytest.importorskip("selenium", reason="Selenium no está instalado en el entorno actual.")
from selenium import webdriver  # noqa: E402
from selenium.webdriver.chrome.options import Options  # noqa: E402
from selenium.webdriver.common.by import By  # noqa: E402
from selenium.webdriver.support import expected_conditions as EC  # noqa: E402
from selenium.webdriver.support.ui import WebDriverWait  # noqa: E402


def _servidor_accesible(url: str, timeout: float = 2.0) -> bool:
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout):
            return True
    except urllib.error.HTTPError:
        # Respuestas HTTP como 302 (redirigir a /login) indican que el servidor está activo
        return True
    except Exception:
        return False


@pytest.fixture
def driver_selenium():
    options = Options()
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--window-size=1366,768")

    try:
        driver = webdriver.Chrome(options=options)
    except Exception as exc:
        pytest.skip(f"No se pudo iniciar ChromeDriver para prueba de interfaz: {exc}")

    driver.implicitly_wait(5)
    try:
        yield driver
    finally:
        driver.quit()


@pytest.mark.selenium
def test_cp_int_08_02_listar_inventario_equipos_custodios_condicion_ubicacion(driver_selenium):
    """CP-INT-08-02: Verifica que la tabla de inventario renderice equipos, custodios, condición y ubicación."""
    base_url = os.getenv("ONCC_BASE_URL", "http://127.0.0.1:5000").rstrip("/")
    if not _servidor_accesible(base_url):
        pytest.skip(f"Servidor en {base_url} no disponible; inicia la app o define ONCC_BASE_URL.")

    wait = WebDriverWait(driver_selenium, 10)

    # 1. Autenticación previa si se definen credenciales de prueba en el entorno
    login_url = os.getenv("ONCC_LOGIN_URL", f"{base_url}/login")
    usuario = os.getenv("ONCC_TEST_USER")
    clave = os.getenv("ONCC_TEST_PASS")

    if usuario and clave:
        driver_selenium.get(login_url)
        driver_selenium.find_element(By.NAME, "usuario").send_keys(usuario)
        driver_selenium.find_element(By.NAME, "password").send_keys(clave)
        driver_selenium.find_element(By.CSS_SELECTOR, "button[type='submit']").click()

    # 2. Navegar al listado de inventario
    driver_selenium.get(f"{base_url}/inventario/")

    tabla = wait.until(
        EC.presence_of_element_located((By.CSS_SELECTOR, "table"))
    )
    filas = tabla.find_elements(By.CSS_SELECTOR, "tbody tr")
    assert len(filas) > 0, "La tabla de inventario no renderizó filas de equipos."

    texto_tabla = tabla.text
    assert texto_tabla.strip() != ""

    # 3. Validar columnas esperadas (custodio/responsable, condición/estado y ubicación)
    encabezados = [
        th.text.strip().lower()
        for th in tabla.find_elements(By.CSS_SELECTOR, "thead th")
        if th.text.strip()
    ]
    encabezados_unidos = " ".join(encabezados)

    assert any(k in encabezados_unidos for k in ("custodio", "responsable")), (
        f"No se encontró columna de custodio/responsable en: {encabezados}"
    )
    assert any(k in encabezados_unidos for k in ("condición", "condicion", "estado")), (
        f"No se encontró columna de condición/estado en: {encabezados}"
    )
    assert any(k in encabezados_unidos for k in ("ubicación", "ubicacion")), (
        f"No se encontró columna de ubicación en: {encabezados}"
    )

    # 4. Verificar que cada fila tenga contenido no vacío en sus celdas visibles
    for idx, fila in enumerate(filas):
        celdas = [td.text.strip() for td in fila.find_elements(By.CSS_SELECTOR, "td")]
        if not celdas or (len(celdas) == 1 and "sin registros" in celdas[0].lower()):
            pytest.fail(f"La fila {idx} no contiene datos válidos de inventario: {celdas}")
        assert all(celda != "" for celda in celdas[:4]), (
            f"La fila {idx} tiene celdas principales vacías: {celdas}"
        )