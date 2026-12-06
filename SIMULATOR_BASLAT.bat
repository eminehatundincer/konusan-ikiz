@echo off
chcp 65001 >nul
echo [1/2] Ditto baslatiliyor (Docker Desktop acik olmali)...
cd /d "%USERPROFILE%\Desktop\ditto\deployment\docker"
docker compose up -d
if errorlevel 1 (
  echo.
  echo HATA: Docker Desktop acik mi? Acip sol altta "Engine running" yazisini bekle, sonra tekrar dene.
  pause
  exit /b 1
)
echo Ditto hazirlaniyor, 20 saniye bekleniyor...
timeout /t 20 /nobreak >nul
echo [2/2] Simulator baslatiliyor. Durdurmak icin Ctrl+C.
cd /d "%~dp0"
".venv\Scripts\python.exe" simulator.py
pause
