"""Readable UI font resolution for the player-facing application.

The in-game message font used to be pygame's ``font.Font(None, size)`` form,
which draws with whatever default face the platform reports and renders as an
unreadable speckle at the small sizes the 256x224 logical canvas uses.  This
module resolves a standard installed sans-serif face instead, in a fixed
preference order, and degrades back to the pygame default only when the host
has no usable font at all.
"""
from __future__ import annotations

import os
from typing import Any

#: Standard sans-serif families, most preferred first.  The order is a
#: portability compromise, not a style statement: each entry is resolved with
#: ``pygame.font.match_font`` against the host's installed fonts.
MESSAGE_FONT_FAMILIES: tuple[str, ...] = (
    "carlito", "calibri", "segoeui", "arial", "dejavusans", "liberationsans",
    "helvetica", "verdana", "tahoma", "notosans", "freesans",
)

#: Well-known font files used when a Windows host has no usable font index.
_WINDOWS_FONT_FILES: tuple[str, ...] = (
    "segoeui.ttf", "arial.ttf", "tahoma.ttf", "verdana.ttf",
)


def message_font_path(pg: Any) -> str | None:
    """Return the path of a standard readable font on this host, or ``None``.

    ``None`` means no candidate could be located, so callers should fall back
    to the pygame default face rather than fail at render time.
    """
    for family in MESSAGE_FONT_FAMILIES:
        try:
            path = pg.font.match_font(family)
        except Exception:
            path = None
        if path and os.path.isfile(path):
            return path
    windir = os.environ.get("WINDIR")
    if windir:
        fonts_dir = os.path.join(windir, "Fonts")
        for name in _WINDOWS_FONT_FILES:
            candidate = os.path.join(fonts_dir, name)
            if os.path.isfile(candidate):
                return candidate
    return None
