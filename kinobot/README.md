# kinobot — Telegram-бот «Кинопоиск → канал»

Личный бот: принимает в личку название фильма/сериала или ссылку на Кинопоиск,
находит карточку через [Kinopoisk API Unofficial](https://kinopoiskapiunofficial.tech)
и публикует её с постером в твой Telegram-канал.

## Ключи и регистрация

| Что | Где взять |
|---|---|
| `BOT_TOKEN` | @BotFather → `/newbot` |
| `KINOPOISK_API_TOKEN` | [kinopoiskapiunofficial.tech](https://kinopoiskapiunofficial.tech) → регистрация → подтверждение по email → API-KEY в профиле (500 запр/сутки бесплатно) |
| `CHANNEL_ID` | `@имя` публичного канала или `-100...` приватного (см. «Подготовка Telegram-части») |
| `ALLOWED_USERS` | свой ID через @userinfobot |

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
| `KINOPOISK_API_TOKEN` | да | ключ с [kinopoiskapiunofficial.tech](https://kinopoiskapiunofficial.tech) (регистрация → API-KEY в профиле; 500 запр/сутки бесплатно) |
| `WEBHOOK_URL` | нет* | только для отдельного webhook-деплоя; в общем сервисе не нужен |
| `WEBHOOK_PATH` | нет | путь webhook (по умолчанию `/telegram/webhook`) |
| `WEBHOOK_SECRET` | нет | секретный токен webhook |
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

## Деплой на Render — внутри существующего сервиса бюджета

Бот работает в том же процессе, что и `app.py` (один сервис, один порт,
бесплатный тариф не тратится на второй инстанс):

- `app.py` при старте проверяет `BOT_TOKEN` и запускает polling в фоновом потоке.
- **Ничего в Build/Start менять не нужно**: `pip install -r requirements.txt`, `gunicorn app:app`.
- В **Environment** того же сервиса добавь переменные бота из таблицы ниже.
  - `WEBHOOK_URL` для этого режима **не нужен** (polling, не webhook).
- ⚠️ Держи gunicorn с **одним воркером** (по умолчанию так и есть) — иначе
  несколько потоков polling будут конфликтовать.
- ⚠️ Render free засыпает без входящих запросов. Поставь **UptimeRobot**
  (бесплатно): HTTP(s) monitor → `https://<сервис>.onrender.com/health`,
  интервал 5 минут — сервис не будет спать и бот останется на связи.

### Альтернатива: отдельный сервис с webhook

Если позже захочешь отдельный инстанс — `main.py` поднимает aiohttp с webhook
и `/health`. Тогда: Root Directory пустой, Build `pip install -r kinobot/requirements.txt`,
Start `python -m kinobot.main`, env + `WEBHOOK_URL=https://<имя>.onrender.com`.

## Подготовка Telegram-части

1. @BotFather → `/newbot` → токен в `BOT_TOKEN`.
2. Создай канал, добавь бота **администратором** с правом «Публикация сообщений».
3. `CHANNEL_ID`: для публичного канала — `@имя`; для приватного — числовой ID (`-100...`, узнать через @userinfobot или Telethon).
4. Свой Telegram ID — через @userinfobot; добавь в `ALLOWED_USERS`.
5. `KINOPOISK_API_TOKEN`: зарегистрируйся на [kinopoiskapiunofficial.tech](https://kinopoiskapiunofficial.tech), подтверди email и скопируй API-KEY со страницы профиля.

## Сценарии

- **Название текстом** → поиск; один результат — сразу карточка, несколько — inline-кнопки выбора.
- **Ссылка на Кинопоиск** (`/film/123/`, `/serial/456/`, старые `?filmId=`) → карточка напрямую.
- Повторная отправка того же фильма — бот напомнит, что уже публиковал.
- Чужие сообщения игнорируются; у владельца антиспам-пауза 1.5 сек между запросами.

## Ограничения v1 (сознательно)

- Дедупликация и список «ожидающих выбора» — в памяти: после рестарта сервиса обнуляются.
- Нет БД — под постоянное хранилище (статусы просмотра, история) понадобится отдельное решение.
- Карточка сериала показывает «Следующая серия» только если API вернул будущие даты эпизодов.
