import csv
from datetime import datetime
from io import StringIO

from flask import Response


def parse_periodo(desde, hasta):
    try:
        fecha_desde = datetime.strptime(desde, '%Y-%m-%d').date() if desde else None
        fecha_hasta = datetime.strptime(hasta, '%Y-%m-%d').date() if hasta else None
    except ValueError as error:
        raise ValueError('Las fechas deben tener el formato AAAA-MM-DD.') from error

    if fecha_desde and fecha_hasta and fecha_desde > fecha_hasta:
        raise ValueError('La fecha inicial no puede ser posterior a la fecha final.')

    return fecha_desde, fecha_hasta


def crear_distribucion(titulo, filas):
    datos = [
        {
            'etiqueta': str(etiqueta or 'Sin clasificar'),
            'cantidad': int(cantidad or 0),
            'detalle': detalle or '',
        }
        for etiqueta, cantidad, detalle in filas
    ]
    maximo = max((fila['cantidad'] for fila in datos), default=0)

    for fila in datos:
        fila['porcentaje'] = round(fila['cantidad'] * 100 / maximo) if maximo else 0

    return {'titulo': titulo, 'filas': datos}


def filas_csv_estadisticas(metricas, distribuciones):
    filas = [
        ('Resumen', metrica['etiqueta'], metrica['cantidad'], metrica.get('detalle', ''))
        for metrica in metricas
    ]
    for distribucion in distribuciones:
        filas.extend(
            (
                distribucion['titulo'],
                fila['etiqueta'],
                fila['cantidad'],
                fila['detalle'],
            )
            for fila in distribucion['filas']
        )
    return filas


def respuesta_csv(nombre_archivo, encabezados, filas):
    """Construye una descarga CSV UTF-8 compatible con Excel."""
    salida = StringIO()
    salida.write('\ufeff')
    escritor = csv.writer(salida)
    escritor.writerow(encabezados)
    escritor.writerows(filas)
    return Response(
        salida.getvalue(),
        mimetype='text/csv; charset=utf-8',
        headers={
            'Content-Disposition': f'attachment; filename={nombre_archivo}',
        },
    )
