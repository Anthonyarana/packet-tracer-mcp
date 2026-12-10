@echo off
setlocal
cd /d "%~dp0"
echo === Instalando MCP de Packet Tracer ===
python -m venv .venv || (echo No se encontro Python. Instalalo desde python.org y marca "Add to PATH". & pause & exit /b 1)
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\pip.exe" install -e .
echo.
echo === Listo. Agrega esto a claude_desktop_config.json (Claude Desktop ^> Configuracion ^> Desarrollador) ===
set "PY=%cd%\.venv\Scripts\python.exe"
set "PY=%PY:\=\\%"
echo {
echo   "mcpServers": {
echo     "packet-tracer": {
echo       "command": "%PY%",
echo       "args": ["-m", "pt_mcp"]
echo     }
echo   }
echo }
echo.
pause
