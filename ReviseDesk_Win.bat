@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -c "import app_server"
if errorlevel 1 (
  echo 请先安装 Python 3.10 或更高版本，并在本目录运行 python -m pip install -r requirements.txt
  pause
  exit /b 1
)
set "RD_PORT=8766"
python -c "import urllib.request as u,json;d=json.load(u.urlopen('http://127.0.0.1:8766/health',timeout=1));assert d.get('app')=='ReviseDesk' and not d.get('settings')" 2>nul
if not errorlevel 1 set "RD_PORT=8767"
python -c "import urllib.request as u,json;d=json.load(u.urlopen('http://127.0.0.1:%RD_PORT%/health',timeout=1));assert d.get('app')=='ReviseDesk' and d.get('settings')" 2>nul
if not errorlevel 1 (
  start "" "http://127.0.0.1:%RD_PORT%/"
  exit /b 0
)
python app_server.py --host 127.0.0.1 --port %RD_PORT% --open-browser
if errorlevel 1 pause
