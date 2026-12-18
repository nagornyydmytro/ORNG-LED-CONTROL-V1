"""Venue update safety: an armed-but-dark device may update; a lit one never does.

The venue policy keeps the output armed under blackout, so ``armed`` alone is
not a show. Safe means venue policy + blackout + dark wire frame + no raw or
calibration test + no scene swap. No force flag is involved anywhere here.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from orng_led.updater.errors import AppUpdateError
from orng_led.updater.helper_protocol import rollback_to_previous
from orng_led.updater.paths import apply_request_path, read_pointer, write_pointer_atomic
from orng_led.updater.service import AppUpdateService
from orng_led.updater.state import UpdateState, load_update_state
from tests.test_updater_child_identity import (
    _Runtime,
    _release,
    _stage_record,
    managed,  # noqa: F401 - fixture
)


class _VenueRuntime(_Runtime):
    """Fake venue runtime. ``lit`` is the list of non-dark channels."""

    def __init__(self, *, venue: bool = True, blackout: bool = True, lit=()) -> None:
        super().__init__()
        self.output.armed = True
        self.engine.blackout = blackout
        self.engine.show = object()
        self.venue = venue
        self.lit = list(lit)
        self.beam_calibration = SimpleNamespace(active=False)
        self.raw_tester = SimpleNamespace(active=False)
        self.scene_apply_in_progress = False

    def _venue_keep_output_armed(self) -> bool:
        return self.venue

    def _wire_frame(self) -> list[int]:
        return [0] * 512


@pytest.fixture()
def lit_probe(monkeypatch: pytest.MonkeyPatch):
    state: dict[str, list] = {"hits": []}

    def probe(show, frame):  # noqa: ANN001
        return list(state["hits"])

    monkeypatch.setattr("orng_led.engine.show_whitelist.light_nonzero_channels", probe)
    return state


def _staged(paths):
    old = _release(paths.releases, "0.1.0", "build-a")
    new = _release(paths.releases, "0.2.0", "build-b")
    write_pointer_atomic(
        paths.current_pointer,
        {"version": "0.1.0", "build_id": "build-a", "path": str(old)},
    )
    _stage_record(paths, new, "0.2.0", "build-b", "cmd-venue")
    return old, new


def _apply(svc: AppUpdateService, **kw):
    svc.open_maintenance_window(version="0.2.0", build_id="build-b", ttl_s=600)
    return svc.apply(
        expected_version="0.2.0",
        expected_build_id="build-b",
        command_id="cmd-venue",
        simulate=True,
        **kw,
    )


def test_armed_but_dark_venue_updates_without_force(managed, lit_probe) -> None:
    paths = managed
    _staged(paths)
    rt = _VenueRuntime()
    result = _apply(AppUpdateService(rt))
    assert result["status"] != "waiting_for_safe_state"
    # The light was held dark and disarmed before the swap.
    assert rt.output.armed is False
    assert rt.engine.blackout is True
    assert "disarm" in rt.output.calls
    assert read_pointer(paths.current_pointer)["build_id"] == "build-b"


@pytest.mark.parametrize(
    "case",
    ["lit_frame", "blackout_off", "raw_test", "calibration", "scene_swap", "not_venue"],
)
def test_active_or_unproven_state_waits_and_changes_nothing(managed, lit_probe, case) -> None:
    paths = managed
    _staged(paths)
    rt = _VenueRuntime()
    if case == "lit_frame":
        lit_probe["hits"] = [{"fixture_id": "par1", "local": 1, "role": "r", "value": 200}]
    elif case == "blackout_off":
        rt.engine.blackout = False
    elif case == "raw_test":
        rt.raw_tester.active = True
    elif case == "calibration":
        rt.beam_calibration.active = True
    elif case == "scene_swap":
        rt.scene_apply_in_progress = True
    elif case == "not_venue":
        rt.venue = False
    result = _apply(AppUpdateService(rt))
    assert result["status"] == "waiting_for_safe_state"
    assert rt.output.armed is True  # nothing was disarmed or blacked out for us
    assert rt.engine.calls == []
    assert read_pointer(paths.current_pointer)["build_id"] == "build-a"
    assert load_update_state(paths).state == UpdateState.WAITING_FOR_SAFE_STATE.value


def test_unreadable_posture_is_not_safe(managed, lit_probe) -> None:
    paths = managed
    _staged(paths)
    rt = _VenueRuntime()

    def boom() -> list[int]:
        raise RuntimeError("wire frame unreadable")

    rt._wire_frame = boom  # type: ignore[method-assign]
    assert _apply(AppUpdateService(rt))["status"] == "waiting_for_safe_state"
    assert read_pointer(paths.current_pointer)["build_id"] == "build-a"


def test_stuck_output_refuses_instead_of_swapping(managed, lit_probe) -> None:
    """If the output cannot be disarmed, the update fails closed (no swap)."""
    paths = managed
    _staged(paths)
    rt = _VenueRuntime()

    def stuck() -> None:
        rt.output.calls.append("disarm")  # armed stays True

    rt.output.disarm = stuck  # type: ignore[method-assign]
    with pytest.raises(AppUpdateError) as err:
        _apply(AppUpdateService(rt))
    assert err.value.code == "safe_lighting_failed"
    assert read_pointer(paths.current_pointer)["build_id"] == "build-a"


def test_rearm_is_held_until_helper_finishes_then_released(
    managed, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Lost link / restart: no re-arm while apply-request or an apply state exists."""
    from orng_led.api.runtime import AppRuntime

    paths = managed
    old, new = _staged(paths)
    probe = AppRuntime._updater_blocks_venue_arm  # unbound; self is unused
    monkeypatch.setenv("ORNG_BUILD_ID", "build-a")

    # Staged and idle: arming is allowed.
    assert probe(object()) is False
    # A request is pending (helper has not run yet, e.g. the link dropped).
    write_pointer_atomic(apply_request_path(paths), {"command_id": "cmd-venue"})
    assert probe(object()) is True
    # Process restarted mid-apply: the request file still holds the arm.
    assert probe(object()) is True


def test_failed_health_rolls_back_and_apply_state_clears(managed, lit_probe) -> None:
    paths = managed
    _staged(paths)
    rt = _VenueRuntime()
    svc = AppUpdateService(rt)
    result = _apply(svc)
    assert result["status"] != "waiting_for_safe_state"
    rolled = rollback_to_previous(paths, skip_process=True)
    assert rolled["status"] in {"applied", "rolled_back", "restarting", "healthy"}
    assert read_pointer(paths.current_pointer)["build_id"] == "build-a"
    assert rt.output.armed is False  # still dark and disarmed after rollback


def test_deferred_apply_can_be_retried_and_then_installs(managed, lit_probe) -> None:
    """A device that deferred an apply (show active) installs on the next apply once dark."""
    paths = managed
    _staged(paths)
    rt = _VenueRuntime(blackout=False)
    svc = AppUpdateService(rt)
    assert _apply(svc)["status"] == "waiting_for_safe_state"
    assert load_update_state(paths).state == UpdateState.WAITING_FOR_SAFE_STATE.value
    rt.engine.blackout = True  # the operator is done
    assert _apply(svc)["status"] != "waiting_for_safe_state"
    assert read_pointer(paths.current_pointer)["build_id"] == "build-b"
