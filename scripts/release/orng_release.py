#!/usr/bin/env python3
"""One command for the whole app-release cycle, with no browser and no password.

  python scripts/release/orng_release.py status
  python scripts/release/orng_release.py release [--build | --package PATH] [--wait-min 15] [--open-window 15]
  python scripts/release/orng_release.py rollback --version V --build-id B

Auth: the machine release token stored under Windows DPAPI
(%LOCALAPPDATA%\\ORNG-LED-CONTROL\\release\\release-token.dpapi, set by
scripts/release/release-token.ps1). The token can only publish/assign/stage/apply
and read state. It cannot force an update, so the device keeps its own safe-state wait.

Exit codes: 0 installed and verified (version and build id read back), 2 staged but the
device is still waiting for a safe state (nothing was forced), 1 any failure.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BASE = os.environ.get("ORNG_ADMIN_BASE", "https://light.orng.wtf")
TOKEN_FILE = Path(os.environ.get("LOCALAPPDATA", "")) / "ORNG-LED-CONTROL" / "release" / "release-token.dpapi"
SIGNING_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "ORNG-LED-CONTROL" / "signing"
KEY_ID = "prod-20261025-02"


def load_token() -> str:
    env = os.environ.get("ORNG_RELEASE_TOKEN", "").strip()
    if env:
        return env
    if not TOKEN_FILE.is_file():
        sys.exit("release token not set: run scripts/release/release-token.ps1 -Rotate")
    ps = (
        "$s = (Get-Content -Raw -LiteralPath $env:ORNG_TOKEN_FILE).Trim() | ConvertTo-SecureString;"
        "[Runtime.InteropServices.Marshal]::PtrToStringBSTR("
        "[Runtime.InteropServices.Marshal]::SecureStringToBSTR($s))"
    )
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        capture_output=True,
        text=True,
        env={**os.environ, "ORNG_TOKEN_FILE": str(TOKEN_FILE)},
        check=True,
    ).stdout.strip()
    if not out:
        sys.exit("release token could not be read (DPAPI belongs to another user?)")
    return out


class ApiError(Exception):
    """HTTP or network failure talking to the control plane."""

    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


# Injectable for tests.
sleep = time.sleep
now = time.time

POLL_S = 15
STAGE_ATTEMPTS = 2  # stage, then (after a confirmed cancel) stage once more
LINK_ERRORS_MAX = 5  # consecutive unreadable polls before the link counts as lost
APPLY_RESEND_S = 120
RESTAGE_MAX = 6
# Apply failures that no amount of waiting fixes. Anything else is treated as "not yet".
APPLY_FATAL = {
    "assignment_replaced", "not_staged", "identity_mismatch", "hash_mismatch",
    "staged_missing", "bad_staged_path", "safe_lighting_failed", "no_runtime",
    "identity_required",
}


class Api:
    def __init__(self) -> None:
        self.token = load_token()

    def call(self, method: str, path: str, body: object | None = None, *,
             raw: tuple[bytes, str] | None = None) -> dict:
        headers = {"authorization": f"Bearer {self.token}", "user-agent": "orng-release-cli/1.0"}
        data = None
        if raw is not None:
            data, ctype = raw
            headers["content-type"] = ctype
        elif body is not None:
            data = json.dumps(body).encode()
            headers["content-type"] = "application/json"
        req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=300) as res:
                return json.loads(res.read() or b"{}")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")[:300]
            raise ApiError(f"{method} {path} -> {exc.code}: {detail}", exc.code) from None
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError, ValueError) as exc:
            raise ApiError(f"{method} {path} unreachable: {exc}") from None


def multipart(fields: dict[str, str], files: dict[str, tuple[str, bytes]]) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    parts: list[bytes] = []
    for name, value in fields.items():
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
        )
    for name, (filename, content) in files.items():
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
            "Content-Type: application/gzip\r\n\r\n".encode() + content + b"\r\n"
        )
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def raspberry(api: Api) -> dict:
    devices = api.call("GET", "/admin/devices")["devices"]
    live = [d for d in devices if d["platform"] == "raspberry" and not d["revoked"]]
    if len(live) != 1:
        raise ApiError(f"expected exactly one active raspberry installation, found {len(live)}")
    return live[0]


def send_and_wait(api: Api, dev_id: str, body: dict, timeout_s: float) -> tuple[str, dict | None]:
    """Queue a command and wait for the device's verdict.

    Returns ("applied" | "failed" | "timeout" | "link_lost", row). "timeout" means no
    ACK in time; "link_lost" means the control plane stayed unreachable. Neither is
    ever reported as success.
    """
    try:
        cid = api.call("POST", f"/admin/devices/{dev_id}/command", body).get("command_id")
    except ApiError as exc:
        print(f"{body['type']}: not queued ({exc})")
        return "link_lost", None
    if not cid:
        print(f"{body['type']}: control plane returned no command id")
        return "failed", None
    deadline = now() + timeout_s
    errors = 0
    while now() < deadline:
        sleep(10)
        try:
            cmds = api.call("GET", f"/admin/devices/{dev_id}/commands")
            errors = 0
        except ApiError:
            errors += 1
            if errors >= LINK_ERRORS_MAX:
                print(f"{body['type']}: control plane unreachable")
                return "link_lost", None
            continue
        cmds = cmds.get("commands", cmds)
        row = next((c for c in cmds if c.get("command_id") == cid), None)
        if row and row.get("status") not in ("accepted", "pending", "queued"):
            if row["status"] == "applied":
                return "applied", row
            print(f"{body['type']}: {row['status']} {row.get('error_code')}")
            return "failed", row
    print(f"{body['type']}: no ack within {timeout_s:.0f}s")
    return "timeout", None


def stage_release(api: Api, dev_id: str, version: str, build_id: str) -> bool:
    """True only after the device acked a stage of exactly this version and build."""
    stage = {"type": "stage_app_update", "payload": {"version": version, "build_id": build_id}}
    for attempt in range(STAGE_ATTEMPTS):
        outcome, row = send_and_wait(api, dev_id, stage, 240)
        if outcome == "applied":
            return True
        stale = outcome == "failed" and row and row.get("error_code") == "staged_candidate"
        if not stale or attempt + 1 >= STAGE_ATTEMPTS:
            return False
        # A leftover staged candidate blocks the stage: clear it, and only go on if cleared.
        cancelled, _ = send_and_wait(api, dev_id, {"type": "cancel_staged_update", "payload": {}}, 240)
        if cancelled != "applied":
            return False
    return False


def read_device(api: Api) -> dict | None:
    try:
        return raspberry(api)
    except ApiError:
        return None


def is_running(device: dict | None, version: str, build_id: str) -> bool:
    return bool(
        device
        and device.get("build_id") == build_id
        and device.get("app_version") == version
        and device.get("online")
    )


def build_package(out: Path) -> Path:
    keys = sorted(p for p in SIGNING_DIR.glob(f"{KEY_ID}.ed25519.*") if "public" not in p.name)
    if not keys:
        sys.exit("signing key not found under the local signing directory")
    env = {**os.environ, "ORNG_APP_SIGNING_KEY": str(keys[0]), "ORNG_APP_SIGNING_KEY_ID": KEY_ID}
    subprocess.run(
        [sys.executable, str(REPO / "scripts" / "build-app-release.py"), "--platform", "raspberry",
         "--arch", "arm64", "--channel", "stable", "--out", str(out)],
        check=True, env=env, cwd=REPO,
    )
    return sorted(out.glob("*.tar.gz"), key=lambda p: p.stat().st_mtime)[-1]


def cmd_status(api: Api, _args: argparse.Namespace) -> int:
    d = raspberry(api)
    keys = ("name", "app_version", "build_id", "online", "armed", "blackout", "last_seen_at")
    print(json.dumps({k: d.get(k) for k in keys}, ensure_ascii=False))
    return 0


def cmd_release(api: Api, args: argparse.Namespace) -> int:
    if args.build:
        package = build_package(Path(args.out))
    else:
        package = Path(args.package)
    manifest_doc = json.loads(Path(str(package) + ".manifest.json").read_text(encoding="utf-8"))
    manifest = manifest_doc["manifest"]
    blob = package.read_bytes()
    digest = hashlib.sha256(blob).hexdigest()
    if digest != manifest["content_sha256"]:
        sys.exit("package sha256 does not match its manifest")
    version, build_id = manifest["version"], manifest["build_id"]
    print(f"package {package.name} sha256 {digest[:12]} signed by {manifest_doc['key_id']}")

    body, ctype = multipart(
        {
            "manifest": json.dumps(manifest),
            "signature_b64": manifest_doc["signature_b64"],
            "key_id": manifest_doc["key_id"],
            "version": version,
            "build_id": build_id,
            "platform": manifest["platform"],
            "arch": manifest["arch"],
            "channel": manifest["channel"],
        },
        {"package": (package.name, blob)},
    )
    published = api.call("POST", "/admin/app/releases/publish", raw=(body, ctype))
    if published["release"]["content_sha256"] != digest:
        sys.exit("cloud hash differs from the local package")
    print(f"published {version} {build_id} (idempotent={published['idempotent']})")

    device = raspberry(api)
    dev_id = device["id"]
    if is_running(device, version, build_id):
        print(f"already running {version} {build_id}")
        return 0
    api.call("POST", f"/admin/installations/{dev_id}/app/assign", {
        "desired_version": version, "desired_build_id": build_id,
        "channel": manifest["channel"], "track_latest": False, "auto_stage": True,
    })
    if not stage_release(api, dev_id, version, build_id):
        print(f"FAILED: {version} {build_id} was not confirmed staged on the device; not applying.")
        return 1
    print("staged (confirmed by the device)")
    apply_body = {"type": "apply_app_update", "payload": {
        "version": version, "build_id": build_id, "content_sha256": digest}}
    deadline = now() + args.wait_min * 60
    last_apply = -APPLY_RESEND_S
    link_errors = 0
    restages = 0
    device = None
    while now() < deadline:
        if now() - last_apply >= APPLY_RESEND_S:
            if args.open_window:
                # The owner's "update now": a short window for exactly this release.
                w_outcome, _ = send_and_wait(api, dev_id, {
                    "type": "open_maintenance_window",
                    "payload": {"version": version, "build_id": build_id,
                                "content_sha256": digest, "ttl_s": args.open_window * 60}}, 240)
                if w_outcome != "applied":
                    print("FAILED: the maintenance window was not confirmed; not applying.")
                    return 1
            outcome, row = send_and_wait(api, dev_id, apply_body, 90)
            last_apply = now()
            if outcome == "failed" and row and row.get("error_code") == "not_staged":
                # A device on older code leaves the staged release in "waiting" after a
                # deferred apply and refuses the retry: stage it again, then retry.
                restages += 1
                if restages > RESTAGE_MAX or not stage_release(api, dev_id, version, build_id):
                    print("FAILED: the release could not be re-staged for another apply.")
                    return 1
                last_apply = -APPLY_RESEND_S
                continue
            if outcome == "failed" and row and row.get("error_code") in APPLY_FATAL:
                print(f"FAILED: device refused the apply ({row['error_code']}).")
                return 1
        sleep(POLL_S)
        seen = read_device(api)
        if seen is None:
            link_errors += 1
            if link_errors >= LINK_ERRORS_MAX:
                print("FAILED: control plane unreachable, the installed version cannot be confirmed.")
                return 1
            continue
        link_errors = 0
        device = seen
        if is_running(device, version, build_id):
            print(f"installed: running {device['app_version']} {device['build_id']}")
            return 0
    if device is None:
        print("FAILED: the installed version could not be read before the deadline.")
        return 1
    print(
        "update staged but not installed: the device is waiting for a maintenance window and "
        f"a safe state (armed={device.get('armed')}, blackout={device.get('blackout')}). "
        "Nothing was forced."
    )
    return 2


def cmd_rollback(api: Api, args: argparse.Namespace) -> int:
    dev_id = raspberry(api)["id"]
    api.call("POST", f"/admin/installations/{dev_id}/app/rollback", {
        "desired_version": args.version, "desired_build_id": args.build_id, "channel": "stable"})
    outcome, _ = send_and_wait(api, dev_id, {
        "type": "rollback_app_update",
        "payload": {"version": args.version, "build_id": args.build_id}}, 240)
    if outcome != "applied" and outcome != "timeout":
        print("FAILED: rollback was not accepted by the device.")
        return 1
    deadline = now() + 600
    while now() < deadline:
        if is_running(read_device(api), args.version, args.build_id):
            print(f"rolled back: running {args.version} {args.build_id}")
            return 0
        sleep(POLL_S)
    print("FAILED: the rolled-back version was not confirmed running.")
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    rel = sub.add_parser("release")
    group = rel.add_mutually_exclusive_group(required=True)
    group.add_argument("--build", action="store_true", help="build and sign from this checkout")
    group.add_argument("--package", help="use an already built and signed package")
    rel.add_argument("--out", default=str(REPO / "dist-app-release"))
    rel.add_argument("--wait-min", type=float, default=15)
    rel.add_argument(
        "--open-window", type=float, default=0, metavar="MINUTES",
        help="open a maintenance window for exactly this release (1-30 min); without it a "
             "venue device never installs",
    )
    rb = sub.add_parser("rollback")
    rb.add_argument("--version", required=True)
    rb.add_argument("--build-id", required=True)
    args = parser.parse_args()
    api = Api()
    try:
        return {"status": cmd_status, "release": cmd_release, "rollback": cmd_rollback}[args.cmd](api, args)
    except ApiError as exc:
        print(f"FAILED: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
