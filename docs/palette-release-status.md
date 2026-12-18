# Palette release status (2026-12-18)

Snapshot, not proof of what is live. Raspberry install is NOT confirmed.

| Item | Status | Evidence |
|---|---|---|
| Code on GitHub | PASS | commit `b52e49e` on `origin/main` |
| Worker deploy | PASS | version `9a1765b2-419c-4baa-a3d4-8f7a8a965a7d` (deploy output) |
| Frontend / cloud tests | PASS | 199 frontend, 146 cloud unit + 10 workers |
| Palette backend tests | PASS | `tests/test_palette_mode.py` (5) |
| Full backend suite | FAIL (pre-existing) | 26 failed / 1087 passed; 23 fail identically on `9693e9c` (parent), 3 pass alone (load-sensitive). No regression from palette. |
| Release package | PASS | `orng-app-0.2.0-b52e49eb4d2d-raspberry-arm64.tar.gz`, sha256 `57c9ad52972d89fe759ec9f564ee633366132ccf356f14dc85619ee18fda1839`, key `prod-20261025-02`, signature verified |
| Publish via admin API | PASS | `POST /admin/app/releases/publish` -> 200, release `aba4e049-848a-4adf-a9ea-37bcc020c636`, cloud `content_sha256` equals the local file hash |
| Assign to Raspberry | PASS | `POST /admin/installations/7e4457ad…/app/assign` -> 200 (`stable`, `0.2.0`, `b52e49eb4d2d`, auto_stage) |
| Stage on device | PARTIAL | 3 `stage_app_update` commands acked `applied`; the device record does not yet show `staged_*`, install not confirmed |
| Apply / version / services / config / rollback | BLOCKED | apply needs blackout + disarm on the live venue output; the auto-mode check denied those commands. Device still runs `af563eb4a7af`. |
| `palette` command to device | BLOCKED | needs the new build on the device |
| `/palette` UI (local, Playwright) | PASS | 10 swatches, 2 strips, no horizontal overflow at 1280 and 375 px; switch, swatch and hue strip reach the engine (`palette_on`, `palette_hex`) and the switch turns it off |
| `/palette` on light.orng.wtf | NOT_TESTED | no browser extension; same bundle as the local build |

Pre-existing failures: preset YAML vs builder drift (`test_staff_presets`,
`test_atmosphere_presets`, `test_scenes`, `test_preset_execution`), music
fragment tests, `test_updater_locking` timing, `test_desk_preview`,
`test_executor_failsafe`. Not touched: fixing them changes presets.

## Update 2026-12-18 (second session)

| Item | Status | Evidence |
|---|---|---|
| Release token (Worker, tests) | PASS | `cloud/tests/release-token.test.ts` (4); cloud unit 150 + workers 10 green; Worker version `748d1efd-47a7-4c99-9453-5abba41db0a5` |
| Token on real infra | PASS | status 200, `/admin/app/releases` 200, wrong token 401, `/admin/audit` 403 |
| Secret and local credential | PASS | `RELEASE_TOKEN_HASH` set (sha256 prefix `33c758f6`), token in DPAPI file |
| One-command cycle | PASS (deferral) | `orng_release.py release --package …` published (idempotent), assigned, staged, apply requested; exit 2, nothing forced |
| Install on Raspberry | BLOCKED | device runs `af563eb4a7af`; apply waits because venue `armed` stays true; `force` was refused by the safety check |
| Version / services / config / rollback / palette on device | BLOCKED | need the install |
| Admin session | PARTIAL | logged out and cookie files deleted; the signed cookie is not server-revocable and expires within 12 h |
