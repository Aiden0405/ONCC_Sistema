import os
import json
import math
import uuid
import warnings
import logging
from datetime import datetime
import xml.etree.ElementTree as ET
from flask import flash, redirect, jsonify, render_template, request, url_for, current_app, abort, send_from_directory
from flask_login import current_user, login_required
from werkzeug.utils import safe_join, secure_filename
from PIL import Image, UnidentifiedImageError
from geoalchemy2.functions import ST_AsGeoJSON, ST_GeomFromGeoJSON
from sqlalchemy.exc import IntegrityError
from app import db
# NOTA: Asegúrate de que el modelo ElementosMapaRiesgo esté bien importado (en tu código original decías ElementoMapaRiesgo en algunas partes, lo he unificado)
from app.models.geomatica import MapaRiesgo, ElementosMapaRiesgo, Simbologia
from app.models.actividad import Actividad
from app.models.esquema_activo import ComunidadActiva, ParroquiaActiva, MunicipioActivo
from app.services.notificacion import ServicioNotificacion
from app.services.bitacora_service import BitacoraService
from app.utils.authorization import verificar_permiso_dinamico
from app.services.reportes import respuesta_csv, respuesta_pdf_tabla

# VALIDACIÓN SEPARADA POR TIPO DE MÓDULO
EXTENSIONES_MAPAS = {'png', 'jpg', 'jpeg', 'webp', 'kml', 'geojson'}
EXTENSIONES_SIMBOLOS = {'png', 'jpg', 'jpeg', 'webp'}
MAX_TAMANO_MAPA = 5 * 1024 * 1024
logger = logging.getLogger(__name__)

def archivo_permitido(filename, extensiones_validas):
    """ Verifica la extensión contra la lista específica que se le pase """
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in extensiones_validas


def _validar_archivo_mapa(archivo):
    nombre_seguro = secure_filename(archivo.filename or '')
    if not nombre_seguro or not archivo_permitido(nombre_seguro, EXTENSIONES_MAPAS):
        return None, 'Formato no soportado. Suba .kml, .geojson o una imagen PNG, JPG o WEBP.'

    extension = nombre_seguro.rsplit('.', 1)[1].lower()
    stream = archivo.stream
    posicion_inicial = stream.tell()
    stream.seek(0, os.SEEK_END)
    tamano = stream.tell()
    stream.seek(posicion_inicial)
    if tamano > MAX_TAMANO_MAPA:
        return None, 'El archivo no debe exceder los 5MB.'

    try:
        if extension in {'png', 'jpg', 'jpeg', 'webp'}:
            formatos_esperados = {'png': 'PNG', 'jpg': 'JPEG', 'jpeg': 'JPEG', 'webp': 'WEBP'}
            with warnings.catch_warnings():
                warnings.simplefilter('error', Image.DecompressionBombWarning)
                with Image.open(stream) as imagen:
                    if imagen.format != formatos_esperados[extension]:
                        return None, 'El contenido del archivo no coincide con su extensión.'
                    imagen.verify()
        elif extension == 'kml':
            ET.parse(stream)
        else:
            datos = json.load(stream)
            if not isinstance(datos, dict):
                return None, 'El archivo GeoJSON no tiene un formato válido.'
    except (ET.ParseError, json.JSONDecodeError, UnicodeDecodeError,
            Image.DecompressionBombError, Image.DecompressionBombWarning, UnidentifiedImageError, OSError):
        return None, 'El contenido del archivo no es válido para su formato.'
    finally:
        stream.seek(0)

    return extension, None


def _validar_archivo_icono(archivo):
    nombre_seguro = secure_filename(archivo.filename or '')
    if not nombre_seguro or not archivo_permitido(nombre_seguro, EXTENSIONES_SIMBOLOS):
        return 'Formato no permitido. Usa PNG, JPG o WEBP.'

    extension = nombre_seguro.rsplit('.', 1)[1].lower()
    formatos_esperados = {'png': 'PNG', 'jpg': 'JPEG', 'jpeg': 'JPEG', 'webp': 'WEBP'}
    stream = archivo.stream
    posicion_inicial = stream.tell()
    stream.seek(0, os.SEEK_END)
    tamano = stream.tell()
    stream.seek(posicion_inicial)
    if tamano > 2 * 1024 * 1024:
        stream.seek(0)
        return 'El archivo supera el límite de 2MB.'

    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(stream) as imagen:
                if imagen.format != formatos_esperados[extension]:
                    return 'El contenido del archivo no coincide con su extensión.'
                imagen.verify()
    except (Image.DecompressionBombError, Image.DecompressionBombWarning, UnidentifiedImageError, OSError):
        return 'El contenido del archivo no es válido para su formato.'
    finally:
        stream.seek(0)

    return None


def _validar_limites_geograficos(limites):
    if not isinstance(limites, list) or len(limites) != 2:
        return False
    if any(not isinstance(punto, list) or len(punto) != 2 for punto in limites):
        return False
    if any(
        isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor)
        for punto in limites for valor in punto
    ):
        return False

    (sur, oeste), (norte, este) = limites
    return -90 <= sur < norte <= 90 and -180 <= oeste < este <= 180


def _validar_geometria_elemento(geometria):
    if not isinstance(geometria, dict):
        return False

    tipo = geometria.get('type')
    coordenadas = geometria.get('coordinates')

    def punto_valido(punto):
        if not isinstance(punto, list) or not 2 <= len(punto) <= 3:
            return False
        if any(isinstance(valor, bool) or not isinstance(valor, (int, float)) for valor in punto):
            return False
        longitud, latitud = punto[:2]
        if not (-180 <= longitud <= 180 and -90 <= latitud <= 90):
            return False
        try:
            return all(math.isfinite(valor) for valor in punto)
        except OverflowError:
            return False

    def linea_valida(linea, minimo=2):
        return isinstance(linea, list) and len(linea) >= minimo and all(punto_valido(p) for p in linea)

    def poligono_valido(poligono):
        return (
            isinstance(poligono, list)
            and bool(poligono)
            and all(linea_valida(anillo, 4) and anillo[0][:2] == anillo[-1][:2] for anillo in poligono)
        )

    if tipo == 'Point':
        return punto_valido(coordenadas)
    if tipo == 'LineString':
        return linea_valida(coordenadas)
    if tipo == 'Polygon':
        return poligono_valido(coordenadas)
    if tipo == 'MultiPolygon':
        return isinstance(coordenadas, list) and bool(coordenadas) and all(
            poligono_valido(poligono) for poligono in coordenadas
        )
    return False


def _simbologia_compatible(tipo_geometria, tipo_simbologia):
    tipo = (tipo_simbologia or '').strip().lower()
    if tipo_geometria == 'Point':
        return tipo == 'point' or 'punto' in tipo
    if tipo_geometria == 'LineString':
        return 'line' in tipo or 'línea' in tipo or 'linea' in tipo
    if tipo_geometria in {'Polygon', 'MultiPolygon'}:
        return 'polygon' in tipo or 'polígono' in tipo or 'poligono' in tipo
    return False


def _nombre_archivo_unico(extension):
    return f'{uuid.uuid4().hex}.{extension}'


def _resolver_archivo_mapa(ruta):
    if ruta and ruta.startswith('privado/mapas/'):
        directorio = os.path.join(current_app.instance_path, 'uploads')
        ruta_relativa = ruta[len('privado/'):]
    elif ruta and ruta.startswith('uploads/mapas/'):
        directorio = current_app.static_folder
        ruta_relativa = ruta
    else:
        return None, None

    ruta_segura = safe_join(directorio, ruta_relativa)
    if not ruta_segura:
        return None, None
    return directorio, ruta_segura


def _archivo_mapa_disponible(ruta, extensiones):
    directorio, ruta_segura = _resolver_archivo_mapa(ruta)
    if not directorio or not ruta_segura or not os.path.isfile(ruta_segura):
        return False
    nombre = os.path.basename(ruta_segura)
    extension = nombre.rsplit('.', 1)[-1].lower() if '.' in nombre else ''
    return extension in extensiones


def obtener_poligono_kml(filepath):
    """
    Parsea un KML estandarizado (Google Earth, QGIS, etc.) buscando EXCLUSIVAMENTE el primer <Polygon>.
    Soporta anidamientos profundos, saltos de línea/tabs en coordenadas y remueve altitudes (3D).
    """
    try:
        tree = ET.parse(filepath)
        root = tree.getroot()

        # Eliminar namespaces de XML dinámicamente para iteración limpia
        for elem in root.iter():
            if '}' in elem.tag:
                elem.tag = elem.tag.split('}', 1)[1]

        # Buscar la primera etiqueta <Polygon> en cualquier nivel del documento
        for polygon in root.iter('Polygon'):
            coords_node = polygon.find('.//coordinates')
            
            if coords_node is not None and coords_node.text:
                coord_tuples = []
                # split() separa automáticamente por espacios, saltos de línea y tabs
                puntos_raw = coords_node.text.strip().split()
                
                for pt in puntos_raw:
                    parts = pt.split(',')
                    if len(parts) >= 2:
                        try:
                            # Se toma partes[0] (Lon) y partes[1] (Lat), descartando la altitud (3D)
                            coord_tuples.append([float(parts[0]), float(parts[1])])
                        except ValueError:
                            continue
                
                if len(coord_tuples) >= 3:
                    # Garantizar cierre del polígono si la primera coordenada no coincide con la última
                    if coord_tuples[0] != coord_tuples[-1]:
                        coord_tuples.append(coord_tuples[0])
                        
                    return {
                        "type": "Polygon",
                        "coordinates": [coord_tuples]
                    }
    except (ET.ParseError, OSError, ValueError):
        logger.exception('Error parseando el polígono KML.')
        
    return None


@login_required
def extraer_y_procesar_vectores(filepath, nuevo_mapa):
    """
    Busca únicamente el polígono delimitador de la comunidad en el archivo subido
    y lo asigna a 'poligonal_comunidad' usando las funciones de PostGIS (WGS84 2D MultiPolygon).
    Omite puntos y líneas para no saturar ni generar inconsistencias con la simbología.
    """
    geom_json = None

    if filepath.endswith('.kml'):
        geom_json = obtener_poligono_kml(filepath)
    else:
        with open(filepath, 'r', encoding='utf-8') as f:
            data = json.load(f)
            
            if data.get('type') in ['Polygon', 'MultiPolygon']:
                geom_json = data
            else:
                features = data.get('features', []) if data.get('type') == 'FeatureCollection' else [data]
                for feat in features:
                    g = feat.get('geometry', {})
                    if g.get('type') in ['Polygon', 'MultiPolygon']:
                        geom_json = g
                        break

    if geom_json:
        geom_str = json.dumps(geom_json)

        # Inyección espacial mediante PostGIS (2D, WGS84, MultiPolygon)
        nuevo_mapa.poligonal_comunidad = db.func.ST_Multi(
            db.func.ST_SetSRID(
                db.func.ST_Force2D(db.func.ST_GeomFromGeoJSON(geom_str)), 
                4326
            )
        )
    else:
        print("Aviso: El archivo no contenía un polígono delimitador válido. Lienzo en blanco.")


@login_required
def catalogo_index():
    verificar_permiso_dinamico('ver_simbologia')
    return render_template('geomatica/gestionar_simbologia.html')


@login_required
def mapas_riesgo_index():
    verificar_permiso_dinamico('ver_mapas_riesgo')
    return render_template('geomatica/mapa_riesgo.html')


def _consultar_mapas_riesgo_filtrados(estado_id=None, municipio_id=None, parroquia_id=None, comunidad_id=None, busqueda=''):
    query = db.session.query(MapaRiesgo, Actividad, ComunidadActiva, MunicipioActivo).outerjoin(
        Actividad,
        (MapaRiesgo.id_actividad == Actividad.id_actividad)
        & (MapaRiesgo.tipo_actividad == Actividad.tipo_actividad),
    ).outerjoin(
        ComunidadActiva, Actividad.id_comunidad == ComunidadActiva.id_comunidad
    ).outerjoin(
        ParroquiaActiva, ComunidadActiva.id_parroquia == ParroquiaActiva.id_parroquia
    ).outerjoin(
        MunicipioActivo, ParroquiaActiva.id_municipio == MunicipioActivo.id_municipio
    )

    if comunidad_id:
        query = query.filter(ComunidadActiva.id_comunidad == comunidad_id)
    elif parroquia_id:
        query = query.filter(ParroquiaActiva.id_parroquia == parroquia_id)
    elif municipio_id:
        query = query.filter(MunicipioActivo.id_municipio == municipio_id)
    elif estado_id:
        query = query.filter(MunicipioActivo.id_estado == estado_id)

    resultados = query.order_by(MapaRiesgo.fecha_creacion.desc()).all()
    if busqueda:
        q_lower = busqueda.lower()
        resultados = [
            item for item in resultados
            if q_lower in (item[0].nombre or '').lower()
            or q_lower in (item[2].nombre_comunidad if item[2] else '').lower()
            or q_lower in (str(item[0].fecha_creacion) if item[0].fecha_creacion else '').lower()
        ]
    return resultados


@login_required
def reporte_mapas_riesgo():
    verificar_permiso_dinamico('reportes_mapas_riesgo')
    formato = (request.args.get('formato') or 'pdf').strip().lower()
    estado_id = request.args.get('estado', type=int)
    municipio_id = request.args.get('municipio', type=int)
    parroquia_id = request.args.get('parroquia', type=int)
    comunidad_id = request.args.get('comunidad', type=int)
    busqueda = (request.args.get('q') or '').strip()

    resultados = _consultar_mapas_riesgo_filtrados(
        estado_id=estado_id,
        municipio_id=municipio_id,
        parroquia_id=parroquia_id,
        comunidad_id=comunidad_id,
        busqueda=busqueda,
    )

    encabezados = (
        'ID',
        'Nombre de Capa',
        'Comunidad / Municipio',
        'Actividad Vinculada',
        'Tipo de Archivo',
        'Elementos',
        'Fecha Creación',
    )
    filas = []
    for mapa, actividad, comunidad, municipio in resultados:
        ubicacion = comunidad.nombre_comunidad if comunidad else 'Sin comunidad'
        if municipio and municipio.nombre_municipio:
            ubicacion = f"{ubicacion} ({municipio.nombre_municipio})"
        act_txt = f"#{mapa.id_actividad}"
        if actividad and actividad.fecha_actividad:
            act_txt = f"#{mapa.id_actividad} ({actividad.fecha_actividad})"
        tipo_archivo = 'KML' if mapa.ruta_kml else ('Imagen' if mapa.ruta_imagen_mapa else 'Digitalizado')
        fecha_txt = mapa.fecha_creacion.strftime('%Y-%m-%d %H:%M') if mapa.fecha_creacion else 'N/D'
        filas.append((
            mapa.id_mapa_riesgo,
            mapa.nombre,
            ubicacion,
            act_txt,
            tipo_archivo,
            len(mapa.elementos),
            fecha_txt,
        ))

    if formato == 'csv':
        return respuesta_csv('reporte_mapas_riesgo.csv', encabezados, filas)

    usuario = getattr(current_user, 'correo', None) or getattr(current_user, 'nombre_usuario', '')
    return respuesta_pdf_tabla(
        'reporte_mapas_riesgo.pdf',
        'Reporte Consolidado de Mapas de Riesgo',
        encabezados,
        filas,
        anchos_columnas=[35, 165, 165, 105, 75, 60, 110],
        usuario=usuario,
        subtitulo_extra=f"Filtro texto: {busqueda}" if busqueda else '',
        color_acento='#16a34a',
    )


@login_required
def reporte_simbologia():
    verificar_permiso_dinamico('reportes_mapas_riesgo')
    simbolos = Simbologia.query.order_by(Simbologia.categoria, Simbologia.nombre_elemento).all()
    filas = [
        (simbolo.id_simbologia, simbolo.categoria, simbolo.nombre_elemento, simbolo.tipo_geometria)
        for simbolo in simbolos
    ]
    return respuesta_csv(
        'reporte_simbologia.csv',
        ('ID', 'Categoría', 'Elemento', 'Tipo de geometría'),
        filas,
    )


@login_required
def vista_carga_ssbc():
    verificar_permiso_dinamico('ver_mapas_riesgo')
    """ Vista del formulario de carga con selector de actividades """
    cargas = MapaRiesgo.query.order_by(MapaRiesgo.fecha_creacion.desc()).all()
    
    # Consulta optimizada: Trae únicamente las actividades de tipo MAPA_RIESGO
    # que NO tienen un registro correspondiente en la tabla MapaRiesgo
    actividades_disponibles = Actividad.query.outerjoin(
        MapaRiesgo,
        (Actividad.id_actividad == MapaRiesgo.id_actividad)
        & (Actividad.tipo_actividad == MapaRiesgo.tipo_actividad),
    ).filter(
        db.func.upper(Actividad.tipo_actividad).in_(['MAPA_RIESGO', 'MAPA DE RIESGO']),
        MapaRiesgo.id_actividad == None,  # Muestra solo las no asignadas
    ).order_by(
        Actividad.fecha_actividad.desc(),
        Actividad.id_actividad.desc(),
    ).all()

    estados_flujo = ['Pendiente', 'En Revisión', 'Aprobado', 'Rechazado']
    
    return render_template(
        'geomatica/carga_ssbc.html', 
        cargas=cargas, 
        actividades_disponibles=actividades_disponibles,
        estados_flujo=estados_flujo
    )

@login_required
def vista_dibujar_mapa(mapa_id):
    verificar_permiso_dinamico('ver_elementos_mapa')
    """ Renderiza la herramienta de dibujo Leaflet """
    mapa = MapaRiesgo.query.get_or_404(mapa_id)
    return render_template('geomatica/dibujar_mapa.html', mapa=mapa)


@login_required
def imprimir_mapa_riesgo(mapa_id):
    verificar_permiso_dinamico('ver_mapas_riesgo')
    mapa = MapaRiesgo.query.get_or_404(mapa_id)
    actividad = Actividad.query.get(mapa.id_actividad) if mapa.id_actividad else None
    comunidad = actividad.comunidad if actividad and actividad.comunidad else None

    elementos_detalle = []
    elementos_db = db.session.query(
        ElementosMapaRiesgo,
        Simbologia,
        ST_AsGeoJSON(ElementosMapaRiesgo.geom).label('geojson_str'),
    ).join(
        Simbologia, ElementosMapaRiesgo.id_simbologia == Simbologia.id_simbologia
    ).filter(
        ElementosMapaRiesgo.id_mapa_riesgo == mapa_id
    ).all()

    for elem, simb, geojson_str in elementos_db:
        elementos_detalle.append({
            'id': elem.id_elemento,
            'nombre': elem.nombre_propio or simb.nombre_elemento,
            'categoria': simb.categoria,
            'simbolo': simb.nombre_elemento,
            'tipo_geometria': simb.tipo_geometria,
            'descripcion': elem.descripcion_especifica or '',
            'estilo': elem.estilo_personalizado or simb.estilo_defecto or {},
            'geojson': json.loads(geojson_str) if geojson_str else None,
        })

    poligonal_geojson = None
    if mapa.poligonal_comunidad is not None:
        poli_str = db.session.query(ST_AsGeoJSON(MapaRiesgo.poligonal_comunidad)).filter(
            MapaRiesgo.id_mapa_riesgo == mapa_id
        ).scalar()
        if poli_str:
            poligonal_geojson = json.loads(poli_str)

    _, ruta_segura_img = _resolver_archivo_mapa(mapa.ruta_imagen_mapa)
    ruta_imagen = (
        url_for('geomatica.archivo_mapa_riesgo', mapa_id=mapa.id_mapa_riesgo, tipo='imagen')
        if ruta_segura_img and os.path.isfile(ruta_segura_img)
        else None
    )

    return render_template(
        'geomatica/imprimir_mapa.html',
        mapa=mapa,
        actividad=actividad,
        comunidad=comunidad,
        elementos=elementos_detalle,
        poligonal_geojson=poligonal_geojson,
        ruta_imagen=ruta_imagen,
        fecha_impresion=datetime.now().strftime('%d/%m/%Y %H:%M'),
    )


@login_required
def crear_mapa(): 
    verificar_permiso_dinamico('registrar_elementos_mapa')
    """ Guarda un dibujo individual recibido desde Leaflet """
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict) or 'id_simbologia' not in datos or 'id_mapa_riesgo' not in datos:
        return jsonify({'status': 'error', 'message': 'Faltan datos requeridos (simbología o mapa).'}), 400

    if isinstance(datos['id_mapa_riesgo'], bool) or isinstance(datos['id_simbologia'], bool):
        return jsonify({'status': 'error', 'message': 'El mapa o la simbología no son válidos.'}), 400
    try:
        id_mapa = int(datos['id_mapa_riesgo'])
        id_simbologia = int(datos['id_simbologia'])
    except (TypeError, ValueError):
        return jsonify({'status': 'error', 'message': 'El mapa o la simbología no son válidos.'}), 400
    if id_mapa <= 0 or id_simbologia <= 0:
        return jsonify({'status': 'error', 'message': 'El mapa o la simbología no son válidos.'}), 400

    geometria = datos.get('geometria')
    if not _validar_geometria_elemento(geometria):
        return jsonify({'status': 'error', 'message': 'La geometría del elemento no es válida.'}), 400

    nombre_propio = datos.get('nombre_propio', '')
    descripcion = datos.get('descripcion', '')
    estilo_personalizado = datos.get('estilo_personalizado', datos.get('estiloCustom'))
    if (
        not isinstance(nombre_propio, str)
        or not isinstance(descripcion, str)
        or (estilo_personalizado is not None and not isinstance(estilo_personalizado, dict))
    ):
        return jsonify({'status': 'error', 'message': 'Los datos del elemento no son válidos.'}), 400

    try:
        mapa_padre = MapaRiesgo.query.get(id_mapa)
        if not mapa_padre:
            return jsonify({'status': 'error', 'message': 'El mapa no existe.'}), 404
        simbolo = Simbologia.query.get(id_simbologia)
        if not simbolo or not _simbologia_compatible(geometria['type'], simbolo.tipo_geometria):
            return jsonify({'status': 'error', 'message': 'La simbología no corresponde a la geometría.'}), 400

        nuevo_elemento = ElementosMapaRiesgo(
            id_mapa_riesgo=id_mapa,
            id_simbologia=id_simbologia,
            nombre_propio=nombre_propio[:150],
            descripcion_especifica=descripcion[:1000],
            estilo_personalizado=estilo_personalizado,
            geom=db.func.ST_SetSRID(db.func.ST_Force2D(db.func.ST_GeomFromGeoJSON(json.dumps(geometria))), 4326)
        )
        db.session.add(nuevo_elemento)
        db.session.flush()
        
        id_recien_creado = nuevo_elemento.id_elemento
        BitacoraService.registrar(
            'geomatica', id_recien_creado, 'Crear', 'Registrado',
            current_user.nombre_usuario, 'Elemento geográfico creado'
        )
        
        mapa_padre.fecha_creacion = datetime.now()

        db.session.commit()
        mensaje = f'Se registró un elemento geográfico en el mapa #{id_mapa}.'
        ServicioNotificacion.notificar_por_permiso('gestionar_geomatica', mensaje, emisor_id=current_user.id_usuario)
        ServicioNotificacion.crear_aviso(id_usuario=current_user.id_usuario, mensaje=mensaje, categoria='Mapas')
        
        return jsonify({
            'status': 'success', 
            'message': 'Elemento geográfico registrado con éxito',
            'id_elemento': id_recien_creado
        }), 201
        
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Error guardando elemento del mapa de riesgo.')
        return jsonify({'status': 'error', 'message': 'No se pudo guardar el elemento.'}), 500


@login_required
def procesar_archivo():
    verificar_permiso_dinamico('registrar_mapas_riesgo')
    """ Procesa la carga inicial del mapa base y responde dinámicamente según el método o cliente """
    if request.method == 'GET':
        return redirect(url_for('geomatica.carga_ssbc'))

    nombre = request.form.get('nombre')
    descripcion = request.form.get('descripcion')
    id_act_dinamico = request.form.get('id_actividad') 
    archivo = request.files.get('archivo_mapa') 

    es_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest' or request.is_json

    extension = None
    if archivo and archivo.filename:
        extension, error_archivo = _validar_archivo_mapa(archivo)
        if error_archivo:
            if es_ajax:
                return jsonify({'status': 'error', 'message': error_archivo}), 400
            flash(error_archivo, 'error')
            return redirect(url_for('geomatica.carga_ssbc'))

    if not id_act_dinamico or not str(id_act_dinamico).isdigit():
        msg = 'Debe seleccionar una actividad válida de la lista.'
        if es_ajax:
            return jsonify({'status': 'error', 'message': msg}), 400
        flash(msg, 'error')
        return redirect(url_for('geomatica.carga_ssbc'))

    try:
        actividad = db.session.get(Actividad, int(id_act_dinamico))
    except Exception:
        actividad = None
    tipo_act = getattr(actividad, 'tipo_actividad', None) if actividad else None
    if isinstance(tipo_act, str) and tipo_act.strip().upper() not in {'MAPA_RIESGO', 'MAPA DE RIESGO'}:
        msg = 'La actividad seleccionada no corresponde a Mapa de Riesgo.'
        if es_ajax:
            return jsonify({'status': 'error', 'message': msg}), 400
        flash(msg, 'error')
        return redirect(url_for('geomatica.carga_ssbc'))

    tipo_actividad_mapa = tipo_act if isinstance(tipo_act, str) and tipo_act.strip() else 'MAPA_RIESGO'

    try:
        nuevo_mapa = MapaRiesgo(
            nombre=nombre,
            descripcion=descripcion,
            id_actividad=int(id_act_dinamico),
            tipo_actividad=tipo_actividad_mapa,
            fecha_creacion=datetime.now(),
            ruta_kml=None,
            ruta_imagen_mapa=None 
        )
        
        db.session.add(nuevo_mapa)
        db.session.flush()

        if extension:
            filename = _nombre_archivo_unico(extension)
            if extension in ['kml', 'geojson']:
                upload_folder = os.path.join(current_app.instance_path, 'uploads', 'mapas', 'vectores')
                os.makedirs(upload_folder, exist_ok=True)
                ruta_guardado = os.path.join(upload_folder, filename)
                archivo.save(ruta_guardado)

                nuevo_mapa.ruta_kml = f'privado/mapas/vectores/{filename}'
                
                # Procesa y extrae la poligonal de la comunidad
                extraer_y_procesar_vectores(ruta_guardado, nuevo_mapa)

                BitacoraService.registrar(
                    'geomatica', nuevo_mapa.id_mapa_riesgo, 'Crear', 'Registrado',
                    current_user.nombre_usuario, 'Mapa de riesgo creado'
                )
                BitacoraService.registrar(
                    'geomatica', nuevo_mapa.id_mapa_riesgo, 'CargarArchivo', None,
                    current_user.nombre_usuario, f'Archivo vectorial cartográfico cargado ({extension})'
                )
                db.session.commit()
                mensaje = f'Se procesó el mapa de riesgo #{nuevo_mapa.id_mapa_riesgo}.'
                ServicioNotificacion.notificar_por_permiso('gestionar_geomatica', mensaje, emisor_id=current_user.id_usuario)
                ServicioNotificacion.crear_aviso(id_usuario=current_user.id_usuario, mensaje=mensaje, categoria='Mapas')
                
                url_destino = url_for('geomatica.dibujar_mapa', mapa_id=nuevo_mapa.id_mapa_riesgo)
                msg = 'Vector cartográfico procesado con éxito.'

                if es_ajax:
                    return jsonify({
                        'status': 'success',
                        'message': msg,
                        'mapa_id': nuevo_mapa.id_mapa_riesgo,
                        'redirect_url': url_destino
                    }), 200

                flash(msg, 'success')
                return redirect(url_destino)

            elif extension in ['png', 'jpg', 'jpeg', 'webp']:
                upload_folder = os.path.join(current_app.instance_path, 'uploads', 'mapas', 'imagenes')
                os.makedirs(upload_folder, exist_ok=True)
                ruta_guardado = os.path.join(upload_folder, filename)
                archivo.save(ruta_guardado)
                
                nuevo_mapa.ruta_imagen_mapa = f'privado/mapas/imagenes/{filename}'
                BitacoraService.registrar(
                    'geomatica', nuevo_mapa.id_mapa_riesgo, 'Crear', 'Registrado',
                    current_user.nombre_usuario, 'Mapa de riesgo creado'
                )
                BitacoraService.registrar(
                    'geomatica', nuevo_mapa.id_mapa_riesgo, 'CargarArchivo', None,
                    current_user.nombre_usuario, f'Imagen cartográfica cargada ({extension})'
                )
                db.session.commit()
                mensaje = f'Se guardó la imagen del mapa de riesgo #{nuevo_mapa.id_mapa_riesgo}.'
                ServicioNotificacion.notificar_por_permiso('gestionar_geomatica', mensaje, emisor_id=current_user.id_usuario)
                ServicioNotificacion.crear_aviso(id_usuario=current_user.id_usuario, mensaje=mensaje, categoria='Mapas')
                
                url_destino = url_for('geomatica.dibujar_mapa', mapa_id=nuevo_mapa.id_mapa_riesgo)
                msg = 'Imagen del mapa de riesgo guardada exitosamente.'

                if es_ajax:
                    return jsonify({
                        'status': 'success',
                        'message': msg,
                        'mapa_id': nuevo_mapa.id_mapa_riesgo,
                        'redirect_url': url_destino
                    }), 200

                flash(msg, 'success')
                return redirect(url_destino) 
        else:
            BitacoraService.registrar(
                'geomatica', nuevo_mapa.id_mapa_riesgo, 'Crear', 'Registrado',
                current_user.nombre_usuario, 'Registro base de mapa de riesgo creado'
            )
            db.session.commit()
            mensaje = f'Se registró la información base del mapa de riesgo #{nuevo_mapa.id_mapa_riesgo}.'
            ServicioNotificacion.notificar_por_permiso('gestionar_geomatica', mensaje, emisor_id=current_user.id_usuario)
            ServicioNotificacion.crear_aviso(id_usuario=current_user.id_usuario, mensaje=mensaje, categoria='Mapas')
            url_destino = url_for('geomatica.dibujar_mapa', mapa_id=nuevo_mapa.id_mapa_riesgo)
            msg = 'Información base registrada en lienzo en blanco.'

            if es_ajax:
                return jsonify({
                    'status': 'success',
                    'message': msg,
                    'mapa_id': nuevo_mapa.id_mapa_riesgo,
                    'redirect_url': url_destino
                }), 200

            flash(msg, 'success')
            return redirect(url_destino)

    except Exception:
        db.session.rollback()
        current_app.logger.exception('Error procesando mapa de riesgo.')
        if es_ajax:
            return jsonify({'status': 'error', 'message': 'No se pudo procesar el mapa.'}), 500
        flash('No se pudo procesar el mapa.', 'error')
        return redirect(url_for('geomatica.carga_ssbc'))
@login_required
def obtener_mapa(mapa_id):
    verificar_permiso_dinamico('ver_mapas_riesgo')
    """ Envía la data espacial (comunidad, encuadre y elementos dibujados) al frontend """
    mapa = MapaRiesgo.query.get(mapa_id)
    if not mapa:
        return jsonify({'message': 'Mapa no encontrado'}), 404

    imagen_no_disponible = bool(
        mapa.ruta_imagen_mapa
        and not _archivo_mapa_disponible(mapa.ruta_imagen_mapa, {'png', 'jpg', 'jpeg', 'webp'})
    )
    imagen_disponible = bool(
        mapa.ruta_imagen_mapa and not imagen_no_disponible
    )

    # 1. Poligonal base de la comunidad (PostGIS)
    poligonal_base = None
    if getattr(mapa, 'poligonal_comunidad', None) is not None:
        geom_base_str = db.session.scalar(db.func.ST_AsGeoJSON(mapa.poligonal_comunidad))
        poligonal_base = json.loads(geom_base_str) if geom_base_str else None

    # 2. Consultamos los elementos dibujados en la tabla ElementosMapaRiesgo
    consulta = db.session.query(
        ElementosMapaRiesgo,
        Simbologia,
        ST_AsGeoJSON(ElementosMapaRiesgo.geom),
    ).join(
        Simbologia, ElementosMapaRiesgo.id_simbologia == Simbologia.id_simbologia
    ).filter(
        ElementosMapaRiesgo.id_mapa_riesgo == mapa_id
    ).all()

    features = []
    for el, simb, geom_json in consulta:
        features.append({
            "type": "Feature",
            "properties": {
                "id": el.id_elemento, 
                "id_elemento": el.id_elemento, 
                "id_simbologia": el.id_simbologia,
                "categoria": simb.categoria,
                "nombre_elemento": simb.nombre_elemento,
                "nombre_propio": el.nombre_propio or "",
                "descripcion": el.descripcion_especifica or "",
                "estilo_defecto": simb.estilo_defecto,
                "estilo_personalizado": el.estilo_personalizado
            },
            "geometry": json.loads(geom_json) if geom_json else None
        })

    # 3. Retornamos la respuesta separando encuadre de elementos dibujados
    return jsonify({
        'id': mapa.id_mapa_riesgo,
        'nombre': mapa.nombre,
        'descripcion': mapa.descripcion,
        'ruta_kml': url_for(
            'geomatica.archivo_mapa_riesgo', mapa_id=mapa.id_mapa_riesgo, tipo='vector'
        ) if mapa.ruta_kml else None,
        'ruta_imagen_mapa': url_for(
            'geomatica.archivo_mapa_riesgo', mapa_id=mapa.id_mapa_riesgo, tipo='imagen'
        ) if imagen_disponible else None,
        'imagen_guia_no_disponible': imagen_no_disponible,
        'poligonal_comunidad': poligonal_base,
        'limites_layout': mapa.limites_layout,
        'limites_imagen': mapa.limites_imagen,
        'elementos_riesgo': features           # <-- La lista de elementos dibujados
    }), 200


@login_required
def archivo_mapa_riesgo(mapa_id, tipo):
    verificar_permiso_dinamico('ver_mapas_riesgo')
    mapa = MapaRiesgo.query.get_or_404(mapa_id)
    if tipo == 'imagen':
        ruta = mapa.ruta_imagen_mapa
        extensiones = {'png', 'jpg', 'jpeg', 'webp'}
    elif tipo == 'vector':
        ruta = mapa.ruta_kml
        extensiones = {'kml', 'geojson'}
    else:
        abort(404)

    directorio, ruta_segura = _resolver_archivo_mapa(ruta)
    if not directorio or not ruta_segura or not os.path.isfile(ruta_segura):
        abort(404)

    nombre = os.path.basename(ruta_segura)
    extension = nombre.rsplit('.', 1)[-1].lower() if '.' in nombre else ''
    if extension not in extensiones:
        abort(404)

    ruta_relativa = os.path.relpath(ruta_segura, directorio).replace('\\', '/')
    return send_from_directory(
        directorio,
        ruta_relativa,
        as_attachment=(tipo == 'vector'),
        conditional=True,
    )


@login_required
def subir_imagen_guia(mapa_id):
    verificar_permiso_dinamico('editar_mapas_riesgo')
    mapa = MapaRiesgo.query.get_or_404(mapa_id)
    archivo = request.files.get('imagen_guia')
    if not archivo or not archivo.filename:
        return jsonify({'status': 'error', 'message': 'Selecciona una imagen para usar como guía.'}), 400

    extension, error_archivo = _validar_archivo_mapa(archivo)
    if error_archivo or extension not in {'png', 'jpg', 'jpeg', 'webp'}:
        return jsonify({
            'status': 'error',
            'message': error_archivo or 'La imagen guía debe ser PNG, JPG o WEBP.',
        }), 400

    filename = _nombre_archivo_unico(extension)
    upload_folder = os.path.join(current_app.instance_path, 'uploads', 'mapas', 'imagenes')
    os.makedirs(upload_folder, exist_ok=True)
    ruta_guardado = os.path.join(upload_folder, filename)
    ruta_anterior = mapa.ruta_imagen_mapa
    try:
        archivo.save(ruta_guardado)
        mapa.ruta_imagen_mapa = f'privado/mapas/imagenes/{filename}'
        mapa.limites_imagen = None
        BitacoraService.registrar(
            'geomatica', mapa.id_mapa_riesgo, 'CargarImagenGuia', None,
            current_user.nombre_usuario, 'Imagen guía cargada para digitalización'
        )
        db.session.commit()
    except Exception:
        db.session.rollback()
        try:
            os.remove(ruta_guardado)
        except OSError:
            current_app.logger.exception('No se pudo limpiar una imagen guía tras un fallo de guardado.')
        current_app.logger.exception('Error guardando la imagen guía del mapa de riesgo.')
        return jsonify({'status': 'error', 'message': 'No se pudo guardar la imagen guía.'}), 500

    if ruta_anterior:
        directorio_anterior, ruta_anterior_segura = _resolver_archivo_mapa(ruta_anterior)
        if directorio_anterior and ruta_anterior_segura and os.path.isfile(ruta_anterior_segura):
            try:
                os.remove(ruta_anterior_segura)
            except OSError:
                current_app.logger.exception('No se pudo eliminar la imagen guía reemplazada.')

    return jsonify({
        'status': 'success',
        'message': 'Imagen guía cargada correctamente. Alinea sus esquinas para digitalizar.',
        'ruta_imagen_mapa': url_for(
            'geomatica.archivo_mapa_riesgo', mapa_id=mapa.id_mapa_riesgo, tipo='imagen'
        ),
    }), 201


@login_required
def actualizar_mapa(mapa_id):
    verificar_permiso_dinamico('editar_mapas_riesgo')
    mapa = MapaRiesgo.query.get(mapa_id)
    if not mapa:
        return jsonify({'status': 'error', 'message': 'El mapa no existe.'}), 404

    datos = request.get_json()
    if not isinstance(datos, dict):
        return jsonify({'status': 'error', 'message': 'La solicitud debe contener un objeto JSON válido.'}), 400

    if 'limites_layout' in datos and datos['limites_layout'] is not None:
        if not _validar_limites_geograficos(datos['limites_layout']):
            return jsonify({'status': 'error', 'message': 'Los límites del marco no son válidos.'}), 400
    if 'limites_imagen' in datos and datos['limites_imagen'] is not None:
        if not _validar_limites_geograficos(datos['limites_imagen']):
            return jsonify({'status': 'error', 'message': 'Los límites de la imagen guía no son válidos.'}), 400

    if 'nombre' in datos and datos['nombre']: 
        mapa.nombre = str(datos['nombre']).strip()[:150]
    
    if 'descripcion' in datos and datos['descripcion']:
        mapa.descripcion = str(datos['descripcion']).strip()[:1000]

    mapa.fecha_creacion = datetime.now()

    # Poligonal comunidad
    clave_geom = 'geometria_comunidad' if 'geometria_comunidad' in datos else ('poligonal_comunidad' if 'poligonal_comunidad' in datos else None)
    if clave_geom is not None:
        geom_val = datos.get(clave_geom)
        if geom_val is not None and (
            not isinstance(geom_val, dict)
            or geom_val.get('type') not in {'Polygon', 'MultiPolygon'}
            or not _validar_geometria_elemento(geom_val)
        ):
            return jsonify({'status': 'error', 'message': 'La geometría de la comunidad no es válida.'}), 400
        mapa.poligonal_comunidad = (
            db.func.ST_SetSRID(db.func.ST_Force2D(ST_GeomFromGeoJSON(json.dumps(geom_val))), 4326)
            if geom_val else None
        )

    # Guarda únicamente las coordenadas del encuadre
    if 'limites_layout' in datos:
        mapa.limites_layout = datos['limites_layout']
    if 'limites_imagen' in datos:
        mapa.limites_imagen = datos['limites_imagen']

    BitacoraService.registrar(
        'geomatica', mapa.id_mapa_riesgo, 'Modificar', 'Actualizado',
        current_user.nombre_usuario, 'Mapa de riesgo actualizado'
    )
    db.session.commit()
    mensaje = f'Se actualizaron los límites del mapa de riesgo #{mapa_id}.'
    ServicioNotificacion.notificar_por_permiso('gestionar_geomatica', mensaje, emisor_id=current_user.id_usuario)
    ServicioNotificacion.crear_aviso(id_usuario=current_user.id_usuario, mensaje=mensaje, categoria='Mapas')
    return jsonify({'status': 'success', 'message': 'Límites del mapa actualizados correctamente.'}), 200
@login_required
def eliminar_mapa(mapa_id):
    verificar_permiso_dinamico('eliminar_mapas_riesgo')
    """ Elimina el mapa base, sus polígonos asociados y limpia los archivos físicos """
    mapa = MapaRiesgo.query.get(mapa_id)
    if not mapa:
        return jsonify({'status': 'error', 'message': 'Operación rechazada: El mapa no existe.'}), 404
    
    try:
        ruta_kml_rollback = mapa.ruta_kml
        ruta_img_rollback = mapa.ruta_imagen_mapa

        BitacoraService.registrar(
            'geomatica', mapa.id_mapa_riesgo, 'Eliminar', None,
            current_user.nombre_usuario, 'Mapa de riesgo eliminado'
        )
        db.session.delete(mapa)
        db.session.commit()
        mensaje = f'Se eliminó el mapa de riesgo #{mapa_id}.'
        ServicioNotificacion.notificar_por_permiso('gestionar_geomatica', mensaje, emisor_id=current_user.id_usuario)
        ServicioNotificacion.crear_aviso(id_usuario=current_user.id_usuario, mensaje=mensaje, categoria='Mapas')

        # VALIDACIÓN: Se agregó manejo de errores al intentar borrar archivos del SO
        if ruta_kml_rollback:
            _, path_kml = _resolver_archivo_mapa(ruta_kml_rollback)
            if path_kml and os.path.exists(path_kml):
                try: os.remove(path_kml)
                except OSError: pass
                
        if ruta_img_rollback:
            _, path_img = _resolver_archivo_mapa(ruta_img_rollback)
            if path_img and os.path.exists(path_img):
                try: os.remove(path_img)
                except OSError: pass

        return jsonify({'status': 'success', 'message': 'Transacción de mapa cancelada/eliminada con éxito.'}), 200
    except IntegrityError:
        db.session.rollback()
        return jsonify({'status': 'error', 'message': 'Dependencias en la base de datos impiden la cancelación.'}), 500
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Error eliminando mapa de riesgo.')
        return jsonify({'status': 'error', 'message': 'Ocurrió un error inesperado al eliminar.'}), 500

@login_required
def obtener_todos_mapas():
    verificar_permiso_dinamico('ver_mapas_riesgo')
    """ Obtiene la lista de mapas aplicando los filtros de ubicación """
    estado_id = request.args.get('estado', type=int)
    municipio_id = request.args.get('municipio', type=int)
    parroquia_id = request.args.get('parroquia', type=int)
    comunidad_id = request.args.get('comunidad', type=int)

    # El JOIN compuesto aquí está excelente y maneja perfecto la validación espacial-relacional
    query = db.session.query(MapaRiesgo, Actividad, ComunidadActiva).join(
        Actividad, (MapaRiesgo.id_actividad == Actividad.id_actividad) & 
                   (MapaRiesgo.tipo_actividad == Actividad.tipo_actividad)
    ).join(
        ComunidadActiva, Actividad.id_comunidad == ComunidadActiva.id_comunidad
    ).join(
        ParroquiaActiva, ComunidadActiva.id_parroquia == ParroquiaActiva.id_parroquia
    ).join(
        MunicipioActivo, ParroquiaActiva.id_municipio == MunicipioActivo.id_municipio
    )

    if comunidad_id:
        query = query.filter(ComunidadActiva.id_comunidad == comunidad_id)
    elif parroquia_id:
        query = query.filter(ParroquiaActiva.id_parroquia == parroquia_id)
    elif municipio_id:
        query = query.filter(MunicipioActivo.id_municipio == municipio_id)
    elif estado_id:
        query = query.filter(MunicipioActivo.id_estado == estado_id)

    resultados = query.order_by(MapaRiesgo.fecha_creacion.desc()).all()
    
    mapas_json = []
    for mapa, _, comunidad in resultados:
        mapas_json.append({
            'id': mapa.id_mapa_riesgo,
            'nombre': mapa.nombre,
            'descripcion': mapa.descripcion,
            'comunidad': comunidad.nombre_comunidad,
            'fecha_creacion': mapa.fecha_creacion.isoformat() if mapa.fecha_creacion else None,
            'tipo_archivo': 'KML' if mapa.ruta_kml else ('Imagen' if mapa.ruta_imagen_mapa else 'Digitalizado')
        })

    return jsonify(mapas_json), 200

@login_required
def crear_simbologia():
    verificar_permiso_dinamico('registrar_simbologia')
    try:
        datos_str = request.form.get('datos')
        if not datos_str:
            return jsonify({'status': 'error', 'message': 'Petición inválida o formulario vacío.'}), 400

        datos = json.loads(datos_str)
        categoria = str(datos.get('categoria', '')).strip()
        nombre_elemento = str(datos.get('nombre_elemento', '')).strip()
        tipo_geometria = str(datos.get('tipo_geometria', 'Point')).strip()

        if not categoria or not nombre_elemento:
            return jsonify({'status': 'error', 'message': 'La categoría y el nombre son obligatorios.'}), 400
        
        estilo_defecto = datos.get('estilo_defecto', {})
        if not isinstance(estilo_defecto, dict):
            return jsonify({'status': 'error', 'message': 'El estilo del símbolo no es válido.'}), 400
        archivo = request.files.get('icono')

        if archivo and archivo.filename != '':
            error_archivo = _validar_archivo_icono(archivo)
            if error_archivo:
                return jsonify({'status': 'error', 'message': error_archivo}), 400

            extension = secure_filename(archivo.filename).rsplit('.', 1)[1].lower()
            filename_unico = _nombre_archivo_unico(extension)
            upload_folder = os.path.join(current_app.root_path, 'static', 'uploads', 'simbologia')
            os.makedirs(upload_folder, exist_ok=True)
            
            archivo.save(os.path.join(upload_folder, filename_unico))
            estilo_defecto['iconUrl'] = f'/static/uploads/simbologia/{filename_unico}'

        nuevo_simbolo = Simbologia(
            categoria=categoria,
            nombre_elemento=nombre_elemento,
            tipo_geometria=tipo_geometria,
            estilo_defecto=estilo_defecto
        )
        db.session.add(nuevo_simbolo)
        db.session.flush()
        BitacoraService.registrar(
            'geomatica', nuevo_simbolo.id_simbologia, 'Crear', 'Registrado',
            current_user.nombre_usuario, 'Símbolo cartográfico creado'
        )
        if archivo and archivo.filename:
            BitacoraService.registrar(
                'geomatica', nuevo_simbolo.id_simbologia, 'CargarArchivo', None,
                current_user.nombre_usuario, 'Icono de simbología cargado'
            )
        db.session.commit()
        mensaje = f'Se creó la simbología "{nuevo_simbolo.nombre_elemento}".'
        ServicioNotificacion.notificar_por_permiso('gestionar_geomatica', mensaje, emisor_id=current_user.id_usuario)
        ServicioNotificacion.crear_aviso(id_usuario=current_user.id_usuario, mensaje=mensaje, categoria='Mapas')
        
        return jsonify({'status': 'success', 'message': 'Símbolo creado con éxito'}), 201

    except Exception:
        db.session.rollback()
        current_app.logger.exception('Error creando simbología de mapa.')
        return jsonify({'status': 'error', 'message': 'No se pudo crear el símbolo.'}), 500

@login_required
def actualizar_simbologia(id_simbologia):
    verificar_permiso_dinamico('editar_simbologia')
    try:
        simbolo = Simbologia.query.get(id_simbologia)
        if not simbolo:
            return jsonify({'status': 'error', 'message': 'El símbolo no existe.'}), 404

        datos_str = request.form.get('datos')
        if not datos_str:
            return jsonify({'status': 'error', 'message': 'Datos inválidos.'}), 400

        datos = json.loads(datos_str)
        
        nueva_cat = datos.get('categoria')
        if nueva_cat: simbolo.categoria = str(nueva_cat).strip()
        
        nuevo_nom = datos.get('nombre_elemento')
        if nuevo_nom: simbolo.nombre_elemento = str(nuevo_nom).strip()[:100]
        
        nueva_geom = datos.get('tipo_geometria')
        if nueva_geom: simbolo.tipo_geometria = str(nueva_geom).strip()
        
        estilo_defecto = datos.get('estilo_defecto', {})
        if not isinstance(estilo_defecto, dict):
            return jsonify({'status': 'error', 'message': 'El estilo del símbolo no es válido.'}), 400
        archivo = request.files.get('icono')
        archivo_cargado = False

        if archivo and archivo.filename != '':
            error_archivo = _validar_archivo_icono(archivo)
            if error_archivo:
                return jsonify({'status': 'error', 'message': error_archivo}), 400

            extension = secure_filename(archivo.filename).rsplit('.', 1)[1].lower()
            filename_unico = _nombre_archivo_unico(extension)
            upload_folder = os.path.join(current_app.root_path, 'static', 'uploads', 'simbologia')
            os.makedirs(upload_folder, exist_ok=True)
            
            estilo_viejo = simbolo.estilo_defecto
            if isinstance(estilo_viejo, dict) and estilo_viejo.get('iconUrl'):
                ruta_vieja = os.path.join(current_app.root_path, estilo_viejo['iconUrl'].lstrip('/'))
                if os.path.exists(ruta_vieja):
                    try:
                        os.remove(ruta_vieja)
                    except OSError:
                        pass

            archivo.save(os.path.join(upload_folder, filename_unico))
            estilo_defecto['iconUrl'] = f'/static/uploads/simbologia/{filename_unico}'
            archivo_cargado = True

        simbolo.estilo_defecto = estilo_defecto
        BitacoraService.registrar(
            'geomatica', simbolo.id_simbologia, 'Modificar', 'Actualizado',
            current_user.nombre_usuario, 'Símbolo cartográfico actualizado'
        )
        if archivo_cargado:
            BitacoraService.registrar(
                'geomatica', simbolo.id_simbologia, 'CargarArchivo', None,
                current_user.nombre_usuario, 'Icono de simbología reemplazado'
            )
        db.session.commit()
        mensaje = f'Se actualizó la simbología "{simbolo.nombre_elemento}".'
        ServicioNotificacion.notificar_por_permiso('gestionar_geomatica', mensaje, emisor_id=current_user.id_usuario)
        ServicioNotificacion.crear_aviso(id_usuario=current_user.id_usuario, mensaje=mensaje, categoria='Mapas')
        return jsonify({'status': 'success', 'message': 'Símbolo actualizado correctamente'}), 200

    except Exception:
        db.session.rollback()
        current_app.logger.exception('Error actualizando simbología de mapa.')
        return jsonify({'status': 'error', 'message': 'No se pudo actualizar el símbolo.'}), 500

@login_required
def eliminar_simbologia(id_simbologia):
    verificar_permiso_dinamico('eliminar_simbologia')
    """Elimina el símbolo y destruye el archivo físico asociado"""
    simbolo = Simbologia.query.get(id_simbologia)
    if not simbolo:
        return jsonify({'status': 'error', 'message': 'Símbolo no encontrado'}), 404

    try:
        nombre_eliminado = simbolo.nombre_elemento
        ruta_icono = simbolo.estilo_defecto.get('iconUrl') if isinstance(simbolo.estilo_defecto, dict) else None

        BitacoraService.registrar(
            'geomatica', simbolo.id_simbologia, 'Eliminar', None,
            current_user.nombre_usuario, 'Símbolo cartográfico eliminado'
        )
        db.session.delete(simbolo)
        db.session.commit()
        mensaje = f'Se eliminó la simbología "{nombre_eliminado}".'
        ServicioNotificacion.notificar_por_permiso('gestionar_geomatica', mensaje, emisor_id=current_user.id_usuario)
        ServicioNotificacion.crear_aviso(id_usuario=current_user.id_usuario, mensaje=mensaje, categoria='Mapas')

        if ruta_icono:
            path_fisico = os.path.join(current_app.root_path, ruta_icono.lstrip('/'))
            if os.path.exists(path_fisico):
                try: os.remove(path_fisico)
                except OSError: pass

        return jsonify({'status': 'success', 'message': 'Símbolo eliminado por completo'}), 200
    except IntegrityError:
        db.session.rollback()
        return jsonify({'status': 'error', 'message': 'No se puede eliminar porque está en uso en algún mapa.'}), 409
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Error eliminando simbología de mapa.')
        return jsonify({'status': 'error', 'message': 'No se pudo eliminar el símbolo.'}), 500

@login_required
def listar_simbologia():
    verificar_permiso_dinamico('ver_simbologia')
    """Obtiene el catálogo permitiendo filtros"""
    try:
        categoria_filtro = request.args.get('categoria', '').strip()
        query = Simbologia.query
        
        if categoria_filtro:
            query = query.filter(Simbologia.categoria == categoria_filtro)
            
        simbolos = query.order_by(Simbologia.categoria, Simbologia.nombre_elemento).all()
        
        resultados = [{
            'id_simbologia': s.id_simbologia,
            'categoria': s.categoria,
            'nombre_elemento': s.nombre_elemento,
            'tipo_geometria': s.tipo_geometria,
            'estilo_defecto': s.estilo_defecto
        } for s in simbolos]
        
        return jsonify(resultados), 200
    except Exception:
        current_app.logger.exception('Error consultando catálogo de simbología.')
        return jsonify({'status': 'error', 'message': 'Error al consultar el catálogo.'}), 500

@login_required
def obtener_simbologia(id_simbologia):
    verificar_permiso_dinamico('ver_simbologia')
    simbolo = Simbologia.query.get(id_simbologia)
    if not simbolo:
        return jsonify({'status': 'error', 'message': 'Símbolo no encontrado'}), 404

    return jsonify({
        'id_simbologia': simbolo.id_simbologia,
        'categoria': simbolo.categoria,
        'nombre_elemento': simbolo.nombre_elemento,
        'tipo_geometria': simbolo.tipo_geometria,
        'estilo_defecto': simbolo.estilo_defecto
    }), 200
@login_required
def actualizar_elemento(id_elemento):
    verificar_permiso_dinamico('editar_elementos_mapa')
    try:
        elemento = ElementosMapaRiesgo.query.get_or_404(id_elemento)
        datos = request.get_json(silent=True)
        if not isinstance(datos, dict) or not datos:
            return jsonify({'status': 'error', 'message': 'La solicitud debe contener cambios válidos.'}), 400
        
        cambios_realizados = False

        if 'id_simbologia' in datos:
            valor_id_simbologia = datos['id_simbologia']
            if isinstance(valor_id_simbologia, bool):
                return jsonify({'status': 'error', 'message': 'La simbología seleccionada no es válida.'}), 400
            try:
                id_simbologia = int(valor_id_simbologia)
            except (TypeError, ValueError):
                return jsonify({'status': 'error', 'message': 'La simbología seleccionada no es válida.'}), 400
            simbolo = Simbologia.query.get(id_simbologia)
            if id_simbologia <= 0 or not simbolo:
                return jsonify({'status': 'error', 'message': 'La simbología seleccionada no existe.'}), 400
        else:
            simbolo = None

        if 'geometria' in datos and not _validar_geometria_elemento(datos['geometria']):
            return jsonify({'status': 'error', 'message': 'La geometría del elemento no es válida.'}), 400

        estilo_personalizado = datos.get('estilo_personalizado', datos.get('estiloCustom'))
        if estilo_personalizado is not None and not isinstance(estilo_personalizado, dict):
            return jsonify({'status': 'error', 'message': 'El estilo del elemento no es válido.'}), 400

        if 'descripcion' in datos and datos['descripcion'] is not None and not isinstance(datos['descripcion'], str):
            return jsonify({'status': 'error', 'message': 'La descripción no es válida.'}), 400
        if 'nombre_propio' in datos and datos['nombre_propio'] is not None and not isinstance(datos['nombre_propio'], str):
            return jsonify({'status': 'error', 'message': 'El nombre del elemento no es válido.'}), 400

        if 'geometria' in datos or simbolo is not None:
            if simbolo is None:
                simbolo = Simbologia.query.get(elemento.id_simbologia)
            tipo_geometria = datos['geometria']['type'] if 'geometria' in datos else None
            if not simbolo or (
                tipo_geometria and not _simbologia_compatible(tipo_geometria, simbolo.tipo_geometria)
            ):
                return jsonify({'status': 'error', 'message': 'La simbología no corresponde a la geometría.'}), 400

        if 'id_simbologia' in datos:
            elemento.id_simbologia = id_simbologia
            cambios_realizados = True
        
        if 'geometria' in datos:
            geojson_geom = json.dumps(datos.get('geometria'))
            elemento.geom = db.func.ST_SetSRID(db.func.ST_GeomFromGeoJSON(geojson_geom), 4326)
            cambios_realizados = True
            
        if 'estilo_personalizado' in datos or 'estiloCustom' in datos:
            elemento.estilo_personalizado = estilo_personalizado
            cambios_realizados = True
            
        if 'descripcion' in datos:
            valor_descripcion = datos.get('descripcion')
            elemento.descripcion_especifica = valor_descripcion[:1000] if valor_descripcion else valor_descripcion
            cambios_realizados = True

        if 'nombre_propio' in datos:
            valor_nombre = datos.get('nombre_propio')
            elemento.nombre_propio = valor_nombre[:150] if valor_nombre else valor_nombre
            cambios_realizados = True
            
        if cambios_realizados:
            BitacoraService.registrar(
                'geomatica', elemento.id_elemento, 'Modificar', 'Actualizado',
                current_user.nombre_usuario, 'Elemento geográfico actualizado'
            )
            db.session.commit()
            mensaje = f'Se actualizó el elemento geográfico #{id_elemento}.'
            ServicioNotificacion.notificar_por_permiso('gestionar_geomatica', mensaje, emisor_id=current_user.id_usuario)
            ServicioNotificacion.crear_aviso(id_usuario=current_user.id_usuario, mensaje=mensaje, categoria='Mapas')
            return jsonify({'status': 'success', 'message': 'Elemento actualizado correctamente'}), 200
        else:
            return jsonify({'status': 'error', 'message': 'No se proporcionaron datos para actualizar'}), 400

    except Exception:
        db.session.rollback()
        current_app.logger.exception('Error actualizando elemento del mapa de riesgo.')
        return jsonify({'status': 'error', 'message': 'No se pudo actualizar el elemento.'}), 500
@login_required
def eliminar_elemento(id_elemento):
    verificar_permiso_dinamico('eliminar_elementos_mapa')
    try:
        elemento = ElementosMapaRiesgo.query.get_or_404(id_elemento)
        BitacoraService.registrar(
            'geomatica', elemento.id_elemento, 'Eliminar', None,
            current_user.nombre_usuario, 'Elemento geográfico eliminado'
        )
        db.session.delete(elemento)
        db.session.commit()
        mensaje = f'Se eliminó el elemento geográfico #{id_elemento}.'
        ServicioNotificacion.notificar_por_permiso('gestionar_geomatica', mensaje, emisor_id=current_user.id_usuario)
        ServicioNotificacion.crear_aviso(id_usuario=current_user.id_usuario, mensaje=mensaje, categoria='Mapas')
        return jsonify({'status': 'success', 'message': 'Elemento eliminado correctamente'})
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Error eliminando elemento del mapa de riesgo.')
        return jsonify({'status': 'error', 'message': 'No se pudo eliminar el elemento.'}), 500