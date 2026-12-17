"""LATEST_GROUPS gating and the per-library Recently Added rows."""
import asyncio
import json

import pytest
from starlette.requests import Request

from stash_jellyfin_proxy import runtime
from stash_jellyfin_proxy.endpoints import views


def _request(parent_id: str):
    return Request({"type": "http", "method": "GET", "path": "/",
                    "query_string": f"ParentId={parent_id}&Limit=5".encode(),
                    "headers": [], "path_params": {}})


@pytest.fixture
def stash(monkeypatch):
    calls = []

    async def fake_query(query, variables=None):
        calls.append(query)
        return {"data": {"findTags": {"tags": [
            {"id": "7", "name": "Outdoor", "scene_count": 3, "image_path": None, "favorite": True},
        ]}}}

    async def no_warm():
        return None

    monkeypatch.setattr(views, "stash_query", fake_query)
    monkeypatch.setattr(views, "_warm_genre_snapshot", no_warm)
    monkeypatch.setattr(runtime, "TAG_GROUPS", ["Watchlist", "German"])
    monkeypatch.setattr(runtime, "PLAYLIST_PARENT_TAG", "")
    return calls


@pytest.mark.parametrize("groups,parent_id,expected", [
    ([], "root-studios", True),
    (["Scenes"], "root-scenes", True),
    (["Scenes"], "root-studios", False),
    (["Scenes", "Studios"], "root-studios", True),
    (["performers"], "root-performers", True),
    (["Groups"], "root-groups", True),
    (["Tags"], "root-tags", True),
    (["Scenes"], "tag-german", False),
    (["german"], "tag-german", True),
    (["Watchlist"], "tag-watchlist", True),
    (["Scenes"], "root-series", False),
])
def test_is_in_latest_groups(stash, monkeypatch, groups, parent_id, expected):
    monkeypatch.setattr(runtime, "LATEST_GROUPS", groups)
    assert views.is_in_latest_groups(parent_id) is expected


def test_skipped_library_does_not_query_stash(stash, monkeypatch):
    monkeypatch.setattr(runtime, "LATEST_GROUPS", ["Scenes"])
    res = asyncio.run(views.endpoint_latest_items(_request("root-studios")))
    assert json.loads(res.body) == []
    assert stash == []


def test_tags_library_returns_newest_tags(stash, monkeypatch):
    monkeypatch.setattr(runtime, "LATEST_GROUPS", [])
    res = asyncio.run(views.endpoint_latest_items(_request("root-tags")))
    items = json.loads(res.body)
    assert any("findTags" in q and "created_at" in q for q in stash)
    assert [i["Id"] for i in items] == ["tagitem-7"]
    assert items[0]["IsFolder"] is True
    assert items[0]["UserData"]["IsFavorite"] is True


def test_tags_library_hides_playlist_tags(monkeypatch):
    """The playlist parent and its children stay out of the Tags row,
    as they do in Tags > All Tags."""
    seen = []

    async def fake_query(query, variables=None):
        seen.append((query, variables))
        return {"data": {"findTags": {"tags": [
            {"id": "50", "name": "Playlists", "scene_count": 9, "image_path": None, "favorite": False},
            {"id": "7", "name": "Outdoor", "scene_count": 3, "image_path": None, "favorite": False},
        ]}}}

    async def fake_tag(name):
        assert name == "Playlists"
        return "50"

    async def no_warm():
        return None

    monkeypatch.setattr(views, "stash_query", fake_query)
    monkeypatch.setattr(views, "get_or_create_tag", fake_tag)
    monkeypatch.setattr(views, "_warm_genre_snapshot", no_warm)
    monkeypatch.setattr(runtime, "PLAYLIST_PARENT_TAG", "Playlists")
    monkeypatch.setattr(runtime, "LATEST_GROUPS", [])
    res = asyncio.run(views.endpoint_latest_items(_request("root-tags")))
    assert [i["Id"] for i in json.loads(res.body)] == ["tagitem-7"]
    query, variables = seen[0]
    assert "EXCLUDES" in query and variables["hidden"] == ["50"]


def test_series_row_named_by_latest_groups(monkeypatch):
    monkeypatch.setattr(runtime, "LATEST_GROUPS", ["Scenes", "Series"])
    assert views.is_in_latest_groups("root-series") is True
    monkeypatch.setattr(runtime, "LATEST_GROUPS", ["Scenes"])
    assert views.is_in_latest_groups("root-series") is False


def test_series_row_returns_newest_episodes(monkeypatch):
    queries = []

    async def fake_query(query, variables=None):
        queries.append((query, variables))
        if "SeriesStudioIds" in query:
            return {"data": {"findStudios": {"studios": [{"id": "1826"}]}}}
        return {"data": {"findScenes": {"scenes": [
            {"id": "5", "title": "Show - S01:E02", "files": [],
             "studio": {"id": "1151", "name": "Sub", "tags": [],
                        "parent_studio": {"id": "1826", "name": "Net", "tags": [{"name": "Series"}]}},
             "tags": [], "performers": []},
        ]}}}

    async def fake_tag(name):
        return "882"

    async def no_warm():
        return None

    monkeypatch.setattr(views, "stash_query", fake_query)
    monkeypatch.setattr(views, "get_or_create_tag", fake_tag)
    monkeypatch.setattr(views, "_warm_genre_snapshot", no_warm)
    monkeypatch.setattr(runtime, "LATEST_GROUPS", [])
    monkeypatch.setattr(runtime, "SERIES_TAG", "Series")
    resp = asyncio.run(views.endpoint_latest_items(_request("root-series")))
    items = json.loads(resp.body)
    assert [i["Id"] for i in items] == ["scene-5"]
    assert items[0]["Type"] == "Episode"
    assert "depth: 1}" in queries[-1][0] and queries[-1][1]["sids"] == ["1826"]
