@echo off
cd /d "%~dp0"
if not exist "ai_config.bat" (
  echo Copy ai_config.example.bat to ai_config.bat and configure your own API key.
  pause
  exit /b 1
)
call ai_config.bat
where py >nul 2>nul
if %errorlevel%==0 (py -3 app.py) else (python app.py)
pause
