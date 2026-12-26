@echo off
chcp 65001 >nul
rem Запуск «Снабженца» на Windows: двойной щелчок. Остановить — закрыть окно.
cd /d "%~dp0"
where python >nul 2>nul || (echo Нужен Python 3: https://www.python.org/downloads/ ^(отметьте "Add python.exe to PATH"^) & pause & exit /b 1)
if not exist .venv (python -m venv .venv || (echo Не удалось создать .venv & pause & exit /b 1))
.venv\Scripts\pip install -q -r requirements.txt || (echo Не удалось поставить зависимости & pause & exit /b 1)
if not exist data mkdir data
if not exist .env (
  copy .env.example .env >nul
  .venv\Scripts\python -c "import re,secrets;p='.env';s=open(p,encoding='utf-8').read();s=re.sub(r'(?m)^SECRET_KEY=$','SECRET_KEY='+secrets.token_urlsafe(48),s);s=re.sub(r'(?m)^BASE_URL=.*$','BASE_URL=http://localhost:8000',s);open(p,'w',encoding='utf-8').write(s)"
  echo Создан файл .env. Впишите в него ключи ^(OPENAI_API_KEY и др.^) и запустите снова.
  notepad .env
  exit /b 0
)
start "" http://localhost:8000
echo Приложение: http://localhost:8000
.venv\Scripts\uvicorn app.main:app --host 0.0.0.0 --port 8000
pause
