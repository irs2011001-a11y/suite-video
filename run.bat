@echo off
rem Modo desarrollo: crea el entorno si falta y arranca la suite con consola visible.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Creando entorno Python...
  python -m venv .venv
  .venv\Scripts\python -m pip install -r requirements.txt
)
set SUITE_AUTOEXIT=0
start "" http://127.0.0.1:8765
.venv\Scripts\python -m uvicorn core.server:app --host 127.0.0.1 --port 8765 --reload
