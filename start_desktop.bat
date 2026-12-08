@echo off
title J.A.R.V.I.S NEO 2
cd /d "%~dp0"
if not exist config.json copy config.example.json config.json >nul
python -c "import fastapi, uvicorn, websockets" 2>nul
if errorlevel 1 (
  echo Premiere installation des dependances, une minute...
  python -m pip install -r requirements.txt
)
python desktop.py
if errorlevel 1 pause
