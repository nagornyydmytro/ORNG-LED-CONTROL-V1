"""Calibration of the installed head: the real beam_13ch DMX profile, no shutter.

beam_13ch has no Shutter and no Master Dimmer: channel 6 is fixed at 255 and the
light is the RGBW channels 8-11. So "dark" means RGBW = 0, whatever the show frame
says. Temporary scene copy, RecordingSocket, no real UDP.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from orng_led.config import global_channel
from orng_led.config.models import ChannelRole
from orng_led.engine.show_whitelist import assert_lights_dark
from orng_led.setup.beam_calibration import VISIBLE_BEAM_DIMMER
from tests.test_executor_failsafe import _arm_recording, _dmx, _temp_runtime

HEAD = "beam_left"
VISIBLE = int(round(VISIBLE_BEAM_DIMMER * 255))


def _setup(tmp_path: Path):
    runtime = _temp_runtime(tmp_path)  # real beam_13ch profile, untouched
    sock = _arm_recording(runtime)
    runtime.apply_blackout(False)
    runtime.engine.select_preset("P01", reset_clock=True)  # lights the heads
    return runtime, sock


def _slots(runtime, frame: list[int]) -> dict[str, int]:
    fixture = runtime.show.patch.fixture(HEAD)
    profile = runtime.show.profile_for(fixture)
    out: dict[str, int] = {}
    for channel in profile.channels:
        value = int(frame[global_channel(fixture.start_address, channel.local) - 1])
        out.setdefault(channel.role.value, value)
    return out


def _last(sock) -> list[int]:
    return _dmx(sock.sent[-1][0])


def _rgbw(slots: dict[str, int]) -> tuple[int, int, int, int]:
    return (slots["red"], slots["green"], slots["blue"], slots["white"])


def _head_range(runtime) -> set[int]:
    fixture = runtime.show.patch.fixture(HEAD)
    profile = runtime.show.profile_for(fixture)
    return {global_channel(fixture.start_address, c.local) - 1 for c in profile.channels}


def test_profile_is_the_real_one_without_shutter_or_dimmer(tmp_path: Path) -> None:
    runtime, _ = _setup(tmp_path)
    profile = runtime.show.profile_for(runtime.show.patch.fixture(HEAD))
    roles = {c.role for c in profile.channels}
    assert profile.id == "beam_13ch"
    assert ChannelRole.SHUTTER not in roles and ChannelRole.DIMMER not in roles
    assert {ChannelRole.RED, ChannelRole.GREEN, ChannelRole.BLUE, ChannelRole.WHITE} <= roles


def test_calibration_keeps_rgbw_zero_while_the_show_lights_the_head(tmp_path: Path) -> None:
    runtime, sock = _setup(tmp_path)
    runtime.tick(dt_s=0.05)
    show = _slots(runtime, _last(sock))
    assert any(_rgbw(show)), "precondition: the show must light this head"

    runtime.begin_beam_calibration_test(HEAD, confirmed=True)
    runtime.set_beam_calibration_position(pan=0.7, tilt=0.3)
    runtime.tick(dt_s=0.05)
    slots = _slots(runtime, _last(sock))
    assert _rgbw(slots) == (0, 0, 0, 0)
    assert slots["fixed"] == 255  # the parked dimmer is not touched
    assert (slots["pan_coarse"], slots["tilt_coarse"]) != (
        show["pan_coarse"], show["tilt_coarse"]
    )

    # Every other fixture is exactly the live show frame.
    live = runtime.engine.render_at(runtime.engine.clock.time(), dt_s=0.0).frame
    calibrated = runtime._source_frame()  # noqa: SLF001
    mine = _head_range(runtime)
    assert [i for i in range(512) if i not in mine and live[i] != calibrated[i]] == []
    # ...and the head's own light channels differ from the show's (the show lights it).
    assert any(live[i] != calibrated[i] for i in mine)


def test_pan_tilt_stay_controllable_and_follow_the_session(tmp_path: Path) -> None:
    runtime, sock = _setup(tmp_path)
    runtime.begin_beam_calibration_test(HEAD, confirmed=True)
    runtime.set_beam_calibration_position(pan=0.2, tilt=0.8)
    a = _slots(runtime, _last(sock))
    runtime.set_beam_calibration_position(pan=0.9, tilt=0.1)
    b = _slots(runtime, _last(sock))
    assert (a["pan_coarse"], a["tilt_coarse"]) != (b["pan_coarse"], b["tilt_coarse"])
    assert _rgbw(a) == _rgbw(b) == (0, 0, 0, 0)


def test_unconfirmed_calibration_keeps_rgbw_and_strobe_zero(tmp_path: Path) -> None:
    runtime, sock = _setup(tmp_path)
    runtime.begin_beam_calibration_test(HEAD, confirmed=True)
    runtime.tick(dt_s=0.05)
    slots = _slots(runtime, _last(sock))
    assert _rgbw(slots) == (0, 0, 0, 0) and slots["strobe_speed"] == 0
    assert runtime.beam_calibration.visible_beam_confirmed is False


def test_visible_beam_needs_explicit_confirmation(tmp_path: Path) -> None:
    runtime, sock = _setup(tmp_path)
    runtime.begin_beam_calibration_test(HEAD, confirmed=True)
    with pytest.raises(ValueError):
        runtime.set_beam_calibration_visible(enabled=True, confirmed=False)
    runtime.tick(dt_s=0.05)
    assert _rgbw(_slots(runtime, _last(sock))) == (0, 0, 0, 0)


def test_confirmed_visible_beam_is_rgbw_at_the_test_level_only(tmp_path: Path) -> None:
    runtime, sock = _setup(tmp_path)
    runtime.begin_beam_calibration_test(HEAD, confirmed=True)
    runtime.set_beam_calibration_position(pan=0.6, tilt=0.4)
    runtime.set_beam_calibration_visible(enabled=True, confirmed=True)
    runtime.tick(dt_s=0.05)
    frame = _last(sock)
    slots = _slots(runtime, frame)
    assert _rgbw(slots) == (VISIBLE,) * 4
    assert slots["strobe_speed"] == 0 and slots["fixed"] == 255
    # Other fixtures are exactly the live show frame.
    live = runtime.engine.render_at(runtime.engine.clock.time(), dt_s=0.0).frame
    mine = _head_range(runtime)
    assert [i for i in range(512) if i not in mine and live[i] != frame[i]] == []
    # pan/tilt still follow the session
    runtime.set_beam_calibration_position(pan=0.1, tilt=0.9)
    again = _slots(runtime, _last(sock))
    assert (again["pan_coarse"], again["tilt_coarse"]) != (slots["pan_coarse"], slots["tilt_coarse"])
    assert _rgbw(again) == (VISIBLE,) * 4


def test_blackout_drops_the_confirmation_and_the_beam_never_returns(tmp_path: Path) -> None:
    runtime, sock = _setup(tmp_path)
    runtime.begin_beam_calibration_test(HEAD, confirmed=True)
    runtime.set_beam_calibration_visible(enabled=True, confirmed=True)
    assert _rgbw(_slots(runtime, _last(sock))) == (VISIBLE,) * 4
    runtime.apply_blackout(True)
    assert_lights_dark(runtime.show, _last(sock))
    assert runtime.beam_calibration.visible_beam_confirmed is False
    with pytest.raises(ValueError):  # cannot be confirmed under Blackout
        runtime.set_beam_calibration_visible(enabled=True, confirmed=True)
    runtime.apply_blackout(False)
    runtime.tick(dt_s=0.05)
    assert _rgbw(_slots(runtime, _last(sock))) == (0, 0, 0, 0)
    assert runtime.beam_calibration.visible_beam_requested is False


def test_blackout_and_lifting_it_never_light_the_calibrated_head(tmp_path: Path) -> None:
    runtime, sock = _setup(tmp_path)
    runtime.begin_beam_calibration_test(HEAD, confirmed=True)
    runtime.apply_blackout(True)
    runtime.tick(dt_s=0.05)
    assert_lights_dark(runtime.show, _last(sock))
    runtime.apply_blackout(False)
    runtime.tick(dt_s=0.05)
    assert _rgbw(_slots(runtime, _last(sock))) == (0, 0, 0, 0)


def test_blackout_on_activation_of_calibration_stays_fully_dark(tmp_path: Path) -> None:
    runtime, sock = _setup(tmp_path)
    runtime.apply_blackout(True)
    runtime.begin_beam_calibration_test(HEAD, confirmed=True)
    runtime.tick(dt_s=0.05)
    assert_lights_dark(runtime.show, _last(sock))


def test_ending_calibration_returns_the_head_to_the_show(tmp_path: Path) -> None:
    runtime, sock = _setup(tmp_path)
    runtime.begin_beam_calibration_test(HEAD, confirmed=True)
    runtime.tick(dt_s=0.05)
    assert _rgbw(_slots(runtime, _last(sock))) == (0, 0, 0, 0)
    runtime.end_beam_calibration_test()
    runtime.tick(dt_s=0.05)
    assert any(_rgbw(_slots(runtime, _last(sock))))
