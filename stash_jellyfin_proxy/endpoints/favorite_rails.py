"""Favorite rails for type-specific `IsFavorite` requests.

Infuse (and other Jellyfin clients) build their favorites screen from one
global `/Items?filters=IsFavorite&includeItemTypes=<T>` probe per type.
The global Items handler only serves Movie/Video, so the Series, Episode
and BoxSet rails used to come back empty. This module answers them:

 - Series  → SERIES-tagged studios with Stash's native `favorite` flag
 - Episode → FAVORITE_TAG scenes whose studio (or an ancestor) is a series
 - BoxSet  → Stash tags with the native `favorite` flag (plumbing tags
             such as FAVORITE_TAG, SERIES_TAG and TAG_GROUPS excluded)

Episodes are excluded from the Movie favorites rail (see
`series_studio_exclusion`) so a favorite episode shows up exactly once.
"""
import logging
from typing import Any, Dict, List, Optional, Tuple

from stash_jellyfin_proxy import runtime
from stash_jellyfin_proxy.mapping.scene import format_jellyfin_item
from stash_jellyfin_proxy.stash.client import stash_query
from stash_jellyfin_proxy.stash.tags import get_or_create_tag

logger = logging.getLogger("stash-jellyfin-proxy")

RAIL_KINDS = ("series", "episode", "boxset")


def favorite_rail_kind(include_types_lower: List[str]) -> Optional[str]:
    """Return the rail kind when the request asks for exactly one of the
    types this module serves, else None (caller falls through)."""
    if len(include_types_lower) != 1:
        return None
    kind = include_types_lower[0]
    return kind if kind in RAIL_KINDS else None


async def series_studio_ids() -> List[str]:
    """IDs of studios tagged SERIES_TAG. Callers cover their direct child
    studios with `depth: 1` on the studios criterion. Not -1: _SCENE_FIELDS
    only fetches studio + parent_studio, so is_series_scene can't see a
    deeper ancestor and would type such a scene Movie (audit §3.5)."""
    if not runtime.SERIES_TAG:
        return []
    tag_id = await get_or_create_tag(runtime.SERIES_TAG)
    if not tag_id:
        return []
    res = await stash_query(
        """query SeriesStudioIds($tid: [ID!]) {
            findStudios(studio_filter: {tags: {value: $tid, modifier: INCLUDES}}, filter: {per_page: -1}) {
                studios { id }
            }
        }""",
        {"tid": [tag_id]},
    )
    studios = (res or {}).get("data", {}).get("findStudios", {}).get("studios", []) or []
    return [s["id"] for s in studios]


async def series_studio_exclusion() -> Tuple[Optional[str], Dict[str, Any]]:
    """scene_filter part that drops series episodes. Stash's EXCLUDES keeps
    scenes without a studio, so non-series scenes are unaffected."""
    ids = await series_studio_ids()
    if not ids:
        return None, {}
    return ("studios: {value: $_filter_series_studios, modifier: EXCLUDES, depth: 1}",
            {"_filter_series_studios": ids})


def _excluded_tag_names() -> set:
    out = set()
    for name in (runtime.SERIES_TAG, runtime.FAVORITE_TAG,
                 runtime.GENRE_PARENT_TAG, runtime.PLAYLIST_PARENT_TAG):
        if name:
            out.add(name.strip().lower())
    for tg in runtime.TAG_GROUPS or []:
        out.add(tg.strip().lower())
    return out


def _series_item(studio: Dict[str, Any]) -> Dict[str, Any]:
    item_id = f"series-{studio['id']}"
    return {
        "Name": studio["name"],
        "Id": item_id,
        "ServerId": runtime.SERVER_ID,
        "Type": "Series",
        "IsFolder": True,
        "ChildCount": studio.get("scene_count", 0),
        "RecursiveItemCount": studio.get("scene_count", 0),
        "PrimaryImageAspectRatio": 0.6667,
        "ImageTags": {"Primary": "img"},
        "ImageBlurHashes": {"Primary": {"img": "000000"}, "Backdrop": {"img": "000000"}},
        "BackdropImageTags": ["img"],
        "UserData": {"PlaybackPositionTicks": 0, "PlayCount": 0,
                     "IsFavorite": True, "Played": False, "Key": item_id},
    }


def _tag_item(tag: Dict[str, Any]) -> Dict[str, Any]:
    item_id = f"tagitem-{tag['id']}"
    return {
        "Name": tag["name"],
        "Id": item_id,
        "ServerId": runtime.SERVER_ID,
        "Type": "BoxSet",
        "IsFolder": True,
        "CollectionType": "movies",
        "ChildCount": tag.get("scene_count", 0),
        "RecursiveItemCount": tag.get("scene_count", 0),
        "PrimaryImageAspectRatio": 0.6667,
        "ImageTags": {"Primary": "img"},
        "ImageBlurHashes": {"Primary": {"img": "000000"}},
        "BackdropImageTags": [],
        "UserData": {"PlaybackPositionTicks": 0, "PlayCount": 0,
                     "IsFavorite": True, "Played": False, "Key": item_id},
    }


async def _series_rail(start_index, limit, folder_sort, folder_dir):
    if not runtime.SERIES_TAG:
        return [], 0
    tag_id = await get_or_create_tag(runtime.SERIES_TAG)
    if not tag_id:
        return [], 0
    page = (start_index // limit) + 1
    res = await stash_query(
        """query FavSeries($tid: [ID!], $page: Int!, $per_page: Int!, $sort: String!, $direction: SortDirectionEnum!) {
            findStudios(
                studio_filter: {favorite: true, tags: {value: $tid, modifier: INCLUDES}},
                filter: {page: $page, per_page: $per_page, sort: $sort, direction: $direction}
            ) { count studios { id name scene_count } }
        }""",
        {"tid": [tag_id], "page": page, "per_page": limit, "sort": folder_sort, "direction": folder_dir},
    )
    data = (res or {}).get("data", {}).get("findStudios", {}) or {}
    return [_series_item(s) for s in data.get("studios", []) or []], data.get("count", 0)


async def _episode_rail(start_index, limit, scene_fields, sort_field, sort_direction):
    if not runtime.FAVORITE_TAG:
        return [], 0
    fav_id = await get_or_create_tag(runtime.FAVORITE_TAG)
    studio_ids = await series_studio_ids()
    if not fav_id or not studio_ids:
        return [], 0
    page = (start_index // limit) + 1
    res = await stash_query(
        f"""query FavEpisodes($fav: [ID!], $sids: [ID!], $page: Int!, $per_page: Int!, $sort: String!, $direction: SortDirectionEnum!) {{
            findScenes(
                scene_filter: {{tags: {{value: $fav, modifier: INCLUDES, depth: -1}},
                               studios: {{value: $sids, modifier: INCLUDES, depth: 1}}}},
                filter: {{page: $page, per_page: $per_page, sort: $sort, direction: $direction}}
            ) {{ count scenes {{ {scene_fields} }} }}
        }}""",
        {"fav": [fav_id], "sids": studio_ids, "page": page, "per_page": limit,
         "sort": sort_field, "direction": sort_direction},
    )
    data = (res or {}).get("data", {}).get("findScenes", {}) or {}
    return [format_jellyfin_item(s) for s in data.get("scenes", []) or []], data.get("count", 0)


async def _boxset_rail(start_index, limit, folder_sort, folder_dir):
    # Favorite tags are few; fetch all so plumbing tags can be dropped
    # without breaking TotalRecordCount / paging.
    res = await stash_query(
        """query FavTags($sort: String!, $direction: SortDirectionEnum!) {
            findTags(tag_filter: {favorite: true}, filter: {per_page: -1, sort: $sort, direction: $direction}) {
                tags { id name scene_count }
            }
        }""",
        {"sort": folder_sort, "direction": folder_dir},
    )
    tags = (res or {}).get("data", {}).get("findTags", {}).get("tags", []) or []
    excluded = _excluded_tag_names()
    tags = [t for t in tags if (t.get("name") or "").strip().lower() not in excluded]
    return [_tag_item(t) for t in tags[start_index:start_index + limit]], len(tags)


async def favorite_rail(kind: str, start_index: int, limit: int, *,
                        scene_fields: str, sort_field: str, sort_direction: str,
                        folder_sort: str, folder_dir: str):
    """Return (items, total_count) for a favorites rail of the given kind."""
    try:
        if kind == "series":
            items, total = await _series_rail(start_index, limit, folder_sort, folder_dir)
        elif kind == "episode":
            items, total = await _episode_rail(start_index, limit, scene_fields, sort_field, sort_direction)
        elif kind == "boxset":
            items, total = await _boxset_rail(start_index, limit, folder_sort, folder_dir)
        else:
            return [], 0
    except Exception as e:
        logger.error(f"Favorite rail '{kind}' failed: {e}")
        return [], 0
    logger.debug(f"Favorite rail '{kind}': {len(items)} items (total {total})")
    return items, total
