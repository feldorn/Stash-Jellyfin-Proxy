"""Config plumbing for the WATCH_STATE_* toggles (watch-state sync)."""
from stash_jellyfin_proxy import runtime
from stash_jellyfin_proxy.config.bootstrap import _load_watch_state
from stash_jellyfin_proxy.ui import api

EXPECTED_KEYS = (
    "WATCH_STATE_READ_PLAYED",
    "WATCH_STATE_READ_PROGRESS",
    "WATCH_STATE_READ_RESUME",
    "WATCH_STATE_READ_RECENT",
    "WATCH_STATE_READ_NEXTUP",
    "WATCH_STATE_READ_FILTERS",
    "WATCH_STATE_WRITE_RESUME",
    "WATCH_STATE_WRITE_PLAYS",
    "WATCH_STATE_WRITE_MANUAL",
)


def test_runtime_defaults_all_true():
    assert runtime.WATCH_STATE_KEYS == EXPECTED_KEYS
    assert all(getattr(runtime, k) is True for k in runtime.WATCH_STATE_KEYS)


def test_keys_registered_live_bool():
    reg = {k: (attr, kind, default, live) for k, attr, kind, default, live in api._P5B_KEYS}
    for k in runtime.WATCH_STATE_KEYS:
        assert reg[k] == (k, "bool", True, True)


def test_apply_update_is_live(monkeypatch):
    monkeypatch.setattr(runtime, "WATCH_STATE_WRITE_PLAYS", True)
    assert api._p5b_apply_update("WATCH_STATE_WRITE_PLAYS", "false") is True
    assert runtime.WATCH_STATE_WRITE_PLAYS is False


def test_load_watch_state_defaults_when_absent():
    assert _load_watch_state({}) == {k: True for k in EXPECTED_KEYS}


def test_load_watch_state_reads_uppercase_keys():
    state = _load_watch_state({"WATCH_STATE_READ_NEXTUP": "false", "WATCH_STATE_WRITE_PLAYS": "no"})
    assert state["WATCH_STATE_READ_NEXTUP"] is False
    assert state["WATCH_STATE_WRITE_PLAYS"] is False
    assert all(v is True for k, v in state.items()
               if k not in ("WATCH_STATE_READ_NEXTUP", "WATCH_STATE_WRITE_PLAYS"))


def test_load_watch_state_tolerates_quoted_values():
    assert _load_watch_state({"WATCH_STATE_READ_PLAYED": '"false"'})["WATCH_STATE_READ_PLAYED"] is False


def test_first_run_defaults_preserve_old_behavior(tmp_path):
    """A config written on first start (no WATCH_STATE_* keys at all) and
    the shipped conf (keys only commented out) must both yield all-on."""
    from stash_jellyfin_proxy.config.loader import load_config
    from pathlib import Path
    shipped = Path(__file__).resolve().parents[2] / "stash_jellyfin_proxy.conf"
    cfg, _keys, _sections = load_config(str(shipped))
    assert _load_watch_state(cfg) == {k: True for k in EXPECTED_KEYS}
