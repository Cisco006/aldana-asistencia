"""Inicio aislado: usa exclusivamente el motor incluido con Aldana."""
from pathlib import Path
import sys
import tkinter as tk
from tkinter import messagebox
try:
    sys.path.insert(0, str(Path(__file__).resolve().parent / 'app'))
    from aldana import Aplicacion
    Aplicacion().mainloop()
except Exception as error:
    raiz = tk.Tk()
    raiz.withdraw()
    messagebox.showerror('Aldana', f'No se pudo iniciar Aldana.\n\n{error}', parent=raiz)
    raiz.destroy()
