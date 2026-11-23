"""Настройки бота из переменных окружения. Никаких секретов в коде."""
import os


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Не задана переменная окружения {name}")
    return value


BOT_TOKEN = _required("BOT_TOKEN")
KINOPOISK_API_TOKEN = _required("KINOPOISK_API_TOKEN")

# ID пользователей через запятую. Для совместимости принимаем и OWNER_ID (один ID).
_allowed = os.getenv("ALLOWED_USERS", "").strip()
if not _allowed:
    _allowed = os.getenv("OWNER_ID", "").strip()
ALLOWED_USERS = {
    int(part) for part in _allowed.replace(";", ",").split(",") if part.strip().isdigit()
}
if not ALLOWED_USERS:
    raise RuntimeError("Не заданы ALLOWED_USERS (или OWNER_ID) — ID пользователей через запятую")

# ID канала: @username или -100xxxxxxxxxx
CHANNEL_ID = _required("CHANNEL_ID")

# Публичный URL сервиса для webhook, например https://kinobot.onrender.com
WEBHOOK_URL = os.getenv("WEBHOOK_URL", "").strip().rstrip("/")
WEBHOOK_PATH = os.getenv("WEBHOOK_PATH", "/telegram/webhook").strip() or "/telegram/webhook"
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "").strip()  # необязательно: секретный заголовок

PORT = int(os.getenv("PORT", "10000"))

# Таймаут запросов к API Кинопоиска, секунд
KP_TIMEOUT = float(os.getenv("KP_TIMEOUT", "15"))
