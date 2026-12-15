"""Studio & tags as Cast & Crew links (Infuse): profile switches, mapping, personIds."""
import pytest

from stash_jellyfin_proxy.players.profiles import load_profiles


def _profiles(sections):
    return {p.name: p for p in load_profiles(sections)}


def test_cast_switches_default_off_for_every_profile():
    p = _profiles({
        "player.infuse": {"user_agent_match": "Infuse"},
        "player.default": {},
    })
    for name in ("infuse", "default"):
        assert p[name].cast_studio is False
        assert p[name].cast_tags is False


def test_cast_switches_parsed_independently():
    p = _profiles({
        "player.infuse": {"user_agent_match": "Infuse", "cast_studio": "true", "cast_tags": "false"},
        "player.default": {"cast_tags": "true"},
    })
    assert p["infuse"].cast_studio is True and p["infuse"].cast_tags is False
    assert p["default"].cast_studio is False and p["default"].cast_tags is True


# --- Request-scoped profile -------------------------------------------------

import asyncio

from stash_jellyfin_proxy import runtime
from stash_jellyfin_proxy.players import matcher


def test_current_profile_outside_request_is_default_with_switches_off():
    prof = matcher.current_profile()
    assert prof.cast_studio is False and prof.cast_tags is False


def test_middleware_sets_profile_from_user_agent(monkeypatch, tmp_path):
    from stash_jellyfin_proxy.middleware.profile import PlayerProfileMiddleware

    monkeypatch.setattr(runtime, "LOG_DIR", str(tmp_path))
    monkeypatch.setattr(runtime, "PLAYER_PROFILES", load_profiles({
        "player.infuse": {"user_agent_match": "Infuse", "cast_studio": "true"},
        "player.default": {},
    }))
    seen = []

    async def app(scope, receive, send):
        seen.append(matcher.current_profile().name)

    mw = PlayerProfileMiddleware(app)
    scope = {"type": "http", "headers": [(b"user-agent", b"Infuse-Direct/8.1")]}
    asyncio.run(mw(scope, None, None))
    assert seen == ["infuse"]
    # Reset after the request: nothing leaks into later code.
    assert matcher.current_profile().cast_studio is False
