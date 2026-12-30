@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -c "import app_server"
if errorlevel 1 (
  echo 请先安装 Python 3.10 或更高版本，并在本目录运行 python -m pip install -r requirements.txt
  pause
  exit /b 1
)
for %%P in (8766 8767 8768 8769) do (
  python -c "import urllib.request as u,json;d=json.load(u.urlopen('http://127.0.0.1:%%P/health',timeout=1));assert d.get('app')=='ReviseDesk' and d.get('folders')" 2>nul
  if not errorlevel 1 (
    start "" "http://127.0.0.1:%%P/"
    exit /b 0
  )
)
for %%P in (8766 8767 8768 8769) do (
  python -c "import socket;s=socket.socket();s.bind(('127.0.0.1',%%P));s.close()" 2>nul
  if not errorlevel 1 (
    python app_server.py --host 127.0.0.1 --port %%P --open-browser
    if errorlevel 1 pause
    exit /b
  )
)
echo 本机端口已占用，请关闭旧服务后重试。
pause
