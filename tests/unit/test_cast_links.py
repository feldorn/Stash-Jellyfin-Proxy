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


# --- Mapping ------------------------------------------------------------------

from stash_jellyfin_proxy.mapping.scene import format_jellyfin_item
from stash_jellyfin_proxy.players.profiles import Profile

_SCENE = {
    "id": "5", "title": "T", "files": [{"path": "/x.mp4", "duration": 60}],
    "studio": {"id": "163", "name": "Sex Mex"},
    "tags": [{"id": "42", "name": "Brunette"}, {"id": "7", "name": "Anal"},
             {"id": "9", "name": "SERIES"}, {"id": "11", "name": "Hidden"}],
    "performers": [{"id": "3", "name": "A", "image_path": "x"}],
}
# Genre allow-list as the global genre settings would produce it: "Hidden"
# is not a genre, SERIES is a system tag.
_ALLOWED = {"brunette", "anal"}


def _item(monkeypatch, studio=False, tags=False):
    prof = Profile(name="infuse", user_agent_match="Infuse", performer_type="Person",
                   poster_format="portrait", cast_studio=studio, cast_tags=tags)
    token = matcher.set_current_profile(prof)
    try:
        return format_jellyfin_item(_SCENE, genre_allowed=_ALLOWED)
    finally:
        matcher.reset_current_profile(token)


def _cast(item):
    return [(p["Name"], p["Role"], p["Id"]) for p in item["People"]]


def test_switches_off_people_are_performers_only(monkeypatch):
    assert _cast(_item(monkeypatch)) == [("A", "", "person-3")]


def test_studio_switch_appends_studio_after_performers(monkeypatch):
    assert _cast(_item(monkeypatch, studio=True)) == [
        ("A", "", "person-3"), ("Sex Mex", "Studio", "studio-163")]


def test_tags_switch_appends_genres_in_genre_order(monkeypatch):
    item = _item(monkeypatch, tags=True)
    assert _cast(item) == [
        ("A", "", "person-3"), ("Anal", "Tag", "tagitem-7"), ("Brunette", "Tag", "tagitem-42")]
    assert [g for g in item["Genres"]] == ["Anal", "Brunette"]


def test_both_switches_order_performers_studio_tags(monkeypatch):
    assert [r for _, r, _ in _cast(_item(monkeypatch, studio=True, tags=True))] == [
        "", "Studio", "Tag", "Tag"]


def test_cast_entries_carry_image_tags(monkeypatch):
    extra = _item(monkeypatch, studio=True, tags=True)["People"][1:]
    for p in extra:
        assert p["Type"] == "Actor"
        assert p["ImageTags"]["Primary"] == p["PrimaryImageTag"]


def test_scene_without_performers_still_gets_cast(monkeypatch):
    prof = Profile(name="infuse", user_agent_match="Infuse", performer_type="Person",
                   poster_format="portrait", cast_studio=True)
    token = matcher.set_current_profile(prof)
    try:
        item = format_jellyfin_item(dict(_SCENE, performers=[]), genre_allowed=_ALLOWED)
    finally:
        matcher.reset_current_profile(token)
    assert _cast(item) == [("Sex Mex", "Studio", "studio-163")]


def test_etag_unchanged_when_switches_off_and_changes_when_on(monkeypatch):
    base = format_jellyfin_item(_SCENE, genre_allowed=_ALLOWED)["Etag"]
    assert _item(monkeypatch)["Etag"] == base
    assert _item(monkeypatch, studio=True)["Etag"] != base
    assert _item(monkeypatch, tags=True)["Etag"] != _item(monkeypatch, studio=True)["Etag"]
