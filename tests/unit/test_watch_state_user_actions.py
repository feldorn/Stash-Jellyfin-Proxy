"""Watch-state sync toggles on the manual played/unplayed endpoints."""
import asyncio
import json
from types import SimpleNamespace

import pytest

from stash_jellyfin_proxy import runtime
from stash_jellyfin_proxy.endpoints import user_actions


@pytest.fixture
def stash_calls(monkeypatch):
    calls = []

    async def fake_query(query, variables=None):
        calls.append((query, variables))
        if "sceneAddPlay" in query:
            return {"data": {"sceneAddPlay": {"count": 1}}}
        if "sceneDeletePlay" in query:
            return {"data": {"sceneDeletePlay": {"count": 0}}}
        return {"data": {}}

    monkeypatch.setattr(user_actions, "stash_query", fake_query)
    for key in runtime.WATCH_STATE_KEYS:
        monkeypatch.setattr(runtime, key, True)
    return calls


def _call(endpoint, item_id="scene-7"):
    request = SimpleNamespace(path_params={"item_id": item_id})
    response = asyncio.run(endpoint(request))
    return json.loads(response.body)


def test_mark_played_response_when_read_on(stash_calls):
    assert _call(user_actions.endpoint_user_played_items)["Played"] is True


def test_mark_played_response_when_read_off(stash_calls, monkeypatch):
    monkeypatch.setattr(runtime, "WATCH_STATE_READ_PLAYED", False)
    body = _call(user_actions.endpoint_user_played_items)
    assert body["Played"] is False
    assert body["PlayCount"] == 0


def test_manual_played_on_mutates(stash_calls):
    _call(user_actions.endpoint_user_played_items)
    assert any("sceneAddPlay" in q for q, _ in stash_calls)


def test_manual_played_off_no_mutation(stash_calls, monkeypatch):
    monkeypatch.setattr(runtime, "WATCH_STATE_WRITE_MANUAL", False)
    body = _call(user_actions.endpoint_user_played_items)
    assert stash_calls == []
    assert body == {"PlayCount": 1, "Played": True, "IsFavorite": False, "PlaybackPositionTicks": 0}


def test_manual_unplayed_off_no_mutation(stash_calls, monkeypatch):
    monkeypatch.setattr(runtime, "WATCH_STATE_WRITE_MANUAL", False)
    body = _call(user_actions.endpoint_user_unplayed_items)
    assert stash_calls == []
    assert body == {"PlayCount": 0, "Played": False, "IsFavorite": False, "PlaybackPositionTicks": 0}


# Legacy /Users/{id}/PlayingItems/{id} are playback start/stop reports,
# so they follow WATCH_STATE_WRITE_PLAYS, not the manual-mark toggle.

def test_playing_items_plays_off_no_mutation(stash_calls, monkeypatch):
    monkeypatch.setattr(runtime, "WATCH_STATE_WRITE_PLAYS", False)
    _call(user_actions.endpoint_user_playing_items)
    assert stash_calls == []


def test_playing_items_ignores_manual_toggle(stash_calls, monkeypatch):
    monkeypatch.setattr(runtime, "WATCH_STATE_WRITE_MANUAL", False)
    _call(user_actions.endpoint_user_playing_items)
    assert any("sceneAddPlay" in q for q, _ in stash_calls)
