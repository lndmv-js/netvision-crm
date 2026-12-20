#!/usr/bin/env bash
# Первая установка на PythonAnywhere. Запускать в Bash-консоли PythonAnywhere
# из корня склонированного репозитория:
#     bash deploy/pythonanywhere/setup.sh <домен>
# <домен> — адрес сайта: ИМЯ.pythonanywhere.com или ИМЯ.eu.pythonanywhere.com
# Повторный запуск безопасен: .env и данные не перезаписываются.
set -euo pipefail

HOST="${1:?Укажите домен, например: bash deploy/pythonanywhere/setup.sh ${USER}.eu.pythonanywhere.com}"
PY="${PYTHON:-python3.10}"
REPO_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
BACKEND="$REPO_DIR/backend"
WSGI_FILE="/var/www/${HOST//./_}_wsgi.py"

cd "$BACKEND"

echo "==> Виртуальное окружение ($PY)"
[ -d .venv ] || "$PY" -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt

echo "==> Файл .env"
if [ -f .env ]; then
  echo "    уже есть, не трогаю"
else
  SECRET=$(.venv/bin/python -c "import secrets; print(secrets.token_urlsafe(50))")
  cat > .env <<ENV
DJANGO_SECRET_KEY=$SECRET
DJANGO_DEBUG=0
DJANGO_ALLOWED_HOSTS=$HOST
DJANGO_CSRF_TRUSTED_ORIGINS=https://$HOST
ENV
  chmod 600 .env
  echo "    создан (секретный ключ сгенерирован)"
fi

echo "==> Миграции, статика, стартовый каталог"
.venv/bin/python manage.py migrate --noinput
.venv/bin/python manage.py collectstatic --noinput -v 0
.venv/bin/python manage.py seed_initial --sample
.venv/bin/python manage.py check --deploy --fail-level ERROR

echo "==> WSGI-файл"
if [ -f "$WSGI_FILE" ]; then
  cat > "$WSGI_FILE" <<WSGI
# Сгенерировано deploy/pythonanywhere/setup.sh
import os
import sys

path = "$BACKEND"
if path not in sys.path:
    sys.path.insert(0, path)
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"

from django.core.wsgi import get_wsgi_application  # noqa: E402

application = get_wsgi_application()
WSGI
  touch "$WSGI_FILE"
  echo "    записан: $WSGI_FILE"
else
  echo "    НЕ НАЙДЕН $WSGI_FILE — сначала создайте веб-приложение на вкладке Web (Manual configuration),"
  echo "    затем запустите этот скрипт ещё раз."
fi

cat <<NEXT

Готово. Осталось на вкладке Web:
  Virtualenv:      $BACKEND/.venv
  Static files:    /static/  ->  $BACKEND/staticfiles
                   /media/   ->  $BACKEND/media
  Force HTTPS:     включить
Затем кнопка Reload и создание администратора:
  cd $BACKEND && .venv/bin/python manage.py createsuperuser
Сайт: https://$HOST/admin/
NEXT
