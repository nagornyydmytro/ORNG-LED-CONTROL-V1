# Machine authorization for releases (proposal, not implemented)

## Why a human is needed today
Admin API access is only a password login (`POST /admin/auth/login`) that issues a
12 h session cookie plus a CSRF cookie. Device tokens cannot publish or assign
app releases (`app:read_assigned` only, enforced by tests). There is no
non-interactive admin credential, so an agent has nothing to use between sessions.

## Proposal
A separate, narrow release token instead of reusing the admin password:
- New Worker secret `RELEASE_TOKEN_HASH` (SHA-256 of a random 256-bit token), checked in
  constant time in `resolveAdminSession` only for an `Authorization: Bearer` header.
- Scope allowlist, nothing else: `GET /admin/devices`, `GET /admin/devices/:id/live`,
  `GET /admin/app/*`, `POST /admin/app/releases/publish`,
  `POST /admin/installations/:id/app/assign|rollback`, and device commands
  `stage_app_update`, `apply_app_update`, `rollback_app_update`, `check_app_update`.
  No scenes, pairing, rotation, revoke, light commands or `arm`.
- Bearer requests skip cookie/CSRF only, keep the origin and gateway checks, and write
  the audit log with actor `release-token`.
- Local storage: DPAPI-encrypted file under `%LOCALAPPDATA%\ORNG-LED-CONTROL\cloudflare\`
  (same pattern as the Cloudflare token), set by an owner-run script with hidden input.
- Rotation: replace the secret, re-run the script. Never in Git, logs or chat.

## Needs the owner
Writing the Worker secret is a production secret write (`wrangler secret put`), which
this project requires to be requested explicitly. Implementation is a Worker change
plus tests; it was not done here.
