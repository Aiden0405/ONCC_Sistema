# Entrega para la evaluación del viernes

## Estado de las pruebas

Las pruebas se clasifican con marcas pytest en `pytest.ini`: `unit`, `integration`, `database`, `smoke` y `security`. El número de pruebas puede cambiar; genera el conteo actualizado antes de presentar resultados:

```powershell
.\venv\Scripts\python.exe -m pytest --collect-only -q
```

La integración de login escribe un usuario en la base configurada. Para la ejecución rutinaria o CI sin una base desechable:

```powershell
.\venv\Scripts\python.exe -m pytest tests -m "not database" -q
```

No afirmar resultados hasta ejecutar el comando en el commit y ambiente que se presentan. Para detalles por tipo, ver `02_Plan_Maestro_Pruebas/Plan_Maestro_Pruebas.md`.

Validación de esta revisión: se recopilaron **72 pruebas**; pasaron **68 unitarias/de componentes**, **1 integración con SQLite temporal**, **2 de humo** y **71 en regresión excluyendo la integración que escribe en BD**. Esos conteos describen los comandos ejecutados en esta revisión; no representan UI, carga ni aceptación.

## Interpretación preliminar

Aunque las pruebas actuales pertenecen al sistema propio, sirven como práctica y evidencia técnica. La evaluación del viernes posiblemente haga que cada estudiante pruebe otro sistema asignado. Hasta que se entregue el sistema ajeno, no se debe inventar el nombre de sus requisitos ni afirmar resultados.

## Orden de ejecución

1. Completar `04_Requisitos/Inventario_Requisitos.md`.
2. Leer `02_Plan_Maestro_Pruebas/Guia_Practica_Pruebas_Python.md` y confirmar que las pruebas no apunten a una base real.
3. Completar `02_Plan_Maestro_Pruebas/Plan_Maestro_Pruebas.md`.
4. Escribir los casos reales en `02_Plan_Maestro_Pruebas/Casos/`.
5. Ejecutar las pruebas en el orden del Plan Maestro y guardar reportes/capturas.
6. Registrar ambiente, base segura y resultados en `05_Base_Datos/Registro_Base_Pruebas.md`.
7. Completar `01_Plan_Aceptacion/Plan_Aceptacion.md` con resultados reales.
8. Preparar la implantación y grabar el vídeo.
9. Ensayar con cada integrante una explicación individual.

## No confundir

- Una prueba manual no queda demostrada solo con una captura: debe indicar datos, pasos, resultado esperado y resultado obtenido.
- Un resultado exitoso no debe depender de la memoria: debe quedar registrado.
- Un `Jenkinsfile`/XML define o configura automatización; no reemplaza el reporte de un build ejecutado ni las pruebas manuales de aceptación.
- La base de datos no debe contener datos personales reales sin autorización.
