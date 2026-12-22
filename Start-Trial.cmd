@echo off
title Assistant trial - close this window to stop
cd /d "%~dp0"
if not exist frontend\dist\index.html (
  cd frontend
  call npm ci && call npm run build
  cd ..
)
set ASSISTANT_PORT=8770
.venv\Scripts\python -m backend.main --voice
pause
