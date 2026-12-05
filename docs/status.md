# Project status and history

Last update: 4 Dec 2026 (v2.22: new wrist hub for the 12 V KK-P25/11 magnet, M4 screw from the back; bring-up of
homing, crash detection and the boom camera calib on the real plotter, see `docs/bringup.md`).

## Where we are
The whole device is modelled in FreeCAD (Python scripts), checked and exported:
- 29 printed parts (17 frame + 9 wrist module + 3 chain parts), STEP in `out/printed/`. All pass the DFM rules except
  the chain links (small, accepted: see the v2.21 check results).
- FEA of the load-carrying printed parts (`tools/fea.py`, `out/fea.json`) and a backlash budget: `docs/stiffness_review.md`.
- Whole device STEP + FCStd in two poses (parked, working), coloured, grouped tree.
- Real cable chains (rebuilt per pose), cable harness tubes, wiring map (`wiring.md`).
- All 140 fasteners modelled and checked (`frame/fasteners.py`, `out/fastener_bom.csv`).
- Stability / rail loads / sag (`tools/stability.py`, `out/stability.json`).
- 11 tolerance test coupons (`tolerance/`), printed and tested (see open item 1).
- Camera test stand (`camera_stand/`, 17 Nov): base + 110 mm post + sliding arm with a blank plate for the DF-1901A
  webcam board (out of its case, lens down; Egor drills the holes). Lens tip about 11..80 mm. DFM clean. Program
  `laptop/cam_stand.py`: focus score, checker colour + px/mm + height from size, QR, ArUco (self-test only, no camera yet).
  Stand built (19 Nov). Checker sticker sheet: `laptop/make_stickers.py` -> `laptop/out/stickers_a4.png` (ArUco, AprilTag, QR).
- Servo bench test (`bench/servo_test/`, 2 Dec): own PlatformIO project, type an angle in the serial monitor and the
  MG996R goes there (GPIO41, speed limit, angle limit, calibration). Works on Egor's servo (2 Dec): 0 deg = arm far up.
- Axis map of the driver and controller boards (`pcb/axes_map.png`, script `pcb/axes_map.py`): which socket / plug is X, Y, wrist.
- Wrist test stand (`wrist_stand/`, 24 Nov): U foot + 20x20 post + head that copies the MGN12H block underside
  (3 inserts, face at z 139). The real wrist bolts on (without the X belt riser, clamp and chain post), magnet h 5..40
  over the desk. No touch over the lift and wrist range, DFM clean, CoM 62 mm inside the foot. Model only, not printed.
- Parts checklist with shop links for the teacher: artifact "ETZ Plotter Parts" (https://claude.ai/artifact/M8HTCgmFh44aH4F9nQc8U6).
- 3D build-steps page (new account, 21 Oct): https://claude.ai/artifact/S7toKVhgE4pYoQYChNBrtc. The old Parts checklist link belonged to the old account.

## Check results (full run 3 Dec 2026, v2.21; same results as v2.17 unless noted)
- v2.22 (4 Dec): magnet KK-P25/11 (d 25 x 11, M4 right through) on a new `wrist_hub` (d 17 with a flat, M4 x 12 cap
  screw: head in a side slot, magnet spun on from below; 3 mm hex key through the shaft bore holds the screw). The magnet
  face stays at H_MID 22.5, so the hub is 4 mm longer. Wrist review: no interference, hub DFM clean (min wall 2.67,
  bridge 6.6). `ETZ_QUICK=wrist` assembly: static_park {}, fasteners, sweeps, detailed models all clean. Export verified.
  Why: the old screw head sat on the magnet face, the checker slid off at the first move (4 Dec).
- v2.21: whole-device run clean with the printed chains (static_park {}, 54-pose sweep, 16-pose fastener sweep,
  detailed models, parked in zones); X bend x 412..494, Y bend y 250..418. Chain link check (own script): one valid
  solid, a neighbour link turns 0..74 deg with no overlap, the stops touch at 0 and 75.4 deg (0.19 mm3 contact = the
  stop faces). Chain DFM: overhang 0, bridge 8.4 (link) / 4.4 / 8.4; NOT clean: min wall 0.19 (the free tips of the
  45 deg supports under the top bar and the stop wedges) and 20..28 sharp internal edges (left by the neighbour-swing
  cut). Accepted for these 3 small parts: the thin bits are tips, not load paths. Stability: tipping 17.9 m/s2, worst
  rail moment 2.13 N m, sag 0.20 mm, servo 20.6 % of stall. Assembly simulation 0 problems. Not printed or tested
  yet: the snap fit and bend. Export + verify_step ok (547 valid solids: 7 fewer links than v2.20). The GUI export
  first crashed with no traceback: the 54-pose chain swing fuse overflows the GUI main thread's stack, so
  `export_gui.py` now builds those shapes in a worker thread with a big stack first.
- v2.20: whole-device run clean (static_park {}, 54-pose sweep, 16-pose fastener sweep, detailed models, every printed
  part DFM thin 0 / sharp 0 / overhang 0; post_foot min wall 3.98, camera_mount 2.42), parked in zones. The first run
  found 3 touches, fixed: Y carriage zip tie in the foot flange (tie + bundle 2.5 mm to +x), a socket bolt head in the
  X motor cable (cable lifted to z 90), the -x camera board screw head on the wrist chain post at PXB 452 (board 1.5 mm
  higher, button heads). Assembly simulation 0 problems; FEA all ok (Y carriage under the foot: 0.006 deg, magnet
  0.04 mm); stability: tipping 18.4 m/s2, worst rail moment 2.05 N m, sag <= 0.19 mm. 125 fasteners. Export +
  verify_step ok (554 valid solids). Lowest part over the field at face 5 is now the shelf, 36 mm (no lens there).
  The post foot itself is not in the FEA (only the carriage under it).
- v2.19: whole-device run clean (static_park {}, 54-pose sweep, fasteners, detailed models, every printed part DFM thin 0 / sharp 0 / overhang 0), assembly simulation 0 problems, FEA all ok (X idler with the clamp wall: tilt 0.113 deg, 6.3 MPa), stability: tipping needs 19.1 m/s2, worst rail moment 1.92 N m, sag <= 0.20 mm. 119 fasteners in the model. Export + verify_step ok (538 valid solids).

### Previous full run (24 Nov 2026, v2.17)
- No clash at rest; no collision in 54 poses (Y 40/124/208/292/376 x X 287/328/369.5/411/452 x face 5/40 mm + 4 wrist extremes); chains, cables, fasteners and the real vendor models included: all clean.
- No fastener clips anything (rest + 16 poses vs moving parts); every screw engages enough; blind screws end in their target.
- Parked inside the polygon and zones 1+2; during the run the wrist shelf goes up to 7 mm past the 600 mm edge at PXB 452 (allowed by the rules); lowest non-gripper part over the field at face 5 mm: camera lens 30 mm.
- Mass 3.11 kg (model without the battery and boards on the base, bought parts by datasheet); CoM >= 65.7 mm inside the feet; tipping needs 19.2 m/s2 (design acceleration 2); worst rail moment 1.9 N m vs 37.5 rated; profile sag <= 0.20 mm (joints not included). Servo lift = 21.8 % of the MG996R stall at 6 V. FEA all ok (worst idler tilt 0.11 deg). Assembly simulation: 0 problems.

## Decisions (and why)
- Cartesian XY plotter (the earlier SCARA arm was dropped). Approved by Egor on 10 Oct.
- All profiles are 2020 V-slot (OpenBuilds section, 6 mm slot opening; Egor, 15 Oct). Corner brackets: Soberizavod 20x20 slot 6 T01 (cast).
- Y: 2020 beam on 4 printed risers (10 mm cable tunnel), MGN12 400 rail, NEMA17 + GT2. Post 2020 x 130 in a printed socket; boom 2020 x 270 with 2 corner brackets; X: MGN12 255 under the boom (Egor's rail, v2.19).
- Wrist module: MG996R servo (Egor's choice, 11 Oct; was DS3218) with a 25T aluminium arm horn drives an 80 mm parallelogram (magnet face 5..40 mm, level), a NEMA17 pancake 17HS4023S rotates the magnet (0..360; Egor, 15 Oct, was a NEMA11), no wrist home sensor (Egor, 12 Oct: the hall switch was dropped; the wrist is set to its mark by hand before power-up), electromagnet NK25/11 12 V from the battery (2 Dec, was P20/15 5 V; the CAD still has the P20/15 until Egor gives its size), camera DF-1901A on top of the shelf (lens down through a hole).
- X travel PXB 287..452 (magnet x 397..562; MAG_X 110), MGN12 rail (250, now 255 as Egor cut it: v2.19, end 5 mm past the boom under the X idler cap) and 270 boom kept (Egor, 24 Nov: no longer rail). The machine stands 13 mm further from the field than the polygon edge (`frame.FIELD_DX`, polygon x = machine x - 13; plywood -x edge 77 mm from the polygon edge), so the worst ETZ sheet placement needs PXB 288.1..451.1: about 1 mm spare each end. Park at Y 40, X 287 (wrist carriage 2 mm clear of the Y carriage).
- Controller ESP32-S3-DevKitC-1 N16R8 (Egor's choice, 11 Oct; replaced the Pico 2). It has Wi-Fi/BT, which the rules require OFF: the firmware never starts the radio. TMC2209 x4 over UART, 4S 2200 LiPo, Pololu 5 V and 6 V regulators, E-stop with 2 NC blocks (drive bus + magnet 5 V).
- No encoders: tolerance 10 mm vs ~1.6 mm calibrated, >10x torque margin, homing every run, StallGuard can detect stalls.
- Outputs are STEP only (never STL) - Egor's standing instruction.
- Belts are open lengths clamped at both ends on the carriage (Egor, 12 Oct), tensioned at idler sliders with M3 screws; the motors are fixed. Load parts printed with 6 walls, >= 50 % infill.

## Version history
- v1 (10 Oct): own prism kernel, first plotter model, viewer artifact (outdated).
- v2 (10 Oct): FreeCAD rebuild to the design rules; wrist module, frame, whole-device checks.
- v2.1 (11 Oct): real cable chains, cable tunnel risers, cable tubes, wiring.md, stability check.
- v2.2 (11 Oct): every fastener modelled and checked (feet pockets, beam bolt counterbores, Y idler to y 12, X idler axle flipped, bracket holes, rail holes, rib, tray ears); tolerance coupons.
- v2.3 (11 Oct): git repo + CLAUDE.md; STEP-only pipeline; Windows/Linux FreeCAD runners.
- v2.4 (11 Oct): white raised 'STOP' lettering (8 mm, cosmetic) on the stop button cap. First run on Egor's PC (FreeCAD 1.1) showed the Y carriage built as an EMPTY shape: in 1.1 a failed fillet damages the input and can return a broken solid. `fillet_all` now fillets a copy, checks strictly and retries one edge at a time with smaller radii; the Y carriage socket corner is filleted before the block-screw counterbores (the +x pair now go through that fillet). All checks clean again on 1.1.
- v2.5 (11 Oct): zip ties and wrist cables. The zip-tie slot pairs were turned 90 deg (a tie could not wrap the cable): `zip_pair` now puts the slots either side of the cable. 10 ties modelled (`W.ZIPS`, `frame.ZIPS`, post ties, 2 round the top arm). Wrist harness drawn and rebuilt per pose (`W.harness_paths`, `cables.wrist_harness`): camera, hall, stepper leads -> end plate -> top arm -> under the X block; servo lead under the carriage plate. Hall lead hole moved: it came up under the stepper; the sensor now sits leads-down and its leads run under the shelf to a hole beside the end plate. All wrist cables stay inside zone 2 when parked (y < 79.9). Spare tie slots with no cable removed (Y motor mount, Y idler bracket, X motor mount). Controller switched to the ESP32-S3-DevKitC-1 N16R8 (Egor): board in the model, new pin map in wiring.md (avoids strapping, flash, PSRAM and USB pins).
- v2.6 (11 Oct): Egor's STEP models in `vendor/` (MG996R, 25T aluminium arm horn, 11HS12-0674S, 17HS16-2004S1; 684 open bearing and MGN12 meshes kept for reference). Export uses them; `world(detail=True)` and `assembly.py` `detailed_*` checks re-check with them. MG996R fitted from its model: case 40.4 x 20, tab holes 48.4 apart (M2 bolts + large washers, M3 left 2 mm of plastic), rib grooves under the tabs, servo plate moved to y 3.56 so the arm stays at y 20, lead exits at the spline end. Top arm: centre screw + one M3 into the horn at r 24 (lightening slot starts at x 31, arm ties at x 36/56). Y motor turned so its lead stub points +y (it hit the battery). TMC2209s were drawn 10 mm wide at 11 mm pitch (real 15.3): now a 2 x 2 grid on female headers. Generated models: ESP32 board with module, USB-C and headers; regulators; DRV5023 body; flag magnet.
- v2.7 (12 Oct): Egor's review request (sag, bending, backlash, open belts; photos of the motor mounts). New `tools/fea.py` (gmsh + CalculiX): x_idler_bracket failed (0.65 deg idler tilt, 14 MPa) and x_motor_mount was borderline (0.2 deg). x_motor_mount: 6 mm plate, flanges, arms also bolted to the post's -x face (0.025 deg). y_motor_mount: 6 mm plate, base both sides, 4 gussets, 4 fixed screws, no slots. Both idlers on sliders pushed by an M3 screw in a lug. The X side plate and slider sit above z 155: the wrist harness passed through the old plate at X 380..400 (the sweep never sampled there). Open belts: Y clamp 30 mm / 3 screws, X clamp 42 mm / 3 screws, ends meet over the middle screw. Backlash budget 0.11 mm (Y), 0.07 mm (X) (`stability.json`). Y motor cable rerouted round the new base. Hall sensor, flag magnet, their pocket, lead and coupon D1 pockets removed (Egor); D1 is now `tol_D1_press_bearing`.
- v2.21 (3 Dec): Egor chose to print the cable chains (option B) instead of buying them. `frame/chains.py` builds a
  PETG link with the bought chain's outside (15 x 23) and R18 bend: pitch 22, narrow rear cheeks with d5 snap pins,
  wide front cheeks with d5.6 holes, bars that stop the joint at 0 and 75.4 deg, 45 deg supports so it prints without
  support (bridge 8.4). Cable space 12.8 x 10, closed links (cables are threaded through). End links keep the old screw
  places; the moving end prints floor down. X chain 14 links (308 mm, fixed end x 230..255), Y chain 11 links (242 mm).
  Print: `chain_link_x28`, `chain_end_fixed_x2`, `chain_end_moving_x2`. The neighbour clearance is a 2D swing of the
  side profile (the 3D sweep took 2.5 h; now 2 min).
- v2.20 (2 Dec): Egor: (1) a real mount for the glued boom camera; (2) the post must come off the Y axis easily but stay
  strong. (1) `camera_mount` (new printed part) on the X idler bracket's end cap, 2x M3x12 into 2 Ruthex inserts in the
  cap's +x face (no free boom face near the end: rail below, chain on top, idler clamp wall + T-nuts on -y). Board on the
  top plate, long side along x, lens down at (499, 14); the upright is outside the view cone; all inside the parking zone
  (x <= 542, y 2.5..61). Wrist shelf camera tab / holes / spacers removed (`W.CAMERA_ON_SHELF = False`). (2) Post socket
  (with the v2.19 gussets) moved into a new part `post_foot`: 6 mm flange, 4x M3x12 from above into inserts in the Y
  carriage, 2 printed pins on the carriage (round hole + slot in the foot) so it goes back in the same place. Y carriage
  = flat plate (REPRINT). X motor cable and Y carriage bundle rerouted over the flange. Checks: see "Check results".
- v2.18 / v2.19 (1 Dec): Egor's own STEP changes ported into the scripts. (1) X idler bracket (v2.18): a 4.5 mm clamp wall on the boom's -y face (x 434..479) with 2x M3x10 into M3 drop-in T-nuts in the boom slot; it replaces the M5 end bolt. Belt window through the wall, r 1.6 relief where the boom end corner sits. (2) X idler bracket (v2.19): notch in the end cap for the X rail end. (3) Y carriage (v2.19): 4 gussets at the post socket (REPRINT). (4) X rail 255 mm (Egor's cut); rail holes keep >= 10 mm from each end (first hole at x 244, VERIFY on the cut rail). Small relief grooves keep DFM clean. Checks: see "Check results".
- v2.17 (24 Nov): X reach fixed without a longer rail (Egor: MGN12 250 and boom 270 stay). The old travel left cells up to 11.9 mm out of reach with the sheet at the ETZ limits. (1) X belt riser + clamp moved 13 mm to -x (X_BELT_GAP -32), so PXB goes to 452 (X block 4 mm from the rail end). (2) The machine stands 13 mm further from the field (`frame.FIELD_DX`; polygon x = machine x - 13; plywood -x edge 77 mm from the polygon edge; laptop `machine.py` origin 577.5). Worst ETZ placement needs PXB 288.1..451.1: 1 mm spare each end. (3) X idler bracket: lug 444..453 (clamp clearance), end cap top lowered to the boom top so the chain passes over it. (4) X chain 297.5 mm (17 links). (5) Firmware X soft limit 165 mm (boards with saved settings keep 143: reset settings); twin limit 165. At PXB 452 the shelf passes 7 mm beyond the 600 mm edge during the run (allowed). The first idea, a longer shelf, was wrong: it shifts the reach, the field is short at both ends. Also fixed: tools/fea.py used names removed in v2.14 (YM_WOOD, IDLER_WOOD). Checks: full assembly run clean, assembly sim 0 problems, FEA all ok, stability ok, firmware compiles, laptop self-tests pass. Plywood DXF and the other printed parts unchanged.
- v2.16 (19 Nov): camera DF-1901A (Egor measured: PCB 54 x 19, 3 M3 holes: single 3 mm from one end, pair 14.5 apart 46 mm on; lens d 14 x 23 in the middle). On top of the shelf along y (54 mm does not fit along x without crossing the 600 mm edge), lens down through a 15 mm hole, 3 nylon spacers 4.2x7x3, 3x M3x12 + nut; shelf tab y -18..-3 for the single hole. Under the shelf the 23 mm lens would have been at 18 mm at face 5 (hits a 5-stack); now 30 mm. The 4 M2 camera posts, cable hole and camera zip tie are gone. Wrist review clean, quick assembly run (ETZ_QUICK=wrist) all clean.
- v2.15 (23 Oct): the plywood shop makes through holes only (Egor): no foot recesses, counterbores or countersinks. Feet 20 x 9 sit flat under the plywood (button-head M3x10 from the top into their insert); Y beam bolts M5x22 (heads under the plywood, 4 mm above the table; M5x20 bit only 2.2 mm, M5x25 hit the beam core). DXF = outline + 18 holes, one layer. Checks clean (sim 0 problems, stability ok). Electronics: 3 split single-sided boards (drivers, power, controller), hand-routed, cables 1:1 checked; new ESP32 pin map in wiring.md.
- v2.14 (22 Oct): Egor: (1) no wood screws: every part on the plywood is held by a bolt through it with a washer + hex nut underneath (Y motor mount 4x M4x16 button, Y idler bracket 2x M4x16 button, chain guide 4x M3x25 button - the cap heads poked 0.5 mm into the chain); new check `near_table`: only the feet may come within 2 mm of the table. (2) Printed PETG feet `foot_x4` (20 x 10, Ruthex insert, M3x10 countersunk from the plywood top) replace the rubber feet. (3) Control board, panel, breadboard and battery (+ trays) removed from the model, the fasteners and the plywood (`ELECTRONICS_ON_BASE = False` in frame.py): Egor places and drills them by hand; their cables stay drawn. (4) `tools/plywood_dxf.py` -> `out/plywood_base.dxf` (1:1 mm, layers CUT / POCKET_BOTTOM / CBORE_BOTTOM / CSK_TOP) + `out/plywood_base_holes.csv`; plywood holes are drill sizes (M3 3.5, M4 4.5, M5 5.5). (5) Regulators: 2x Mini560 Pro 5 V (servo on 5 V; no 6 V version). (6) PCB v1.0 in KiCad (`pcb/`): SMD, XT60/XT30, JLCPCB rules, routed with Freerouting, 0 unconnected; module pinouts VERIFY before ordering. Checks: whole device clean, assembly sim 0 problems, tipping 19.2 m/s2 (battery no longer counted on the base).
- v2.13 (21 Oct): coupon A2 (Egor): M4 and M5 holes fit at +0, vertical and horizontal -> `TOL_BOLT_D` 0.0. Full check clean (sim 0 problems, FEA ok), re-exported, coupons regenerated (A2 kept as printed).
- v2.11 (16 Oct): TOF400C (VL53L1X) distance sensor under the wrist shelf (x 125.5, 2 posts, M2 self-tapping; header cut off, wires soldered), camera to x 150; I2C GPIO11/12, XSHUT GPIO38. The RDS3235 servo was modelled and then dropped (Egor): the wrist is back on the MG996R. `assembly.py` has a quick mode, `ETZ_QUICK=wrist`.
- v2.9 (16 Oct): Egor: 'make sure it is humanly possible to assemble'. New `tools/assembly_sim.py` builds the device in the order of `docs/print_test_order.md` and checks that every part slides in along an axis, every screw head can travel in, a hex key / screwdriver reaches it (straight driver or L-key with 60 deg swing; Phillips stubby / precision), nuts can be held (socket or spanner), T-nut slots are still open and the soldering iron reaches every insert. Carriages may be pushed by hand to other positions. Real problems found and fixed: (1) Y carriage: all 4 block screw heads were partly under the post socket walls (no way in) -> vertical notches through the walls, y walls 6 mm, round recesses where the notches meet the socket bolts (py/my now M5x12); (2) X motor mount: the +x motor screw heads hit the cheeks -> grooves in the cheeks; (3) wrist carriage: the +y block screw heads were under the servo plate -> notch at (-10, +10) with a flat dip in the window roof; the (+10, +10) hole cannot get one (servo tab screw 3.6 mm away): the X block is held by 3 screws; (4) servo tab nylocs could not be held (case, boom) -> M2x8 self-tapping screws into the servo plate (coupon F3 pilot); (5) magnet screw head could not pass the 5 mm shaft bore -> M3x8 set screw stud in a Ruthex insert in the hub bottom, magnet spun on with Loctite 243; (6) connector board screws in the panel: no room for a driver -> two 6 x 6 access windows in the +x wall. Wrist and controller order matters: the wrist is built on the machine (plate on the block first), ESP32 plugged in after the board is screwed down. 6 mm plywood (Egor): feet 20 x 10 in 1 mm recesses (9 mm below, so the plywood top stays at z 15 and nothing above moved), beam bolt heads sunk 2 mm, wood screws shortened (4x10, 3.5x8, 3.5x20, 3.5x45; panel), standoff screws M3x10 csk. Y carriage bundle moved 1 mm (thicker socket wall). All checks clean.
- v2.8 (15 Oct): two changes Egor asked for. (1) All 2020 profiles are V-slot: OpenBuilds section (mouth 9.16, 6.25 throat, lips 1.8 deep, 11 mm cavity, 4.2 centre hole, r 1.5 corners). Drop-in M3/M5 T-nuts still sit under the lips (engagement checked), the beam riser tongues (5.2) fit the throat, rails and brackets sit on the flat faces; corner bracket = Soberizavod slot 6 T01 (VERIFY hole position / keys). (2) Wrist stepper NEMA11 -> NEMA17 pancake 17HS4023S (42 x 42 x 23, 0.14 kg). The 42 mm body hit the lower arm's B boss and the end plate, so the magnet axis moved from (105, 21) to (110, 18.5): the motor is 1.35 mm clear of the arm boss, 1.85 mm of the end plate (narrowed to x 87), and stays at y < 40 (parked in zone 2). X travel shifts with it to PXB 287..430 (the magnet still covers 397..540). Shelf wider (y -3..39) and longer (x 168); motor on 4x M3x8 from below; camera moved to x 147 and fixed with M2 self-tapping screws from below (the motor now covers the old screw heads). Motor socket turned to +x; stepper and camera cables run over the motor top to a new junction J (80, 35.4, 94). Hub unchanged (5 mm D, 12.5 mm on the shaft). New servo lift check in stability.py: 0.23 N m = 21 % of MG996R stall. TMC2209 wrist current 0.6 A. Coupons D2/E2 now for the pancake (E2 = `tol_E2_nema17_pancake`). fea.py uses an ASCII temp folder when the repo path has non-ASCII letters (gmsh failed on 'Рабочий стол'). All checks clean.

## Open items (in order)
0. Build order: `docs/print_test_order.md` (coupons, then Y, X, wrist, electronics, chains, full test).
   Printed so far: `docs/print_log.md` (24 Nov: feet, Y beam risers, Y motor mount, Y idler bracket, Y carriage).
1. Tolerance coupons: done and in the model (A, B, C, D2, E1, F2, F3 on 16 Oct; A2 on 21 Oct; `wrist/wrist_module.py` section 1). Still listed as not tested in `tolerance/README.md`: D1 (684ZZ press seat), F1 (servo), G (panel holes), E2 (pancake boss). Egor, 24 Nov: skip them and print the wrist parts with the model values (risk: a tight bearing seat, servo window or pilot means a reprint of that part).
2. **Done (Egor, 4 Dec): the VERIFY sizes are right** (MG996R tab holes "perfect", the pancake motor, rail, horn and
   magnet threads, V-slot, brackets: "same with everything else"). Still open: the NK25/11 magnet's own size (the CAD
   still has the P20/15) and the boom camera lens height over the sheet (`bcam_h` 187, ruler).
3. Egor checks which parts the school has (parts checklist artifact); BOM may change.
4. **Open (30 Nov): camera placement.** DF-1901A chosen and modelled on the wrist shelf (v2.16). No datasheet exists
   (searched 30 Nov): HFOV ~72 deg is an estimate, measure it on the camera stand (lens at a known height over a ruler).
   Unsolved: wrist (now) or a short mast on the boom's +x end (a fixed stand over the field is not allowed: parked, nothing
   may be over the field). Wrist: close view ~94 x 53 mm (~20 px/mm), checks every pick and the wrist angle, no parallax,
   already checked; but ~16 photos to scan the field (run time is the score) - cut by photographing the 3 marks first and
   only where checkers can be. Boom mast (~260-300 mm above the field): whole field in 1 photo (~6.5 px/mm); risks: stack
   parallax up to ~10 mm (correct with the TOF height), the wrist shelf may hide the left edge, wait for the boom to settle,
   parked footprint not checked. Decide after the HFOV measurement and the first real scan; the full ETZ tasks (is the
   checker's angle or picture read?) also decide it. Vault: `vault/Components/DF-1901A camera.md`.
   **2 Dec:** `laptop/cam_app.py` (calib / offset / find / scan, simulator-tested) showed that the wrist camera (40 mm +x
   of the magnet) cannot get over row Е and mark 29. Egor saw the same on the real camera and decided: camera on top
   of the X 2020 profile (boom), one sweep along Y. Estimate: lens near the boom's +x end (x ~490, z ~175) sees
   ~250 mm across x if HFOV is 72 deg (needed: cells + marks x 395..590 plus sheet tolerance, ~235 mm), so 2-3 photos
   cover the field. Risks: HFOV unmeasured; the wrist module hangs between camera and field (take photos at several Y,
   each spot seen from one where the wrist is not over it); stack parallax up to ~17 mm at the picture edge.
   **Done (2 Dec): camera glued on top of the X idler bracket**; first photo: whole width, ~8 px/mm, wrist hides the
   bottom third. App `laptop/boom_cam.py` (calib from the printed grid dots, offset by dropping and re-finding a
   checker, scan by one Y sweep): picture part tested on the real photo, motor parts not yet run. Open: stack parallax,
   the wrist part in CAD (camera now on the idler bracket, not the wrist shelf).
   **Done in CAD (v2.20, 2 Dec):** printed `camera_mount` on the X idler end cap (2 inserts), lens at (499, 14, ~187);
   wrist shelf camera removed. Open: camera USB cable route (not modelled), recalibrate after fitting.
   **2 Dec, written without the plotter:** `run.py` drives the boom camera (`BoomCamera`: the boom_cam scan, the sheet
   map measured from every grid dot with the real scale / X-Y angle, `machine.AffineTransform`), `home_at_start`
   (false = no switches, zero by hand) and an optional check scan after the last move (top colour per goal cell,
   reported, not fixed). Tested on the twin only; the BoomCamera glue only with a stub (no camera, no board).
   Also 2 Dec: firmware homing on the end stop without switches (`set xhomesg 1`, StallGuard load drop; only
   compiled), every homing reports steps lost since the last one; boom_cam waits until the picture stops shaking
   (frame difference) instead of a fixed 0.4 s (tested on a shaken real photo).
   **4 Dec, without the plotter: stack heights + a simulated camera.** `boom_cam` scan: photos close enough that
   every checker is seen whole twice; from how its top shifts between photos (the lens moves with Y) it solves the
   stack height and true position (stereo; the top of a 5-stack looks up to ~15 mm off). Seen from one place only
   (the corner by the far Y end next to the wrist shelf): height from how big the top looks (less sure, logged).
   Needs `bcam_h` (lens height, ruler). Also fixed: `offset` measured the dropped checker's top (5 mm up) as if on the
   table (up to ~3 mm error); `offset` saved machine_cal.json even in a test; the sheet search gave up when the first
   mark photo's dots lay in one row. `laptop/boom_sim.py`: a simulated boom camera (pinhole + lens distortion + tilt,
   3D stacks, the wrist shelf from the CAD) drives calib -> offset -> scan -> run.py on the twin. `--test`: lens k1
   measured exactly, point under the lens 0.5 mm, offset map 1.1 mm, 12 / 12 stacks (1..5 high) found with the right
   height and colour within 0.2 mm, full runs (Д1 -> Д5; top of a 3-stack Б2 -> Г6) done. The simulated pictures are
   clean: real light, blur and the checkers' side colour (VERIFY, drawn grey) will be worse. The scan now takes about
   10 photos instead of 6 (`bcam_stereo` false = the old spacing, flat checkers only).
5. Organisers: is a self-designed PCB with plug-in TMC2209 allowed; V pin of connectors A and B.
6. Boards: the JLCPCB board (PCB v1.0) is not used; the 3 split single-sided boards (`pcb/split_boards.md`) are
   made at home (Egor, 4 Dec: "we already have pcbs"). No new boards: fixes with add-on modules and wires only.
7. Not modelled: magnet leads (loose coil, they turn with the wrist). VERIFY which side the 17HS4023S connector is on (modelled on +x) and where the servo lead leaves its case.
8. Firmware v3 (24 Oct, `firmware/`): no outside libraries - own `Tmc2209` (UART), `StepGen` (timer-interrupt steps
   with acceleration) and `Console` libraries; same command protocol as v2, so the laptop dashboard is unchanged. Compiled,
   motion maths checked in a simulation; runs on the board (25 Oct; the shaking was a loose motor connection).
   Firmware v4 (25 Oct): heat guard (motor temperature model), `selftest`, StallGuard crash detection, black box
   (survives crashes), `tune`, settings profiles in flash, S-curve and coordinated XY `line` (checked on the board: X and Y
   arrive together), own libraries `Settings`, `BlackBox`, `Guard`. X / wrist STEP-DIR pins swapped in `pins.h` for the
   crossed J1/J3 cables. Laptop: dashboard with all of it, `route_planner.py` (best order of moves, ~18 % faster than
   checker-by-checker on 200 random tasks; "Run on the plotter" drives X/Y with `line`). Ideas list: `docs/ideas.md`.
   VERIFY: battery reads 11.8 V with the drive power off - measure the battery with a multimeter (divider / ADC check);
   heat model numbers (80 K rated rise, tau) and PARK / field-to-plotter mapping in the planner.
9. Laptop software without the plotter (29 Oct): `laptop/field.py` now in the OFFICIAL ETZ coordinates (cell = row letter
   + column, X = 28 n, Y = 28 k; was transposed / mirrored; vision self-test 10/10); `machine.py` (field <-> machine fit
   from the marks, carriage / firmware-axis mapping, lift, motion times); `twin.py` (digital twin: firmware protocol +
   field physics; the dashboard demo runs on it); `tasks.py` (task registry: ETZ 4.2 debug tasks + colours, tags, stack,
   rotate; numbers are ours until the full ETZ); `route_planner.py` (official coords, off-centre checkers, real times);
   `run.py` (the competition run program; end-to-end on the twin: debug tasks + 30/30 random tasks + fault aborts).
   Firmware v5 (29 Oct, separate session): homing + soft limits, `gomm` / `linemm`, servo lift (slew-limited LEDC),
   magnet (full then hold PWM, on-time guard; no reverse release pulse with one low-side MOSFET), `wrist <deg>`,
   `led red`, Start button event, battery guard, move queue (`q` / `qrun`); own libs Inputs, Magnet, MoveQueue,
   SlewServo. Builds clean (0 warnings); NOT run on the board yet (first test: docs/bringup.md). Its command syntax
   matches the twin, so run.py drives both the same way. Docs: `docs/bringup.md`, `docs/competition.md`.
   **Found 29 Oct, fixed 24 Nov (v2.17): X reach.** The old travel (PXB 287..430) left cells up to 11.9 mm out of reach
   with the sheet at the ETZ limits. Fixed without a longer rail: X belt clamp moved 13 mm to -x (PXB max 452, X block
   4 mm from the rail end) and the machine placed 13 mm further from the field. `machine.worst_reach_shortfall()` = 0.
   Only about 1 mm spare at each end: measure the real travel at bring-up (bringup.md 10).
   Also: firmware default speed was 3200 steps/s = 40 mm/s, below the ETZ minimum 100 mm/s (run.py sets its own per
   run); since 5 Dec the X / Y defaults are the measured 8200 steps/s (102 mm/s), accel 40000, jerk 20.
   Firmware 5 Dec (compiled + twin only): stop button handled (positions not trusted), checked driver writes, strict
   numbers, reason event before `q stopped` (see `firmware/README.md`, protection table).
11. **Open (9 Nov): AI-use rule.** The regional requirements (7.2.6, 8.2.5, 8.4.4) ban AI-generated code and check the
   submitted files (photos, STEP, all programs) for AI use: 0 points if found. The code here was written with Claude.
   Egor decides how to handle it (his own code for the submitted programs; see docs/etz_rules_summary.md). Files due ~18 Jan.
10. Next big items: the full ETZ (scoring, the 10 final tasks -> tasks.py), camera choice + scan on the real plotter.
