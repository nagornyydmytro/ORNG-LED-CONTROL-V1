# Backend test debt (17 failures that predate the palette and updater work)

Counted in the project `.venv` on 2026-12-18: 1107 pass, 17 fail, 1124 total. The same tests fail on commit
`9693e9c`, before the palette work. No test was weakened, no preset, tempo algorithm or preview geometry was changed.

| Tests | Count | What differs |
|---|---|---|
| `test_staff_presets::test_staff_yaml_matches_catalog_builder[P01..P10]` | 10 | YAML presets tuned on site (e.g. palette `warm_orange`) differ from the code builder (`rose`). |
| `test_atmosphere_presets` yaml-vs-builder, `exactly_one_vertical_episode[A01-glow_line]`, `a01_ep4_is_the_red_static3_wave` | 3 | Same drift (e.g. effect `glow` vs `glow_eq`). |
| `test_scenes::test_equivalence_vs_pre_scene_fixture` | 1 | Pad preset list `Mix` vs the old fixture's `A03`. |
| `test_preset_execution::test_transition_frames_for_cut_soft_fade_and_a_short_episode` | 1 | Beam dimmer 0.2 where the test expects 0. |
| `test_musical_phase_path::test_preset_musical_beats_carry_the_heard_offset` | 1 | Beat offset 0.0 where 1.55 s is expected. |
| `test_desk_preview::test_oval_preview_seam_stays_on_the_motion_loop` | 1 | Seam error 0.176 where under 0.05 is expected. |

Needs an owner decision per item: either the tuned YAML or the builder/fixture is the truth. Until then they stay red.

Load- or order-sensitive, not counted above (pass on a quiet machine or inside the full run): `test_tick_loop_delivery`,
`test_musical_session`, `test_head_travel_frame`, `test_auto_strobe` worker test, `test_linux_keyboard_hotplug`,
`test_structure` corpus, `test_musical_fragments` (fails when run as a subset). Run tests with the project `.venv`:
the global Python has other library versions (websockets 13 vs 16) and fails `test_lan_desk`.
