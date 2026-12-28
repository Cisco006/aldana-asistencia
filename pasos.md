# Pasos vigentes

Se conservan todas las filas, los cuadros superiores y los encabezados y pies de impresión.

1. Insertar columna C: encabezado Dirección General y completar cada registro con la Dirección General que corresponde a su Repartición según `criterios_direccion_general.csv` (si no está en la tabla, queda vacía y se avisa).
2. Insertar incidencia2 a la izquierda de Incidencia. Unificar Incidencia desde Estado Incidencia usando la tabla CSV.
3. Clasificar incidencia2 según horas, incidencia y Convocado con los textos exactos: `Presente`, `con incidencia`, `Presente - No completa jornada`, `Ausente por HO` y `Posible Ausente Injustificado`. Reglas completas en LEEME.md.
4. Añadir AI: diferencia entre Hora Ingreso (R) y Hora Salida (R), en horas decimales. Contempla cruce de medianoche. Menos de una hora, marcaciones vacías o inválidas: vacío. No cambia las reglas de incidencia2.

Verificaciones: preservación de todas las filas y valores no modificados, 4890 clasificaciones contrastadas con el original y encabezados y tabla coherentes. La aplicación permite guardar cada resultado con «Guardar como…» (de a uno o desde el enlace del propio resultado) o todos los pendientes en una carpeta con «Guardar todos», abre el último resultado guardado mediante su botón correspondiente y cada resultado del registro, esté guardado o pendiente, tiene su enlace `Ver resultado` para abrir su `.xlsx`.
