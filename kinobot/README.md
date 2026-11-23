# kinobot — Telegram-бот «Кинопоиск → канал»

Личный бот: принимает в личку название фильма/сериала или ссылку на Кинопоиск,
находит карточку через [Kinopoisk API Unofficial](https://kinopoiskapiunofficial.tech)
и публикует её с постером в твой Telegram-канал.

## Стек

Python 3.11+, aiogram 3 (webhook), aiohttp. Данные — только из API Кинопоиска,
никаких LLM и выдуманных полей: чего нет в источнике — того нет в карточке.

## Структура

| Файл | Назначение |
|---|---|
| `config.py` | все настройки из переменных окружения |
| `kinopoisk.py` | клиент API Кинопоиска (поиск, детали, сезоны, дистрибуции, разбор ссылок). Заменяемый модуль источника данных |
| `cards.py` | форматирование карточек |
| `bot.py` | хендлеры aiogram: сообщения, выбор из списка, дедупликация |
| `main.py` | aiohttp-приложение: webhook Telegram + `GET /health` |

## Переменные окружения

| Переменная | Обязательна | Описание |
|---|---|---|
| `BOT_TOKEN` | да | токен от @BotFather |
| `ALLOWED_USERS` | да | Telegram ID через запятую, например `123456789,987654321`. Для одного — просто ID. Совместимо с `OWNER_ID` |
| `CHANNEL_ID` | да | `@username` канала или `-100xxxxxxxxxx` |
| `KINOPOISK_API_TOKEN` | да | ключ Kinopoisk API Unofficial (выдаёт их TG-бот) |
| `WEBHOOK_URL` | да | публичный URL сервиса без слэша в конце, напр. `https://kinobot.onrender.com` |
| `WEBHOOK_PATH` | нет | путь webhook, по умолчанию `/telegram/webhook` |
| `WEBHOOK_SECRET` | нет | секретный токен webhook (заголовок `X-Telegram-Bot-Api-Secret-Token`) |
| `PORT` | нет | Render задаёт сам; локально по умолчанию `10000` |
| `KP_TIMEOUT` | нет | таймаут запросов к API, сек (по умолчанию 15) |

## Локальный запуск

```bash
cd kinobot
pip install -r requirements.txt
# заполни .env или экспортируй переменные, затем:
BOT_TOKEN=... ALLOWED_USERS=... CHANNEL_ID=... KINOPOISK_API_TOKEN=... \
WEBHOOK_URL=https://<твой-ngrok или публичный url> python -m kinobot.main
```

`WEBHOOK_URL` локально можно поднять через ngrok: `ngrok http 10000`,
тогда `WEBHOOK_URL=https://<xxx>.ngrok-free.app`.

Проверка: `curl http://localhost:10000/health` → `{"ok": true}`.

## Деплой на Render (новый отдельный сервис)

1. **Render Dashboard → New → Web Service** → тот же репозиторий `OopsPoops/budget-app-api`.
2. **Name:** например `kinopoisk-bot`.
3. **Root Directory:** оставить пустым (код в корне репо, подпапка `kinobot/`).
4. **Build Command:** `pip install -r kinobot/requirements.txt`
5. **Start Command:** `python -m kinobot.main`
6. **Health Check Path:** `/health`
7. **Environment** — добавь все переменные из таблицы выше.
   - `WEBHOOK_URL` = `https://<имя-сервиса>.onrender.com` (URL появится после первого деплоя).
8. Deploy. После поднятия сервис сам вызовет `setWebhook` на `WEBHOOK_URL + WEBHOOK_PATH`.

## Подготовка Telegram-части

1. @BotFather → `/newbot` → токен в `BOT_TOKEN`.
2. Создай канал, добавь бота **администратором** с правом «Публикация сообщений».
3. `CHANNEL_ID`: для публичного канала — `@имя`; для приватного — числовой ID (`-100...`, узнать через @userinfobot или Telethon).
4. Свой Telegram ID — через @userinfobot; добавь в `ALLOWED_USERS`.
5. `KINOPOISK_API_TOKEN`: напиши боту [@kinopoiskapiunofficial_bot](https://t.me/kinopoiskapiunofficial_bot) в Telegram — он выдаст ключ (бесплатно 500 запросов/сутки).

## Сценарии

- **Название текстом** → поиск; один результат — сразу карточка, несколько — inline-кнопки выбора.
- **Ссылка на Кинопоиск** (`/film/123/`, `/serial/456/`, старые `?filmId=`) → карточка напрямую.
- Повторная отправка того же фильма — бот напомнит, что уже публиковал.
- Чужие сообщения игнорируются; у владельца антиспам-пауза 1.5 сек между запросами.

## Ограничения v1 (сознательно)

- Дедупликация и список «ожидающих выбора» — в памяти: после рестарта сервиса обнуляются.
- Нет БД — под постоянное хранилище (статусы просмотра, история) понадобится отдельное решение.
- Карточка сериала показывает «Следующая серия» только если API вернул будущие даты эпизодов.
