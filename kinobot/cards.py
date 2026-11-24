"""Форматирование карточек фильма/сериала для публикации в канал."""
from html import escape
from typing import Optional

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from .kinopoisk import FilmInfo, SearchHit, _fmt_date

KIND_TITLE = {"film": "Фильм", "serial": "Сериал"}
KIND_ICON = {"film": "🎬", "serial": "📺"}
KIND_TAG = {"film": "Фильм", "serial": "Сериал"}


def search_list_text(hits: list[SearchHit]) -> str:
    lines = ["🔎 Нашёл вариант — это то, что нужно?" if len(hits) == 1
             else "🔎 Нашёл несколько:"]
    for i, h in enumerate(hits, 1):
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
    """Текст карточки. Поля без данных не показываем — ничего не выдумываем."""
    kind = info.kind if info.kind in KIND_TITLE else "film"
    tags = [_hashtag(KIND_TAG[kind])] + [_hashtag(g) for g in info.genres[:3]]
    lines = [f"{KIND_ICON[kind]} <b>{' '.join(tags)}</b>"]
    alt = f" ({escape(info.original_name)})" if info.original_name and info.original_name != info.name else ""
    lines.append(f"<b>{escape(info.name)}{alt}</b>")
    if info.year:
        lines.append(f"Год выпуска: {info.year}")
    if info.countries:
        lines.append(f"Страна: {', '.join(info.countries)}")
    if info.watch_platforms or info.web_url:
        # external_sources у Кинопоиска часто неполный (не всегда отдаёт сам
        # Кинопоиск) — показываем его первым в любом случае: страница-то есть.
        names = [p["platform"] for p in sorted(info.watch_platforms, key=_platform_key)]
        if not any("кинопоиск" in n.lower() or "kinopoisk" in n.lower() for n in names):
            names.insert(0, "Кинопоиск")
        shown = names[:6]
        extra = f" и ещё {len(names) - 6}" if len(names) > 6 else ""
        lines.append(f"Где смотреть: {', '.join(shown)}{extra}")
    if kind == "film":
        if info.premiere_date:
            lines.append(f"Дата выхода: {_fmt_date(info.premiere_date)}")
        if info.duration_minutes:
            lines.append(f"Длительность: {_fmt_duration(info.duration_minutes)}")
    if kind == "serial":
        if info.seasons_count and info.episodes_count:
            lines.append(f"Сезонов: {info.seasons_count} (всего серий {info.episodes_count})")
        elif info.seasons_count:
            lines.append(f"Сезонов: {info.seasons_count}")
        elif info.episodes_count:
            lines.append(f"Серий: {info.episodes_count}")
    if info.status:
        lines.append(f"Статус: {info.status}")
    if info.next_episode_date:
        lines.append(f"Следующая серия: {_fmt_date(info.next_episode_date)}")
    if info.rating is not None:
        lines.append(f"Рейтинг Кинопоиска: ⭐ {info.rating:.1f}")
    return "\n".join(lines)


# Порядок платформ «где посмотреть»: сначала Кинопоиск, потом Netflix/Apple TV,
# остальные — в порядке получения.
_WATCH_PRIORITY = ("кинопоиск", "kinopoisk", "netflix", "apple tv", "apple")


def _platform_key(platform: dict) -> int:
    name = platform["platform"].lower()
    for i, kw in enumerate(_WATCH_PRIORITY):
        if kw in name:
            return i
    return len(_WATCH_PRIORITY)


def _similar_url(info: FilmInfo) -> Optional[str]:
    """Страница «похожие» на Кинопоиске: /film/{id}/like/ (для сериалов — /serial/{id}/like/)."""
    if not info.web_url:
        return None
    return info.web_url.rstrip("/") + "/like/"


def inline_keyboard(info: FilmInfo) -> Optional[InlineKeyboardMarkup]:
    """Кнопки под карточкой: Кинопоиск + Похожие."""
    links = []
    if info.web_url:
        links.append(InlineKeyboardButton(text="🔗 Кинопоиск", url=info.web_url))
    similar = _similar_url(info)
    if similar:
        links.append(InlineKeyboardButton(text="🎞 Похожие", url=similar))
    if links:
        return InlineKeyboardMarkup(inline_keyboard=[links])
    return None
