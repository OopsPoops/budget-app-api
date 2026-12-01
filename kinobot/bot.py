"""Хендлеры бота: поиск фильма/сериала и публикация карточки в канал."""
import logging
import re
import time
from pathlib import Path
from typing import Optional

import aiohttp
from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    BufferedInputFile, CallbackQuery, FSInputFile,
    InlineKeyboardButton, InlineKeyboardMarkup, Message, ReactionTypeEmoji,
    WidgetQuery,
)

from . import cards, widget
from .config import ALLOWED_USERS, CHANNEL_ID
from .kinopoisk import (
    FilmInfo, KinopoiskClient, KinopoiskError, RateLimitError,
    SearchHit, parse_kinopoisk_link,
)

log = logging.getLogger(__name__)
router = Router()

# Состояние в памяти: дедупликация опубликованного и ожидающие варианты выбора.
# При перезапуске очищается — для личного бота это приемлемо.
POSTED_IDS: set[int] = set()
PUBLISHED_MSG_IDS: set[int] = set()   # id постов бота в канале — чтобы не реагировать на них самих
# PENDING[user] = {ts, keyword, hits, api_page, api_more, pos, chat_id, msg_id}
# hits — все найденные варианты; pos — позиция первой показанной (окно по 5)
PENDING: dict[int, dict] = {}
PICKER_WINDOW = widget.WINDOW   # сколько вариантов видно на экране одновременно
PENDING_TTL = 600          # секунд, сколько помним варианты выбора
MIN_INTERVAL = 1.5         # антиспам: минимальная пауза между запросами, сек
_last_request: dict[int, float] = {}

_client: Optional[KinopoiskClient] = None
NO_POSTER = Path(__file__).parent / "assets" / "no_poster.jpg"
# Постеры меньше этого размера — почти наверняка заглушка Кинопоиска,
# а не настоящее изображение. Размер смотрим в логах и при необходимости правим.
MIN_POSTER_BYTES = 10 * 1024


def init(client: KinopoiskClient):
    global _client
    _client = client


def _allowed(user_id: int) -> bool:
    return user_id in ALLOWED_USERS


def _throttled(user_id: int) -> bool:
    now = time.monotonic()
    if now - _last_request.get(user_id, 0) < MIN_INTERVAL:
        return True
    _last_request[user_id] = now
    return False


async def _reply(message: Message, text: str):
    await message.answer(text)


async def _fetch_poster(url: str) -> Optional[bytes]:
    """Скачивает постер у Кинопоиска. None — не скачался."""
    try:
        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    return None
                data = await resp.read()
                return data or None
    except Exception as e:
        log.warning("Не удалось скачать постер %s: %s", url, e)
        return None


async def _resolve_photo(info: FilmInfo):
    """Возвращает InputFile для send_photo: постер Кинопоиска или наша заглушка.
    Кинопоиск иногда отдаёт URL своей серой заглушки вместо null — такие
    картинки крошечные, отсекаем по размеру."""
    if not info.poster_url:
        return FSInputFile(NO_POSTER)
    data = await _fetch_poster(info.poster_url)
    if data and len(data) >= MIN_POSTER_BYTES:
        return BufferedInputFile(data, filename="poster.jpg")
    log.info("Постер подозрительный/не скачался: %s (%d байт) — берём заглушку",
             info.poster_url, len(data or b""))
    return FSInputFile(NO_POSTER)


async def _publish(info: FilmInfo) -> Optional[int]:
    """Публикует карточку в канал. Возвращает id сообщения или None."""
    photo = await _resolve_photo(info)
    # Сначала пробуем rich-сообщение: постер + текст + кнопки внутри поста (Bot API 10.3+)
    rich = cards.rich_message(info, photo)
    if rich is not None:
        try:
            msg = await _client_bot.send_rich_message(
                chat_id=CHANNEL_ID, rich_message=rich,
            )
            return msg.message_id
        except Exception as e:
            log.warning("sendRichMessage не удался (%s) — обычный пост", e)
    text = cards.film_card_text(info)
    markup = cards.inline_keyboard(info)
    try:
        msg = await _client_bot.send_photo(
            chat_id=CHANNEL_ID, photo=photo,
            caption=text, parse_mode="HTML", reply_markup=markup,
        )
        return msg.message_id
    except Exception as e:
        log.warning("send_photo не удался (%s), шлём текст", e)
    msg = await _client_bot.send_message(
        chat_id=CHANNEL_ID, text=text, parse_mode="HTML", reply_markup=markup,
    )
    return msg.message_id


_client_bot: Optional[Bot] = None


def init_bot(bot: Bot):
    global _client_bot
    _client_bot = bot


async def _delete_quiet(message):
    """Удаляет сообщение best-effort. В личке бот не может удалять чужие
    сообщения (ограничение Telegram API) — там просто молча не сработает.
    В канале/группе, где бот админ, — удалит."""
    try:
        await message.delete()
    except Exception:
        pass


async def _delete_by_id(chat_id, message_id):
    try:
        await _client_bot.delete_message(chat_id=chat_id, message_id=message_id)
    except Exception:
        pass


async def _handle_film(message: Message, film_id: int, force: bool = False,
                       notify: bool = True):
    """Публикует карточку. Возвращает FilmInfo при успехе, иначе None.
    notify=False — для постов в канале: ошибки не спамим в чат, только лог."""
    info = await _client.get_film(film_id)
    if not info:
        if notify:
            await _reply(message, "😕 Кинопоиск ничего не нашёл по этой ссылке — возможно, страница удалена или id неверный.")
        return None
    if info.film_id in POSTED_IDS and not force:
        if notify:
            # пост могли удалить из канала вручную — даём кнопку перепубликации
            await message.answer(
                f"↩️ «{info.name}» уже публиковался в канале — повторно не отправляю.",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                    InlineKeyboardButton(text="Опубликовать ещё раз", callback_data=f"kp:re:{info.film_id}")
                ]]),
            )
        return None
    try:
        msg_id = await _publish(info)
    except TelegramAPIError as e:
        log.warning("Не удалось опубликовать в канал: %s", e)
        if notify:
            await _reply(message, "🚫 Не смог опубликовать в канал — проверь, что бот добавлен в канал как администратор с правом публикации.")
        return None
    if msg_id:
        PUBLISHED_MSG_IDS.add(msg_id)
    POSTED_IDS.add(info.film_id)
    return info


def _relevant(query: str, hit: SearchHit) -> bool:
    """Похоже ли название результата на запрос — защита от нерелевантной выдачи:
    если единственный «результат» вообще не пересекается с запросом, публиковать
    его сразу нельзя, пусть пользователь подтвердит кнопкой."""
    def tokens(s):
        return set(re.findall(r"[a-zа-я0-9]+", (s or "").lower().replace("ё", "е")))
    q, n = tokens(query), tokens(hit.name)
    if not q or not n:
        return True
    if any(len(t) >= 4 for t in q & n):
        return True
    qs, ns = " ".join(sorted(q)), " ".join(sorted(n))
    return qs in ns or ns in qs


def _picker_markup(window: list[SearchHit], offset: int, has_more: bool) -> InlineKeyboardMarkup:
    """Клавиатура выбора варианта + навигация. style — цветные кнопки (Bot API).
    offset — глобальный индекс первой показанной кнопки в hits."""
    buttons = [
        [InlineKeyboardButton(
            text=f"{offset + i}. {h.name}" + (f" ({h.year})" if h.year else ""),
            callback_data=f"kp:{offset + i - 1}",
            style="primary",
        )]
        for i, h in enumerate(window, 1)
    ]
    nav = []
    if has_more:
        nav.append(InlineKeyboardButton(text="➡️ Ещё", callback_data="kp:more", style="primary"))
    nav.append(InlineKeyboardButton(text="🚪 Выйти", callback_data="kpx", style="danger"))
    buttons.append(nav)
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def _picker_view(p: dict) -> tuple[str, InlineKeyboardMarkup]:
    """Текст и клавиатура для текущего окна из 5 вариантов."""
    window = p["hits"][p["pos"]:p["pos"] + PICKER_WINDOW]
    has_more = p["pos"] + PICKER_WINDOW < len(p["hits"]) or p["api_more"]
    return cards.search_list_text(window, start=p["pos"] + 1), _picker_markup(window, p["pos"], has_more)


async def _handle_search(message: Message, keyword: str):
    hits = await _client.search_films(keyword, page=1)
    log.info("kinobot: поиск %r → %d результатов: %s", keyword, len(hits),
             [(h.film_id, h.name) for h in hits])
    if not hits:
        await _reply(message, "🔍 Ничего не нашлось. Попробуй другое название или ссылку на Кинопоиск.")
        return
    if len(hits) == 1 and _relevant(keyword, hits[0]):
        return await _handle_film(message, hits[0].film_id)
    p = {
        "ts": time.monotonic(), "keyword": keyword, "hits": hits,
        "api_page": 1, "api_more": len(hits) >= PICKER_WINDOW,
        "pos": 0, "chat_id": message.chat.id, "msg_id": message.message_id,
    }
    PENDING[message.from_user.id] = p
    try:
        sent = await _client_bot.send_widget(
            chat_id=message.chat.id,
            html=widget.PICKER_HTML,
            chat_data=widget.widget_data(p),
            allow_queries=True,
            caption="Выбери вариант — карточка уйдёт в канал 👇",
        )
        # id сообщения виджета — чтобы «Ещё»/тапы старого виджета не трогали новый поиск
        p["wmsg"] = sent.message_id
    except Exception as e:
        # виджеты поддерживают не все клиенты — откатываемся на список кнопок
        log.warning("send_widget не удался (%s) — отправляю список кнопками", e)
        text, markup = _picker_view(p)
        await message.answer(text, reply_markup=markup)
    return None


@router.message(CommandStart())
@router.message(Command("help"))
async def cmd_help(message: Message):
    if not _allowed(message.from_user.id):
        return
    await _reply(message,
        "Привет! Отправь название фильма/сериала или ссылку на Кинопоиск — "
        "я найду карточку и опубликую её в канале.")


@router.message(F.text)
async def on_text(message: Message):
    user_id = message.from_user.id
    if not _allowed(user_id):
        # Чужие сообщения игнорируем, но пишем в лог — для диагностики доступа
        log.info("kinobot: сообщение от user_id=%s — нет в ALLOWED_USERS, игнорирую", user_id)
        return
    text = message.text.strip()
    if not text:
        return
    if _throttled(user_id):
        await _reply(message, "⏳ Секунду, не спеши 🙂")
        return
    try:
        posted = None
        film_id = parse_kinopoisk_link(text)
        if film_id:
            posted = await _handle_film(message, film_id)
        else:
            posted = await _handle_search(message, text)
        if posted:
            await _delete_quiet(message)   # запрос отработал — убираем его
    except RateLimitError:
        await _reply(message, "🚦 Кинопоиск ограничил запросы — попробуй через минуту.")
    except KinopoiskError as e:
        log.warning("Ошибка Кинопоиска: %s", e)
        await _reply(message, "⚠️ Не удалось получить данные из Кинопоиска. Попробуй позже.")
    except Exception:
        log.exception("Неожиданная ошибка в on_text")
        await _reply(message, "⚠️ Что-то пошло не так. Попробуй ещё раз.")


@router.callback_query(F.data.startswith("kp:re:"))
async def on_repost(call: CallbackQuery):
    """Повторная публикация фильма, который уже есть в POSTED_IDS
    (например, пост удалили из канала вручную)."""
    if not _allowed(call.from_user.id):
        await call.answer()
        return
    try:
        film_id = int(call.data.rsplit(":", 1)[1])
    except ValueError:
        await call.answer("Неверный запрос", show_alert=True)
        return
    await call.answer()
    try:
        posted = await _handle_film(call.message, film_id, force=True)
        if posted:
            await _delete_quiet(call.message)
    except KinopoiskError as e:
        log.warning("Ошибка Кинопоиска: %s", e)
        await call.message.answer("⚠️ Не удалось получить данные из Кинопоиска. Попробуй позже.")
    except Exception:
        log.exception("Неожиданная ошибка в on_repost")
        await call.message.answer("⚠️ Что-то пошло не так. Попробуй ещё раз.")


@router.callback_query(F.data == "kpx")
async def on_cancel(call: CallbackQuery):
    """Кнопка «Выйти» в списке вариантов: убираем и список, и запрос пользователя."""
    if not _allowed(call.from_user.id):
        await call.answer()
        return
    pending = PENDING.pop(call.from_user.id, None)
    await call.answer()
    await _delete_quiet(call.message)          # список вариантов
    if pending:
        await _delete_by_id(pending["chat_id"], pending["msg_id"])  # запрос пользователя


async def _fill_window(p: dict, pos: int) -> bool:
    """Догружает страницы API, пока pos не окажется внутри hits
    (страница может целиком состоять из дублей). True — окно можно показать,
    False — вариантов больше нет."""
    for _ in range(3):
        if pos < len(p["hits"]) or not p["api_more"]:
            return pos < len(p["hits"])
        new_hits = await _client.search_films(p["keyword"], page=p["api_page"] + 1)
        p["api_page"] += 1
        p["api_more"] = len(new_hits) >= PICKER_WINDOW
        seen = {h.film_id for h in p["hits"]}
        p["hits"] += [h for h in new_hits if h.film_id not in seen]
    return pos < len(p["hits"])


@router.callback_query(F.data == "kp:more")
async def on_more(call: CallbackQuery):
    """«➡️ Ещё» — сдвигает окно на следующие 5 вариантов; при необходимости
    подгружает следующую страницу из API. Старые варианты убираются."""
    if not _allowed(call.from_user.id):
        await call.answer()
        return
    p = PENDING.get(call.from_user.id)
    if not p or time.monotonic() - p["ts"] > PENDING_TTL:
        await call.answer("Варианты устарели — отправь запрос ещё раз.", show_alert=True)
        return
    pos = p["pos"] + PICKER_WINDOW
    try:
        ok = await _fill_window(p, pos)
    except KinopoiskError as e:
        log.warning("Ошибка Кинопоиска при подгрузке: %s", e)
        await call.answer("⚠️ Не удалось загрузить ещё варианты. Попробуй позже.", show_alert=True)
        return
    if not ok:
        p["api_more"] = False
        await call.answer("Это всё — больше вариантов нет.")
        try:
            _, markup = _picker_view(p)
            await call.message.edit_reply_markup(reply_markup=markup)
        except Exception:
            pass
        return
    p["pos"] = pos
    p["ts"] = time.monotonic()
    text, markup = _picker_view(p)
    try:
        await call.message.edit_text(text, reply_markup=markup)
    except Exception as e:
        log.warning("Не удалось обновить список вариантов: %s", e)
        await call.message.answer(text, reply_markup=markup)
    await call.answer()


@router.callback_query(F.data.startswith("kp:"))
async def on_pick(call: CallbackQuery):
    user_id = call.from_user.id
    if not _allowed(user_id):
        await call.answer()
        return
    p = PENDING.get(user_id)
    if not p or time.monotonic() - p["ts"] > PENDING_TTL:
        await call.answer("Варианты устарели — отправь запрос ещё раз.", show_alert=True)
        return
    idx = int(call.data.split(":", 1)[1])
    if idx < 0 or idx >= len(p["hits"]):
        await call.answer("Неверный выбор", show_alert=True)
        return
    PENDING.pop(user_id, None)
    await call.answer()
    try:
        # выбор принят — убираем сообщение со списком в любом случае
        # (в т.ч. когда фильм уже публиковался и _handle_film вернул None)
        await _handle_film(call.message, p["hits"][idx].film_id)
        await _delete_by_id(p["chat_id"], p["msg_id"])  # запрос пользователя
        await _delete_quiet(call.message)                 # список вариантов
    except KinopoiskError as e:
        log.warning("Ошибка Кинопоиска: %s", e)
        await call.message.answer("⚠️ Не удалось получить данные из Кинопоиска. Попробуй позже.")
    except Exception:
        log.exception("Неожиданная ошибка в on_pick")
        await call.message.answer("⚠️ Что-то пошло не так. Попробуй ещё раз.")


# ---------- посты в канале: реагируем на ссылки Кинопоиска ----------

CHANNEL_POST_MAX_AGE = 900  # сек — игнорируем старые посты (могут накопиться при деплое)


def _is_own_channel(chat) -> bool:
    cid = CHANNEL_ID
    if cid.lstrip("-").isdigit():
        return chat.id == int(cid)
    return (chat.username or "").lower() == cid.lstrip("@").lower()


def _film_id_from_message(message: Message) -> Optional[int]:
    """Ищем ссылку на Кинопоиск в тексте/подписи или в text_link-сущностях."""
    text = message.text or message.caption or ""
    film_id = parse_kinopoisk_link(text)
    if film_id:
        return film_id
    for e in (message.entities or message.caption_entities or []):
        if e.type == "text_link" and e.url:
            film_id = parse_kinopoisk_link(e.url)
            if film_id:
                return film_id
    return None


async def _react(message: Message, emoji: str):
    try:
        await _client_bot.set_message_reaction(
            chat_id=message.chat.id, message_id=message.message_id,
            reaction=[ReactionTypeEmoji(emoji=emoji)],
        )
    except Exception:
        pass


@router.channel_post()
async def on_channel_post(message: Message):
    """В канале запостили ссылку на Кинопоиск — бот делает карточку.
    Свои посты пропускаем по message_id, дубликаты помечаем реакцией."""
    if not _is_own_channel(message.chat):
        return
    if message.message_id in PUBLISHED_MSG_IDS:
        return
    try:
        if time.time() - message.date.timestamp() > CHANNEL_POST_MAX_AGE:
            return
    except Exception:
        pass
    film_id = _film_id_from_message(message)
    if not film_id:
        return
    try:
        if film_id in POSTED_IDS:
            await _react(message, "↩️")
            return
        info = await _handle_film(message, film_id, notify=False)
    except KinopoiskError as e:
        log.warning("kinobot: channel_post, ошибка Кинопоиска: %s", e)
        return
    except Exception:
        log.exception("kinobot: channel_post")
        return
    await _react(message, "✅" if info else "🤔")


# ---------- виджет-выбор в личке (Bot API 10.4) ----------

async def _edit_widget(query: WidgetQuery, chat_data: str):
    """Обновляет состояние виджета — он перерисуется по chatDataChanged."""
    try:
        await _client_bot.edit_message_widget_data(
            chat_id=query.chat.id, message_id=query.message_id,
            chat_data=chat_data,
        )
    except Exception as e:
        log.warning("edit_message_widget_data не удался: %s", e)


@router.widget_query()
async def on_widget_query(query: WidgetQuery):
    """Запросы из виджета-карусели: 'more' — следующее окно вариантов,
    'pick:<film_id>' — публикуем карточку в канал."""
    user_id = query.from_user.id
    if not _allowed(user_id):
        await query.answer()
        return
    if not query.chat or query.message_id is None:
        await query.answer()
        return
    data = query.data or ""
    p = PENDING.get(user_id)

    if data == "more":
        # «Ещё» работает только для актуального поиска этого виджета
        if not p or p.get("wmsg") != query.message_id \
                or time.monotonic() - p["ts"] > PENDING_TTL:
            await query.answer("Варианты устарели — отправь запрос ещё раз.")
            return
        pos = p["pos"] + PICKER_WINDOW
        try:
            ok = await _fill_window(p, pos)
        except KinopoiskError as e:
            log.warning("Ошибка Кинопоиска при подгрузке (widget): %s", e)
            await query.answer("⚠️ Не удалось загрузить ещё варианты.")
            return
        if not ok:
            p["api_more"] = False
            await query.answer("Это всё — больше вариантов нет.")
            await _edit_widget(query, widget.widget_data(p))
            return
        p["pos"] = pos
        p["ts"] = time.monotonic()
        await _edit_widget(query, widget.widget_data(p))
        await query.answer()
        return

    if data.startswith("pick:"):
        try:
            film_id = int(data.split(":", 1)[1])
        except ValueError:
            await query.answer("Неверный запрос")
            return
        # p привязываем к этому виджету: при нескольких поисках PENDING хранит
        # только последний, а chat_data виджета самодостаточна (film_id в запросе)
        pw = p if (p and p.get("wmsg") == query.message_id) else None
        # Отвечаем сразу: публикация (постер + карточка) может не влезть в 15 сек.
        # Результат виджет покажет по новой chat_data.
        await query.answer()
        try:
            info = await _client.get_film(film_id)
        except KinopoiskError as e:
            log.warning("Ошибка Кинопоиска (widget pick): %s", e)
            await _edit_widget(query, widget.widget_data(pw, err="⚠️ Кинопоиск недоступен — попробуй позже"))
            return
        except Exception:
            log.exception("widget pick: get_film")
            await _edit_widget(query, widget.widget_data(pw, err="⚠️ Что-то пошло не так"))
            return
        if not info:
            await _edit_widget(query, widget.widget_data(pw, err="Фильм не найден на Кинопоиске"))
            return
        if info.film_id in POSTED_IDS:
            await _edit_widget(query, widget.widget_data(pw, err="↩️ Уже публиковался в канале"))
            return
        try:
            msg_id = await _publish(info)
        except TelegramAPIError as e:
            log.warning("Не удалось опубликовать в канал (widget): %s", e)
            await _edit_widget(query, widget.widget_data(pw, err="🚫 Не смог опубликовать в канал"))
            return
        if pw is not None and PENDING.get(user_id) is p:
            PENDING.pop(user_id, None)
        if msg_id:
            PUBLISHED_MSG_IDS.add(msg_id)
        POSTED_IDS.add(info.film_id)
        await _edit_widget(query, widget.widget_data(p, done=info.name))
        return

    await query.answer()
