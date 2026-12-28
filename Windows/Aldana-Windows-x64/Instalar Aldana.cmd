@echo off
setlocal
if not exist "%~dp0contenido\runtime\python.exe" (
 echo Falta el motor incluido. Extraiga o copie la carpeta completa.
 pause
 exit /b 1
)
"%~dp0contenido\runtime\python.exe" -I -B "%~dp0contenido\instalar.py"
if errorlevel 1 (
 echo No se pudo iniciar el instalador. Requiere Windows 10/11 x64.
 pause
)
