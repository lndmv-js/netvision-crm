#!/usr/bin/env bash
# Обновление после git push. Запускать в Bash-консоли PythonAnywhere из корня репозитория:
#     bash deploy/pythonanywhere/update.sh <домен>
set -euo pipefail

HOST="${1:?Укажите домен, например: bash deploy/pythonanywhere/update.sh ${USER}.eu.pythonanywhere.com}"
REPO_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
WSGI_FILE="/var/www/${HOST//./_}_wsgi.py"

cd "$REPO_DIR"
git pull --ff-only
cd backend
.venv/bin/pip install -q -r requirements.txt
.venv/bin/python manage.py migrate --noinput
.venv/bin/python manage.py collectstatic --noinput -v 0
touch "$WSGI_FILE"   # перезапуск веб-приложения
echo "Обновлено: https://$HOST/admin/"
