import csv
import io
from datetime import datetime
from io import StringIO
from xml.sax.saxutils import escape

from flask import Response
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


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


def respuesta_pdf_tabla(
    nombre_archivo,
    titulo,
    encabezados,
    filas,
    anchos_columnas=None,
    usuario='',
    subtitulo_extra='',
    color_acento='#16a34a',
):
    """Genera un reporte PDF institucional en formato tabla horizontal."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(letter),
        rightMargin=24,
        leftMargin=24,
        topMargin=24,
        bottomMargin=24,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        'OnccTitle',
        parent=styles['Heading1'],
        fontSize=15,
        textColor=colors.HexColor(color_acento),
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        'OnccSubtitle',
        parent=styles['Normal'],
        fontSize=8.5,
        textColor=colors.HexColor('#4b5563'),
        spaceAfter=10,
    )
    header_style = ParagraphStyle(
        'OnccHeaderCell',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=8,
        textColor=colors.whitesmoke,
    )
    body_style = ParagraphStyle(
        'OnccBodyCell',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=7.5,
        textColor=colors.HexColor('#1f2937'),
    )

    elementos = [Paragraph(escape(str(titulo)), title_style)]
    meta = f"Generado por: {usuario or 'Sistema ONCC'} | Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M')} | Registros: {len(filas)}"
    if subtitulo_extra:
        meta = f"{meta} | {subtitulo_extra}"
    elementos.append(Paragraph(escape(meta), subtitle_style))

    datos_tabla = [[Paragraph(escape(str(h)), header_style) for h in encabezados]]
    if filas:
        for fila in filas:
            datos_tabla.append([Paragraph(escape(str(c if c is not None else '')), body_style) for c in fila])
    else:
        datos_tabla.append(
            [Paragraph('No se encontraron registros con los filtros aplicados.', body_style)]
            + [Paragraph('', body_style) for _ in range(len(encabezados) - 1)]
        )

    tabla = Table(datos_tabla, colWidths=anchos_columnas, repeatRows=1)
    estilos_tabla = [
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor(color_acento)),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, 0), 6),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 6),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#e5e7eb')),
        ('TOPPADDING', (0, 1), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 1), (-1, -1), 4),
    ]
    for idx in range(1, len(datos_tabla)):
        bg = '#ffffff' if idx % 2 == 1 else '#f9fafb'
        estilos_tabla.append(('BACKGROUND', (0, idx), (-1, idx), colors.HexColor(bg)))
    if not filas and len(encabezados) > 1:
        estilos_tabla.append(('SPAN', (0, 1), (-1, 1)))

    tabla.setStyle(TableStyle(estilos_tabla))
    elementos.append(tabla)
    elementos.append(Spacer(1, 8))

    doc.build(elementos)
    buffer.seek(0)
    return Response(
        buffer,
        mimetype='application/pdf',
        headers={'Content-Disposition': f'inline; filename={nombre_archivo}'},
    )
