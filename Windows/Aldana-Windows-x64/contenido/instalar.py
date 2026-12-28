"""Instalador por usuario, sin Internet ni instalación global de Python."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import messagebox, ttk

ID = 'aldana-local-v1'
ORIGEN = Path(__file__).resolve().parent

def verificar(origen):
    registros = json.loads((origen / 'manifest.json').read_text(encoding='utf-8'))
    for relativo, esperado in registros.items():
        archivo = origen / relativo
        if not archivo.is_file() or hashlib.sha256(archivo.read_bytes()).hexdigest() != esperado:
            raise RuntimeError(f'Archivo incompleto o modificado: {relativo}. Volvé a copiar el instalador completo.')

def acceso_directo(destino):
    programa = r'''$ErrorActionPreference='Stop'; $c=[Console]::In.ReadToEnd() | ConvertFrom-Json;
$s=New-Object -ComObject WScript.Shell;
$carpeta=Join-Path ([Environment]::GetFolderPath('Programs')) 'Aldana';
New-Item -ItemType Directory -Force -Path $carpeta | Out-Null;
foreach($ruta in @((Join-Path $carpeta 'Aldana.lnk'),(Join-Path ([Environment]::GetFolderPath('Desktop')) 'Aldana.lnk'))){
$l=$s.CreateShortcut($ruta); $l.TargetPath=$c.exe; $l.Arguments=$c.args; $l.WorkingDirectory=$c.dir; $l.Description='Aldana - Asistencia'; $l.Save(); }'''
    datos = {'exe': str(destino / 'runtime' / 'pythonw.exe'),
             'args': f'-I -B "{destino / "iniciar.py"}"', 'dir': str(destino)}
    subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', programa],
                   input=json.dumps(datos, ensure_ascii=True), text=True, check=True,
                   capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)

def instalar(destino):
    verificar(ORIGEN)
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.exists():
        marcador = destino / 'aldana-install.json'
        if not marcador.is_file() or json.loads(marcador.read_text(encoding='utf-8')).get('id') != ID:
            raise RuntimeError('La carpeta de destino ya existe y no pertenece a este instalador. No se modificó.')
    temporal = Path(tempfile.mkdtemp(prefix='Aldana-nueva-', dir=destino.parent))
    anterior = None
    try:
        for nombre in ('runtime', 'app'):
            shutil.copytree(ORIGEN / nombre, temporal / nombre)
        for nombre in ('iniciar.py', 'comprobar.py'):
            shutil.copy2(ORIGEN / nombre, temporal / nombre)
        # Conservar las tablas editadas en una instalación previa.
        for nombre in ('criterios_incidencia.csv', 'criterios_direccion_general.csv'):
            anterior_csv = destino / 'app' / nombre
            if anterior_csv.is_file():
                shutil.copy2(anterior_csv, temporal / 'app' / nombre)
        (temporal / 'aldana-install.json').write_text(json.dumps({'id': ID}), encoding='utf-8')
        resultado = subprocess.run([str(temporal / 'runtime' / 'python.exe'), '-I', '-B', str(temporal / 'comprobar.py')],
            capture_output=True, text=True, timeout=90, creationflags=subprocess.CREATE_NO_WINDOW)
        if resultado.returncode:
            raise RuntimeError('Falló la comprobación de componentes:\n' + resultado.stderr[-3000:])
        if destino.exists():
            anterior = Path(tempfile.mkdtemp(prefix='Aldana-anterior-', dir=destino.parent))
            anterior.rmdir()
            destino.rename(anterior)
        try:
            temporal.rename(destino)
        except Exception:
            if anterior:
                anterior.rename(destino)
                anterior = None
            raise
        aviso = ''
        try:
            acceso_directo(destino)
        except Exception:
            aviso = '\nNo se pudieron crear los accesos directos. Podés abrir Aldana desde Iniciar Aldana.cmd en la carpeta instalada.'
        (destino / 'Iniciar Aldana.cmd').write_bytes(b'@echo off\r\nstart "Aldana" "%~dp0runtime\\pythonw.exe" -I -B "%~dp0iniciar.py"\r\n')
        if anterior:
            # Conserva la versión anterior para recuperación; nunca borra archivos del usuario.
            aviso += '\nSe conservó una copia de la versión anterior en:\n' + str(anterior)
        return aviso
    finally:
        if temporal.exists():
            shutil.rmtree(temporal, ignore_errors=True)

def main():
    if os.name != 'nt':
        raise SystemExit('Este instalador se ejecuta en Windows x64.')
    destino = Path(os.environ['LOCALAPPDATA']) / 'Programs' / 'Aldana'
    raiz = tk.Tk()
    raiz.title('Instalar Aldana')
    raiz.geometry('560x320')
    raiz.resizable(False, False)
    marco = ttk.Frame(raiz, padding=24)
    marco.pack(fill='both', expand=True)
    ttk.Label(marco, text='Aldana', font=('Segoe UI', 23, 'bold')).pack(anchor='w')
    ttk.Label(marco, text='Instalación para Windows 10/11 de 64 bits.\nIncluye Python y todas las bibliotecas; no necesita Internet.\nCerrá las ventanas de Aldana antes de actualizar.', wraplength=505).pack(anchor='w', pady=12)
    ttk.Label(marco, text='Se instalará en:\n' + str(destino), wraplength=505).pack(anchor='w')
    estado = tk.StringVar(value='Listo para instalar.')
    ttk.Label(marco, textvariable=estado, wraplength=505).pack(anchor='w', pady=12)
    progreso = ttk.Progressbar(marco, mode='indeterminate')
    progreso.pack(fill='x')
    eventos = []
    activo = [False]
    def cerrar():
        if not activo[0]:
            raiz.destroy()
    raiz.protocol('WM_DELETE_WINDOW', cerrar)
    def trabajar():
        try:
            eventos.append(('ok', instalar(destino)))
        except Exception as error:
            eventos.append(('error', str(error)))
    def recibir():
        if not eventos:
            raiz.after(150, recibir)
            return
        tipo, texto = eventos.pop()
        activo[0] = False
        progreso.stop()
        boton.config(state='normal')
        if tipo == 'error':
            estado.set('No se completó la instalación.')
            messagebox.showerror('Instalación de Aldana', texto, parent=raiz)
        else:
            estado.set('Instalación completa.')
            messagebox.showinfo('Aldana instalada', 'Abrí Aldana desde el escritorio o el menú Inicio.' + texto, parent=raiz)
            raiz.destroy()
    def empezar():
        activo[0] = True
        boton.config(state='disabled')
        estado.set('Verificando y copiando los componentes…')
        progreso.start()
        threading.Thread(target=trabajar, daemon=True).start()
        raiz.after(150, recibir)
    boton = ttk.Button(marco, text='Instalar Aldana', command=empezar)
    boton.pack(anchor='e', pady=14)
    raiz.mainloop()

if __name__ == '__main__':
    main()
