# Venue update safe state

The venue Raspberry keeps its output armed under blackout, so `armed` alone does not mean a show is running.
`AppUpdateService._venue_confirmed_dark()` defines the safe state, and apply proceeds without `force` only when all hold:

- venue always-armed policy is on;
- blackout is on;
- every light channel of the outbound wire frame is zero;
- no raw test, no beam calibration, no scene swap in progress.

Anything unread or unexpected is not safe, and the apply stays `waiting_for_safe_state`.

Lifecycle: the apply disarms and re-verifies dark, moves to APPLYING, which holds the venue re-arm
(`_updater_blocks_venue_arm`: apply-request file or an apply state). Every process start begins in blackout
(`AppRuntime.create`), and arming happens only under blackout after the update window closes.
Rollback uses the same helper path, so the same holds apply.

Tests: `backend/tests/test_updater_venue_safe_state.py`.

The machine release token cannot send `force`. A device that still runs code from before this change needs one
reviewed force-apply to migrate; later releases need none.

A stale staged candidate blocks a new stage (`staged_candidate`) and a replaced assignment fails apply
(`assignment_replaced`). `scripts/release/orng_release.py` sends `cancel_staged_update` first (allowed for the token).

## Evidence (2026-12-18, real venue Raspberry)

| Step | Result |
|---|---|
| Release 0bdb099e80e6 (palette + safe-state fix), signed `prod-20261025-02` | published, sha256 verified |
| Old build af563eb4a7af refused the update without force (armed) | expected, old code |
| One-time migration: stale staged candidate cancelled, new staged, force-apply by admin session under blackout=true | installed, device runs 0bdb099e80e6, blackout kept |
| `palette` command on the device (blackout on) | acked `applied`, switched off after |
| Production `/palette` (Playwright, 1280 px) | switch, 10 swatches, 2 strips, no overflow |
| Second release 9e81f0d9dd6a via release token only, no force, no admin session | installed, blackout kept |
| Rollback to 0bdb099e80e6 via release token | device ran 0bdb099e80e6, blackout kept |
| Roll forward to 9e81f0d9dd6a via release token | installed, device runs 9e81f0d9dd6a, blackout kept |

Open backend test failures (pre-existing, unchanged by this work): `test_staff_presets` / `test_atmosphere_presets`
(YAML presets tuned on site differ from the code builder), `test_scenes` equivalence fixture, `test_preset_execution`,
`test_musical_fragments` and `test_musical_phase_path` (tempo lock), `test_desk_preview`, `test_executor_failsafe`
(calibration cached-visible). Fixing them means changing presets, light behaviour or tempo algorithms, which was
excluded, so they are left as they are. `test_updater_locking`, `test_head_travel_frame`, `test_musical_session`,
`test_tick_loop_delivery` pass alone and fail only under load.
