# Pipeline de integración continua de ONCC

## Archivos

- `Jenkinsfile` en la raíz del repositorio: define las etapas ejecutables por Jenkins.
- `ONCC-Jenkins-config.xml`: configuración de ejemplo para crear un Pipeline Job de Jenkins que lee el `Jenkinsfile` de la rama `aiden`.

El XML no es un formato universal de pipelines. Este archivo corresponde a un job Jenkins y requiere que Jenkins tenga instalados los plugins Git, Pipeline (Workflow) y JUnit.

## Qué ejecuta

1. Crea un entorno virtual e instala las dependencias de `requirements.txt`.
2. Comprueba sintaxis Python en `app`, `migrations` y `tests`.
3. Ejecuta todas las pruebas excepto las marcadas `database` y publica el resultado JUnit en Jenkins.

El selector `-m "not database"` excluye `tests/integration/test_auth_integration.py`, que crea y confirma un usuario en la base de datos configurada. La prueba de migración usa SQLite temporal y sí se ejecuta. No conectar CI a una base real o compartida.

## Cargar el XML en Jenkins

1. Instala los plugins Git, Pipeline y JUnit.
2. Crea una carpeta/job Pipeline con nombre `ONCC-Pipeline`.
3. Copia `ONCC-Jenkins-config.xml` al archivo de configuración del job:
   `$JENKINS_HOME/jobs/ONCC-Pipeline/config.xml`.
4. Recarga la configuración de Jenkins o reinicia Jenkins.
5. Abre `ONCC-Pipeline` y pulsa **Build Now**.
6. Revisa **Console Output** y el resultado de pruebas publicado en el job.

El XML apunta al repositorio público `Aiden0405/ONCC_Sistema`, rama `aiden`, y al `Jenkinsfile` de la raíz. No contiene credenciales. Si el repositorio pasa a ser privado, configura credenciales en Jenkins en vez de escribirlas en el XML.

## Evidencia

La ejecución final debe realizarse en una instancia Jenkins con los plugins instalados. Guarda la captura de la ejecución real (etapas completadas y resultado de pruebas) en esta carpeta; el XML por sí solo no demuestra que el pipeline se haya ejecutado.
