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
| Publish via admin | BLOCKED | no admin session; Chrome extension not connected (`list_connected_browsers` = []) |
| Assign / update / health on Raspberry | BLOCKED | depends on publish |
| Rollback check | BLOCKED | depends on install |
| `palette` command to device | BLOCKED | device runs the old build until updated |
| `/palette` visual check | BLOCKED | needs browser |

Pre-existing failures: preset YAML vs builder drift (`test_staff_presets`,
`test_atmosphere_presets`, `test_scenes`, `test_preset_execution`), music
fragment tests, `test_updater_locking` timing, `test_desk_preview`,
`test_executor_failsafe`. Not touched: fixing them changes presets.
