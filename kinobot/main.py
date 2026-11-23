"""Точка входа: aiohttp-приложение с webhook Telegram и health-check.

Запуск: python -m kinobot.main   (из корня репозитория budget-app-api)
Render: Root Directory = kinobot, Start = python -m kinobot.main
"""
import logging
import sys
from pathlib import Path

# чтобы работал запуск и как `python -m kinobot.main`, и как `python main.py`
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application

from kinobot import bot as bot_module
from kinobot.config import (
    BOT_TOKEN, KINOPOISK_API_TOKEN, KP_TIMEOUT, PORT,
    WEBHOOK_PATH, WEBHOOK_SECRET, WEBHOOK_URL,
)
from kinobot.kinopoisk import KinopoiskClient

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger(__name__)


async def health(_request: web.Request) -> web.Response:
    return web.json_response({"ok": True})


async def on_startup(app: web.Application):
    bot: Bot = app["bot"]
    if WEBHOOK_URL:
        url = WEBHOOK_URL + WEBHOOK_PATH
        await bot.set_webhook(
            url=url,
            secret_token=WEBHOOK_SECRET or None,
            drop_pending_updates=True,
        )
        log.info("Webhook установлен: %s", url)
    else:
        log.warning("WEBHOOK_URL не задан — webhook не будет установлен!")


async def on_shutdown(app: web.Application):
    bot: Bot = app["bot"]
    await bot.delete_webhook(drop_pending_updates=False)
    await bot.session.close()


def main():
    if not WEBHOOK_URL:
        log.error("Задай WEBHOOK_URL (публичный адрес сервиса) в переменных окружения.")
        sys.exit(1)

    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(bot_module.router)

    bot_module.init(KinopoiskClient(KINOPOISK_API_TOKEN, timeout=KP_TIMEOUT))
    bot_module.init_bot(bot)

    app = web.Application()
    app["bot"] = bot
    app.router.add_get("/health", health)
    app.router.add_get("/", health)

    webhook_handler = SimpleRequestHandler(
        dispatcher=dp,
        bot=bot,
        secret_token=WEBHOOK_SECRET or None,
    )
    webhook_handler.register(app, path=WEBHOOK_PATH)
    setup_application(app, dp, bot=bot)

    app.on_startup.append(on_startup)
    app.on_shutdown.append(on_shutdown)

    log.info("Сервер запущен на порту %s", PORT)
    web.run_app(app, host="0.0.0.0", port=PORT, print=None)


if __name__ == "__main__":
    main()
