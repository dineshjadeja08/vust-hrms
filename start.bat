@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe py -3 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt || goto fail
python manage.py migrate || goto fail
if not exist .demo-created (
  choice /M "Create fictional demo accounts on an empty installation"
  if not errorlevel 2 python manage.py demo
  echo initialized > .demo-created
)
echo Open http://127.0.0.1:8000/
python manage.py runserver --noreload --settings=veluno.local
:fail
pause
