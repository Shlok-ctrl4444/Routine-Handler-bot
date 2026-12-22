@echo off
title Routine assistant - close this window to stop
cd /d "%~dp0"
if not exist frontend\dist\index.html (
  cd frontend
  call npm ci && call npm run build
  cd ..
)
.venv\Scripts\python -m backend.main
pause
