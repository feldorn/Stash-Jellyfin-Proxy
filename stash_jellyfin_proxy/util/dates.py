"""Stash date → Jellyfin timestamp."""


def premiere_timestamp(date: str) -> str:
    """Full timestamp for a Stash date, which may be only YYYY or YYYY-MM.

    Missing parts become 01: clients reject an item over a malformed date
    (Infuse fails to open it at all)."""
    return f"{date}{'-01-01'[len(date) - 4:] if len(date) in (4, 7) else ''}T00:00:00.0000000Z"
