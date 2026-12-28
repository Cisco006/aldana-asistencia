"""Transformaciones del reporte de asistencia."""
from copy import copy
from pathlib import Path
import csv
from collections import Counter
from datetime import time, timedelta
from decimal import Decimal
import re
import struct
import zlib
import os
import tempfile
import warnings
import unicodedata
import xml.etree.ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo
from openpyxl import load_workbook
from openpyxl.worksheet.table import TableColumn
from openpyxl.worksheet.filters import AutoFilter
from openpyxl.worksheet.views import Selection
from openpyxl.workbook.properties import CalcProperties
from openpyxl.utils import get_column_letter, range_boundaries

ENCABEZADO_DIRECCION = "Dirección General"

def conservar_pies_impresion(origen, destino):
    """Preserva el XML de encabezados/pies que openpyxl no interpreta."""
    patron = rb"<headerFooter\b[^>]*(?:/>|>.*?</headerFooter>)"
    with ZipFile(origen) as fuente:
        originales = {}
        for nombre in fuente.namelist():
            if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", nombre):
                encontrado = re.search(patron, fuente.read(nombre), re.DOTALL)
                if encontrado:
                    originales[nombre] = encontrado.group(0)
    if not originales:
        return
    descriptor, reparado = tempfile.mkstemp(suffix=".xlsx", dir=Path(destino).parent)
    os.close(descriptor)
    try:
        with ZipFile(destino) as generado, ZipFile(reparado, "w") as salida:
            for info in generado.infolist():
                datos = generado.read(info.filename)
                if info.filename in originales:
                    pie = originales[info.filename]
                    if re.search(patron, datos, re.DOTALL):
                        datos = re.sub(patron, lambda _: pie, datos, count=1, flags=re.DOTALL)
                    else:
                        # Orden OOXML: headerFooter va después de pageSetup.
                        siguiente = re.search(rb"<(?:rowBreaks|colBreaks|customProperties|cellWatches|ignoredErrors|smartTags|drawing|legacyDrawing|legacyDrawingHF|picture|oleObjects|controls|webPublishItems|tableParts|extLst)\b|</worksheet>", datos)
                        if siguiente is None:
                            raise ValueError("No se pudo conservar el pie de impresión original.")
                        datos = datos[:siguiente.start()] + pie + datos[siguiente.start():]
                salida.writestr(info, datos)
        os.replace(reparado, destino)
    finally:
        Path(reparado).unlink(missing_ok=True)

_RELACION_DOCPROPS = re.compile(
    rb'<Relationship\b[^>]*\bTarget="(?:/|\.\./)*docProps/[^"]*"[^>]*/>')
_TIPO_DOCPROPS = re.compile(
    rb'<Override\b[^>]*\bPartName="/docProps/[^"]*"[^>]*/>')


def exif_solo_orientacion(datos):
    """Conserva orientación visual; elimina los demás campos EXIF reconocibles."""
    if datos[:2] not in (b"II", b"MM") or len(datos) < 8:
        return datos
    orden = "<" if datos[:2] == b"II" else ">"
    try:
        if struct.unpack_from(orden + "H", datos, 2)[0] != 42:
            return datos
        inicio = struct.unpack_from(orden + "I", datos, 4)[0]
        cantidad = struct.unpack_from(orden + "H", datos, inicio)[0]
        orientacion = 1
        for indice in range(cantidad):
            posicion = inicio + 2 + indice * 12
            etiqueta, tipo, n = struct.unpack_from(orden + "HHI", datos, posicion)
            if etiqueta == 274 and tipo == 3 and n == 1:
                orientacion = struct.unpack_from(orden + "H", datos, posicion + 8)[0]
        if orientacion == 1:
            return b""
        if not 1 <= orientacion <= 8:
            return datos
        return b"II" + struct.pack("<HIHHHIHH", 42, 8, 1, 274, 3, 1, orientacion, 0) + struct.pack("<I", 0)
    except (struct.error, ValueError):
        # Formatos desconocidos se conservan antes que arriesgar su visualización.
        return datos


def limpiar_metadatos_imagen(datos):
    """Quita EXIF/IPTC/comentarios sin recomprimir ni cambiar los píxeles."""
    if datos.startswith(b"\x89PNG\r\n\x1a\n"):
        partes, posicion = [datos[:8]], 8
        while posicion + 12 <= len(datos):
            longitud = int.from_bytes(datos[posicion:posicion + 4], "big")
            fin = posicion + longitud + 12
            if fin > len(datos):
                return datos
            tipo = datos[posicion + 4:posicion + 8]
            if tipo == b"eXIf":
                exif = exif_solo_orientacion(datos[posicion + 8:fin - 4])
                if exif:
                    contenido = tipo + exif
                    partes.append(struct.pack(">I", len(exif)) + contenido + struct.pack(">I", zlib.crc32(contenido)))
            elif tipo not in (b"tEXt", b"zTXt", b"iTXt", b"tIME"):
                partes.append(datos[posicion:fin])
            posicion = fin
            if tipo == b"IEND":
                return b"".join(partes)
        return datos
    if datos.startswith(b"\xff\xd8"):
        partes, posicion = [datos[:2]], 2
        while posicion < len(datos):
            inicio = posicion
            if datos[posicion] != 255:
                return datos
            while posicion < len(datos) and datos[posicion] == 255:
                posicion += 1
            if posicion >= len(datos):
                return datos
            marcador = datos[posicion]
            posicion += 1
            if marcador in (0xDA, 0xD9):
                return b"".join(partes) + datos[inicio:]
            if marcador == 0x01 or 0xD0 <= marcador <= 0xD7:
                partes.append(datos[inicio:posicion])
                continue
            if posicion + 2 > len(datos):
                return datos
            longitud = int.from_bytes(datos[posicion:posicion + 2], "big")
            fin = posicion + longitud
            if longitud < 2 or fin > len(datos):
                return datos
            if marcador == 0xE1 and datos[posicion + 2:posicion + 8] == b"Exif\x00\x00":
                exif = exif_solo_orientacion(datos[posicion + 8:fin])
                if exif:
                    contenido = b"Exif\x00\x00" + exif
                    partes.append(b"\xff\xe1" + struct.pack(">H", len(contenido) + 2) + contenido)
            elif marcador not in (0xE1, 0xED, 0xFE):
                partes.append(datos[inicio:fin])
            posicion = fin
        return datos
    return datos

def quitar_metadatos_xlsx(ruta):
    """Limpia propiedades personales; conserva contenido y estructura funcional."""
    ruta = Path(ruta)
    descriptor, limpio = tempfile.mkstemp(suffix=".xlsx", dir=ruta.parent)
    os.close(descriptor)
    try:
        with ZipFile(ruta) as origen, ZipFile(limpio, "w", compression=ZIP_DEFLATED) as destino:
            for original in origen.infolist():
                nombre = original.filename
                if nombre == "docProps" or nombre.startswith("docProps/"):
                    continue
                datos = origen.read(original)
                if nombre.endswith(".rels"):
                    raiz = ET.fromstring(datos)
                    for elemento in list(raiz):
                        tipo = elemento.attrib.get("Type", "")
                        destino_rel = elemento.attrib.get("Target", "").lstrip("./")
                        if destino_rel.startswith("docProps/") or tipo.endswith(("/metadata/core-properties", "/extended-properties", "/custom-properties")):
                            raiz.remove(elemento)
                    datos = ET.tostring(raiz, encoding="utf-8", xml_declaration=True)
                elif nombre == "[Content_Types].xml":
                    raiz = ET.fromstring(datos)
                    for elemento in list(raiz):
                        if elemento.attrib.get("PartName", "").startswith("/docProps/"):
                            raiz.remove(elemento)
                    datos = ET.tostring(raiz, encoding="utf-8", xml_declaration=True)
                elif nombre.startswith("xl/comments/") and nombre.endswith(".xml"):
                    raiz = ET.fromstring(datos)
                    for indice, autor in enumerate(raiz.findall(".//{*}author"), 1):
                        autor.text = f"Autor {indice}"
                    datos = ET.tostring(raiz, encoding="utf-8", xml_declaration=True)
                elif nombre.startswith("xl/persons/") and nombre.endswith(".xml"):
                    raiz = ET.fromstring(datos)
                    for indice, persona in enumerate(raiz.findall(".//{*}person"), 1):
                        for atributo in ("displayName", "userId", "providerId"):
                            if atributo in persona.attrib:
                                persona.set(atributo, f"Autor {indice}" if atributo == "displayName" else "anonymous")
                    datos = ET.tostring(raiz, encoding="utf-8", xml_declaration=True)
                elif nombre.startswith("xl/media/"):
                    datos = limpiar_metadatos_imagen(datos)
                info = ZipInfo(nombre, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = ZIP_DEFLATED
                info.create_system = 0
                info.external_attr = 0
                destino.writestr(info, datos)
        os.replace(limpio, ruta)
    finally:
        Path(limpio).unlink(missing_ok=True)


def formula_cantidad_horas(ingreso, salida):
    """Horas entre marcaciones reales; admite medianoche, blancos y tiempos Excel."""
    inicio = f'IF(ISNUMBER({ingreso}),{ingreso},TIMEVALUE({ingreso}))'
    fin = f'IF(ISNUMBER({salida}),{salida},TIMEVALUE({salida}))'
    horas = f'ROUND(MOD({fin}-{inicio},1)*86400,0)/3600'
    return f'=IFERROR(IF(OR(TRIM({ingreso}&"")="",TRIM({salida}&"")=""),"",IF({horas}<1,"",{horas})),"")'

def agregar_cantidad_horas(hoja, tabla, fila_encabezado, ultima):
    """Añade AI desde ingreso y salida reales, localizados por encabezado."""
    columnas = {}
    for titulo in ("hora ingreso (r)", "hora salida (r)"):
        coincidencias = [c.column for c in hoja[fila_encabezado] if normalizar(c.value) == titulo]
        if len(coincidencias) != 1:
            raise ValueError(f"No se encontró una única columna {titulo}.")
        columnas[titulo] = get_column_letter(coincidencias[0])
    if any(hoja.cell(fila, 35).value is not None for fila in range(1, hoja.max_row + 1)):
        raise ValueError("AI ya contiene datos; no se sobrescribió esa columna.")
    for fila in range(fila_encabezado, ultima + 1):
        celda = hoja.cell(fila, 35)
        celda._style = copy(hoja.cell(fila, 34)._style)
        if fila == fila_encabezado:
            celda.value = "cantidad de horas"
        else:
            ingreso = f'{columnas["hora ingreso (r)"]}{fila}'
            salida = f'{columnas["hora salida (r)"]}{fila}'
            celda.value = formula_cantidad_horas(ingreso, salida)
            celda.number_format = "0.00"
    tabla.tableColumns.append(TableColumn(id=len(tabla.tableColumns) + 1, name="cantidad de horas"))
    tabla.ref = f"B{fila_encabezado}:AI{ultima}"
    if tabla.autoFilter is not None:
        tabla.autoFilter.ref = tabla.ref
    if hoja.auto_filter.ref:
        hoja.auto_filter.ref = tabla.ref
    hoja.column_dimensions["AI"].width = 20
    hoja.print_area = f"A1:AI{hoja.max_row}"
    hoja.parent.calculation = CalcProperties(calcMode="auto", fullCalcOnLoad=True, forceFullCalc=True)

def segundos_trabajados(valor):
    """Lee duración HH:MM[:SS], hora Excel o fracción numérica de día."""
    if valor is None or (isinstance(valor, str) and valor.strip() in ("", ":")):
        return None
    if isinstance(valor, timedelta):
        segundos = Decimal(str(valor.total_seconds()))
    elif isinstance(valor, time):
        segundos = Decimal(valor.hour * 3600 + valor.minute * 60 + valor.second) + Decimal(valor.microsecond) / 1000000
    elif isinstance(valor, (int, float)) and not isinstance(valor, bool):
        # Excel almacena duraciones numéricas como fracciones de día.
        segundos = (Decimal(str(valor)) * 86400).quantize(Decimal("0.000001"))
    elif isinstance(valor, str):
        coincidencia = re.fullmatch(r"(\d+):([0-5]\d)(?::([0-5]\d))?", valor.strip())
        if not coincidencia:
            raise ValueError(f"Formato de horas no reconocido: {valor!r}")
        horas, minutos, segundos_texto = coincidencia.groups()
        segundos = Decimal(int(horas) * 3600 + int(minutos) * 60 + int(segundos_texto or 0))
    else:
        raise ValueError(f"Formato de horas no reconocido: {valor!r}")
    if not segundos.is_finite() or segundos < 0:
        raise ValueError(f"Duración no válida: {valor!r}")
    return segundos

def clasificar_incidencia(incidencia, segundos, convocado=None):
    if segundos == 0:
        return "Posible Ausente Injustificado"
    if segundos is None:
        if normalizar(convocado) == "si":
            return "Posible Ausente Injustificado"
        if normalizar(convocado) == "no":
            return "Ausente por HO"
        return None
    if segundos >= 7 * 3600:
        return "Presente"
    if incidencia is not None and str(incidencia).strip():
        return "con incidencia"
    return "Presente - No completa jornada"

def clave_codigo(valor):
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return str(valor).strip().upper()

def cargar_criterios():
    ruta = Path(__file__).resolve().parent / "criterios_incidencia.csv"
    criterios = {}
    with ruta.open(encoding="utf-8-sig", newline="") as archivo:
        lector = csv.DictReader(archivo, delimiter=";")
        if lector.fieldnames != ["incidencia_original", "criterio_unificado"]:
            raise ValueError("La tabla de criterios debe tener las columnas incidencia_original y criterio_unificado.")
        for fila in lector:
            codigo = clave_codigo(fila["incidencia_original"])
            descripcion = (fila["criterio_unificado"] or "").strip()
            if not codigo or not descripcion or codigo in criterios:
                raise ValueError("La tabla de criterios contiene un código duplicado o un campo vacío.")
            criterios[codigo] = descripcion
    if not criterios:
        raise ValueError("La tabla de criterios está vacía.")
    return criterios

def normalizar(valor):
    texto = unicodedata.normalize("NFKD", str(valor or ""))
    return " ".join("".join(c for c in texto if not unicodedata.combining(c)).casefold().split())

def cargar_criterios_direccion():
    ruta = Path(__file__).resolve().parent / "criterios_direccion_general.csv"
    criterios = {}
    with ruta.open(encoding="utf-8-sig", newline="") as archivo:
        lector = csv.DictReader(archivo, delimiter=";")
        if lector.fieldnames != ["direccion_general", "reparticion"]:
            raise ValueError("La tabla de Dirección General debe tener las columnas direccion_general y reparticion.")
        for fila in lector:
            direccion = (fila["direccion_general"] or "").strip()
            reparticion = (fila["reparticion"] or "").strip()
            clave = normalizar(reparticion)
            if not clave or not direccion:
                raise ValueError("La tabla de Dirección General contiene un campo vacío.")
            if clave in criterios and normalizar(criterios[clave]) != normalizar(direccion):
                raise ValueError(f"La repartición '{reparticion}' tiene más de una Dirección General: revisa la tabla de criterios.")
            criterios[clave] = direccion
    if not criterios:
        raise ValueError("La tabla de Dirección General está vacía.")
    return criterios

def criterios_por_descripcion(criterios):
    resultado = {}
    # Las dos descripciones repetidas se unifican en el código base.
    alias = {"PFRP": "FRP", "PFRA": "FRA"}
    for codigo, descripcion in criterios.items():
        clave = normalizar(descripcion)
        canonico = alias.get(codigo, codigo)
        if clave in resultado and resultado[clave] != canonico:
            raise ValueError(f"La descripción '{descripcion}' tiene más de un código: revisa la tabla de criterios.")
        resultado[clave] = canonico
    return resultado

def buscar_criterio(criterios, descripcion):
    clave = normalizar(descripcion)
    if not clave:
        return None
    if clave in criterios:
        return criterios[clave]
    # Algunos reportes traen un carácter corrupto (?) en lugar de una letra acentuada.
    if "?" in clave or "\ufffd" in clave:
        partes = [re.escape(p) for p in re.split(r"[?\ufffd]", clave)]
        patron = re.compile("^" + ".".join(partes) + "$")
        coincidencias = {codigo for texto, codigo in criterios.items() if patron.match(texto)}
        if len(coincidencias) == 1:
            return coincidencias.pop()
        if len(coincidencias) > 1:
            raise ValueError(f"La descripción '{str(descripcion).strip()}' coincide con más de un código: "
                             "revisa la tabla de criterios.")
    return None

def detectar_encabezado(hoja):
    esperados = {2: "Unidad Organizativa", 3: "Repartición", 4: "Id RH",
                 7: "Nombre y apellido", 16: "Fecha", 32: "Estado"}
    candidatos = [fila[0].row for fila in hoja.iter_rows(min_col=1, max_col=32)
                  if all(normalizar(fila[col - 1].value) == normalizar(texto)
                         for col, texto in esperados.items())]
    if len(candidatos) != 1:
        raise ValueError("No se pudo identificar un único encabezado del cuadro grande. No se eliminaron filas. Puede ser un archivo ya procesado.")
    return candidatos[0]

def procesar_archivo(entrada, carpeta, encabezado=ENCABEZADO_DIRECCION):
    entrada, carpeta = Path(entrada).resolve(), Path(carpeta).expanduser().resolve()
    encabezado = encabezado.strip() or ENCABEZADO_DIRECCION
    if normalizar(encabezado) == "pendiente":
        encabezado = ENCABEZADO_DIRECCION
    if entrada.suffix.lower() != ".xlsx":
        raise ValueError("Selecciona un archivo .xlsx.")
    criterios = criterios_por_descripcion(cargar_criterios())
    direcciones = cargar_criterios_direccion()
    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        libro = load_workbook(entrada)
    mensajes = [str(a.message) for a in avisos if "Cannot parse header or footer" not in str(a.message)]
    try:
        if "Asistencia biometrico" not in libro.sheetnames:
            raise ValueError("Falta la hoja Asistencia biometrico.")
        hoja = libro["Asistencia biometrico"]
        fila_encabezado = detectar_encabezado(hoja)
        tablas = list(hoja.tables.values())
        if len(tablas) != 1:
            raise ValueError("Se esperaba una única tabla de datos en la hoja.")
        tabla = tablas[0]
        primera_col, primera_fila, ultima_col, ultima = range_boundaries(tabla.ref)
        if (primera_col, primera_fila, ultima_col) != (2, fila_encabezado, 32):
            raise ValueError("La tabla de Excel no coincide con el encabezado detectado entre B y AF.")
        if ultima <= fila_encabezado:
            raise ValueError("La tabla no contiene registros.")
        if normalizar(encabezado) in {normalizar(c.value) for c in hoja[fila_encabezado] if c.value is not None}:
            raise ValueError("El nuevo encabezado no puede repetir otro encabezado.")
        if normalizar(encabezado) in ("incidencia2", "cantidad de horas"):
            raise ValueError("El encabezado de Dirección General no puede repetir incidencia2 ni cantidad de horas.")
        incidencias = [c.column for c in hoja[fila_encabezado] if normalizar(c.value) == "incidencia"]
        if len(incidencias) != 1:
            raise ValueError("No se encontró una única columna Incidencia.")
        estados_incidencia = [c.column for c in hoja[fila_encabezado] if normalizar(c.value) == "estado incidencia"]
        if len(estados_incidencia) != 1:
            raise ValueError("No se encontró una única columna Estado Incidencia.")
        columnas_horas = [c.column for c in hoja[fila_encabezado] if normalizar(c.value) == "cant horas (r)"]
        if len(columnas_horas) != 1:
            raise ValueError("No se encontró una única columna Cant Horas (R).")
        columnas_convocado = [c.column for c in hoja[fila_encabezado] if normalizar(c.value) == "convocado"]
        if len(columnas_convocado) != 1:
            raise ValueError("No se encontró una única columna Convocado.")
        if any(c.data_type == "f" for fila in hoja for c in fila):
            raise ValueError("Esta versión admite reportes sin fórmulas, como el original. Este archivo requiere adaptar el proceso.")
        columnas = [(k, copy(d)) for k, d in hoja.column_dimensions.items()]
        combinadas = list(hoja.merged_cells.ranges)
        for rango in combinadas:
            hoja.unmerge_cells(str(rango))
        # Conservar todas las filas superiores. Solo completar la tabla.
        # Paso 1: insertar la nueva columna C y completar la Dirección General según la Repartición.
        hoja.insert_cols(3)
        sin_direccion = Counter()
        for fila in range(fila_encabezado, ultima + 1):
            celda = hoja.cell(fila, 3)
            celda._style = copy(hoja.cell(fila, 4)._style)
            if fila == fila_encabezado:
                celda.value = encabezado
                continue
            reparticion = hoja.cell(fila, 4).value
            direccion = direcciones.get(normalizar(reparticion))
            if direccion is not None:
                celda.value = direccion
            else:
                celda.value = None
                texto = str(reparticion).strip() if reparticion is not None else ""
                sin_direccion[texto or "(vacía)"] += 1
        if sin_direccion:
            mensajes.append("Reparticiones sin equivalencia para la columna Dirección General; quedó vacía: " +
                            ", ".join(f"{r} ({n})" for r, n in sorted(sin_direccion.items())))
        hoja.column_dimensions.clear()
        for clave, dimension in columnas:
            dimension.reindex()
            if dimension.min >= 3:
                dimension.min += 1
                dimension.max += 1
                clave = get_column_letter(dimension.min)
                dimension.index = clave
            elif dimension.max >= 3:
                dimension.max += 1
            hoja.column_dimensions[clave] = dimension
        hoja.column_dimensions["C"].width = 58
        for rango in combinadas:
            hoja.merge_cells(start_row=rango.min_row, end_row=rango.max_row,
                             start_column=rango.min_col + (rango.min_col >= 3),
                             end_column=rango.max_col + (rango.max_col >= 3))
        # Paso 2: localizar Incidencia por su nombre e insertar incidencia2.
        posicion = next(c.column for c in hoja[fila_encabezado] if normalizar(c.value) == "incidencia")
        combinadas_actuales = list(hoja.merged_cells.ranges)
        for rango in combinadas_actuales:
            hoja.unmerge_cells(str(rango))
        hoja.insert_cols(posicion)
        dimensiones = [(k, copy(d)) for k, d in hoja.column_dimensions.items()]
        hoja.column_dimensions.clear()
        for clave, dimension in dimensiones:
            dimension.reindex()
            if dimension.min >= posicion:
                dimension.min += 1
                dimension.max += 1
                clave = get_column_letter(dimension.min)
                dimension.index = clave
            elif dimension.max >= posicion:
                dimension.max += 1
            hoja.column_dimensions[clave] = dimension
        for rango in combinadas_actuales:
            hoja.merge_cells(start_row=rango.min_row, end_row=rango.max_row,
                             start_column=rango.min_col + (rango.min_col >= posicion),
                             end_column=rango.max_col + (rango.max_col >= posicion))
        for fila in range(fila_encabezado, ultima + 1):
            hoja.cell(fila, posicion)._style = copy(hoja.cell(fila, posicion + 1)._style)
        hoja.cell(fila_encabezado, posicion, "incidencia2")
        hoja.column_dimensions[get_column_letter(posicion)].width = 24
        # Leer Estado Incidencia y escribir el código en Incidencia.
        columna_estado = next(c.column for c in hoja[fila_encabezado] if normalizar(c.value) == "estado incidencia")
        desconocidos = Counter()
        for fila in range(fila_encabezado + 1, ultima + 1):
            celda = hoja.cell(fila, posicion + 1)
            descripcion = hoja.cell(fila, columna_estado).value
            codigo = buscar_criterio(criterios, descripcion)
            if codigo is not None:
                celda.value = codigo
            elif normalizar(descripcion):
                desconocidos[str(descripcion).strip()] += 1
        if desconocidos:
            mensajes.append("Descripciones de Estado Incidencia sin equivalencia; se conservó el valor de Incidencia: " +
                            ", ".join(f"{c} ({n})" for c, n in sorted(desconocidos.items())))
        # Paso 3: clasificar cada registro usando su duración literal, sin promediar.
        columna_horas = next(c.column for c in hoja[fila_encabezado] if normalizar(c.value) == "cant horas (r)")
        columna_convocado = next(c.column for c in hoja[fila_encabezado] if normalizar(c.value) == "convocado")
        convocados_invalidos = Counter()
        horas_invalidas = Counter()
        for fila in range(fila_encabezado + 1, ultima + 1):
            valor_horas = hoja.cell(fila, columna_horas).value
            try:
                segundos = segundos_trabajados(valor_horas)
            except (ValueError, ArithmeticError):
                horas_invalidas[str(valor_horas)] += 1
                continue
            convocado = hoja.cell(fila, columna_convocado).value
            clasificacion = clasificar_incidencia(hoja.cell(fila, posicion + 1).value, segundos, convocado)
            hoja.cell(fila, posicion).value = clasificacion
            if clasificacion is None:
                convocados_invalidos[str(convocado)] += 1
        hoja.column_dimensions[get_column_letter(posicion)].width = 34
        if convocados_invalidos:
            mensajes.append("incidencia2 sin clasificar: faltan horas y Convocado no indica Sí/No: " +
                            ", ".join(f"{v!r} ({n})" for v, n in sorted(convocados_invalidos.items())))
        if horas_invalidas:
            mensajes.append("incidencia2 sin clasificar por horas no válidas: " +
                            ", ".join(f"{v!r} ({n})" for v, n in sorted(horas_invalidas.items())))
        tabla.ref = f"B{fila_encabezado}:AH{ultima}"
        tabla.tableColumns.insert(1, TableColumn(id=0, name=encabezado))
        tabla.tableColumns.insert(posicion - 2, TableColumn(id=0, name="incidencia2"))
        for indice, columna in enumerate(tabla.tableColumns, 1):
            columna.id = indice
        if tabla.autoFilter is not None:
            tabla.autoFilter = AutoFilter(ref=tabla.ref)
        if hoja.auto_filter.ref:
            hoja.auto_filter = AutoFilter(ref=tabla.ref)
        primera_fila_datos = fila_encabezado + 1
        hoja.freeze_panes = f"D{primera_fila_datos}"
        # No heredar el desplazamiento de apertura del reporte original.
        hoja.sheet_view.topLeftCell = "A1"
        hoja.sheet_view.pane.topLeftCell = f"D{primera_fila_datos}"
        hoja.sheet_view.pane.activePane = "bottomRight"
        hoja.sheet_view.selection = [
            Selection(pane="topRight", activeCell=f"D{fila_encabezado}", sqref=f"D{fila_encabezado}"),
            Selection(pane="bottomLeft", activeCell=f"B{primera_fila_datos}", sqref=f"B{primera_fila_datos}"),
            Selection(pane="bottomRight", activeCell=f"D{primera_fila_datos}", sqref=f"D{primera_fila_datos}"),
        ]
        libro.active = libro.index(hoja)
        hoja.print_area = f"A1:AH{hoja.max_row}"
        # Último paso: cantidad de horas desde las marcaciones reales.
        agregar_cantidad_horas(hoja, tabla, fila_encabezado, ultima)
        carpeta.mkdir(parents=True, exist_ok=True)
        salida = carpeta / f"{entrada.stem}_procesado.xlsx"
        numero = 2
        while True:
            try:
                with salida.open("xb"):
                    pass
                break
            except FileExistsError:
                salida = carpeta / f"{entrada.stem}_procesado_{numero}.xlsx"
                numero += 1
        temporal = None
        try:
            descriptor, temporal = tempfile.mkstemp(suffix=".xlsx", dir=carpeta)
            os.close(descriptor)
            libro.save(temporal)
            conservar_pies_impresion(entrada, temporal)
            quitar_metadatos_xlsx(temporal)
            os.replace(temporal, salida)
        except Exception:
            salida.unlink(missing_ok=True)
            raise
        finally:
            if temporal:
                Path(temporal).unlink(missing_ok=True)
        return salida, ultima - fila_encabezado, list(dict.fromkeys(mensajes))
    finally:
        libro.close()
