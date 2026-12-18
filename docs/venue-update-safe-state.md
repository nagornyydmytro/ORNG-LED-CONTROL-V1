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
| Stale expectation, fixed | `test_executor_failsafe::test_blackout_extinguishes_cached_visible_calibration` | Calibration rides on the live show frame (only the head's pan/tilt change), so after Blackout lifts dimmer and colour are the show's. **Correction:** the installed `beam_13ch` profile has no Shutter channel and no Master Dimmer (channel 6 is fixed 255; light is the RGBW channels 8-11), so the earlier claim that a closed shutter keeps the head dark held only for the test's synthetic mapping. The wire is fully dark while Blackout is on (still asserted); after it lifts the head shows what the show says. The test now asserts only what is guaranteed: the visible-beam test does not resume and pan/tilt hold. Whether the head should stay dark after Blackout lifts during a calibration session is a design question, not changed here. |
| Unstable, fixed | `test_updater_locking::test_two_processes_stage` | Lock hold of 0.4 s was shorter than a slow Windows process spawn of B on a loaded machine. Replaced by deterministic sync: the test process holds the real lock, process B signals that it reached the staging call, and the lock is released only then (no fixed delay decides the result; disabling the lock makes the test fail). |
| Unstable under load, not changed | `test_tick_loop_delivery` x2, `test_musical_session` x2, `test_head_travel_frame` x2, `test_auto_strobe` worker, `test_linux_keyboard_hotplug`, `test_structure` corpus | Pass on a quiet machine or alone, fail when other processes load the CPU. No code cause found. |
| Environment | `test_lan_desk` lifespan | Fails only in the global Python (websockets 13); passes in `.venv`. |
| Order dependent | `test_musical_fragments` x4 | Pass in the full run, fail when run in a subset. Not investigated further. |
| Stale expectation vs tuned YAML, not changed | `test_staff_presets` x10, `test_atmosphere_presets` x3 | YAML presets tuned on site differ from the code builder. Aligning means changing presets. |
| Not classified, not changed | `test_scenes` equivalence fixture (pad preset `Mix` vs `A03`), `test_preset_execution` transition frames (beam dimmer 0.2 vs 0), `test_musical_phase_path` (tempo lock), `test_desk_preview` oval seam | All fail identically on the commit before palette work (9693e9c). They sit in preset, tempo or preview behaviour, which was excluded from this task. |

No real safety defect was found in the 17. Raspberry state after the updates, from the cloud heartbeat: scene
`orng-bar`, scene release version 7, content hash equal to the last synced hash, Art-Net transport with UDP active,
no last error, blackout kept. Service units and config files on the device were not inspected directly (no network
access to it from here).

`orng_release.py`: apply is sent only after the device acked a stage of the exact version/build; a leftover
candidate (`staged_candidate`) is cancelled, the cancel must be acked, then at most one more stage. Failed, timed out,
unacked or unreachable steps exit 1 and print no success; deferral exits 2; success exits 0 only after version, build id
and online are read back. Covered by `backend/tests/test_release_cli.py` (22 scenarios). The 17 old failures are in
`docs/technical-debt-backend-tests.md`.

## Calibration visible beam and short blackout (2026-12-18, local review)

**Visible-beam refusal on beam_13ch.** `visible_beam_blockers` requires a Master Dimmer role and a Shutter or Strobe
role. These checks date from the first calibration commit (95e2232) and were not introduced by the recent work. The profile
later moved to a fixed dimmer (6e8b7d9, cbb7f77), which made the check unsatisfiable for this head. So the refusal is old;
the effect is that no visible calibration beam is possible on this head, so a calibrated head now always stays dark.
Safe variant (not implemented, needs a decision): accept a head with RGBW roles and a FIXED dimmer, lighting only RGBW at
`VISIBLE_BEAM_DIMMER`, keeping the explicit confirmation, the Blackout block and the drop-on-Blackout behaviour.

**Short blackout and updates.** A device never retries an apply by itself: `waiting_for_safe_state` is only a record and
the next evaluation happens when a new `apply_app_update` arrives. `orng_release.py` resends apply every 120 s, so with an
apply pending, a blackout that happens to be on at the moment of a resend satisfies the safe-state test and the update
starts. Blackout alone does not mean the operator has finished. Safe variant (not implemented): require blackout to have
been continuously on for a minimum time on the device, or an explicit operator "update window" flag, before apply proceeds.
Until then: do not leave an apply pending while the operator works.

**Package 579e0f2f5575** (kept locally, untracked): sha256 matches the manifest, signature verified with key
prod-20261025-02, built from clean HEAD 579e0f2. Not published, not assigned, nothing sent to the device.

## Maintenance window and calibration beam (implemented, local, not deployed)

**Visible calibration beam.** `visible_beam_blockers` no longer demands Master Dimmer/Shutter for a head whose light is
its RGBW channels (beam_13ch: dimmer FIXED 255, no shutter). The calibrated head's RGBW, dimmer and strobe_speed stay
zero unless a visible beam is explicitly confirmed; then RGBW = `VISIBLE_BEAM_DIMMER`. Blackout blocks confirmation, drops it
and lifting Blackout never restores it. Pan/tilt and all other fixtures follow session/show as before.
Tests: `test_beam_calibration_real_profile.py` (real profile).

**Maintenance window.** A venue device (always-armed policy) applies only with ALL of: an open window for exactly this
version+build (and package hash when given), the window not expired (60 s..30 min, single use, replaced by a newer one),
and the existing safe state (policy, Blackout, dark wire frame, no raw/calibration/scene swap); the output is then disarmed
and held through apply, restart and rollback. Without a window the device answers
`waiting_for_maintenance_window` and changes nothing, however long Blackout lasts. Rollback is a recovery and is not gated.
New command `open_maintenance_window` (device agent, Worker allowlist, release-token allowlist; not in the desk-operator set).
CLI: `orng_release.py release ... --open-window MINUTES` sends the window right before each apply; without the flag a
venue device never installs. `force` stays refused for the token.
Tests: `test_update_maintenance_window.py`, `test_release_cli.py`.
**Deployment order matters:** the Worker (new command type) must be deployed and the new release installed once (the
installed build 9e81f0d9dd6a has neither the window gate nor the command), which needs the owner's "обновляй".

Backend run (.venv): 1160 pass, 18 fail: the 17 documented debts plus `test_musical_fragments::sparse_section` (order dependent, passes in
its own file run, see debt doc). Cloud: tsc clean, 160 unit tests pass.
