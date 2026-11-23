@echo off
setlocal
cd /d "%~dp0"

set "PYTHON=python"
where py >nul 2>&1
if not errorlevel 1 (
    py -3.11 --version >nul 2>&1
    if not errorlevel 1 set "PYTHON=py -3.11"
)

if "%PYTHON%"=="python" (
    where python >nul 2>&1
    if errorlevel 1 (
        echo Error: instala Python 3.11 o superior y vuelve a ejecutar este archivo.
        pause
        exit /b 1
    )
    python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
    if errorlevel 1 (
        echo Error: se requiere Python 3.11 o superior.
        pause
        exit /b 1
    )
)

if not exist ".venv\Scripts\python.exe" (
    echo Creando entorno virtual...
    %PYTHON% -m venv .venv
    if errorlevel 1 (
        echo Error: no se pudo crear el entorno virtual.
        pause
        exit /b 1
    )
)

echo Instalando o verificando dependencias...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo Error: no se pudieron instalar las dependencias.
    pause
    exit /b 1
)

if not exist ".env" (
    if exist ".env.example" (
        copy ".env.example" ".env" >nul
        if errorlevel 1 (
            echo Error: no se pudo crear .env desde .env.example.
            pause
            exit /b 1
        )
        echo Se creo .env desde la plantilla. Configura tus credenciales LLM antes de usar el chat.
    )
)

echo.
echo Iniciando el agente en http://localhost:8000/
echo Documentacion API: http://localhost:8000/docs
echo Para detener el servidor, presiona Ctrl+C.
echo.
".venv\Scripts\python.exe" -m uvicorn main:app --reload --port 8000
if errorlevel 1 (
    echo El servidor termino con un error.
    pause
    exit /b 1
)

endlocal
