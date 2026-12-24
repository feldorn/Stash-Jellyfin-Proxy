"""Season/episode numbers for scenes of SERIES_TAG studios.

By default numbers come from the title only (util/series.py), so a studio
without "S01E02" titles ends up as one unnumbered "Specials" season. With
SERIES_NUMBER_BY_DATE on, a studio where at most half of the titles carry
numbers gets one season per release year, episodes numbered in release
order. Mostly numbered studios keep their own numbers.

A position needs every scene of the studio, while format_jellyfin_item is
sync and sees one scene. SeriesNumberingMiddleware therefore keeps an index
of all series scenes (one light Stash query) that is read synchronously.
"""
import asyncio
import logging
import time
from collections import defaultdict
from typing import Any, Dict, FrozenSet, List, NamedTuple, Optional, Tuple

from stash_jellyfin_proxy import runtime
from stash_jellyfin_proxy.util.series import parse_episode

logger = logging.getLogger("stash-jellyfin-proxy")

_TTL_SECONDS = 300.0
# Lower bound between loads, so an unknown scene or a failing Stash can't
# trigger a load per request.
_MIN_RELOAD_SECONDS = 30.0


class _Index(NamedTuple):
    key: Tuple[str, str]                    # settings it was built with
    numbers: Dict[str, Tuple[int, int]]     # scene id -> (year, position)
    by_date: FrozenSet[str]                 # studio ids numbered by date


_index: Optional[_Index] = None
_loaded_at: Optional[float] = None
_stale = False
_lock = asyncio.Lock()
_tasks: set = set()  # keeps background reloads referenced


def invalidate() -> None:
    global _index, _loaded_at, _stale
    _index, _loaded_at, _stale = None, None, False


def _settings_key() -> Tuple[str, str]:
    return (runtime.SERIES_TAG or "", runtime.SERIES_EPISODE_PATTERNS or "")


def _year(date: Optional[str]) -> int:
    d = date or ""
    return int(d[:4]) if d[:4].isdigit() and len(d) >= 4 else 0


def _id_key(scene_id: Any) -> int:
    return int(scene_id) if str(scene_id).isdigit() else 0


def _build(scenes: List[dict], key: Tuple[str, str]) -> _Index:
    studios = defaultdict(list)
    for s in scenes:
        studio_id = (s.get("studio") or {}).get("id")
        if studio_id:
            studios[str(studio_id)].append(s)
    numbers: Dict[str, Tuple[int, int]] = {}
    by_date = set()
    for studio_id, own in studios.items():
        titled = sum(1 for s in own if parse_episode(s.get("title") or ""))
        if titled * 2 > len(own):
            continue
        by_date.add(studio_id)
        positions: Dict[int, int] = defaultdict(int)
        for s in sorted(own, key=lambda s: (s.get("date") or "", _id_key(s["id"]))):
            year = _year(s.get("date"))
            positions[year] += 1
            numbers[str(s["id"])] = (year, positions[year])
    return _Index(key, numbers, frozenset(by_date))


async def _load() -> None:
    global _index, _loaded_at, _stale
    from stash_jellyfin_proxy.stash.client import stash_query
    from stash_jellyfin_proxy.stash.tags import get_or_create_tag
    key = _settings_key()
    _loaded_at, _stale = time.monotonic(), False
    try:
        tag_id = await get_or_create_tag(runtime.SERIES_TAG)
        res = await stash_query(
            """query SeriesStudioIds($tid: [ID!]) {
                findStudios(studio_filter: {tags: {value: $tid, modifier: INCLUDES}},
                            filter: {per_page: -1}) { studios { id } }
            }""", {"tid": [tag_id]}) if tag_id else {}
        studios = res["data"]["findStudios"]["studios"] if tag_id else []
        scenes: List[dict] = []
        if studios:
            # depth 1: a tag on the parent studio counts too, same rule as
            # mapping.scene.is_series_scene.
            res = await stash_query(
                """query SeriesSceneDates($sid: [ID!]) {
                    findScenes(scene_filter: {studios: {value: $sid, modifier: INCLUDES, depth: 1}},
                               filter: {per_page: -1}) { scenes { id title date studio { id } } }
                }""", {"sid": [s["id"] for s in studios]})
            scenes = res["data"]["findScenes"]["scenes"]
        _index = _build(scenes, key)
        logger.debug(f"Series numbering: {len(_index.by_date)} studios by release date")
    except Exception as e:
        # Keep the previous index; without one, titles decide as before.
        logger.warning(f"Series numbering index failed to load: {e!r}")


def _needs_load() -> bool:
    if _loaded_at is None or (_index is not None and _index.key != _settings_key()):
        return True
    age = time.monotonic() - _loaded_at
    return age >= _TTL_SECONDS or ((_stale or _index is None) and age >= _MIN_RELOAD_SECONDS)


async def ensure_index() -> None:
    """Load the index when missing; refresh an old one in the background."""
    if not (runtime.SERIES_NUMBER_BY_DATE and runtime.SERIES_TAG) or not _needs_load():
        return
    if _index is not None and _index.key == _settings_key():
        if not _tasks:
            task = asyncio.get_running_loop().create_task(_load())
            _tasks.add(task)
            task.add_done_callback(_tasks.discard)
        return
    async with _lock:
        if _needs_load():
            await _load()


def episode_numbers(scene: dict, studio_id: Optional[str] = None) -> Tuple[int, int]:
    """(season, episode) of a series scene; (0, 0) when it has no number.
    Pass `studio_id` when the scene was fetched without its studio."""
    global _stale
    if runtime.SERIES_NUMBER_BY_DATE and _index is not None:
        known = _index.numbers.get(str(scene.get("id")))
        if known:
            return known
        studio_id = studio_id or (scene.get("studio") or {}).get("id")
        if str(studio_id) in _index.by_date:
            _stale = True  # newer than the index: right season, number follows
            return (_year(scene.get("date")), 0)
    return parse_episode(scene.get("title") or "") or (0, 0)


def season_label(studio_id: Any, season: int) -> str:
    if runtime.SERIES_NUMBER_BY_DATE and _index is not None and str(studio_id) in _index.by_date:
        return str(season) if season else "Undated"
    return f"Season {season}" if season else "Specials"


def in_episode_order(scenes: List[dict], studio_id: str) -> List[dict]:
    """Order a studio's scenes by number when it is numbered by date; other
    studios keep the order they came in."""
    if runtime.SERIES_NUMBER_BY_DATE and _index is not None and str(studio_id) in _index.by_date:
        return sorted(scenes, key=lambda s: (episode_numbers(s, studio_id), _id_key(s.get("id"))))
    return scenes


class SeriesNumberingMiddleware:
    """Have the index ready before a handler builds items. Pure ASGI."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and not any(
                part in scope["path"] for part in ("/Images/", "/Videos/", "/System/", "/Sessions/")):
            await ensure_index()
        await self.app(scope, receive, send)
