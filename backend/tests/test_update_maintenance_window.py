"""A venue device updates only inside an explicit, short, per-release window.

Blackout (short or long) never authorises an update. Fake clock via monkeypatch.
"""

from __future__ import annotations

import pytest

from orng_led.updater import service as service_mod
from orng_led.updater.errors import AppUpdateError
from orng_led.updater.paths import read_pointer
from orng_led.updater.service import AppUpdateService
from tests.test_updater_venue_safe_state import (  # noqa: F401
    _staged,
    _VenueRuntime,
    lit_probe,
)
from tests.test_updater_child_identity import managed  # noqa: F401

NO_WINDOW = "waiting_for_maintenance_window"


@pytest.fixture()
def clock(monkeypatch: pytest.MonkeyPatch):
    state = {"t": 10_000.0}
    monkeypatch.setattr(service_mod.time, "time", lambda: state["t"])
    return state


def _apply(svc, **kw):
    return svc.apply(
        expected_version="0.2.0", expected_build_id="build-b",
        command_id="cmd-venue", simulate=True, **kw,
    )


def _open(svc, **kw):
    args = {"version": "0.2.0", "build_id": "build-b", "ttl_s": 600}
    args.update(kw)
    return svc.open_maintenance_window(**args)


def _untouched(paths, rt) -> None:
    assert read_pointer(paths.current_pointer)["build_id"] == "build-a"
    assert rt.output.armed is True and rt.engine.calls == [] and rt.output.calls == []


def test_normal_install_inside_the_window(managed, lit_probe, clock) -> None:
    paths = managed
    _staged(paths)
    rt = _VenueRuntime()
    svc = AppUpdateService(rt)
    _open(svc)
    assert _apply(svc)["status"] != NO_WINDOW
    assert read_pointer(paths.current_pointer)["build_id"] == "build-b"
    assert rt.output.armed is False and rt.engine.blackout is True
    assert not svc._window_path().exists()  # consumed


@pytest.mark.parametrize("held_s", [3, 40, 7200], ids=["short", "medium", "long"])
def test_blackout_of_any_length_without_a_window_changes_nothing(
    managed, lit_probe, clock, held_s
) -> None:
    paths = managed
    _staged(paths)
    rt = _VenueRuntime(blackout=True)  # dark and idle: safe state is true
    svc = AppUpdateService(rt)
    assert svc._venue_confirmed_dark() is True
    clock["t"] += held_s
    assert _apply(svc)["status"] == NO_WINDOW
    _untouched(paths, rt)


def test_window_is_bound_to_one_release(managed, lit_probe, clock) -> None:
    paths = managed
    _staged(paths)
    rt = _VenueRuntime()
    svc = AppUpdateService(rt)
    _open(svc, build_id="some-other-build")
    assert _apply(svc)["status"] == NO_WINDOW
    _open(svc, content_sha256="a" * 64)
    # a window bound to another package hash does not authorise this one
    assert svc._window_allows("0.2.0", "build-b", "b" * 64) is False
    _untouched(paths, rt)


def test_expired_window_is_refused_and_removed(managed, lit_probe, clock) -> None:
    paths = managed
    _staged(paths)
    rt = _VenueRuntime()
    svc = AppUpdateService(rt)
    _open(svc, ttl_s=120)
    clock["t"] += 121
    assert _apply(svc)["status"] == NO_WINDOW
    assert not svc._window_path().exists()
    _untouched(paths, rt)


def test_window_ttl_is_clamped(managed, clock) -> None:
    svc = AppUpdateService(_VenueRuntime())
    assert _open(svc, ttl_s=10**9)["ttl_s"] == svc.WINDOW_MAX_S
    assert _open(svc, ttl_s=1)["ttl_s"] == svc.WINDOW_MIN_S
    with pytest.raises(AppUpdateError):
        _open(svc, version="")


def test_window_inside_but_show_active_still_waits(managed, lit_probe, clock) -> None:
    paths = managed
    _staged(paths)
    rt = _VenueRuntime(blackout=False)
    svc = AppUpdateService(rt)
    _open(svc)
    assert _apply(svc)["status"] == "waiting_for_safe_state"
    assert read_pointer(paths.current_pointer)["build_id"] == "build-a"
    assert rt.output.armed is True


def test_window_is_single_use(managed, lit_probe, clock) -> None:
    paths = managed
    _staged(paths)
    svc = AppUpdateService(_VenueRuntime())
    _open(svc)
    _apply(svc)
    assert svc._window_allows("0.2.0", "build-b", None) is False  # a replay is refused


def test_lost_link_between_window_and_apply_expires_it(managed, lit_probe, clock) -> None:
    """The cloud link drops after the window opened; the apply arrives too late."""
    paths = managed
    _staged(paths)
    rt = _VenueRuntime()
    svc = AppUpdateService(rt)
    _open(svc, ttl_s=300)
    clock["t"] += 3600  # link down for an hour
    assert _apply(svc)["status"] == NO_WINDOW
    _untouched(paths, rt)


def test_window_survives_a_restart_within_its_ttl_but_not_beyond(
    managed, lit_probe, clock
) -> None:
    _staged(managed)
    _open(AppUpdateService(_VenueRuntime()), ttl_s=600)
    after_restart = AppUpdateService(_VenueRuntime())  # new process, same disk
    assert after_restart._window_allows("0.2.0", "build-b", None) is True
    clock["t"] += 601
    assert after_restart._window_allows("0.2.0", "build-b", None) is False


def test_rollback_is_not_gated_by_a_window(managed, lit_probe, clock) -> None:
    paths = managed
    _staged(paths)
    rt = _VenueRuntime()
    svc = AppUpdateService(rt)
    _open(svc)
    _apply(svc)
    assert read_pointer(paths.current_pointer)["build_id"] == "build-b"
    svc.rollback(command_id="rb", simulate=True)  # recovery never needs permission
    assert read_pointer(paths.current_pointer)["build_id"] == "build-a"
    assert rt.output.armed is False


def test_non_venue_device_is_unaffected(managed, lit_probe, clock) -> None:
    paths = managed
    _staged(paths)
    rt = _VenueRuntime(venue=False, blackout=True)
    rt.output.armed = False
    assert _apply(AppUpdateService(rt))["status"] != NO_WINDOW
