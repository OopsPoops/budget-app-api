"""Запуск бота в режиме polling — для совместной работы с Flask-приложением
в одном процессе (один сервис Render, один порт).

Используется из app.py: если задан BOT_TOKEN, стартует фоновый поток
с asyncio-циклом aiogram.Webhook-режим (main.py) остаётся как отдельный
вариант деплоя.
"""
import asyncio
import logging
import threading

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from . import bot as bot_module
from .config import BOT_TOKEN, KINOPOISK_API_TOKEN, KP_TIMEOUT
from .kinopoisk import KinopoiskClient

log = logging.getLogger("kinobot")


def _build() -> tuple[Bot, Dispatcher]:
    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(bot_module.router)
    bot_module.init(KinopoiskClient(KINOPOISK_API_TOKEN, timeout=KP_TIMEOUT))
    bot_module.init_bot(bot)
    return bot, dp


async def _poll():
    bot, dp = _build()
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await bot.session.close()


def start_polling_thread():
    """Запускает polling в daemon-потоке. Безопасно вызывать при импорте app.py."""
    # В процессе gunicorn root-логгер без handler'ов — настраиваем вывод в stdout,
    # иначе сообщения kinobot не попадут в логи Render.
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    def run():
        try:
            asyncio.run(_poll())
        except Exception:
            log.exception("Polling бота остановлен с ошибкой")

    thread = threading.Thread(target=run, name="kinobot-polling", daemon=True)
    thread.start()
    log.info("kinobot: polling запускается в фоне")
