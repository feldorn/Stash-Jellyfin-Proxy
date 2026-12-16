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


# --- personIds resolution -------------------------------------------------------

import json as _json

from stash_jellyfin_proxy.endpoints.items import person_filter


@pytest.mark.parametrize("pid,expected", [
    ("person-12", ("performers", "12")),
    ("performer-12", ("performers", "12")),
    ("12", ("performers", "12")),
    ("studio-163", ("studios", "163")),
    ("tagitem-42", ("tags", "42")),
])
def test_person_filter(pid, expected):
    assert person_filter(pid) == expected


def _run_person_ids(monkeypatch, pid):
    from starlette.requests import Request
    from stash_jellyfin_proxy.endpoints import items as items_mod
    from stash_jellyfin_proxy.stash import client as client_mod
    import sys

    calls = []

    async def fake_query(query, variables=None):
        calls.append((query, variables))
        if "findScenes" in query:
            scenes = [] if "count }" in query else [dict(_SCENE)]
            return {"data": {"findScenes": {"count": 1, "scenes": scenes}}}
        return {"data": {}}

    original = client_mod.stash_query
    for mod in list(sys.modules.values()):
        if getattr(mod, "__name__", "").startswith("stash_jellyfin_proxy") \
                and getattr(mod, "stash_query", None) is original:
            monkeypatch.setattr(mod, "stash_query", fake_query)
    qs = f"includeItemTypes=Series,Movie,MusicVideo,Video&personIds={pid}&recursive=true"
    request = Request({"type": "http", "method": "GET", "path": "/Items",
                       "query_string": qs.encode(), "headers": [], "path_params": {}})
    resp = asyncio.run(items_mod.endpoint_items(request))
    return calls, _json.loads(resp.body)


@pytest.mark.parametrize("pid,key,raw", [
    ("studio-163", "studios", "163"),
    ("tagitem-42", "tags", "42"),
    ("person-3", "performers", "3"),
])
def test_person_ids_queries_matching_stash_filter(monkeypatch, pid, key, raw):
    calls, body = _run_person_ids(monkeypatch, pid)
    scene_calls = [(q, v) for q, v in calls if "findScenes" in q]
    assert scene_calls and all(f"{key}: {{value: $pid" in q for q, _ in scene_calls)
    assert all(v["pid"] == [raw] for _, v in scene_calls)
    assert body["TotalRecordCount"] == 1
    assert body["Items"][0]["Id"] == "scene-5"


# --- Web UI API -------------------------------------------------------------------

def test_profile_dict_exposes_cast_switches():
    from stash_jellyfin_proxy.ui.api import _profile_dict
    d = _profile_dict(Profile(name="infuse", user_agent_match="Infuse", performer_type="Person",
                              poster_format="portrait", cast_studio=True))
    assert d["castStudio"] is True and d["castTags"] is False


def test_save_profile_writes_cast_switches(monkeypatch):
    from starlette.requests import Request
    from stash_jellyfin_proxy.ui import api

    written = {}
    monkeypatch.setattr(api, "_rewrite_player_sections", lambda upd: written.update(upd))
    monkeypatch.setattr(runtime, "config_sections", {
        "player.infuse": {"user_agent_match": "Infuse", "cast_tags": "true"}})
    body = _json.dumps({"name": "infuse", "userAgentMatch": "Infuse", "performerType": "Person",
                        "posterFormat": "portrait", "castStudio": True, "castTags": False}).encode()

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    req = Request({"type": "http", "method": "POST", "path": "/api/players/profile",
                   "headers": [], "query_string": b""}, receive)
    asyncio.run(api.ui_api_players_save_profile(req))
    assert written["player.infuse"]["cast_studio"] == "true"
    assert written["player.infuse"]["cast_tags"] == "false"


def test_rewrite_keeps_cast_keys(monkeypatch, tmp_path):
    from stash_jellyfin_proxy.ui import api
    cfg = tmp_path / "proxy.conf"
    cfg.write_text("STASH_URL = x\n\n[player.infuse]\nuser_agent_match = Infuse\n", encoding="utf-8")
    monkeypatch.setattr(runtime, "CONFIG_FILE", str(cfg))
    monkeypatch.setattr(runtime, "config_sections", {})
    monkeypatch.setattr(runtime, "PLAYER_PROFILES", [])
    api._rewrite_player_sections({"player.infuse": {
        "user_agent_match": "Infuse", "cast_studio": "true", "cast_tags": "false"}})
    text = cfg.read_text(encoding="utf-8")
    assert "cast_studio = true" in text and "cast_tags = false" in text
    infuse = [p for p in runtime.PLAYER_PROFILES if p.name == "infuse"][0]
    assert infuse.cast_studio is True and infuse.cast_tags is False


# --- Shared Next Up cache must not leak one client's cast entries ---------------

def test_nextup_cache_not_shared_across_cast_settings(monkeypatch):
    import time
    from starlette.requests import Request
    from stash_jellyfin_proxy.endpoints import views

    async def no_warm():
        return None

    computed = []

    async def fake_compute(limit):
        prof = matcher.current_profile()
        computed.append(prof.cast_studio)
        return [{"Id": "scene-1", "cast": prof.cast_studio}]

    monkeypatch.setattr(views, "_warm_genre_snapshot", no_warm)
    monkeypatch.setattr(views, "_compute_nextup", fake_compute)
    monkeypatch.setattr(runtime, "WATCH_STATE_READ_NEXTUP", True)
    monkeypatch.setitem(views._NEXTUP_CACHE, "payload", None)
    monkeypatch.setitem(views._NEXTUP_CACHE, "expires", 0.0)
    req = Request({"type": "http", "method": "GET", "path": "/Shows/NextUp",
                   "query_string": b"", "headers": [], "path_params": {}})

    infuse = Profile(name="infuse", user_agent_match="Infuse", performer_type="Person",
                     poster_format="portrait", cast_studio=True)
    token = matcher.set_current_profile(infuse)
    try:
        first = _json.loads(asyncio.run(views.endpoint_shows_nextup(req)).body)["Items"]
    finally:
        matcher.reset_current_profile(token)
    other = _json.loads(asyncio.run(views.endpoint_shows_nextup(req)).body)["Items"]
    assert first[0]["cast"] is True
    assert other[0]["cast"] is False
    assert computed == [True, False]
