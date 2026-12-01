"""Форматирование карточек фильма/сериала для публикации в канал."""
from html import escape
from typing import Optional

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from .kinopoisk import FilmInfo, SearchHit, _fmt_date


def _card_lines(info: FilmInfo) -> list[tuple[str, bool]]:
    """Строки карточки: (текст, жирный). Поля без данных не показываем."""
    kind = info.kind if info.kind in KIND_TITLE else "film"
    tags = [_hashtag(KIND_TAG[kind])] + [_hashtag(g) for g in info.genres[:3]]
    lines = [(f"{KIND_ICON[kind]} {' '.join(tags)}", True)]
    alt = f" ({info.original_name})" if info.original_name and info.original_name != info.name else ""
    lines.append((f"{info.name}{alt}", True))
    if info.year:
        lines.append((f"Год выпуска: {info.year}", False))
    if info.countries:
        lines.append((f"Страна: {', '.join(info.countries)}", False))
    if kind == "film":
        if info.premiere_date:
            lines.append((f"Дата выхода: {_fmt_date(info.premiere_date)}", False))
        if info.duration_minutes:
            lines.append((f"Длительность: {_fmt_duration(info.duration_minutes)}", False))
    if kind == "serial":
        if info.seasons_count and info.episodes_count:
            lines.append((f"Сезонов: {info.seasons_count} (всего серий {info.episodes_count})", False))
        elif info.seasons_count:
            lines.append((f"Сезонов: {info.seasons_count}", False))
        elif info.episodes_count:
            lines.append((f"Серий: {info.episodes_count}", False))
    if info.status:
        lines.append((f"Статус: {info.status}", False))
    if info.next_episode_date:
        lines.append((f"Следующая серия: {_fmt_date(info.next_episode_date)}", False))
    if info.rating is not None:
        lines.append((f"Рейтинг Кинопоиска: ⭐ {info.rating:.1f}", False))
    return lines

KIND_TITLE = {"film": "Фильм", "serial": "Сериал"}
KIND_ICON = {"film": "🎬", "serial": "📺"}
KIND_TAG = {"film": "Фильм", "serial": "Сериал"}


def search_list_text(hits: list[SearchHit], start: int = 1) -> str:
    lines = ["🔎 Нашёл вариант — это то, что нужно?" if len(hits) == 1
             else "🔎 Нашёл несколько:"]
    for i, h in enumerate(hits, start):
        alt = f" ({h.alt_name})" if h.alt_name else ""
        year = f" ({h.year})" if h.year else ""
        rating = f" ⭐{h.rating:.1f}" if h.rating else ""
        lines.append(f"{i}. {h.name}{alt}{year}{rating}")
    return "\n".join(lines)


def _hashtag(text: str) -> str:
    return "#" + text.strip().lower().replace(" ", "")


def _fmt_duration(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    if h and m:
        return f"{h} ч {m} мин"
    if h:
        return f"{h} ч"
    return f"{m} мин"


def film_card_text(info: FilmInfo) -> str:
    """Текст карточки (HTML). Поля без данных не показываем — ничего не выдумываем."""
    return "\n".join(
        f"<b>{escape(text)}</b>" if bold else escape(text)
        for text, bold in _card_lines(info)
    )


def _web_url(info: FilmInfo) -> Optional[str]:
    """Ссылка на карточку Кинопоиска: из API, а если его нет — собираем из film_id."""
    if info.web_url:
        return info.web_url
    if info.film_id:
        section = "serial" if info.kind == "serial" else "film"
        return f"https://www.kinopoisk.ru/{section}/{info.film_id}/"
    return None


def _similar_url(info: FilmInfo) -> Optional[str]:
    """Страница «похожие» на Кинопоиске: /film/{id}/like/ (для сериалов — /serial/{id}/like/)."""
    url = _web_url(info)
    if not url:
        return None
    return url.rstrip("/") + "/like/"


def inline_keyboard(info: FilmInfo) -> Optional[InlineKeyboardMarkup]:
    """Кнопки под карточкой: Кинопоиск + Похожие — в один ряд."""
    links = _rich_links(info)
    if not links:
        return None
    buttons = [
        InlineKeyboardButton(
            text=label, url=url,
            style="danger" if i == 0 else "success")
        for i, (label, url) in enumerate(links)
    ]
    return InlineKeyboardMarkup(inline_keyboard=[buttons])


def _rich_links(info: FilmInfo) -> list[tuple[str, str]]:
    """[(подпись, url)] — кнопки Кинопоиск/Похожие, общие для inline и rich."""
    kind = info.kind if info.kind in KIND_TITLE else "film"
    links = []
    url = _web_url(info)
    if url:
        links.append((f"{KIND_ICON[kind]} Кинопоиск", url))
    similar = _similar_url(info)
    if similar:
        links.append(("🎞 Похожие", similar))
    return links


def rich_message(info: FilmInfo, photo):
    """Rich-сообщение (Bot API 10.3+): постер + текст + кнопки внутри поста.
    photo — результат _resolve_photo (InputFile). Возвращает InputRichMessage
    или None, если aiogram слишком старый."""
    try:
        from aiogram.types import (
            InputMediaPhoto, InputRichBlockButtons, InputRichBlockParagraph,
            InputRichBlockPhoto, InputRichMessage, RichMessageButton,
            RichTextBold,
        )
    except ImportError:
        return None
    blocks = [InputRichBlockPhoto(photo=InputMediaPhoto(media=photo))]
    for text, bold in _card_lines(info):
        content = RichTextBold(text=text) if bold else text
        blocks.append(InputRichBlockParagraph(text=content))
    links = _rich_links(info)
    if links:
        buttons = [
            RichMessageButton(
                text=label, url=url,
                style="danger" if i == 0 else "success")
            for i, (label, url) in enumerate(links)
        ]
        blocks.append(InputRichBlockButtons(buttons=buttons, align="center"))
    return InputRichMessage(blocks=blocks)
