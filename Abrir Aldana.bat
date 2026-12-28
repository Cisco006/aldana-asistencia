@echo off
if exist "%LOCALAPPDATA%\Programs\Aldana\Iniciar Aldana.cmd" (
 call "%LOCALAPPDATA%\Programs\Aldana\Iniciar Aldana.cmd"
) else (
 call "%~dp0Windows\Aldana-Windows-x64\Instalar Aldana.cmd"
)
