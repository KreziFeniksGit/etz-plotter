# Print log

What Egor has printed, from `out/printed/`. Claude updates this when Egor reports a print, and marks a part
**REPRINT** when its geometry changes after it was printed (see `.claude/rules/cad.md`).

Status: `printed` / `REPRINT` (model changed since) / `-` (not printed yet).
"Model" = the model version whose geometry was printed.

| Step | Part (`out/printed/*.step`) | Qty | Status | Model | Reported | Note |
|---|---|---|---|---|---|---|
| 1 | `foot_x4` | 4 | printed | v2.15+ | 24 Nov | all 4 |
| 1 | `y_beam_riser_x4` | 4 | printed | v2.15+ | 24 Nov | |
| 1 | `y_motor_mount` | 1 | printed | v2.15+ | 24 Nov | |
| 1 | `y_idler_bracket` | 1 | printed | v2.15+ | 24 Nov | |
| 1 | `y_idler_slider` | 1 | printed | v2.15+ | 24 Nov | |
| 1 | `y_carriage` | 1 | **REPRINT** | v2.15+ | 24 Nov | v2.20: flat plate, the socket moved to `post_foot`; 4 inserts on top + 2 pins (the post comes off with 4 screws) |
| 2 | `post_foot` | 1 | - | | | v2.20 new: the post socket (with the v2.19 gussets) on a flange; 4 M3 x 12 into the carriage |
| 1 | `y_belt_clamp` | 1 | printed | v2.15+ | 24 Nov | |
| 1 | `y_belt_spacer` | 1 | printed | v2.15+ | 24 Nov | |
| 2 | `post_cap` | 1 | printed | v2.19 | 3 Dec | |
| 2 | `x_motor_mount` | 1 | printed | v2.19 | 3 Dec | |
| 2 | `x_idler_bracket` | 1 | **REPRINT** | v2.19 | 3 Dec | v2.18/v2.19 (Egor): clamp wall with 2 M3 + T-nuts on the boom's -y face (no M5 into the boom end), notch for the 255 mm rail. v2.20: 2 insert holes in the end cap's +x face for the camera mount (or keep the old one: drill 4 mm, 6.5 deep, heat-set 2 inserts) |
| 2 | `camera_mount` | 1 | - | | | v2.20 new: boom camera holder on the X idler end cap; prints standing on its +x end |
| 2 | `x_idler_slider` | 1 | printed | v2.19 | 3 Dec | |
| 2 | `wrist_wrist_carriage` | 1 | printed | v2.19 | 3 Dec | |
| 2 | `wrist_x_belt_riser` | 1 | printed | v2.19 | 3 Dec | |
| 2 | `wrist_x_belt_clamp` | 1 | printed | v2.19 | 3 Dec | |
| 3 | `wrist_chain_post` | 1 | printed | v2.19 | 3 Dec | |
| 3 | `wrist_arm_top` | 1 | printed | v2.19 | 3 Dec | |
| 3 | `wrist_arm_bottom` | 1 | printed | v2.19 | 3 Dec | |
| 3 | `wrist_end_plate` | 1 | printed | v2.19 | 3 Dec | |
| 3 | `wrist_shelf` | 1 | printed (old) | v2.19 | 3 Dec | v2.20 removed the camera tab and holes (camera moved to the boom). No reprint needed: the old tab is only unused; cut it off if it touches anything |
| 3 | `wrist_wrist_hub` | 1 | **REPRINT** | v2.19 | 3 Dec | v2.22 (4 Dec): new hub for the 12 V KK-P25/11 magnet, M4 x 12 cap screw from the back (head slides in from the side), no insert |
| 5 | `y_chain_guide` | 1 | printed | v2.19 | 3 Dec | |
| 5 | `chain_link_x28` | 28 | - | | | v2.21 new: printed cable chain, 14 X + 11 Y + 3 spare. PETG. Print 3 links + 1 of each end first and test the snap and the bend |
| 5 | `chain_end_fixed_x2` | 2 | - | | | v2.21: fixed end of each chain (boom top, Y chain guide), open top |
| 5 | `chain_end_moving_x2` | 2 | - | | | v2.21: moving end (chain post, Y carriage); prints floor down |

Test stands (not plotter parts):

| Stand | Part | Qty | Status | Reported | Note |
|---|---|---|---|---|---|
| camera | `camera_stand/out/camera_stand_{base,post,slider}.step` | 3 | printed | 19 Nov | stand built |
| wrist | `wrist_stand/out/wrist_stand_base.step` | 1 | - | | 24 Nov model |
| wrist | `wrist_stand/out/wrist_stand_post.step` | 1 | - | | |
| wrist | `wrist_stand/out/wrist_stand_head.step` | 1 | - | | 3 Ruthex inserts |

Step 1: all printed (24 Nov). Waiting for the MGN12 rails (400 + 255, MGN12H blocks) to assemble the Y axis.

"v2.15+": these parts have the same geometry from v2.15 (23 Oct) to v2.17 (y_carriage changed in v2.19). A print made before 23 Oct may be
the older shape (feet, beam bolts); tell Claude if so.
