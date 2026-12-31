@echo off
setlocal
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if defined VERSIONRAG_PYTHON set "PY=%VERSIONRAG_PYTHON%"
if not exist "%PY%" (
 echo Python environment missing. Run setup.ps1 or setup.ps1 -OfflineAssets, or set VERSIONRAG_PYTHON.
 exit /b 1
)
set "PYTHONNOUSERSITE=1"
set "PYTHONPATH="
set "PYTHONHOME="
set "OPEN=--open"
if /i "%~1"=="--no-browser" set "OPEN="
"%PY%" -B -X utf8 -m desk43 %OPEN% %*
exit /b %errorlevel%
