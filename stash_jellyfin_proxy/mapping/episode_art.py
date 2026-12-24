"""Scene-bound series/season ids (player-profile switch episode_own_artwork).

Infuse draws an Episode with its Season's Primary and its Series' Backdrop,
so outside its series every scene of a SERIES studio shows the studio image.
With the switch on, such an Episode points at `series-<studio>s<scene>` and
`season-<studio>-<n>s<scene>` instead. EpisodeArtMiddleware resolves images
of those ids to the scene and everything else to the real series/season.
"""
import re
from typing import Any, Optional, Tuple

_PLAIN = r"(?:series-\d+|season-\d+-\d+)"
_PLAIN_RE = re.compile(_PLAIN)
_BOUND_RE = re.compile(rf"({_PLAIN})s(\d+)")


def split_bound_id(value: str) -> Tuple[str, Optional[str]]:
    """`series-28s5` -> (`series-28`, `5`); any other id -> (id, None)."""
    m = _BOUND_RE.fullmatch(value)
    return (m.group(1), m.group(2)) if m else (value, None)


def bind_ids(data: Any, scene_id: str) -> Any:
    """Bind every plain series/season id in a JSON-like structure to a scene,
    so a client that asked for a bound id gets matching ids back."""
    if isinstance(data, dict):
        return {k: bind_ids(v, scene_id) for k, v in data.items()}
    if isinstance(data, list):
        return [bind_ids(v, scene_id) for v in data]
    if isinstance(data, str) and _PLAIN_RE.fullmatch(data):
        return f"{data}s{scene_id}"
    return data
