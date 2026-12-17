"""Favorites rails for Infuse's per-type IsFavorite probes (Series,
Episode, BoxSet) and the matching favorite toggles."""
import asyncio

import pytest

from stash_jellyfin_proxy import runtime
from stash_jellyfin_proxy.endpoints import favorite_rails, user_actions


def test_rail_kind_only_for_single_supported_type():
    assert favorite_rails.favorite_rail_kind(["series"]) == "series"
    assert favorite_rails.favorite_rail_kind(["episode"]) == "episode"
    assert favorite_rails.favorite_rail_kind(["boxset"]) == "boxset"
    assert favorite_rails.favorite_rail_kind(["movie"]) is None
    assert favorite_rails.favorite_rail_kind(["series", "movie"]) is None
    assert favorite_rails.favorite_rail_kind([]) is None


@pytest.fixture
def plumbing(monkeypatch):
    monkeypatch.setattr(runtime, "SERIES_TAG", "SERIES")
    monkeypatch.setattr(runtime, "FAVORITE_TAG", "Favorites")
    monkeypatch.setattr(runtime, "TAG_GROUPS", ["Watchlist"])


def test_boxset_rail_drops_plumbing_tags_and_pages(monkeypatch, plumbing):
    tags = [{"id": str(i), "name": n, "scene_count": i}
            for i, n in enumerate(["favorites", "Beach", "Series", "Watchlist", "Pool", "Gym"])]

    async def fake_query(q, v=None):
        return {"data": {"findTags": {"tags": tags}}}

    monkeypatch.setattr(favorite_rails, "stash_query", fake_query)
    items, total = asyncio.run(favorite_rails.favorite_rail(
        "boxset", 1, 1, scene_fields="", sort_field="", sort_direction="ASC",
        folder_sort="name", folder_dir="ASC"))
    assert total == 3
    assert [i["Name"] for i in items] == ["Pool"]
    assert items[0]["Id"] == "tagitem-4"
    assert items[0]["IsFolder"] is True and items[0]["Type"] == "BoxSet"
    assert items[0]["UserData"]["IsFavorite"] is True


def test_series_exclusion_empty_without_series_studios(monkeypatch, plumbing):
    async def no_ids():
        return []
    monkeypatch.setattr(favorite_rails, "series_studio_ids", no_ids)
    assert asyncio.run(favorite_rails.series_studio_exclusion()) == (None, {})


def _call(endpoint, item_id):
    class Req:
        path_params = {"item_id": item_id}
    return asyncio.run(endpoint(Req()))


def test_series_and_tag_toggles_write_native_flags(monkeypatch):
    calls = []

    async def fake_query(q, v=None):
        calls.append((q, v))
        return {"data": {}}

    monkeypatch.setattr(user_actions, "stash_query", fake_query)
    _call(user_actions.endpoint_user_item_favorite, "series-42")
    _call(user_actions.endpoint_user_item_unfavorite, "tagitem-7")
    assert "studioUpdate" in calls[0][0]
    assert calls[0][1] == {"input": {"id": "42", "favorite": True}}
    assert "tagUpdate" in calls[1][0]
    assert calls[1][1] == {"input": {"id": "7", "favorite": False}}


def test_series_exclusion_covers_one_studio_level(monkeypatch, plumbing):
    """depth: 1, not -1: the scene mapper only sees studio + parent_studio,
    so deeper descendants must stay Movies (audit §3.5 consistency)."""
    async def ids():
        return ["12"]
    monkeypatch.setattr(favorite_rails, "series_studio_ids", ids)
    part, variables = asyncio.run(favorite_rails.series_studio_exclusion())
    assert "EXCLUDES, depth: 1}" in part
    assert variables == {"_filter_series_studios": ["12"]}
