@echo off
REM Instala Ollama (LLM local del agente Cripto-Sim) desde el sitio oficial y descarga el modelo llama3.2:3b.
REM 1) Descarga OllamaSetup.exe de https://ollama.com  2) verifica la firma digital  3) instala para este usuario
REM 4) descarga el modelo. No pide claves ni cuentas.
setlocal
set "SETUP=%TEMP%\OllamaSetup.exe"
echo ============================================================
echo  1/4  Descargando OllamaSetup.exe desde https://ollama.com ...
echo ============================================================
powershell -NoProfile -Command "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest -Uri 'https://ollama.com/download/OllamaSetup.exe' -OutFile $env:TEMP\OllamaSetup.exe"
if not exist "%SETUP%" ( echo No se pudo descargar. Revisa tu internet. & pause & exit /b 1 )
echo  2/4  Verificando la firma digital del instalador...
powershell -NoProfile -Command "$s=Get-AuthenticodeSignature $env:TEMP\OllamaSetup.exe; Write-Host ('Firma: ' + $s.Status + ' / ' + $s.SignerCertificate.Subject); if ($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notmatch 'Ollama') { exit 1 }"
if errorlevel 1 ( echo La firma no es valida: NO se instala. & pause & exit /b 1 )
echo  3/4  Instalando Ollama (para este usuario)...
"%SETUP%" /VERYSILENT /NORESTART /SUPPRESSMSGBOXES
timeout /t 15 /nobreak >nul
set "OLLAMA_EXE=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
if not exist "%OLLAMA_EXE%" ( echo No se encontro ollama.exe tras instalar. & pause & exit /b 1 )
echo  4/4  Descargando el modelo llama3.2:3b (unos 2 GB, puede tardar)...
start "" "%LOCALAPPDATA%\Programs\Ollama\ollama app.exe"
timeout /t 10 /nobreak >nul
"%OLLAMA_EXE%" pull llama3.2:3b
"%OLLAMA_EXE%" list
echo.
echo Listo: el agente de Cripto-Sim detecta Ollama solo. Puedes cerrar esta ventana.
pause
