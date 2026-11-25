# budget-app-api

Бэкенд бюджетного приложения (Flask + Google Sheets). Публичный сайт — в репозитории `budget-app`.

## Деплой на Render

- **Build command:** `pip install -r requirements.txt`
- **Start command:** `gunicorn app:app`
- **Health check path:** `/health`

## Переменные окружения

| Переменная | Назначение |
|---|---|
| `GOOGLE_SHEET_ID` | ID таблицы Google Sheets |
| `GOOGLE_SVC_EMAIL` | email сервисного аккаунта Google |
| `GOOGLE_SVC_TOKEN` | приватный ключ сервисного аккаунта |
| `BUDGET_USER_1`, `BUDGET_PASS_1` | первый логин/пароль (пароль можно хэшем `scrypt:`/`pbkdf2:`) |
| `BUDGET_USER_2`, `BUDGET_PASS_2` | второй логин/пароль |
| `BUDGET_SECRET_KEY` | ключ подписи сессий, минимум 32 символа |
| `FRONTEND_ORIGIN` | origin публичного сайта (по умолчанию `https://oopspoops.github.io`) |
| `TRUSTED_PROXY_HOPS` | число прокси перед приложением (по умолчанию 1) |

## kinobot/

Telegram-бот «Кинопоиск → канал» (aiogram 3, webhook) — отдельный сервис на Render из того же репозитория. Своя инструкция и переменные: [kinobot/README.md](kinobot/README.md).
https://kinopoiskapiunofficial.tech/profile
