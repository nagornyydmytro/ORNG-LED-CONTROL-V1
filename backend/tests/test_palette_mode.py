"""Palette mode paints the running look in one colour and keeps its brightness."""

from __future__ import annotations

import pytest

from orng_led.api.runtime import AppRuntime
from orng_led.engine.intents import BarIntent, BeamIntent, ParIntent, Rgbw, StageIntent
from orng_led.engine.palette_mode import hex_to_rgb, normalize_hex, recolor_stage
from orng_led.output.mock import MockTransport


def _runtime() -> AppRuntime:
    runtime = AppRuntime.create(autostart_loop=False)
    assert isinstance(runtime.output.transport, MockTransport)
    runtime.engine.set_blackout(False)
    return runtime


def test_hex_helpers() -> None:
    assert normalize_hex("#FF00aa") == "#ff00aa"
    assert normalize_hex("ff00aa") is None
    assert normalize_hex(None) is None
    assert hex_to_rgb("#0000ff") == (0.0, 0.0, 1.0)


def test_recolor_keeps_level_and_dark_fixtures() -> None:
    stage = StageIntent(
        fixtures={
            "par": ParIntent(color=Rgbw(r=0.5, g=0.0, b=0.0), intensity=0.8),
            "off": ParIntent(color=Rgbw(), intensity=0.0),
            "bar": BarIntent(color=Rgbw(r=1.0, g=0.4, b=0.0), dimmer=0.6, whole=True),
            "beam": BeamIntent(color=Rgbw(r=1.0, g=1.0, b=1.0), dimmer=0.9),
        }
    )
    out = recolor_stage(stage, (0.0, 0.0, 1.0))
    par = out.fixtures["par"]
    assert (par.color.r, par.color.g, par.color.b) == (0.0, 0.0, 0.5)
    assert par.intensity == 0.8
    assert out.fixtures["off"] == stage.fixtures["off"]
    bar = out.fixtures["bar"]
    assert (bar.color.r, bar.color.g, bar.color.b) == (0.0, 0.0, 1.0)
    assert bar.dimmer == 0.6
    beam = out.fixtures["beam"]
    assert (beam.color.r, beam.color.g, beam.color.b) == (0.0, 0.0, 1.0)


def test_palette_changes_frame_and_off_restores_it() -> None:
    runtime = _runtime()
    runtime.engine.select_preset("A01", reset_clock=True)
    runtime.apply_pause(True)
    runtime.engine.tick(dt_s=0.3)
    original = list(runtime.engine.render_at(runtime.engine.clock.time(), dt_s=0.0).frame)
    state, _ = runtime.apply_palette(True, "#0000ff")
    assert state.engine.palette_on is True
    assert state.engine.palette_hex == "#0000ff"
    painted = list(runtime.engine.render_at(runtime.engine.clock.time(), dt_s=0.0).frame)
    assert painted != original
    assert sum(painted) > 0
    state, _ = runtime.apply_palette(False)
    assert state.engine.palette_on is False
    assert state.engine.palette_hex == "#0000ff"
    restored = list(runtime.engine.render_at(runtime.engine.clock.time(), dt_s=0.0).frame)
    assert restored == original


def test_palette_survives_preset_switch_and_rejects_bad_colour() -> None:
    runtime = _runtime()
    runtime.apply_palette(True, "#ff0000")
    runtime.engine.select_preset("A01", reset_clock=True)
    assert runtime.engine.overlays.palette_on is True
    with pytest.raises(ValueError):
        runtime.apply_palette(True, "red")
    assert runtime.engine.overlays.palette_hex == "#ff0000"


def test_cloud_palette_command_ack() -> None:
    import asyncio
    import json

    from orng_led.cloud.agent import CloudDeviceAgent

    class Sock:
        def __init__(self) -> None:
            self.sent: list[dict] = []

        async def send(self, text: str) -> None:
            self.sent.append(json.loads(text))

    runtime = _runtime()
    agent = CloudDeviceAgent(runtime)
    ws = Sock()

    async def run() -> None:
        await agent._handle_message(
            ws,
            {
                "type": "palette",
                "message_id": "pal-1",
                "payload": {
                    "command_id": "pal-1",
                    "enabled": True,
                    "color": "#00ff00",
                    "source": "cloud:web:a",
                },
            },
        )

    asyncio.run(run())
    acks = [item for item in ws.sent if item.get("type") == "ack"]
    assert acks and acks[-1]["payload"]["status"] == "applied"
    assert runtime.engine.overlays.palette_on is True
    assert runtime.engine.overlays.palette_hex == "#00ff00"
