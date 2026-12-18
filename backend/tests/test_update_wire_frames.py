"""Update safety at the level of the Art-Net frames actually sent.

Real AppRuntime on RecordingSocket (no UDP, no Pi). "Dark" means every light
channel of every ArtDMX packet is zero (assert_lights_dark), not just a flag.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from orng_led.engine.show_whitelist import assert_lights_dark, light_nonzero_channels
from orng_led.updater.service import AppUpdateService
from orng_led.output import RecordingSocket
from tests.test_executor_failsafe import SAFE_IP, _dmx, _temp_runtime
from tests.test_updater_child_identity import _release
from tests.test_updater_child_identity import _stage_record
from orng_led.updater.paths import ensure_managed_layout, read_pointer, write_pointer_atomic


def _arm_recording(runtime):
    """Venue policy arms the output under blackout by itself on activation."""
    sock = RecordingSocket()
    runtime.output.configure_artnet(target_ip=SAFE_IP, injected_socket=sock)
    runtime.activate_artnet_network(confirmed=True, allow_real_udp=True)
    assert runtime.output.armed is True and runtime.engine.overlays.blackout is True
    return sock


@pytest.fixture(autouse=True)
def venue_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORNG_OUTPUT_POLICY", "venue_ready")


def _lit(runtime, sock) -> None:
    runtime.apply_blackout(False)
    runtime.engine.select_preset("P01", reset_clock=True)
    for _ in range(3):
        runtime.tick(dt_s=0.1)
    assert light_nonzero_channels(runtime.show, _dmx(sock.sent[-1][0])), "precondition: lit"


def _all_dark_since(runtime, sock, start: int) -> None:
    assert len(sock.sent) > start, "no frames were sent"
    for packet, *_ in sock.sent[start:]:
        assert_lights_dark(runtime.show, _dmx(packet))


def test_start_and_restart_send_only_dark_frames(tmp_path: Path) -> None:
    for run in ("start", "restart"):  # a restart is a fresh process from the same config
        runtime = _temp_runtime(tmp_path / run)
        sock = _arm_recording(runtime)
        assert runtime.engine.overlays.blackout is True
        for _ in range(4):
            runtime.tick(dt_s=0.1)
        _all_dark_since(runtime, sock, 0)


def test_dark_check_follows_the_real_wire_frame(tmp_path: Path) -> None:
    runtime = _temp_runtime(tmp_path)
    sock = _arm_recording(runtime)
    svc = AppUpdateService(runtime)
    assert svc._venue_confirmed_dark() is True  # armed under blackout, dark wire
    _lit(runtime, sock)
    assert svc._venue_confirmed_dark() is False  # the show is on: update must wait
    runtime.apply_blackout(True)
    assert svc._venue_confirmed_dark() is True


def test_safe_lighting_for_apply_darkens_the_wire_and_disarms(tmp_path: Path) -> None:
    runtime = _temp_runtime(tmp_path)
    sock = _arm_recording(runtime)
    _lit(runtime, sock)
    mark = len(sock.sent)
    AppUpdateService(runtime)._enter_safe_lighting(require_confirm=True)
    for _ in range(3):
        runtime.tick(dt_s=0.1)
    assert runtime.output.armed is False
    _all_dark_since(runtime, sock, mark)


def test_lost_link_forces_a_dark_wire(tmp_path: Path) -> None:
    runtime = _temp_runtime(tmp_path)
    sock = _arm_recording(runtime)
    _lit(runtime, sock)
    mark = len(sock.sent)
    runtime._on_artnet_publish_failure(OSError("network unreachable"))  # noqa: SLF001
    assert runtime.engine.overlays.blackout is True
    runtime.tick(dt_s=0.1)
    runtime.tick(dt_s=0.1)
    assert_lights_dark(runtime.show, runtime._wire_frame())  # noqa: SLF001
    for packet, *_ in sock.sent[mark:]:
        assert_lights_dark(runtime.show, _dmx(packet))


def test_apply_then_rollback_keep_every_frame_dark(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = _temp_runtime(tmp_path / "rt")  # built from the repo scene before the managed env
    sock = _arm_recording(runtime)
    monkeypatch.setenv("ORNG_APP_ROOT", str(tmp_path / "app"))
    monkeypatch.setenv("ORNG_CONFIG_ROOT", str(tmp_path / "data"))
    monkeypatch.setenv("ORNG_INSTALL_MODE", "managed")
    monkeypatch.setenv("ORNG_APP_PLATFORM", "desktop_windows")
    monkeypatch.setenv("ORNG_APP_ARCH", "amd64")
    paths = ensure_managed_layout()
    old = _release(paths.releases, "0.1.0", "build-a")
    new = _release(paths.releases, "0.2.0", "build-b")
    write_pointer_atomic(
        paths.current_pointer, {"version": "0.1.0", "build_id": "build-a", "path": str(old)}
    )
    _stage_record(paths, new, "0.2.0", "build-b", "cmd-wire")
    runtime.apply_blackout(True)  # a dark venue: the only state an update may start in
    svc = AppUpdateService(runtime)
    assert svc._venue_confirmed_dark() is True
    mark = len(sock.sent)
    svc.open_maintenance_window(version="0.2.0", build_id="build-b", ttl_s=600)
    result = svc.apply(
        expected_version="0.2.0", expected_build_id="build-b",
        command_id="cmd-wire", simulate=True,
    )
    assert result["status"] != "waiting_for_safe_state"
    assert read_pointer(paths.current_pointer)["build_id"] == "build-b"
    runtime.tick(dt_s=0.1)
    assert runtime.output.armed is False
    svc.rollback(command_id="cmd-wire-rb", simulate=True)
    runtime.tick(dt_s=0.1)
    assert read_pointer(paths.current_pointer)["build_id"] == "build-a"
    assert runtime.output.armed is False
    _all_dark_since(runtime, sock, mark)
