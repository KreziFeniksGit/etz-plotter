# Bring-up: from the first power-on to the first task (real plotter)

Do the steps in order; each has the commands (serial monitor or the dashboard's command box) and a pass check.
Numbers you measure go into `laptop/machine_cal.json` (keys in brackets; `laptop/machine.py` has the defaults), and
firmware settings into a profile with `save`. Commit `machine_cal.json` after each session.
Before anything: practise the whole run on the digital twin (`python laptop/run.py`, board = TWIN).

## 0. Battery (do this first - see pcb/review_2026-10-27.md)
- Multimeter on the pack and on each cell (balance lead). 4S: 3.7..4.2 V per cell. A cell under 3.0 V: charge on a
  balance charger at 0.1-0.2 C; under ~2.5 V or swollen: do not use the pack.
- Compare the multimeter with the dashboard's battery number; more than 0.3 V apart -> tell Claude (calibration factor).
- Unplug the battery after every session (the logic regulator drains it, docs/pcb_guide.md section 4).

## 1. First power-on
1. Motors unplugged, battery on, stop button released. Dashboard -> Connect -> **Self-test**.
   Pass: drive power on, battery >= 14.8 V, all 3 drivers answer, "settings arrived", "sees STEP and DIR", "counts our steps".
2. Plug the motors (power off while plugging!). Self-test again. Which plug is which axis: `pcb/axes_map.png`.
3. Motors loose on the desk (or the belts off): `status` (each driver OK, its current), then `test` (each motor one
   turn forward and back, X, then Y, then wrist) and `r x 0.25`, `r y 0.25`, `r w 0.25`. Pass: smooth turn, no
   buzzing, the right motor moves. Buzzes / shakes in place = coil pairs mixed in that cable.
   On a bench supply below 14 V instead of the battery: `set batlow 0`, `set batstop 0` first (else the battery guard
   refuses moves), and set them back to 14.8 / 14.0 for the battery.

## 2. Directions
- `r x 0.1`, `r y 0.1`: the carriage must move towards larger machine x / y (away from the home switch side).
  Wrong way: `dir x` / `dir y`, then `save`.
- Wrist: `r w 0.25` turns a quarter; note which way (positive = counter-clockwise seen from above is our convention;
  else `dir w`).

## 3. Home switches and homing
1. Self-test shows "home switches: X free, Y free". Press each switch by hand: it must show PRESSED (NC wiring: a
   broken wire also reads PRESSED, which is the safe side).
2. `home x`, then `home y` (`home all` later). Pass: `ok home x`, the carriage stops gently at the switch.
3. With the carriages at home, measure the CAD positions: X carriage pivot x and Y carriage centre y from the
   polygon's corner -> [`home_pxb`, `home_pyc`] (CAD park = 287 / 40). Machine x = polygon x + 13 (v2.17: the machine
   stands 13 mm further from the field, plywood -x edge 77 mm from the polygon edge), so add 13 to the measured x.
4. Soft limits: after homing, `gomm x 200` must answer `err limit x`.

**Measured 2 Dec (Egor, no switches yet: zero set by hand ~1 mm from one end, jogged to ~1 mm from the other):**
X 0..12300 steps (153.8 mm at 80 steps/mm; model 165, worst ETZ sheet needs 163) - **11 mm short, cause open**.
Y 0..-27500 steps, zeroed at the Y idler end (343.8 mm; model 336): Y ran backwards, Egor set `dir y` (2 Dec), so
now + = away from the idler / home switch end, as the firmware and laptop expect. Limits: `xmax 150`, `ymax 339`.
Ruler: `m y 10000` = 124 mm (80.6 steps/mm), `m x 8000` = 99 mm (80.8 steps/mm) -> X travel 152 mm, Y 341 mm.
X is stopped by the orange plastic stopper in the rail end (keeps the block from sliding off). In the model the X
block (z 139..149) passes UNDER the X idler end cap (bottom z 150), so the cap is not a hard stop: do not just
remove the stopper - the block could run off the rail and lose its balls.

**Homing without switches (firmware 2 Dec, only compiled):** the motor feels the end stop through its load reading.
1. `tune y` first and read the "load normal" numbers: they must be well above 20 at 40 mm/s (3200 steps/s). X read 0
   on 2 Dec: if `tune x` shows ~0 too, X cannot home this way (check `reg x`: GCONF bit 2 must be 0 = StealthChop).
2. `set yhomesg 1`, `set yhome -1`, Y in the middle, `home y`. Pass: it bumps the idler end once, gently, and the
   event shows `load normal n, at the stop m` with m well under n. Repeat 5 times: `(... mm lost)` must stay
   within 0.3 mm. Too eager (stops in the middle): `set homesgpct 35`; does not stop: `set homesgpct 65`; too hard a
   bump: `set homesgcur 45`. Then the same for X (its stop is the orange plastic stopper). `save`.
3. Then in `machine_cal.json` `"home_at_start": true` again: run.py homes at every Start.

**Y end-stop homing works (4 Dec, Egor):** load normal 206..209, at the stop 0 (trip below 103): a clean signal.
5 homings, "mm lost" -0.77 / -0.79 / -0.77 / -0.80 (spread 0.03 mm = repeats very well). The ~0.78 mm is not lost
steps: it is how far the count runs on while the motor already presses on the stop, before 2 low readings trip it
(~20 ms at 40 mm/s); the same every time, so the zero is the same every time. Real lost steps = the change from ~0.78.
**X (4 Dec):** `tune x` read load ~80 (2 Dec: 0), no slip up to the firmware's 16000 steps/s; the acceleration
readings were noise (lowest 64, 50, 0, 0, 14, 118 as it rose), so the 143360 steps/s^2 it kept is not proven.
End-stop homing on the orange stopper: load normal ~190, at the stop 32..88 (trip below ~95, a softer drop than Y).
"mm lost" -1.55 / -1.60 / -1.61 / -0.82 / -0.78: two groups exactly 0.8 mm apart. 0.8 mm = 4 full steps = one
electrical turn of the motor: a stalled stepper skips in whole electrical turns, so on the stop it skipped 1 or 2.
The zero itself repeats within ~0.06 mm (the values minus whole 0.8 mm skips); Y's 0.78 is the same single skip.
So "mm lost" can only show real lost steps in steps other than 0.8 mm: check lost steps with calipers at a fixed
position instead (`gomm x 5`, measure carriage to frame, fast moves, `gomm x 5`, measure again).

**CRASH in the middle of fast moves (4 Dec):** `m y 20000` from home stopped twice with CRASH y at pos 10098 / 10321
(the middle of the move = where it starts to slow down), load 48 / 0; also CRASH x at pos 862 and y at pos 121 just
after the start. The event always said "at 0 steps/s" (it read the speed after the halt: fixed). Likely false trips:
the detector also judged while speeding up / slowing down, where the load reading swings to 0 by itself. Firmware
(only compiled): it now judges only at cruise speed and prints the real speed. Check after flashing: `home y`,
`m y 20000` x 5 without CRASH, then `home y` again ("mm lost" ~0.8 = no real slip). If CRASH still comes at cruise
speed at the same spot: look for something real there (cable / chain catching, belt rubbing).
**Measured by Claude over the serial port (4 Dec, after the cruise-only fix):** CRASH y still came at cruise, 11200
steps/s, loads 22..86 against normals 136..302, at random places. With `crash y 0`, 3 round trips 5 <-> 250 mm each at
accel 20000, 60000 and 143360, then `home y`: "mm lost" 0.04 / -0.85 / -0.74 = 0 or one 0.8 mm homing skip, so no real
slip at any of them: the CRASHes were false. At 140 mm/s the load reading dips by itself. `crash y 10`: 8 + 6 legs at
full speed, no false trip (a real hit on Y reads 0..2). X at 30 %: 8 legs 5 <-> 140 mm, no trip, 0.02 mm lost.
Advice: `crash y 10`, `save`. (Bare `speed` / `accel` used to SET every motor to 50 / 100: now they only show.)
**Homing missed the end once (4 Dec):** `home y` from 5 mm ran on without tripping and the motor ground on the idler
end for ~9 s until Egor cut the motor power. The load at the stop had been 60..84 against a trip line of 89..100 in
the homings before (0..2 in the first ones): too thin a margin. Firmware (flashed): a trusted axis now searches only
to the end it expects + 10 mm.
**`homesgpct 65` (4 Dec, Egor):** 5 x `home y`: normal 204..210, trip below 132..136, at the stop 112..120; mm lost
-0.38 (first after the change of trip point), then -0.77 / -0.79 / -0.77 (repeats within 0.02 mm). "At the stop" is the
reading that tripped it, so it always sits just under the line: the trip comes sooner, with less push into the end.
From far away (`crash y 10`, `gomm y 200`, `home y`): -0.82 mm lost = tripped at the real end, pass.
X at 65 % (4 Dec): mm lost +0.59 / +0.23 / +0.01 / +0.80 (last one from 120 mm away): the trip now comes on the
first touch of the soft orange stopper, which gives a little differently each time, so X's zero repeats within
~0.8 mm (at 50 % it pushed in harder and repeated within ~0.06 mm plus whole 0.8 mm skips). Accepted for now: much
less than the magnet's capture radius. If X picks miss: a per-axis trip % (X 50, Y 65) or a hard printed X stop.

## 4. Steps per mm
1. `home all`, mark the carriage on the profile, `gomm y 200`, measure the real distance D with a ruler.
   [`steps_per_mm_y`] = 80 x 200 / D. Same for X with 120 mm. Expect 80 +- 1.
2. `gomm y 0` -> it returns to the mark (within 0.2 mm: else the belt slips or the pulley grub screw is loose).

## 5. Speed (ETZ: at least 100 mm/s = 8000 steps/s)
- The firmware default (3200 steps/s = 40 mm/s) is BELOW the rule. run.py sets the speeds from machine_cal.json at
  every start, but also set them in the board: `speed 8000`, `accel 40000`, `jerk 20`, `save`.
- `tune x` / `tune y` (needs the carriage in the middle and free travel both ways) -> fastest reliable values;
  write 70 % of them into [`speed_x`, `accel_x`, ...] and `save`.

## 6. Servo lift
0. Before the boards: the servo alone with `bench/servo_test` (type an angle, see its README for wiring). Does it
   follow 0 / 90 / 180? Does it buzz at the ends (then narrow `cal`)? Note the pulses.
   **Done 2 Dec (Egor): servo works; 0 deg (500 us) = arm far up**, so a lower pulse lifts ([`servo_sign`] likely -1).
   The grab heights he calibrates himself.
   **Measured 2 Dec (Egor), servo degrees (0 deg = 500 us) to touch the top of a stack:** 1 stack 32, 2: 28, 3: 25,
   4: 22, 5: 19, 6: 15. Fit (all within 0.4 deg): `servo_us_level` 724.6, `servo_us_per_deg` 10.14, `servo_sign` -1
   (in `laptop/machine_cal.json`). Carry height 36 mm = servo 11.3 deg. Egor drives the machine from the serial
   monitor for now, not the laptop programs.
   **Re-measured 5 Dec (Egor), new hub and 12 V magnet:** 1 stack 52, 2: 48, 3: 45, 4: 42, 5: 39, 6: 35. All exactly
   20 deg above the 2 Dec numbers: the same slope (10.14 us per arm degree, all within 0.45 deg), only
   `servo_us_level` moves to 946.8. Carry height 36 mm = servo 31.3 deg, face 40 mm = 28.7 deg. A shift the same at
   every height means the arm angle moved (servo horn re-seated / arm moved on the horn), not the magnet face.
1. `servo 1500`: arms level? Measure the magnet face height above the table: should be about 22.5 mm.
2. Find the pulse for face height 5 mm (touching a single checker: 5 mm) and for 40 mm: `servo 1300`, `servo 1700`...
   With us5, us40: [`servo_us_per_deg`] = |us40 - us5| / 25.2, [`servo_sign`] = +1 if us40 > us5 else -1,
   [`servo_us_level`] = the pulse at 22.5 mm (or the mean of us5 and us40).
3. Time a full 5 -> 40 mm move with the phone's slow-motion video -> [`servo_s_per_deg`] = time / 25.2.

## 7. Magnet
0. **2 Dec: 12 V NK25/11 magnet** (the 5 V one was too weak). Wire stop block 2's input to the fused battery + (jumper
   from block 1's input), its output stays on power board J7 pin 2; insulate the old J7 pin 1 wire. Flash the new
   firmware, then `set maghold 100`, `set magkick 300`, `save` (an old saved profile keeps maghold 40). Multimeter on
   the magnet plug while `mag on`: about 12 V (the meter averages the PWM). Hold it 30 s: warm is fine.
1. A checker on the sheet, magnet face on it (`servo` to the 5 mm pulse), `mag on`, lift: it must hold through a
   fast move (`linemm`) and a wrist turn (`wrist 180`).
2. `mag off` over a cell from 1 mm above: it must drop at once. If it sticks (the M8 washer stays magnetised):
   there is no reverse pulse in our hardware (one low-side MOSFET) -> add a thin non-magnetic spacer (tape / felt)
   on the magnet face, or raise [`mag_release`].
3. Capture radius: put the checker 2, 4, 6, 8 mm off the magnet axis, lower, `mag on`, lift: the largest offset that
   still picks reliably (5 of 5) -> [`capture_r`]. Note how far off-centre it then hangs (does it self-centre?).

## 8. Wrist zero
- Before every power-on set the wrist to its mark by hand (no home sensor). `wrist 0` must then point it at the mark.

## 9. Camera (after the camera is chosen)
- **Boom camera mount (v2.20):** print `camera_mount`, heat-set 2 inserts in the X idler end cap's +x face (already
  printed bracket: drill 4 mm, 6.5 deep at the model positions), 2x M3x12 through the mount's tunnels (long 2.5 mm key),
  board with 3x M3x16 + nut. Then redo `calib` and `offset`: the camera moved from the glued spot.
- **Boom camera (2 Dec, glued on the X idler bracket):** `python laptop/boom_cam.py COM5 0`, then `calib` (empty
  sheet) -> `offset` (one checker on the magnet) -> `scan` -> `goto Д1` etc. (`laptop/README.md`). Note what calib and
  offset print: real X / Y steps/mm, the X-Y angle, how well the dots fit. Pass: `goto` puts the magnet within 1 mm of
  the cell centres all over the field.
  **First calib run (2 Dec):** worked through the sweep, but a move ran past the Y end (the board had no limits: they
  only came on after `home`, and there are no switches yet), and the app kept moving after Egor hit the stop.
  Fixed: `zero x` / `zero y` now turn the soft limits on (flash the new firmware), the app refuses to move until X and Y
  are zeroed, and any CRASH / driver without power / battery stop / watchdog / HOT event sends `stop` and aborts the
  command. The dot fit was 4.1 mm (too loose): calib now keeps one model per Y position (the camera may tilt along Y),
  prints each photo's fit and saves the photos in `laptop/out/calib/`. Dots end past Y ~200 (end of the sheet).
  **Second calib (2 Dec):** every photo fits within 0.46 mm, the whole model within 0.73 mm (was 4.1); Y moves 1.011
  field mm per mm (Y steps/mm 79.75 IF the print is to scale: measure mark 27 -> 28 = 224 mm). With X at 0 the wrist
  only hides the bottom-left corner (not a strip): calib now masks the still part of the picture. At Y 0 / 70 the
  dots next to the mark did not match (mark in the bent picture corner): matching now runs on lens-corrected photos.
  **Third calib (2 Dec):** photos matched one cell off (6 of 6 rejected): the grid repeats every 28 mm, so a guess one
  cell off matches as many dots, and the photo-to-photo chain carried the slip on. Fixed: photos with a mark are
  matched by the mark alone (a line of dots now extends the grid the right way round: the picture is mirrored), the Y
  motion is measured from the marks 27 and 28, and every other photo is matched from the nearest mark photo. Replayed
  on Egor's saved photos: all 10 good photos fit within 0.8 mm; Y motion 1.009 field mm per mm; the wrist mask hides
  10 % (the yellow plate, bottom left). Three of the photos are now a self-test (`test_data/sweep_y*`).
  **False crashes (2 Dec):** `CRASH x: load 0 (normal 0)` twice, each right after "idle x: driver back on": X's load
  reading stayed 0 through the move, so 0 counted as a crash. Firmware: no trip while the learnt normal is under 20.
  Open: why X reads 0 (StallGuard needs StealthChop and a speed above its threshold; check `status` / `reg x`).
  **Scan at the field edges (4 Dec):** the wrist (yellow plate, grey blur) moves with X and hid the edge cells at
  X 136. The scan now makes two Y sweeps: X 136 (`bcam_photo_x`), then X 0 (`bcam_photo_x2`), and each photo uses the
  wrist mask for its own X. Calib learns the second mask from a few extra photos at X 0 (rerun `calib` once). A photo's
  own dot fit is used only if it agrees with the calib model within 5 mm; stacks found off the sheet are dropped.
  Passed on the simulated camera (12/12 stacks within 0.21 mm), NOT run on the plotter yet. Stack heights about 2x
  too high on the first real scan: most likely the lens height `bcam_h` = 187 mm (a guess): measure it with a ruler.
  **"driver x/y: no answer" aborts (4 Dec):** each was followed by "answered, configured" a moment later: one failed
  status read on the shared UART wire, not drive power off, but the laptop aborted the scan. Firmware: a driver counts
  as off only after 3 failed reads in a row (~1 s). Compiled only; flash it and watch whether scans still abort.
  If the misses are frequent, check the UART wire / 1k resistor and the ground between the boards.
  Flashed: scans run through. One sweep at X 136 found white А0, black Е0 / Е8, green А7 (edges included, heights 1),
  so the second sweep is now off by default (set `bcam_photo_x2`, e.g. 0, in machine_cal.json to turn it back on).
  The first 4-5 scan photos (Y 0..~85) saw only the table: the scan now starts one step before the first Y where
  calib saw the sheet's dots (Y 130 in Egor's calib). If the sheet is laid much lower than at calib, rerun calib.
  **Firmware 5 Dec (compiled + twin only, flash and test):** stop button now stops everything and marks positions
  not trusted (`event drive power off`; ignored below 14.5 V battery); driver writes checked and re-sent; a missing /
  mistyped number answers `err`; the reason event comes before `q stopped` (run.py re-homes after a real crash);
  defaults = measured speed / accel / jerk and `homesgpct` 65. Test: stop button during a move, `status` UART counts,
  `gomm y` -> err.
- First photo (2 Dec): the whole field width in one picture (~8 px/mm), the wrist hides the bottom third; lens
  correction from the grid dots brings the worst dot from 1.5 to 0.33 mm. Mark 27 has only ~13 mm spare at the
  picture edge (a sheet pushed 5 mm and turned 3 deg may lose it; the dots still locate the sheet).
- Intrinsics: print a chessboard, 15 photos, OpenCV calibrateCamera (script to be written).
- Camera -> magnet offset: put a checker under the magnet, move the camera over it, read its position in the image;
  the difference = the offset (to be added to machine.py).
- Field check: scan, then send the magnet over mark 27, 28, 29 (run window / `linemm`): must be within 1 mm of the centres.

- **Run program with the boom camera (written 2 Dec, not run yet):** after boom_cam calib + offset, close boom_cam,
  `python laptop/run.py`, board = COM3, Camera 0, task 1. No switches yet: put `"home_at_start": false` in
  `machine_cal.json` and `zero x` / `zero y` at the ends first. Tick "check scan at the end" for the first runs.
  Pass: the log says "field: ... (from the grid dots)", the checker lands in the cell, the check scan says 1 / 1.

## 10. Reach check (fixed in the model v2.17)
- v2.17: X travel PXB 287..452 and the machine 13 mm further from the field (plywood -x edge 77 mm from the polygon
  edge). Even with the sheet at the ETZ limits (5 mm off, 3 deg turned) every cell is in reach, with about 1 mm to spare
  at each end (before: up to 11.9 mm short). The margin is small: place the base carefully (77 mm), and check on the real
  machine: `home all`, then `gomm x 0` / `gomm x 165` and see that the magnet covers row А and row Е with the sheet
  pushed 5 mm toward each side. If the real switch or rail end costs travel, run.py still clamps and warns.

## 11. First tasks (ETZ 4.2)
1. On the twin first: `python laptop/run.py`, TWIN, task 1 (Д1 -> Д5), Enter task, Start.
2. Real plotter: board = COM port, task 1, Enter task (red LED on), put the checker in Д1, press the real Start button.
3. Then task 2 (far along one axis) and task 3 (three on a line), then the stack task 6.
4. Each run: note the run time and any clamp / crash warnings in the log.

## 12. Save
- `save` (power-on profile `boot`), `save fast` for the tuned profile; commit `laptop/machine_cal.json`.
