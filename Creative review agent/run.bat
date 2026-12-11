@echo off
cd /d "%~dp0"
python -c "import fastapi, uvicorn, fitz, yaml, dotenv, multipart, httpx, PIL" 2>nul || python -m pip install -r requirements.txt || goto :fail
if not exist "web\dist\index.html" (
  pushd web
  call npm install || goto :fail
  call npm run build || goto :fail
  popd
)
echo Creative Review Agent is starting at http://127.0.0.1:8000
start "" /min cmd /c "timeout /t 3 >nul & start http://127.0.0.1:8000"
python server.py
goto :eof
:fail
echo Setup failed. Read the message above.
pause
