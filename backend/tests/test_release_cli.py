"""scripts/release/orng_release.py: no success without a device-confirmed install.

A scripted fake control plane stands in for the cloud; the clock is fake so
timeouts cost nothing. Nothing here touches the network or a device.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "release" / "orng_release.py"
spec = importlib.util.spec_from_file_location("orng_release_cli", SCRIPT)
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)

VERSION, BUILD, OLD = "0.2.0", "newbuild0001", "oldbuild0001"


class Fake:
    """Control plane + device. ``script`` maps a command type to queued verdicts."""

    def __init__(self, digest: str, script: dict | None = None, *, running=OLD) -> None:
        self.digest = digest
        self.script = {k: list(v) for k, v in (script or {}).items()}
        self.device = {
            "id": "dev1", "platform": "raspberry", "revoked": False, "online": True,
            "app_version": VERSION, "build_id": running, "armed": True, "blackout": True,
        }
        self.sent: list[str] = []
        self.rows: list[dict] = []
        self.assigns = 0
        self.install_on_apply = True
        self.commands_down = False  # GET /commands raises
        self.queue_down = False  # POST /command raises
        self.device_down = False  # GET /admin/devices raises
        self.publish_down = False

    def verdict(self, kind: str) -> tuple[str, str | None]:
        queue = self.script.get(kind)
        return queue.pop(0) if queue else ("applied", None)

    def call(self, method, path, body=None, *, raw=None):  # noqa: ANN001
        if path.endswith("/releases/publish"):
            if self.publish_down:
                raise cli.ApiError("unreachable")
            return {"release": {"content_sha256": self.digest}, "idempotent": False}
        if path == "/admin/devices":
            if self.device_down:
                raise cli.ApiError("unreachable")
            return {"devices": [dict(self.device)]}
        if "/app/assign" in path or "/app/rollback" in path:
            self.assigns += 1
            return {}
        if path.endswith("/command"):
            if self.queue_down:
                raise cli.ApiError("unreachable")
            kind = body["type"]
            self.sent.append(kind)
            status, code = self.verdict(kind)
            cid = f"c{len(self.sent)}"
            self.rows.insert(0, {"command_id": cid, "type": kind, "status": status, "error_code": code})
            if kind in ("apply_app_update", "rollback_app_update") and status == "applied":
                if self.install_on_apply:
                    self.device["build_id"] = body["payload"]["build_id"]
            return {"command_id": cid}
        if path.endswith("/commands"):
            if self.commands_down:
                raise cli.ApiError("unreachable")
            return {"commands": self.rows}
        raise AssertionError(path)


@pytest.fixture()
def env(tmp_path, monkeypatch):
    blob = b"signed-package-bytes"
    digest = hashlib.sha256(blob).hexdigest()
    pkg = tmp_path / "pkg.tar.gz"
    pkg.write_bytes(blob)
    manifest = {"content_sha256": digest, "version": VERSION, "build_id": BUILD,
                "platform": "raspberry", "arch": "arm64", "channel": "stable"}
    Path(str(pkg) + ".manifest.json").write_text(
        json.dumps({"manifest": manifest, "signature_b64": "sig", "key_id": "k"}), encoding="utf-8")
    clock = {"t": 1000.0}
    monkeypatch.setattr(cli, "now", lambda: clock["t"])
    monkeypatch.setattr(cli, "sleep", lambda s: clock.__setitem__("t", clock["t"] + s))

    def run(fake: Fake, wait_min: float = 5.0, window: float = 0) -> int:
        args = type("A", (), {"build": False, "package": str(pkg), "wait_min": wait_min, "open_window": window})()
        try:
            return cli.cmd_release(fake, args)
        except cli.ApiError as exc:
            print(f"FAILED: {exc}")
            return 1

    return digest, run


def _done(out: str) -> bool:
    return "installed: running" in out


def test_happy_path_applies_only_after_confirmed_stage(env, capsys) -> None:
    digest, run = env
    fake = Fake(digest)
    assert run(fake) == 0
    assert fake.sent == ["stage_app_update", "apply_app_update"]
    assert _done(capsys.readouterr().out)


@pytest.mark.parametrize(
    "script",
    [
        {"stage_app_update": [("failed", "download_failed")]},
        {"stage_app_update": [("failed", "hash_mismatch")]},
        {"stage_app_update": [("accepted", None)]},  # never acked -> timeout
    ],
    ids=["failed", "hash_mismatch", "timeout"],
)
def test_unconfirmed_stage_never_applies(env, capsys, script) -> None:
    digest, run = env
    fake = Fake(digest, script)
    assert run(fake) == 1
    assert "apply_app_update" not in fake.sent
    out = capsys.readouterr().out
    assert not _done(out) and "FAILED" in out


def test_stale_candidate_is_cancelled_then_restaged_in_order(env) -> None:
    digest, run = env
    fake = Fake(digest, {"stage_app_update": [("failed", "staged_candidate")]})
    assert run(fake) == 0
    assert fake.sent == ["stage_app_update", "cancel_staged_update", "stage_app_update", "apply_app_update"]


@pytest.mark.parametrize(
    "cancel", [("failed", "ttl_expired"), ("accepted", None)], ids=["cancel_failed", "cancel_timeout"]
)
def test_unconfirmed_cancel_blocks_restage_and_apply(env, cancel) -> None:
    digest, run = env
    fake = Fake(digest, {"stage_app_update": [("failed", "staged_candidate")],
                         "cancel_staged_update": [cancel]})
    assert run(fake) == 1
    assert fake.sent == ["stage_app_update", "cancel_staged_update"]


def test_stage_retries_are_bounded(env) -> None:
    digest, run = env
    fake = Fake(digest, {"stage_app_update": [("failed", "staged_candidate")] * 10})
    assert run(fake) == 1
    assert fake.sent.count("stage_app_update") == cli.STAGE_ATTEMPTS
    assert fake.sent.count("cancel_staged_update") == cli.STAGE_ATTEMPTS - 1
    assert "apply_app_update" not in fake.sent


def test_link_lost_while_waiting_for_stage_ack(env, capsys) -> None:
    digest, run = env
    fake = Fake(digest, {"stage_app_update": [("accepted", None)]})
    fake.commands_down = True
    assert run(fake) == 1
    assert fake.sent == ["stage_app_update"]
    assert not _done(capsys.readouterr().out)


def test_link_lost_when_queueing_stage(env) -> None:
    digest, run = env
    fake = Fake(digest)
    fake.queue_down = True
    assert run(fake) == 1
    assert fake.sent == []


def test_publish_failure_is_an_error(env) -> None:
    digest, run = env
    fake = Fake(digest)
    fake.publish_down = True
    assert run(fake) == 1
    assert fake.sent == []


def test_cloud_hash_mismatch_aborts(env) -> None:
    digest, run = env
    fake = Fake("0" * 64)
    with pytest.raises(SystemExit):
        run(fake)
    assert fake.sent == []


@pytest.mark.parametrize("code", ["assignment_replaced", "identity_mismatch"])
def test_fatal_apply_refusal_exits_nonzero(env, capsys, code) -> None:
    digest, run = env
    fake = Fake(digest, {"apply_app_update": [("failed", code)]})
    assert run(fake) == 1
    out = capsys.readouterr().out
    assert code in out and not _done(out)


def test_waiting_for_safe_state_is_deferred_not_success(env, capsys) -> None:
    digest, run = env
    fake = Fake(digest)
    fake.install_on_apply = False
    assert run(fake, wait_min=3) == 2
    out = capsys.readouterr().out
    assert not _done(out) and "Nothing was forced" in out
    assert "force" not in " ".join(fake.sent)


@pytest.mark.parametrize("field,value", [("app_version", "0.1.9"), ("online", False)])
def test_wrong_version_or_offline_is_not_installed(env, capsys, field, value) -> None:
    digest, run = env
    fake = Fake(digest)
    orig = fake.call

    def call(method, path, body=None, *, raw=None):  # noqa: ANN001
        res = orig(method, path, body, raw=raw)
        if path == "/admin/devices":
            res["devices"][0][field] = value
        return res

    fake.call = call  # type: ignore[method-assign]
    assert run(fake, wait_min=3) != 0
    assert not _done(capsys.readouterr().out)


def test_device_unreadable_after_apply_is_failure(env, capsys) -> None:
    digest, run = env
    fake = Fake(digest)
    fake.install_on_apply = False
    orig = fake.call
    state = {"calls": 0}

    def call(method, path, body=None, *, raw=None):  # noqa: ANN001
        if path == "/admin/devices":
            state["calls"] += 1
            if state["calls"] > 1:  # the first read finds the device; later reads fail
                raise cli.ApiError("unreachable")
        return orig(method, path, body, raw=raw)

    fake.call = call  # type: ignore[method-assign]
    assert run(fake, wait_min=10) == 1
    assert not _done(capsys.readouterr().out)


def test_rerun_when_already_installed_is_a_noop(env, capsys) -> None:
    digest, run = env
    fake = Fake(digest, running=BUILD)
    assert run(fake) == 0
    assert fake.sent == [] and fake.assigns == 0
    assert "already running" in capsys.readouterr().out


def test_rerun_after_deferral_converges(env) -> None:
    digest, run = env
    fake = Fake(digest)
    fake.install_on_apply = False
    assert run(fake, wait_min=3) == 2
    fake.install_on_apply = True
    assert run(fake) == 0
    assert fake.device["build_id"] == BUILD


def test_rollback_requires_the_version_to_run(env, capsys, monkeypatch) -> None:
    digest, _ = env
    fake = Fake(digest, running=BUILD)
    args = type("A", (), {"version": VERSION, "build_id": OLD})()
    assert cli.cmd_rollback(fake, args) == 0
    assert fake.device["build_id"] == OLD
    bad = Fake(digest, {"rollback_app_update": [("failed", "no_previous")]}, running=BUILD)
    assert cli.cmd_rollback(bad, args) == 1
    stuck = Fake(digest, running=BUILD)
    stuck.install_on_apply = False
    assert cli.cmd_rollback(stuck, args) == 1


def test_without_open_window_no_window_command_is_sent(env) -> None:
    digest, run = env
    fake = Fake(digest)
    assert run(fake) == 0
    assert "open_maintenance_window" not in fake.sent


def test_open_window_precedes_each_apply_and_is_per_release(env) -> None:
    digest, run = env
    fake = Fake(digest)
    sent_bodies: list[dict] = []
    orig = fake.call

    def call(method, path, body=None, *, raw=None):  # noqa: ANN001
        if path.endswith("/command"):
            sent_bodies.append(body)
        return orig(method, path, body, raw=raw)

    fake.call = call  # type: ignore[method-assign]
    assert run(fake, window=10) == 0
    assert fake.sent == ["stage_app_update", "open_maintenance_window", "apply_app_update"]
    win = next(b for b in sent_bodies if b["type"] == "open_maintenance_window")["payload"]
    assert (win["version"], win["build_id"], win["content_sha256"], win["ttl_s"]) == (
        VERSION, BUILD, digest, 600)


@pytest.mark.parametrize("verdict", [("failed", "bad_window"), ("accepted", None)])
def test_unconfirmed_window_never_applies(env, verdict) -> None:
    digest, run = env
    fake = Fake(digest, {"open_maintenance_window": [verdict]})
    assert run(fake, window=10) == 1
    assert "apply_app_update" not in fake.sent


def test_not_staged_after_a_deferred_apply_restages_then_installs(env) -> None:
    digest, run = env
    fake = Fake(digest, {"apply_app_update": [("failed", "not_staged")]})
    assert run(fake) == 0
    assert fake.sent == [
        "stage_app_update", "apply_app_update", "stage_app_update", "apply_app_update"]


def test_restaging_is_bounded(env) -> None:
    digest, run = env
    fake = Fake(digest, {"apply_app_update": [("failed", "not_staged")] * 50})
    assert run(fake, wait_min=60) == 1
    assert fake.sent.count("stage_app_update") == cli.RESTAGE_MAX + 1
