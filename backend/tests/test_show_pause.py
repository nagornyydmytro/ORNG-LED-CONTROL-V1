"""Pause freezes the show clock on the current lit frame."""

from __future__ import annotations

from orng_led.api.runtime import AppRuntime
from orng_led.output.mock import MockTransport


def _runtime() -> AppRuntime:
    runtime = AppRuntime.create(autostart_loop=False)
    assert isinstance(runtime.output.transport, MockTransport)
    runtime.engine.set_blackout(False)
    return runtime


def test_pause_holds_preset_clock() -> None:
    runtime = _runtime()
    runtime.engine.select_preset("A01", reset_clock=True)
    before = runtime.engine.tick(dt_s=0.5).preset_time_s
    runtime.apply_pause(True)
    held = runtime.engine.tick(dt_s=0.5).preset_time_s
    again = runtime.engine.tick(dt_s=1.0).preset_time_s
    assert abs(held - before) < 1e-9
    assert abs(again - held) < 1e-9
    assert runtime.engine.overlays.paused is True
    runtime.apply_pause(False)
    resumed = runtime.engine.tick(dt_s=0.5).preset_time_s
    assert resumed > held
    assert runtime.engine.overlays.paused is False


def test_pause_is_not_blackout() -> None:
    runtime = _runtime()
    runtime.engine.select_preset("A01", reset_clock=True)
    runtime.engine.set_blackout(False)
    lit = sum(runtime.engine.tick(dt_s=0.1).frame)
    runtime.apply_pause(True)
    paused = runtime.engine.render_at(runtime.engine.clock.time(), dt_s=0.0)
    assert paused.paused is True
    assert paused.blackout is False
    assert sum(paused.frame) > 0
    assert abs(sum(paused.frame) - lit) < 1e-6 or sum(paused.frame) == lit


def test_cloud_pause_command_ack() -> None:
    import asyncio
    import json

    from orng_led.cloud.agent import CloudDeviceAgent

    class RecordingCloudSocket:
        def __init__(self) -> None:
            self.sent: list[dict] = []

        async def send(self, text: str) -> None:
            self.sent.append(json.loads(text))

    runtime = _runtime()
    agent = CloudDeviceAgent(runtime)
    ws = RecordingCloudSocket()

    async def run() -> None:
        await agent._handle_message(
            ws,
            {
                "type": "pause",
                "message_id": "pause-1",
                "payload": {"command_id": "pause-1", "enabled": True, "source": "cloud:web:a"},
            },
        )

    asyncio.run(run())
    acks = [item for item in ws.sent if item.get("type") == "ack"]
    assert acks
    assert acks[-1]["payload"]["status"] == "applied"
    assert runtime.engine.overlays.paused is True
    assert acks[-1]["payload"].get("paused") is True
