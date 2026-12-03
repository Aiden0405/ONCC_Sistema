# Observaciones — Prueba de rendimiento del módulo Divulgación

## Herramienta y ejecución

- **Herramienta:** Locust (load testing).
- **Archivo:** `test/locustfile_divulgacion.py`.
- **Ejecución headless sugerida:**
  `locust -f test/locustfile_divulgacion.py --headless -u 100 -r 10 -t 2m --host=http://localhost:5000`
- **Credenciales:** se toman de `ONCC_USER` / `ONCC_PASS` (por defecto `prueba@oncc.gob.ve`).

## Observaciones

1. Se modelan tres perfiles de usuario con pesos distintos: `UsuarioPublico` (peso 3), `UsuarioAdmin` (peso 2) y el flujo secuencial `FlujoDivulgacion`, lo que reproduce una carga mixta donde predomina el tráfico anónimo del portal público.

2. El `UsuarioPublico` solo consume vistas públicas (`/`, `/publicaciones/[id]`, estáticas) y no requiere autenticación, por lo que mide el rendimiento del portal sin sobrecarga de sesión.

3. El `UsuarioAdmin` ejecuta el flujo completo `login -> vistas públicas -> panel admin -> reporte PDF`, con esperas de 2 a 5 s; esto valida el coste real de la autenticación con CSRF y de la generación de PDF bajo carga.

4. El login extrae el `csrf_token` del formulario antes de enviar las credenciales y considera éxito una redirección 301/302; se observa que el WTF_CSRF activo en producción está contemplado en la prueba.

5. El detalle público (`/publicaciones/[id]`) acepta 200 y 404 como respuestas válidas, ya que los IDs aleatorios (1–50) pueden no existir; el reporte PDF exige `200` y `Content-Type: application/pdf`.

6. Las esperas entre peticiones (`between(1,3)` y `between(2,5)`) evitan un bombardeo irreal y aproximan el comportamiento de usuarios reales, por lo que las métricas reflejan carga sostenida y no picos artificiales.

7. Se recomienda levantar el servidor y poblar datos (`flask seed`) antes de ejecutar, y variar `-u`/`-r`/`-t` para comparar el comportamiento del portal público frente al panel administrativo y detectar el punto de degradación.