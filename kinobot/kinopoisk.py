"""Клиент Kinopoisk API Unofficial (https://kinopoiskapiunofficial.tech).

Изолирован от бота: вся работа с источником данных живёт здесь.
Чтобы сменить источник — достаточно переписать этот модуль, интерфейс
функций (search_films / get_film / get_next_episode_date / get_premiere_date)
оставить прежним.
"""
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional
from zoneinfo import ZoneInfo

import aiohttp

log = logging.getLogger(__name__)

BASE_URL = "https://kinopoiskapiunofficial.tech"
MOSCOW = ZoneInfo("Europe/Moscow")

# Сколько вариантов показываем при неоднозначном поиске
SEARCH_PAGE_SIZE = 5


class KinopoiskError(Exception):
    """Ошибка обращения к API Кинопоиска. Текст — для лога, пользователю
    показывается общий дружелюбный текст из bot.py."""


class RateLimitError(KinopoiskError):
    pass


@dataclass
class SearchHit:
    film_id: int
    name: str
    alt_name: Optional[str]   # оригинальное/английское название
    year: Optional[int]
    kind: str            # "film" | "serial" | "other"
    rating: Optional[float]
    poster_url: Optional[str]
    name_ru: Optional[str] = None   # русское название как пришло из API (может отсутствовать)


@dataclass
class FilmInfo:
    film_id: int
    name: str
    original_name: Optional[str]
    year: Optional[int]
    kind: str                       # "film" | "serial"
    status: Optional[str]           # "Выходит" | "Завершён" | None
    rating: Optional[float]
    web_url: Optional[str]
    poster_url: Optional[str]
    premiere_date: Optional[date]   # дата выхода фильма
    next_episode_date: Optional[date]  # ближайшая будущая серия
    premiere_year_only: bool = False  # True — Кинопоиск знает только год (дата-заглушка 01.01)
    duration_minutes: Optional[int] = None
    seasons_count: Optional[int] = None
    episodes_count: Optional[int] = None
    genres: list = field(default_factory=list)
    countries: list = field(default_factory=list)
    extra: dict = field(default_factory=dict)


def _kind(film_type: Optional[str], serial: Optional[bool]) -> str:
    t = (film_type or "").upper()
    if t in {"TV_SERIES", "MINI_SERIES", "TV_SHOW"} or serial:
        return "serial"
    if t in {"FILM", "VIDEO"}:
        return "film"
    return "other"


def _parse_date(value) -> Optional[date]:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _to_int(value) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _norm(s: str) -> str:
    return re.sub(r"[^a-zа-я0-9]+", " ", (s or "").lower().replace("ё", "е")).strip()


def _match_tier(hit_name: str, query: str) -> int:
    """0 — название совпадает с запросом или начинается с него (по границе слова),
    1 — все слова запроса есть в названии, 2 — остальные."""
    n, q = _norm(hit_name), _norm(query)
    if not q:
        return 2
    if n == q or n.startswith(q + " "):
        return 0
    q_tokens, n_tokens = set(q.split()), set(n.split())
    if q_tokens and q_tokens <= n_tokens:
        return 1
    return 2


def _merge_hits(hits: list[SearchHit], extra: list[SearchHit], keyword: str) -> list[SearchHit]:
    """Объединяет выдачу search-by-keyword и films?keyword без дублей;
    точные совпадения названия поднимает наверх (стабильно).
    Дубли по film_id сливаем, а не отбрасываем: у одного источника может
    быть русское название/постер, у другого — рейтинг, берём всё вместе."""
    merged = list(hits)
    by_id = {h.film_id: h for h in merged}
    for h in extra:
        cur = by_id.get(h.film_id)
        if cur is None:
            by_id[h.film_id] = h
            merged.append(h)
            continue
        if not cur.poster_url and h.poster_url:
            cur.poster_url = h.poster_url
        if cur.rating is None and h.rating is not None:
            cur.rating = h.rating
        # русское название приоритетнее оригинального/английского
        if cur.name_ru is None and h.name_ru:
            cur.name_ru = h.name_ru
            cur.name = h.name_ru
            cur.alt_name = h.alt_name or cur.alt_name
    return sorted(merged, key=lambda h: _match_tier(h.name, keyword))


def _film_length_minutes(value) -> Optional[int]:
    """filmLength приходит в минутах, но на всякий случай понимаем и 'H:MM:SS'."""
    if value is None:
        return None
    if isinstance(value, str) and ":" in value:
        try:
            nums = [int(p) for p in value.split(":")]
        except ValueError:
            return None
        if len(nums) >= 3:
            h, m, s = nums[-3], nums[-2], nums[-1]
        elif len(nums) == 2:
            h, m, s = nums[0], nums[1], 0
        else:
            return _to_int(nums[0])
        return h * 60 + m + (1 if s >= 30 else 0)
    return _to_int(value)


def _fmt_date(d: Optional[date]) -> Optional[str]:
    return d.strftime("%d.%m.%Y") if d else None


class KinopoiskClient:
    def __init__(self, token: str, timeout: float = 15):
        self._headers = {"X-API-KEY": token, "Accept": "application/json"}
        self._timeout = aiohttp.ClientTimeout(total=timeout)

    async def _get(self, path: str, params: Optional[dict] = None):
        url = BASE_URL + path
        try:
            async with aiohttp.ClientSession(timeout=self._timeout) as session:
                async with session.get(url, headers=self._headers, params=params) as resp:
                    if resp.status == 401:
                        raise KinopoiskError("Неверный ключ Кинопоиска (401)")
                    if resp.status == 402:
                        raise KinopoiskError("Исчерпан лимит запросов Кинопоиска (402)")
                    if resp.status == 429:
                        raise RateLimitError("Слишком много запросов к Кинопоиску (429)")
                    if resp.status == 404:
                        return None
                    if resp.status != 200:
                        raise KinopoiskError(f"Кинопоиск ответил {resp.status}")
                    return await resp.json(content_type=None)
        except aiohttp.ClientError as e:
            raise KinopoiskError(f"Сеть: {e}") from e

    # ---------- поиск ----------
    async def search_films(self, keyword: str, page: int = 1) -> list[SearchHit]:
        hits = await self._search_by_keyword(keyword, page)
        if page == 1:
            # второй источник: films?keyword= ищет слово буквально в названии
            # (другой матчинг и ранжирование) — ловит нишевые тайтлы,
            # которые search-by-keyword топит по популярности
            extra = await self._search_by_filters(keyword)
            hits = _merge_hits(hits, extra, keyword)
        return hits

    async def _search_by_keyword(self, keyword: str, page: int) -> list[SearchHit]:
        data = await self._get(
            "/api/v2.1/films/search-by-keyword",
            params={"keyword": keyword, "page": page},
        )
        films = (data or {}).get("films") or []
        hits = []
        for f in films[:SEARCH_PAGE_SIZE]:
            fid = f.get("filmId")
            name_ru = f.get("nameRu")
            name_en = f.get("nameEn")
            name = name_ru or name_en
            if not fid or not name:
                continue
            try:
                rating = float(f.get("rating"))
            except (TypeError, ValueError):
                rating = None
            hits.append(SearchHit(
                film_id=int(fid),
                name=name,
                alt_name=name_en if name_ru and name_en and name_en != name_ru else None,
                year=f.get("year"),
                kind=_kind(f.get("type"), None),
                rating=rating,
                poster_url=f.get("posterUrlPreview") or f.get("posterUrl"),
                name_ru=name_ru,
            ))
        return hits

    async def _search_by_filters(self, keyword: str) -> list[SearchHit]:
        """ films?keyword= — ключевое слово в названии, сортировка по рейтингу.
        Берём первую страницу (20 шт.) — только для расширения выдачи page=1. """
        try:
            data = await self._get(
                "/api/v2.2/films",
                params={"keyword": keyword, "order": "RATING", "page": 1},
            )
        except KinopoiskError as e:
            log.info("films?keyword недоступен: %s", e)
            return []
        hits = []
        for f in (data or {}).get("items") or []:
            fid = f.get("kinopoiskId")
            name_ru, name_en = f.get("nameRu"), f.get("nameEn")
            name = name_ru or name_en
            if not fid or not name:
                continue
            try:
                rating = float(f.get("ratingKinopoisk"))
            except (TypeError, ValueError):
                rating = None
            hits.append(SearchHit(
                film_id=int(fid),
                name=name,
                alt_name=name_en if name_ru and name_en and name_en != name_ru else None,
                year=f.get("year"),
                kind=_kind(f.get("type"), None),
                rating=rating,
                poster_url=f.get("posterUrl"),
                name_ru=name_ru,
            ))
        return hits

    # ---------- детали ----------
    async def get_film(self, film_id: int) -> Optional[FilmInfo]:
        data = await self._get(f"/api/v2.2/films/{film_id}")
        if not data:
            return None
        kind = _kind(data.get("type"), data.get("serial"))
        try:
            rating = float(data.get("ratingKinopoisk"))
        except (TypeError, ValueError):
            rating = None
        info = FilmInfo(
            film_id=int(data.get("kinopoiskId") or film_id),
            name=data.get("nameRu") or data.get("nameOriginal") or data.get("nameEn") or "Без названия",
            original_name=data.get("nameOriginal") or data.get("nameEn"),
            year=data.get("year"),
            kind=kind,
            status=self._status(kind, data.get("completed"), data.get("productionStatus")),
            rating=rating,
            web_url=data.get("webUrl"),
            poster_url=data.get("posterUrl"),
            genres=[g.get("genre") for g in (data.get("genres") or []) if g.get("genre")],
            countries=[c.get("country") for c in (data.get("countries") or []) if c.get("country")],
            premiere_date=None,
            next_episode_date=None,
            duration_minutes=_film_length_minutes(data.get("filmLength")),
        )
        if kind == "film":
            info.premiere_date = await self._premiere_date(film_id)
            # у неизданных фильмов Кинопоиск отдаёт дату-заглушку 01.01.YYYY —
            # точный день неизвестен, показываем только год
            year = _to_int(data.get("year"))
            if (info.premiere_date and info.premiere_date.month == 1
                    and info.premiere_date.day == 1
                    and (year is None or info.premiere_date.year == year)):
                info.premiere_year_only = True
        elif kind == "serial":
            seasons = await self._seasons(film_id)
            info.seasons_count = len(seasons)
            info.episodes_count = sum(len(s.get("episodes") or []) for s in seasons)
            info.next_episode_date = self._next_episode(seasons)
        return info

    @staticmethod
    def _status(kind: str, completed, production_status) -> Optional[str]:
        if kind != "serial":
            return None
        if completed:
            return "Завершён"
        if production_status == "COMPLETED":
            return "Завершён"
        return "Выходит"

    async def _premiere_date(self, film_id: int) -> Optional[date]:
        """Дата выхода фильма — из дистрибуций (тип PREMIERE/WORLD_PREMIER)."""
        data = await self._get(f"/api/v2.2/films/{film_id}/distributions")
        items = (data or {}).get("items") or []
        dates = []
        for d in items:
            if d.get("type") in {"PREMIERE", "WORLD_PREMIER"}:
                parsed = _parse_date(d.get("date"))
                if parsed:
                    dates.append(parsed)
        return min(dates) if dates else None

    async def _seasons(self, film_id: int) -> list:
        data = await self._get(f"/api/v2.2/films/{film_id}/seasons")
        return (data or {}).get("items") or []

    @staticmethod
    def _next_episode(seasons: list) -> Optional[date]:
        """Ближайшая дата выхода серии не раньше сегодня (по Москве)."""
        today = datetime.now(MOSCOW).date()
        dates = []
        for season in seasons:
            for ep in season.get("episodes") or []:
                parsed = _parse_date(ep.get("releaseDate"))
                if parsed and parsed >= today:
                    dates.append(parsed)
        return min(dates) if dates else None


# ---------- разбор ссылки на Кинопоиск ----------
# kinopoisk.ru/film/301/ , kinopoisk.ru/serial/12345/ , с локалью /en/film/301/
KP_ID_RE = re.compile(r"kinopoisk\.[a-z.]+/(?:[a-z]{2}/)?(film|serial)s?/(\d+)", re.I)
# старые ссылки вида index.php?filmId=123
KP_FILMID_RE = re.compile(r"[?&]filmId=(\d+)", re.I)


def parse_kinopoisk_link(text: str) -> Optional[int]:
    """Достаёт kinopoisk id из ссылки на фильм/сериал."""
    m = KP_ID_RE.search(text or "")
    if m:
        return int(m.group(2))
    m = KP_FILMID_RE.search(text or "")
    return int(m.group(1)) if m else None
