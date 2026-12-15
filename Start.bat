@echo off
setlocal
cd /d "%~dp0"
set "ENV_DIR=%~dp0runtime\conda_env"
set "PATH=%ENV_DIR%;%ENV_DIR%\Library\bin;%ENV_DIR%\Scripts;%PATH%"
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONUTF8=1"
if not exist "%ENV_DIR%\pythonw.exe" (
    echo Missing runtime\conda_env. Extract the full package first.
    goto fail
)
"%ENV_DIR%\python.exe" -c "import importlib.util as u;assert all(u.find_spec(x) for x in ('qfluentwidgets','qframelesswindow','PySide6','psutil'))" >nul 2>&1 || (
    "%ENV_DIR%\python.exe" -m pip install -r requirements.txt || goto fail
)
start "" "%ENV_DIR%\pythonw.exe" "%~dp0main.py"
if errorlevel 1 goto fail
exit /b
:fail
if not "%~1"=="--launcher" pause
exit /b 1
