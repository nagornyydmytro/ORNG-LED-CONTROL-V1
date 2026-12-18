# Machine authorization for releases

Implemented 2026-12-18.

## Why a human was needed
Admin API access was only a password login (12 h signed session cookie + CSRF). Device
tokens cannot publish or assign app releases. There was no non-interactive credential.

## What exists now
- `cloud/src/auth/releaseToken.ts`: a Bearer token checked against the Worker secret
  `RELEASE_TOKEN_HASH` (SHA-256, constant-time compare). No cookie or CSRF needed.
- Scope: read `/admin/devices*`, `/admin/app/releases`, `/admin/app/events`;
  `POST /admin/app/releases/publish`; `POST /admin/installations/:id/app/assign|rollback`;
  device commands `request_state`, `check|stage|apply|cancel|rollback` app update.
  Everything else is 403 (scenes, pairing, rotation, revoke, audit, lights, arm/disarm).
  `force` / `force_unsafe` in an update command is 403, so the token cannot skip the
  device's own safe-state wait.
- Audit actor is `release-token`.
- Local storage: DPAPI file `%LOCALAPPDATA%\ORNG-LED-CONTROL\release\release-token.dpapi`
  (current user only). Create or rotate: `scripts/release/release-token.ps1 -Rotate`
  (sets the Worker secret first, then stores the token; the token is never printed).
- CLI: `python scripts/release/orng_release.py status | release --build|--package P | rollback`.
  Cloudflare rejects the default `Python-urllib` User-Agent (error 1010), so the CLI
  sends `orng-release-cli/1.0`.

## Known limit: the venue Raspberry never reports a safe state
`disarm_output` on the venue Raspberry immediately re-arms under blackout
(`runtime.py`, "BLACKOUT is the only light kill switch"), so `armed` stays true. A normal
`apply_app_update` waits while armed, therefore it never starts on the venue device.
The last successful install (2026-11-28, `venue-pause-force-apply`) used `force`. The
release token cannot force, so the CLI exits 2 ("waiting for a safe state") and changes
nothing. Resolving this needs a decision by the owner: either a one-off forced apply
under confirmed blackout by an admin session, or a change to the device's safe-state
rule (blackout confirmed counts as safe on the venue role).

## Session cookies
Admin sessions are signed cookies with no server-side revocation list. Logging out
clears the browser copy only; invalidating every session needs a new
`ADMIN_SESSION_SECRET`.

## staged_* looks empty
`staged_app_version` / `staged_build_id` are only broadcast from the WebSocket heartbeat.
A device that links through the REST mailbox (as the venue Raspberry does) never fills
them in the admin API, so an empty field does not mean the stage failed.
