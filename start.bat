@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在启动 机维智链 MaintGraph AI（知识服务 + 前端）...
".venv\Scripts\python.exe" -X utf8 "deploy\scripts\dev_servers.py" start
if errorlevel 1 (
  echo.
  echo 启动失败，请查看 logs\api.log 或 logs\web.log
  pause
  exit /b 1
)
start "" "http://127.0.0.1:5173"
echo.
pause
