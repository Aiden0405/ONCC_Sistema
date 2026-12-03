# Estructura del proyecto ONCC

Los cambios de esquema de la aplicación se gestionan mediante las migraciones versionadas de `migrations/versions/`. El archivo [archive/20260607/oncc_schema.sql](../archive/20260607/oncc_schema.sql) es una copia histórica, no una fuente activa. La carpeta `database/` contiene un respaldo; no lo uses como script de migración.

## Vista / UI

Todo lo visible para el usuario vive en `app/templates/` y `app/static/`.

- `app/templates/base.html`: layout principal del sistema interno.
- `app/templates/public/`: portal público.
- `app/templates/divulgacion/`: panel administrativo de publicaciones.
- `app/templates/usuarios/`, `app/templates/roles/`, `app/templates/actividades/`, `app/templates/geomatica/`, etc.: vistas por dominio.
- `app/static/`: CSS, JS, imágenes y archivos subidos.

## Backend

La lógica de negocio vive en `app/blueprints/`, `app/models/`, `app/services/`, `app/utils/` y `app/cli.py`.

### Ubicación recomendada de archivos

- `migrations/versions/`: cambios de esquema versionados.
- `app/models/`: modelos ORM alineados con el esquema activo.
- `app/blueprints/`: rutas y controladores por dominio.
- `app/services/`: procesos reutilizables como sesión, notificación, auditoría e inventario.
- `app/utils/`: utilidades comunes y decoradores.
- `app/templates/`: HTML por módulo.
- `app/static/`: CSS, JavaScript, imágenes y subidas.
- `migrations/`: migraciones versionadas de la base de datos.
- `archive/`: archivos antiguos o congelados que ya no deben usarse como fuente activa.

### Servicios clave

- `app/services/gestor_sesion.py`: encapsula el inicio y cierre de sesión con Flask-Login y la recuperación de contraseña.
- `app/services/bitacora_service.py`: agrega eventos de auditoría a la sesión SQLAlchemy actual, sin confirmar por separado; los controladores y servicios registran el evento antes de confirmar el cambio de negocio.
- `app/services/inventario_service.py`: valida y gestiona equipos y movimientos, incluida la bitácora de sus cambios.
- `app/services/notificacion.py`: servicio de salida para publicar o disparar integraciones externas cuando una publicación pasa a estado publicado.

La bitácora `BitacoraTransaccion` usa el bind `seguridad`, separado de la base de datos de negocio. Un `db.session.commit()` puede confirmar cambios en ambos binds, pero SQLAlchemy no garantiza que las confirmaciones de bases distintas sean atómicas: un fallo parcial puede dejar el cambio de negocio y su auditoría desincronizados. No se debe presentar la bitácora como inmutable ni como un registro exhaustivo; su cobertura depende de las operaciones instrumentadas.

Actualmente no hay borrado automático ni una política de retención implementada. Por seguridad, los eventos existentes se conservan; antes de eliminar registros debe aprobarse una política institucional que defina plazos por categoría, respalde y archive los eventos y verifique la restauración. En particular, los fallos de autenticación pueden tener un plazo distinto al de cambios administrativos y de negocio.

### Dominios principales según la base de datos entregada

- `core`: `usuario`, `roles`, `permiso`, `modulos`.
- `territorio`: `estado`, `municipio`, `parroquia`, `comunidad`, `ubicacion `.
- `comunitario`: `actividad`, `nivel`, `formacion`, `sensibilizacion `, `material`, `intitucion`.
- `monitoreo`: `monitoreo`, `actividad_tecnico`, `pruebas`, `imagenes_pruebas`.
- `mapas`: `mapa_riesgo`, `mapa_climatico`, `imagenes_publicacion`.
- `logistica`: `tecnicos`, `modelo`, `modelos_equipo`, `equipo`, `ubicacion_equipo`, `movimientos`, `equipo_monitoreo`.
- `divulgacion`: `divulgacion`, `publicacion`, `imagenes`.

### Mapa módulo a tabla

- `core`: autenticación, usuarios, roles y permisos.
- `comunitario`: actividades comunitarias, formaciones y sensibilizaciones.
- `monitoreo`: actividad-tecnico, monitoreo y pruebas.
- `mapas`: mapas de riesgo y mapas climáticos.
- `logistica`: técnicos, modelos, equipos y movimientos.
- `divulgacion`: divulgación, publicaciones e imágenes.

### Correspondencia técnica actual

- `app.models.usuario` -> `usuario`
- `app.models.role` -> `roles` y `modulos`
- `app.models.divulgacion` -> `publicaciones` de compatibilidad
- `app.models.actividad` -> `actividades` de compatibilidad
- `app.models.geomatica` -> `mapas_registro` de compatibilidad
- `app.models.inventario` -> `inventario_equipos` de compatibilidad
- `app.models.visita_portal` -> `visitas_portal` de compatibilidad
- `app.models.password_reset` -> `password_resets` de compatibilidad

### Módulo de divulgación

- Panel interno: lista publicaciones, crea borradores y aprueba contenidos.
- Portal público: muestra solo publicaciones con estado `publicado`.
- Flujo principal: borrador -> aprobado/publicado -> visible en portal.

### Reportes estadísticos

Cada área presenta sus estadísticas junto a sus tareas y conserva el permiso de reporte del módulo:

- Actividades: registros por tipo, mes y comunidad, con suma de población reportada.
- Formación y sensibilización: registros por tipo, mes, destino y nivel, con suma de población reportada.
- Divulgación: publicaciones por tipo, estado actual y mes de creación; incluye el contador mensual existente del portal.

Las tres páginas aceptan período, muestran desgloses visuales y permiten descargar CSV. La población es una suma de participaciones, no un conteo de personas únicas. Las visitas del portal se registran por sesión/mes y no identifican una publicación vista ni visitantes únicos.

## Esquema PostgreSQL histórico

El archivo [archive/20260607/oncc_schema.sql](archive/20260607/oncc_schema.sql) queda solo como referencia histórica/legado.

### Núcleo territorial

- `estado`
- `municipio`
- `parroquia`
- `comunidad`
- `ubicacion `

Relaciones principales:

- `municipio.id_estado -> estado.id_estado`
- `parroquia.id_municipio -> municipio.id_municipio`
- `comunidad.id_parroquia -> parroquia.id_parroquia`
- `ubicacion .id_parroquia -> parroquia.id_parroquia`

### Seguridad y acceso

- `usuario`
- `roles`
- `permiso`
- `modulos`
- `modulos_sistema`
- `modulo_permiso`

Relaciones principales:

- `usuario.id_rol -> roles.id_rol`
- `permiso.id_rol -> roles.id_rol`
- `permiso.id_modulo -> modulos.id_modulo`
- `modulo_permiso.id_modulo_sistema -> modulos_sistema.id_modulo_sistema`
- `modulo_permiso.id_modulo -> modulos.id_modulo`

### Reglas de autorización

- `modulos_sistema` guarda los nombres funcionales (por ejemplo, Actividades o Usuarios); `modulos` guarda permisos/acciones (por ejemplo, `ver_usuarios` o `editar_usuarios`); `modulo_permiso` relaciona las acciones con su módulo.
- La matriz de roles agrupa las acciones por módulo. Marcar una acción asocia el permiso al rol mediante `permiso`; las acciones internas requieren también la acción de lectura del módulo.
- Los módulos y permisos integrados se enlazan al ejecutar `flask seed` después de aplicar las migraciones. Los códigos integrados no se pueden eliminar y no se permite borrar un módulo con permisos vinculados.
- Registrar un módulo o permiso personalizado no crea una pantalla ni protege una ruta automáticamente; el controlador de esa operación debe comprobar explícitamente el permiso.
- Los roles son configurables; su ID no representa jerarquía. Al asignar roles o gestionar cuentas se comparan los permisos efectivos y los del rol base; un operador solo puede modificar matrices de roles dentro de su ámbito y no puede otorgar permisos de rol o excepciones individuales que no posee.
- El superusuario es el único que puede crear el rol Administrador y conserva su acceso estructural; sus permisos no se editan desde la matriz.
- Las excepciones individuales no pueden habilitar permisos fuera de los del operador. Para permisos de módulos con matriz, las acciones internas requieren el permiso de lectura correspondiente.
- En divulgación, los borradores solo los puede editar o eliminar su autor, salvo aprobación o superusuario. Publicar requiere permisos de aprobación y publicación; retirar contenido requiere permiso de despublicación.

### Auditoría y portal

- `divulgacion`
- `publicacion`
- `imagenes`

### Comunitario

- `actividad`
- `nivel`
- `formacion`
- `sensibilizacion `
- `material`
- `intitucion`

Relaciones principales:

- `actividad.id_comunidad -> comunidad.id_comunidad`
- `actividad.id_nivel -> nivel.id_nivel`
- `formacion.id_actividad -> actividad.id_actividad`
- `formacion.id_institucion -> intitucion.id_institucion`
- `sensibilizacion .id_actividad -> actividad.id_actividad`
- `material.id_nivel -> nivel.id_nivel`
- `intitucion.id_comunidad -> comunidad.id_comunidad`

### Monitoreo y operación

- `tecnicos`
- `monitoreo`
- `actividad_tecnico`
- `pruebas`
- `imagenes_pruebas`

Relaciones principales:

- `actividad_tecnico.id_actividad -> actividad.id_actividad`
- `actividad_tecnico.id_tecnico -> tecnicos.id_tecnicos`
- `monitoreo.id_actividad -> actividad.id_actividad`
- `pruebas.id_actividad -> actividad.id_actividad`
- `imagenes_pruebas.id_pruebas -> pruebas.id_pruebas`

### Geomática

- `mapa_riesgo`
- `mapa_climatico`

Relaciones principales:

- `mapa_riesgo.id_comunidad -> comunidad.id_comunidad`
- `mapa_riesgo.id_sensibilizacion -> sensibilizacion .id_sensivilizacion`
- `mapa_climatico.id_parroquia -> parroquia.id_parroquia`

### Logística

- `modelo`
- `modelos_equipo`
- `equipo`
- `ubicacion_equipo`
- `movimientos`

## Modelos actuales y compatibilidad

Los modelos activos del sistema están en `app/models/`.

- `usuario.py`
- `role.py`
- `bitacora.py`
- `divulgacion.py`
- `actividad.py`
- `inventario.py`
- `reporte.py`
- `visita_portal.py`
- `password_reset.py`
- `geomatica.py`

El punto de compatibilidad más sensible sigue siendo geomática, porque el código existente todavía usa nombres previos mientras la base entregada trabaja con `mapa_riesgo` y `mapa_climatico`.

## Formularios core

- `app/blueprints/core/forms.py`: validaciones de login, recuperación y publicaciones.

## Arranque

- `run.py` crea la app.
- `app/__init__.py` registra extensiones, blueprints y rutas de compatibilidad.
- `init_db.py` ejecuta el seed inicial.

## Base de datos

El sistema ya está preparado para PostgreSQL desde `config.py`.
`config.py` construye la conexión con `DB_ENGINE`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `DB_NAME` y `DB_NAME_SEGURIDAD`; no usa `DATABASE_URL`.
SQLite queda solo como respaldo local para desarrollo rápido.

Flujo recomendado:

- instalar PostgreSQL
- crear las bases de negocio y seguridad para el ambiente correspondiente
- configurar `DB_ENGINE`, `DB_NAME`, `DB_NAME_SEGURIDAD`, `DB_USER`, `DB_PASSWORD`, `DB_HOST` y `DB_PORT` en `.env`
- ejecutar `flask db upgrade` para aplicar las migraciones versionadas
- ejecutar el seed inicial si el ambiente lo requiere

## Nota práctica

La separación real es esta:

- Vista/UI: plantillas, estilos, JavaScript e imágenes.
- Backend: blueprints, modelos, servicios, utilidades y migraciones.

Si un archivo solo define HTML/CSS/JS, es vista/UI.
Si un archivo define rutas, consultas, validaciones o reglas de negocio, es backend.

### Estructura recomendada actual

- `app/blueprints/`: organización por dominio funcional.
- `app/models/`: entidades persistentes.
- `app/services/`: lógica de negocio y procesos reutilizables.
- `app/utils/`: decoradores y utilidades comunes.
- `app/templates/`: vistas por módulo.
- `app/static/`: recursos estáticos.
- `migrations/`: cambios de esquema versionados.
- `tests/`: pruebas automatizadas.