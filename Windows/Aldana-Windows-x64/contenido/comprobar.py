from pathlib import Path
import sys
import tempfile
sys.path.insert(0, str(Path(__file__).resolve().parent / 'app'))
import tkinter
import aldana
from openpyxl import Workbook, load_workbook
from procesador import cargar_criterios, cargar_criterios_direccion, formula_cantidad_horas
assert cargar_criterios() and cargar_criterios_direccion(), 'Faltan las tablas de criterios'
assert 'Y16' in formula_cantidad_horas('Y16', 'AA16')
with tempfile.TemporaryDirectory() as carpeta:
    ruta = Path(carpeta) / 'prueba.xlsx'
    libro = Workbook()
    libro.active['A1'] = 'Aldana'
    libro.save(ruta)
    leido = load_workbook(ruta)
    assert leido.active['A1'].value == 'Aldana'
    leido.close()
raiz = tkinter.Tk()
raiz.withdraw()
raiz.update_idletasks()
raiz.destroy()
print('Componentes de Aldana verificados')
