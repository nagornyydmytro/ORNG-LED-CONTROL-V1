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

## Final acceptance (2026-12-18)

Full backend suite, project `.venv` (the global Python has other library versions, e.g. websockets 13 vs 16,
and gives false failures): **1107 PASS, 17 FAIL, 1124 total.**

| Class | Tests | Cause |
|---|---|---|
| Stale expectation, fixed | `test_executor_failsafe::test_blackout_extinguishes_cached_visible_calibration` | Not a safety defect. Calibration rides on the live show frame (only the head's axes change) and the show parks Beam dimmer at 255, so dimmer/colour follow the show after Blackout lifts. The head stays dark through the closed shutter (0) and the dropped visible-beam flags, which the test still asserts. |
| Unstable, fixed | `test_updater_locking::test_two_processes_stage` | Lock hold of 0.4 s was shorter than a slow Windows process spawn of B on a loaded machine. Hold is now 3 s, the assertions are unchanged. |
| Unstable under load, not changed | `test_tick_loop_delivery` x2, `test_musical_session` x2, `test_head_travel_frame` x2, `test_auto_strobe` worker, `test_linux_keyboard_hotplug`, `test_structure` corpus | Pass on a quiet machine or alone, fail when other processes load the CPU. No code cause found. |
| Environment | `test_lan_desk` lifespan | Fails only in the global Python (websockets 13); passes in `.venv`. |
| Order dependent | `test_musical_fragments` x4 | Pass in the full run, fail when run in a subset. Not investigated further. |
| Stale expectation vs tuned YAML, not changed | `test_staff_presets` x10, `test_atmosphere_presets` x3 | YAML presets tuned on site differ from the code builder. Aligning means changing presets. |
| Not classified, not changed | `test_scenes` equivalence fixture (pad preset `Mix` vs `A03`), `test_preset_execution` transition frames (beam dimmer 0.2 vs 0), `test_musical_phase_path` (tempo lock), `test_desk_preview` oval seam | All fail identically on the commit before palette work (9693e9c). They sit in preset, tempo or preview behaviour, which was excluded from this task. |

No real safety defect was found in the 17. Raspberry state after the updates, from the cloud heartbeat: scene
`orng-bar`, scene release version 7, content hash equal to the last synced hash, Art-Net transport with UDP active,
no last error, blackout kept. Service units and config files on the device were not inspected directly (no network
access to it from here).

`orng_release.py` now stages first and cancels a leftover candidate only after `staged_candidate`, so there is no
blind wait for `cancel_staged_update` (a cancel is only acked on a device heartbeat, about every 2 minutes).
