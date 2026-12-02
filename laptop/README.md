# Laptop programs (Python 3.12)

## ESP32 dashboard
`laptop\.venv\Scripts\python laptop\esp_dashboard.py` (add `--demo` to try it without the board). Close the PlatformIO
monitor first. Shows each driver live (answers?, position, moving / holding / free, current, load, overheating, short,
open wire), the watchdog, and has buttons: turns, zero, on / off (free), reverse, current, speed / accel, STOP ALL, a
command line and a log. `esp_link.py` = the connection (no board reset on connect, status stream, ping every 0.4 s:
the firmware stops the motors if the laptop goes silent for 1.5 s).

## Boom camera app (`boom_cam.py`, 2 Dec) - the one in use
The camera is glued on the X idler bracket: it sees the whole field width and rides with Y; the wrist hides the
bottom of each picture. `laptop\.venv\Scripts\python laptop\boom_cam.py COM5 0` (port, camera index 0).
1. `calib` (empty sheet, axes zeroed): X to 0, Y sweeps the travel; the printed grid dots (`grid_dots.py`) give the
   lens distortion, the camera model (one per Y position), a check of Y steps/mm, and the mask of what the wrist
   hides (`bcam_mask.png`: the part of the picture that never changes while the sheet slides past). Photos (raw and
   with the matched dots) in `out/calib/`. `boom_cam.py --replay` redoes the calib maths from those saved photos
   (no board, nothing moves) and saves the result like `calib` does.
2. `offset`: `mag on`, stick one checker on the magnet, then `offset`. The plotter drops it at 4 places, finds it with
   the camera, picks it up again: camera-to-magnet, real X / Y steps/mm and the X-Y angle. Saved (`bcam_*`).
3. `scan`: one Y sweep -> where the sheet lies, every checker / code, `out/scan_mosaic.png`, `out/scan_map.png`.
4. `goto Д1`: magnet over a cell, to check by eye. `look`: a photo with the matched dots (`out/bcam_look.png`).
`--test` checks the picture part on a real photo (`test_data/boom_photo_1.jpg`): dots, cells, lens. **calib / offset /
scan have not run on the plotter yet.** Stack tops are not corrected for parallax (up to ~15 mm at the picture edge).

**In the run program** (`run.py`, board = COM port, Camera = 0): after Start it homes (or, with `"home_at_start": false`
in `machine_cal.json` while there are no switches, needs `zero x` / `zero y` done first), runs the same scan, and moves
by the sheet map the camera measured. "check scan at the end" = one more sweep after the last move: prints which goal
cells have the wrong colour on top (it does not fix them; costs one sweep of time). Close `boom_cam.py` first (one
program per port and camera). Tested on the twin; on the plotter NOT yet.

## Wrist camera app (`cam_app.py`, 2 Dec; not used since the camera moved to the boom)
`laptop\.venv\Scripts\python laptop\cam_app.py COM5 1` (port, camera index; `--demo` = twin + simulated camera,
`--test` = self-test). A live camera window and a terminal. Type `calib` (camera scale/turn from two 15 mm moves),
`offset` (checker centred under the magnet -> camera-to-magnet offset), `find` (marks 27/28/29 -> where the sheet
lies), `scan` (photo grid -> mosaic `out/scan_mosaic.png`, checker map `out/scan_map.png`, and a NOT SEEN list of
cells the camera cannot get over), `detect`, `look`. Other lines go straight to the ESP32 (serial-monitor style).
Results go to `machine_cal.json` (`cam_A`). **Tested only on the simulator** (camera on the wrist shelf, as modelled);
the real camera moved to the boom: use `boom_cam.py`.

## Vision (OpenCV)

Finds the field by its ArUco marks (27, 28, 29), then the coloured checkers (red, green, blue, yellow, magenta) and QR
codes, and tells which **cell** each one is in. Own algorithms on OpenCV building blocks (allowed by the rules).

| File | What |
|---|---|
| `field.py` | the real ETZ field (A4 portrait): columns А..Е (А right), rows 0..8, buffer row above (А..Д), marks 27 (origin, bottom-right), 28, 29. Measured from the official drawing: marks fit to 0.2 mm, cell centres to 0.3 mm |
| `vision.py` | field homography, checker detection (colour + cell), QR reading (whole picture, then cell by cell) |
| `show_field.py` | shows the test field in a window with random checkers and QR codes (no printer needed) |
| `camera_test.py` | live camera: draws what it found, prints it |
| `cam_stand.py` | camera on the test stand (`camera_stand/`), close up: focus score, checker colour / px per mm / height, QR, ArUco. `--test` = no camera |
| `make_stickers.py` | A4 sheet `out/stickers_a4.pdf` (print this) + `.png` (300 dpi): 16 ArUco 4x4 (no 27-29), 16 AprilTag 36h11, 16 QR (15 mm), each in a 26 mm cut circle + 100 mm scale bar; reads the sheet back to check every sticker |
| `selftest.py` | no camera: fake photos (tilt, blur, noise, colour cast) of known layouts -> must find everything. Now: 10 / 10 |

## Setup (done once; already done on Egor's PC)
```
py -3.12 -m venv laptop\.venv
laptop\.venv\Scripts\python -m pip install opencv-contrib-python numpy
```

## Test with a webcam and the laptop screen
1. Terminal 1: `laptop\.venv\Scripts\python laptop\show_field.py` - the field opens in a window (resize it); N = new layout (the
   true layout is printed), Q = quit.
2. Terminal 2: `laptop\.venv\Scripts\python laptop\camera_test.py` (**USB webcam is usually `camera_test.py 1`**; 0 = laptop camera). Point
   the webcam at the screen so all three marks are visible. Q quit, P print, S save a snapshot.
3. Compare what it prints with what `show_field.py` printed.

Tips: turn screen brightness up, avoid reflections of lamps/windows on the screen, hold the webcam steady. If colours
come out wrong, tune `SAT_MIN`, `VAL_MIN` and the `HUE` ranges at the top of `vision.py`.
