---
tags: [component, open]
source: docs/status.md
updated: 2026-11-30
---
# DF-1901A camera

USB webcam board, chosen by Egor (19 Nov), out of its case. Measured: PCB 54 x 19, lens d 14 x 23 in the middle, 3 M3 holes.
1080p. No datasheet anywhere (searched 30 Nov): HFOV ~72 deg is only an estimate from the camera stand test - measure it
(lens at a known height over a ruler, `laptop/cam_stand.py` +/- keys). Modelled on top of the wrist shelf, lens down
through a hole (v2.16). Goes to the laptop over USB, not to the ESP32.

**Open (30 Nov): where it sits.** Left unsolved on purpose; full pros/cons in `docs/status.md` open item 4.
- Wrist (now): close, sharp (~20 px/mm), checks each pick and the wrist angle, no parallax; but ~16 photos per field scan.
- Short mast on the boom's +x end: whole field in 1 photo; stack parallax, shelf in the view, parked footprint unchecked.
- A fixed stand over the field is not allowed: parked, nothing may be over the field ([[ETZ device task]]).
Decide after the HFOV measurement, the first real scan and the full ETZ tasks.

Blocks: the real scan in [[Vision pipeline]] and [[Run program]] (RealCamera not built), bring-up step 9 ([[Bring-up]]).
Related: [[Open Items]], [[TOF400C distance sensor]] (stack height, also the parallax fix for a high camera).
