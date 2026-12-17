"""Palette mode: paint the whole running look in one chosen colour.

The preset keeps its timing, brightness and pattern. Only the colour of every
lit fixture is replaced. Live effects (strobe, sweep, hits) compose on top and
keep their own colours.
"""

from __future__ import annotations

import re
from dataclasses import replace

from orng_led.engine.intents import BarIntent, BeamIntent, ParIntent, Rgbw, StageIntent

DEFAULT_PALETTE_HEX = "#ff6b00"
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def normalize_hex(value: object) -> str | None:
    """Return ``#rrggbb`` (lower case) or None when the value is not a colour."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not _HEX.match(text):
        return None
    return text.lower()


def hex_to_rgb(value: str) -> tuple[float, float, float]:
    text = normalize_hex(value) or DEFAULT_PALETTE_HEX
    return (
        int(text[1:3], 16) / 255.0,
        int(text[3:5], 16) / 255.0,
        int(text[5:7], 16) / 255.0,
    )


def _peak(color: Rgbw) -> float:
    return max(color.r, color.g, color.b, color.w)


def recolor_stage(base: StageIntent, rgb: tuple[float, float, float]) -> StageIntent:
    """Replace the colour of every lit fixture, keeping how bright it was.

    RGB fixtures (PAR, moving head) get the target scaled by the old colour's
    peak, so a dim part of the look stays dim. LED bars pick a wheel colour
    nearest to the target, so they get it at full value: their brightness is
    the dimmer and segment level, not the colour.
    """
    peak = max(rgb)
    if peak <= 0.0:
        return base
    unit = Rgbw(r=rgb[0] / peak, g=rgb[1] / peak, b=rgb[2] / peak)
    fixtures = {}
    for fixture_id, intent in base.fixtures.items():
        if not isinstance(intent, ParIntent | BarIntent | BeamIntent):
            fixtures[fixture_id] = intent
            continue
        level = min(1.0, _peak(intent.color))
        if level <= 0.0:
            fixtures[fixture_id] = intent
        elif isinstance(intent, BarIntent):
            fixtures[fixture_id] = replace(intent, color=unit)
        else:
            fixtures[fixture_id] = replace(intent, color=unit.scaled(level))
    return replace(base, fixtures=fixtures)
