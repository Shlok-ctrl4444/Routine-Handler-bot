@echo off
title Assistant trial - close this window to stop
cd /d "%~dp0"
.venv\Scripts\python trial\server.py
pause
