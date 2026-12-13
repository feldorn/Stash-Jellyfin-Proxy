"""WATCH_STATE_READ_FILTERS: played filters and play-based sorting (variant A)."""
import asyncio
from types import SimpleNamespace

import pytest
from starlette.datastructures import QueryParams

from stash_jellyfin_proxy import runtime
from stash_jellyfin_proxy.endpoints.items import _filter_clause
from stash_jellyfin_proxy.stash.query_helpers import get_stash_sort_params


def _req(query: str = ""):
    return SimpleNamespace(query_params=QueryParams(query))


@pytest.fixture(autouse=True)
def _flags(monkeypatch):
    monkeypatch.setattr(runtime, "WATCH_STATE_READ_FILTERS", True)
    monkeypatch.setattr(runtime, "SCENES_DEFAULT_SORT", "DateCreated")
    monkeypatch.setattr(runtime, "TAG_GROUPS_DEFAULT_SORT", "PlayCount")


def _parts(**kw):
    parts, _vars = asyncio.run(_filter_clause(_req(), **kw))
    return parts


def test_filter_on_played_unchanged():
    assert "play_count: {value: 0, modifier: GREATER_THAN}" in _parts(filter_played=True)


def test_filter_off_played_matches_nothing(monkeypatch):
    monkeypatch.setattr(runtime, "WATCH_STATE_READ_FILTERS", False)
    assert _parts(filter_played=True) == ["play_count: {value: -1, modifier: EQUALS}"]


def test_filter_off_unplayed_no_part(monkeypatch):
    monkeypatch.setattr(runtime, "WATCH_STATE_READ_FILTERS", False)
    assert _parts(filter_unplayed=True) == []


def test_filter_off_played_and_unplayed_together(monkeypatch):
    # The endpoint turns "IsPlayed,IsUnplayed" into played=False, unplayed=True.
    monkeypatch.setattr(runtime, "WATCH_STATE_READ_FILTERS", False)
    assert _parts(filter_played=False, filter_unplayed=True) == []


def test_sort_playcount_kept_when_on():
    assert get_stash_sort_params(_req("SortBy=PlayCount"))[0] == "play_count"
    assert get_stash_sort_params(_req("SortBy=DatePlayed"))[0] == "last_played_at"


def test_sort_playcount_falls_back_when_off(monkeypatch):
    monkeypatch.setattr(runtime, "WATCH_STATE_READ_FILTERS", False)
    assert get_stash_sort_params(_req("SortBy=PlayCount")) == ("date", "DESC")
    assert get_stash_sort_params(_req("SortBy=DatePlayed"))[0] == "date"


def test_default_playcount_sort_falls_back(monkeypatch):
    monkeypatch.setattr(runtime, "WATCH_STATE_READ_FILTERS", False)
    assert get_stash_sort_params(_req("ParentId=tag-x"))[0] == "date"


def test_non_play_sort_unaffected_when_off(monkeypatch):
    monkeypatch.setattr(runtime, "WATCH_STATE_READ_FILTERS", False)
    assert get_stash_sort_params(_req("SortBy=SortName"))[0] == "title"


# --- Endpoint level: global Movie rail with Filters=IsUnplayed ---

def test_movie_rail_unplayed_filter_off_still_returns_scenes(monkeypatch):
    """Swiftfin's filter drawer sends IncludeItemTypes=Movie&Filters=IsUnplayed.
    With READ_FILTERS off, "Unplayed" means everything — but still scenes,
    never the Groups/BoxSets list the unfiltered Movie rail returns."""
    from starlette.requests import Request
    from stash_jellyfin_proxy.endpoints import items as items_mod

    queries = []

    async def fake_query(query, variables=None):
        queries.append(query)
        if "findScenes" in query:
            return {"data": {"findScenes": {"count": 0, "scenes": []}}}
        if "findMovies" in query:
            return {"data": {"findMovies": {"count": 0, "movies": []}}}
        return {"data": {}}

    import sys
    from stash_jellyfin_proxy.stash import client as client_mod
    original = client_mod.stash_query
    for mod in list(sys.modules.values()):
        if getattr(mod, "__name__", "").startswith("stash_jellyfin_proxy") \
                and getattr(mod, "stash_query", None) is original:
            monkeypatch.setattr(mod, "stash_query", fake_query)
    monkeypatch.setattr(runtime, "WATCH_STATE_READ_FILTERS", False)
    request = Request({"type": "http", "method": "GET", "path": "/Items",
                       "query_string": b"IncludeItemTypes=Movie&Filters=IsUnplayed&Recursive=true",
                       "headers": [], "path_params": {}})
    asyncio.run(items_mod.endpoint_items(request))
    assert any("findScenes" in q for q in queries)
    assert not any("findMovies" in q for q in queries)
