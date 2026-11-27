@echo off
REM Abre Ollama (servidor local en http://127.0.0.1:11434) y descarga el modelo del agente si falta.
set "OLLAMA_DIR=%LOCALAPPDATA%\Programs\Ollama"
if not exist "%OLLAMA_DIR%\ollama.exe" ( echo Ollama no esta instalado: ejecuta instalar_ollama.bat & pause & exit /b 1 )
echo Iniciando Ollama...
start "" "%OLLAMA_DIR%\ollama app.exe"
timeout /t 12 /nobreak >nul
echo Descargando el modelo llama3.2:3b si falta (unos 2 GB)...
"%OLLAMA_DIR%\ollama.exe" pull llama3.2:3b
"%OLLAMA_DIR%\ollama.exe" list
echo.
echo Listo: Ollama queda abierto en segundo plano (icono junto al reloj). Puedes cerrar esta ventana.
pause
