# budget-app-api

Бэкенд бюджетного приложения (Flask + Google Sheets). Публичный сайт — в репозитории `budget-app`.

## Деплой на Render

- **Build command:** `pip install -r requirements.txt`
- **Start command:** `gunicorn app:app`
- **Health check path:** `/health`

## kinobot/

Telegram-бот «Кинопоиск → канал» (aiogram 3, webhook) — отдельный сервис на Render из того же репозитория. Своя инструкция и переменные: [kinobot/README.md](kinobot/README.md).
https://kinopoiskapiunofficial.tech/profile
