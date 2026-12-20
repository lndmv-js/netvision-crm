# NETVISION CRM

Внутренняя CRM: каталог и цены, сметы, документы, объекты, финансы. Делаем по модулям.

## Шаг 1 — каталог, сметы, закупки (готово, на ревью)

```
backend/
  config/            настройки Django
  apps/catalog/      категории, ступени наценки, товары, магазины, предложения, история цен
                     pricing.py — расчёт цены клиенту
                     seed_data.py — стартовый каталог из КП июня 2026
  apps/estimates/    сметы и строки сметы (снимок цен), типы систем, команда seed_initial
  apps/purchases/    фактические закупки: магазин, чек, позиции, серийные номера
```

### Правила цены
- База: самое дорогое активное предложение магазинов.
- Процент: ступень категории по закупочной цене (дешевле — больше %), либо своя наценка товара, либо фиксированная цена.
- Округление до 10 сом. Работы: всегда фиксированная цена.
- Строка сметы хранит снимок названия и цен: правки каталога старые сметы не меняют.

### Запуск локально
```powershell
cd backend
.\.venv\Scripts\python manage.py migrate
.\.venv\Scripts\python manage.py seed_initial --sample
.\.venv\Scripts\python manage.py runserver
```
Админка: http://127.0.0.1:8000/admin/ (логин локального админа в `backend/DEV_CREDENTIALS.txt`, файл не коммитится).

Тесты: `.\.venv\Scripts\python manage.py test`

## Демо на PythonAnywhere

Сайт: https://lndmv.pythonanywhere.com/admin/ (бесплатный аккаунт `lndmv`).

- Код: `/home/lndmv/netvision-crm`, секреты: `backend/.env` на сервере (не в git).
- Обновить после `git push` — в Bash-консоли PythonAnywhere:
  `cd ~/netvision-crm && bash deploy/pythonanywhere/update.sh lndmv.pythonanywhere.com`
- Раз в месяц нажимать «Run until 1 month from today» на вкладке Web, иначе сайт отключат.
- `/media/` намеренно не раздаётся: сканы чеков загружаются, но открыть их пока нельзя
  (нужна раздача только для вошедших пользователей — отдельная задача).
