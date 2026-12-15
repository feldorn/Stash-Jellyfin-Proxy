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
