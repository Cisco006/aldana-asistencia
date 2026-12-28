# Aldana — procesamiento de reportes de asistencia

> **Uso restringido — todos los derechos reservados.** © 2026 Cisco006. Este repositorio se publica únicamente a modo de exhibición. No se concede licencia ni autorización para usar, copiar, modificar, distribuir ni instalar el código, los archivos o el instalador, salvo autorización expresa del titular.

Aplicación de escritorio (Python + tkinter) para procesar reportes `.xlsx` de asistencia biométrica. Genera un libro nuevo por cada archivo con:

- **Dirección General** completada según la Repartición, usando `criterios_direccion_general.csv`.
- **Incidencia** unificada a partir de Estado Incidencia, usando `criterios_incidencia.csv`.
- **incidencia2** clasificada según horas, incidencia y Convocado.
- **cantidad de horas** calculada entre Hora Ingreso y Hora Salida.
- Limpieza de propiedades del documento y metadatos de imágenes en los resultados.

La guía completa de uso, reglas y detalles está en [LEEME.md](LEEME.md). La guía de ejecución desde el código está en [GUIA_PYTHON.md](GUIA_PYTHON.md) y el resumen de pasos en [pasos.md](pasos.md).

## Inicio rápido

- **Windows 10/11 x64:** copiar la carpeta `Windows/Aldana-Windows-x64` a la PC, ejecutar `Instalar Aldana.cmd` y pulsar **Instalar Aldana**. Incluye Python, Tk y openpyxl; no requiere conexión ni permisos de administrador.
- **macOS / Linux:** `python3 -m pip install -r requirements.txt` y luego `python3 aldana.py` (en macOS también `Abrir Aldana.command` o `Iniciar Aldana.app`).

## Contenido del repositorio

- `aldana.py` y `procesador.py`: interfaz y lógica de procesamiento.
- `criterios_direccion_general.csv` y `criterios_incidencia.csv`: tablas de equivalencias.
- `Windows/`: paquete instalable para Windows x64 con su runtime incluido.
- Documentación y lanzadores.

El repositorio no incluye reportes de asistencia, resultados generados ni datos personales: las únicas tablas de datos son los archivos de criterios.
