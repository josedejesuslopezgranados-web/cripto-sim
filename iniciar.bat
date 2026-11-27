@echo off
REM Lanzador para Windows. Crea un entorno virtual la primera vez e inicia el dashboard.
cd /d "%~dp0"
set "PYEXE="
if exist "%USERPROFILE%\anaconda3\python.exe" set "PYEXE=%USERPROFILE%\anaconda3\python.exe"
if not defined PYEXE (where py >nul 2>nul && set "PYEXE=py -3")
if not defined PYEXE (where python >nul 2>nul && set "PYEXE=python")
if not defined PYEXE (
  echo No se encontro Python 3.11+. Instala Python desde python.org o Anaconda.
  pause
  exit /b 1
)
if not exist .venv\Scripts\python.exe (
  echo Creando entorno virtual con %PYEXE% ...
  %PYEXE% -m venv .venv
  if errorlevel 1 ( echo No se pudo crear el entorno virtual. & pause & exit /b 1 )
  .venv\Scripts\python -m pip install --upgrade pip
)
REM Instala o actualiza dependencias en cada arranque (rapido si ya estan instaladas)
.venv\Scripts\python -m pip install -q -r requirements.txt
if errorlevel 1 ( echo Aviso: no se pudieron instalar o actualizar dependencias. Se intentara iniciar igual. )
.venv\Scripts\python -m app %*
pause
