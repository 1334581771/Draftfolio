@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Starting Draftfolio Word/WPS MCP Server on http://127.0.0.1:8790/mcp ...
echo (For live Microsoft Word / WPS control, make sure pywin32 is installed: pip install pywin32)
python word_mcp_server.py --port 8790
pause
