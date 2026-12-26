#!/bin/bash
# Запуск «Снабженца» на Mac: двойной щелчок. Остановить — закрыть окно терминала.
cd "$(dirname "$0")" || exit 1
if ! command -v python3 >/dev/null; then
  echo "Нужен Python 3: скачайте с https://www.python.org/downloads/ и запустите снова."; read -r; exit 1
fi
[ -d .venv ] || python3 -m venv .venv || { echo "Не удалось создать .venv"; read -r; exit 1; }
.venv/bin/pip install -q -r requirements.txt || { echo "Не удалось поставить зависимости"; read -r; exit 1; }
mkdir -p data
if [ ! -f .env ]; then
  cp .env.example .env
  KEY=$(python3 -c "import secrets; print(secrets.token_urlsafe(48))")
  sed -i '' "s|^SECRET_KEY=$|SECRET_KEY=$KEY|; s|^BASE_URL=.*|BASE_URL=http://localhost:8000|" .env
  echo "Создан файл .env. Впишите в него ключи (OPENAI_API_KEY и др.) и запустите снова."
  open -e .env; read -r; exit 0
fi
(sleep 3; open http://localhost:8000) &
echo "Приложение: http://localhost:8000  (с телефона в той же Wi-Fi: http://$(ipconfig getifaddr en0 2>/dev/null):8000)"
caffeinate -i .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
