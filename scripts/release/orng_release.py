#!/usr/bin/env python3
"""One command for the whole app-release cycle, with no browser and no password.

  python scripts/release/orng_release.py status
  python scripts/release/orng_release.py release [--build | --package PATH] [--wait-min 15]
  python scripts/release/orng_release.py rollback --version V --build-id B

Auth: the machine release token stored under Windows DPAPI
(%LOCALAPPDATA%\\ORNG-LED-CONTROL\\release\\release-token.dpapi, set by
scripts/release/release-token.ps1). The token can only publish/assign/stage/apply
and read state. It cannot force an update, so the device keeps its own safe-state wait.

Exit codes: 0 installed and verified, 2 update accepted but the device is still
waiting for a safe state (nothing was forced), 1 failure.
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
            raise SystemExit(f"{method} {path} -> {exc.code}: {detail}") from None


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
        sys.exit(f"expected exactly one active raspberry installation, found {len(live)}")
    return live[0]


def send_and_wait(api: Api, dev_id: str, body: dict, timeout_s: int) -> dict | None:
    """Queue a command and wait until the device acks it (applied or failed)."""
    cid = api.call("POST", f"/admin/devices/{dev_id}/command", body).get("command_id")
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        time.sleep(10)
        cmds = api.call("GET", f"/admin/devices/{dev_id}/commands")
        cmds = cmds.get("commands", cmds)
        row = next((c for c in cmds if c["command_id"] == cid), None)
        if row and row["status"] not in ("accepted", "pending", "queued"):
            if row["status"] != "applied":
                print(f"{body['type']}: {row['status']} {row.get('error_code')}")
            return row
    print(f"{body['type']}: no ack within {timeout_s}s")
    return None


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
    if device.get("build_id") == build_id:
        print(f"already running {build_id}")
        return 0
    api.call("POST", f"/admin/installations/{dev_id}/app/assign", {
        "desired_version": version, "desired_build_id": build_id,
        "channel": manifest["channel"], "track_latest": False, "auto_stage": True,
    })
    stage = {"type": "stage_app_update", "payload": {"version": version, "build_id": build_id}}
    row = send_and_wait(api, dev_id, stage, 240)
    if row and row["status"] == "failed" and row.get("error_code") == "staged_candidate":
        # A leftover staged candidate blocks a new stage: clear it only when needed.
        send_and_wait(api, dev_id, {"type": "cancel_staged_update", "payload": {}}, 240)
        send_and_wait(api, dev_id, stage, 240)
    print("assigned and staged")
    apply_body = {"type": "apply_app_update", "payload": {
        "version": version, "build_id": build_id, "content_sha256": digest}}
    deadline = time.time() + args.wait_min * 60
    last_apply = 0.0
    while time.time() < deadline:
        if time.time() - last_apply > 120:
            api.call("POST", f"/admin/devices/{dev_id}/command", apply_body)
            last_apply = time.time()
        time.sleep(15)
        device = raspberry(api)
        if device.get("build_id") == build_id and device.get("online"):
            print(f"installed: running {device['app_version']} {device['build_id']}")
            return 0
    print(
        "update accepted but not installed: the device is waiting for a safe state "
        f"(armed={device.get('armed')}, blackout={device.get('blackout')}). Nothing was forced."
    )
    return 2


def cmd_rollback(api: Api, args: argparse.Namespace) -> int:
    dev_id = raspberry(api)["id"]
    api.call("POST", f"/admin/installations/{dev_id}/app/rollback", {
        "desired_version": args.version, "desired_build_id": args.build_id, "channel": "stable"})
    api.call("POST", f"/admin/devices/{dev_id}/command", {
        "type": "rollback_app_update", "payload": {"version": args.version, "build_id": args.build_id}})
    print("rollback requested")
    return 0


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
    rb = sub.add_parser("rollback")
    rb.add_argument("--version", required=True)
    rb.add_argument("--build-id", required=True)
    args = parser.parse_args()
    api = Api()
    return {"status": cmd_status, "release": cmd_release, "rollback": cmd_rollback}[args.cmd](api, args)


if __name__ == "__main__":
    sys.exit(main())
