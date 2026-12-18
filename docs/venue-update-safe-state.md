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
