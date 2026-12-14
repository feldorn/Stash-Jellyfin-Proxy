"""Watch-state read toggles for Continue Watching, Next Up and the
recently-watched hero banner."""
import asyncio
import json
import time

import pytest
from starlette.requests import Request

from stash_jellyfin_proxy import runtime
from stash_jellyfin_proxy.endpoints import items, views


def _request(query: bytes = b""):
    return Request({"type": "http", "method": "GET", "path": "/", "query_string": query,
                    "headers": [], "path_params": {}})


@pytest.fixture
def recorder(monkeypatch):
    calls = []

    async def fake_query(query, variables=None):
        calls.append(query)
        return {"data": {"findScenes": {"count": 0, "scenes": []}}}

    async def no_warm():
        return None

    monkeypatch.setattr(views, "stash_query", fake_query)
    monkeypatch.setattr(items, "stash_query", fake_query)
    monkeypatch.setattr(views, "_warm_genre_snapshot", no_warm)
    for key in runtime.WATCH_STATE_KEYS:
        monkeypatch.setattr(runtime, key, True)
    return calls


def test_resume_on_queries_stash(recorder):
    asyncio.run(views.endpoint_user_items_resume(_request()))
    assert any("resume_time" in q for q in recorder)


def test_resume_off_returns_empty_without_query(recorder, monkeypatch):
    monkeypatch.setattr(runtime, "WATCH_STATE_READ_RESUME", False)
    resp = asyncio.run(views.endpoint_user_items_resume(_request()))
    assert json.loads(resp.body) == {"Items": [], "TotalRecordCount": 0, "StartIndex": 0}
    assert recorder == []


def test_nextup_off_ignores_warm_cache(recorder, monkeypatch):
    monkeypatch.setattr(runtime, "WATCH_STATE_READ_NEXTUP", False)
    monkeypatch.setitem(views._NEXTUP_CACHE, "payload", [{"Id": "scene-1"}])
    monkeypatch.setitem(views._NEXTUP_CACHE, "expires", time.monotonic() + 3600)
    resp = asyncio.run(views.endpoint_shows_nextup(_request()))
    assert json.loads(resp.body) == {"Items": [], "TotalRecordCount": 0}


def test_nextup_on_serves_cache(recorder, monkeypatch):
    monkeypatch.setitem(views._NEXTUP_CACHE, "payload", [{"Id": "scene-1"}])
    monkeypatch.setitem(views._NEXTUP_CACHE, "expires", time.monotonic() + 3600)
    resp = asyncio.run(views.endpoint_shows_nextup(_request()))
    assert json.loads(resp.body)["Items"] == [{"Id": "scene-1"}]


def test_hero_recently_watched_when_on(recorder, monkeypatch):
    monkeypatch.setattr(runtime, "HERO_SOURCE", "recently_watched")
    monkeypatch.setattr(runtime, "BANNER_MODE", "recent")
    asyncio.run(items._hero_pool("id", []))
    assert "last_played_at" in recorder[-1]


def test_hero_recently_watched_falls_back_to_recent_when_off(recorder, monkeypatch):
    monkeypatch.setattr(runtime, "WATCH_STATE_READ_RECENT", False)
    monkeypatch.setattr(runtime, "HERO_SOURCE", "recently_watched")
    monkeypatch.setattr(runtime, "BANNER_MODE", "recent")
    asyncio.run(items._hero_pool("id", []))
    assert len(recorder) == 1
    assert 'sort: "created_at"' in recorder[0]
    assert "last_played_at" not in recorder[0]
