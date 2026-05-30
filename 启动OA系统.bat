@echo off
cd /d "%~dp0"
echo Starting OA system...
echo.
echo Open this URL in your browser after startup:
echo http://127.0.0.1:5000
echo.
echo If you want to open it on a phone in the same Wi-Fi, use this computer's LAN IP:
echo http://192.168.1.6:5000
echo.
echo Admin login URL:
echo http://127.0.0.1:5000/admin
echo.
echo Employee page example:
echo http://127.0.0.1:5000/employee/E1001
echo.
echo Do not close this window while using the OA system.
echo.
".venv\Scripts\python.exe" "backend\app.py"
pause
