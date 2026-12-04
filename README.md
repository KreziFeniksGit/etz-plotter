# ETZ plotter v2: whole device

**Open in FreeCAD:** `out/ETZ_plotter_parked.FCStd` (native, coloured, grouped) or `out/ETZ_plotter_parked.step`.
`ETZ_plotter_working.*` is the same model at Y 250, X 400, magnet face 5 mm, wrist 90 deg.
Tree: ETZ_plotter > Base_and_Y_axis, Y_carriage_and_X_axis, Wrist_module, Electronics_and_controls, Cables_and_chains, Fasteners, Field_reference.
Coordinates: X along the 600 mm side of the polygon, Y along the 500 mm side, Z up from the table (mm).

**Print files:** `out/printed/` has all 24 printed designs (15 frame parts + 9 wrist module parts) in print orientation, as STEP (PrusaSlicer, OrcaSlicer, Bambu Studio and Cura 5.x open STEP).
`y_beam_riser_x4` is printed four times.

**Wiring:** `wiring.md` (power, stop button, ESP32-S3 pins, every harness, driver currents).

**Tolerance tests:** `tolerance/` has 11 test coupons (STEP) and `tolerance/README.md` says how to test each one and which
constant to change. Print them before the real parts.

## Plywood, bolts and feet (v2.14)
- **Plywood DXF:** `out/plywood_base.dxf` (1:1, mm, origin = the board's -x/-y corner, seen from the top): outline + 18 through
  holes only (the shop cannot do depths). Hole list: `out/plywood_base_holes.csv`. Feet sit flat under the board; beam bolts M5x22.
- No wood screws: bolts through the plywood with a washer and hex nut underneath. Printed PETG feet (`foot_x4`) with an insert.
- The control board, panel, breadboard and battery are not in the model: place and drill them where you want.
- Control PCB: `pcb/README.md`.

## Stack-height sensor (v2.11)
- **TOF400C (VL53L1X)** under the wrist shelf at x 125.5, looking down, on 2 posts with M2 self-tapping screws.

## Boom camera and post foot (v2.20)
- **Camera on the boom end:** printed `camera_mount` bolts to the X idler bracket's end cap (+x face) with 2x M3x12 into
  2 Ruthex inserts. The boom has no free face there (rail under it, chain on top, idler clamp wall and T-nuts on -y), so
  the mount rides on the idler bracket, which is already clamped to the boom with T-nuts. DF-1901A board on its top
  plate, long side along the boom (x 472..526, y 7..26, z 211.9), lens down at (499, 14); 3x M3x16 button head + nut through
  4.5 mm bosses (button heads: the -x one passes 2.25 mm over the wrist chain post at full X). Whole mount inside the parking zone (x <= 542, y 2.5..61). Wrist shelf camera removed (`W.CAMERA_ON_SHELF`).
- **Post foot:** the post socket is now its own part `post_foot`, fixed on the Y carriage with 4x M3x12 from above into
  inserts and located by 2 pins (one hole, one slot), so the post + boom come off with 4 screws and go back in the same
  place (camera calibration stays valid). The Y carriage is a flat plate (REPRINT).

## Camera on the wrist shelf (v2.16, replaced in v2.20)
- **DF-1901A** board (54 x 19, lens d 14 x 23 in the middle, 3 M3 holes) sits ON TOP of the wrist shelf at x 150,
  along y, lens down through a 15 mm hole, on 3 nylon spacers 4.2x7x3 with 3x M3x12 + nut. Under the shelf the long lens
  would hit a 5-stack; on top its lowest point is 30 mm at face height 5. The single hole sits on a shelf tab at y -18..-3.
  It counts the checkers in a stack, reading with the magnet up (49..74 mm). Wiring and firmware notes: `wiring.md`.
  (An RDS3235 servo was tried and dropped, 16 Oct: the wrist stays on the MG996R.)

## Assembly simulation and 6 mm plywood (v2.9)
`tools/assembly_sim.py` builds the device in order (`docs/print_test_order.md`, "Order that matters") and checks that every
part can slide into place, every screw head can get in, a hex key or screwdriver reaches it, nuts can be held, T-nut slots are
still open and the soldering iron reaches every insert (`out/assembly_sim.json`: 0 problems). It found six places a person
could not assemble, now fixed:
- **Y carriage:** the 4 block screw heads were partly under the post socket walls: vertical notches through the walls (y walls 6 mm).
- **X motor mount:** two motor screw heads hit the cheeks: grooves in the cheeks.
- **Wrist carriage:** two block screw heads were under the servo plate: a notch for one; the other hole is dropped (3 screws on the X block).
- **Servo tabs:** the nylocs could not be held (servo case, boom): M2x8 self-tapping screws into the servo plate instead.
- **Magnet (v2.22):** an M4x12 cap screw from the back: its head slides into a side slot in the hub, the magnet spins on from below (Loctite 243) while a 3 mm hex key down the shaft bore holds the screw. Nothing on the magnet face.
- **Control panel:** no room for a driver at the connector board screws: two 6 x 6 access windows in the +x wall.
**6 mm plywood** (Egor's board): 20 x 10 rubber feet in 1 mm recesses keep the plywood top at z 15, so nothing above moved;
beam bolt heads sunk 2 mm; all wood screws shortened so they bite 4..6 mm and none comes out underneath.

## V-slot frame and NEMA17 pancake wrist (v2.8)
- **2020 V-slot** everywhere (Y beam 400, post 130, boom 270): OpenBuilds section, 6 mm slot opening with the V-groove. The drop-in
  T-nuts, beam riser tongues, rails, socket and Soberizavod slot-6 cast brackets (T01) all still fit; the fastener check passes.
- **Wrist stepper = NEMA17 pancake 17HS4023S** (42 x 42 x 23, 0.7 A, ~13 N cm, 0.14 kg), on 4x M3x8 from under the shelf.
  To clear the lower arm and the end plate, the magnet axis moved +5 mm in X (to 110 from the servo axis) and -2.5 mm in Y,
  so **X travel is now pivot X 287..430** (the magnet still reaches X 397..540). The camera moved to x 147 and screws on from below.
  Picture: `out/render_wrist_nema17_pancake.png`.
- Servo lift: 0.23 N m needed with the heavier motor = 21 % of the MG996R's stall torque at 6 V.

## Stiffness, backlash and open belts (v2.7)
`docs/stiffness_review.md` has the whole review. FEA of the load-carrying printed parts (`tools/fea.py` -> `out/fea.json`,
gmsh + CalculiX from FreeCAD): every part now moves its pulley or idler <= 0.04 mm and tilts it <= 0.11 deg under 50 N of belt pull.
- **x_motor_mount:** 6 mm plate, top and bottom flanges, each arm also bolted (M5) to the post's -x face: pulley tilt 0.20 -> 0.025 deg.
- **y_motor_mount:** 6 mm plate, base on both sides, 4 gussets, 4 fixed wood screws (no tension slots any more).
- **x_idler_bracket** (the weakest part, 0.65 deg tilt -> 0.11): 12 mm end cap, a channel round an `x_idler_slider` pushed by an M3 screw in line with the axle. Since v2.18 (Egor) a clamp wall on the boom's -y face holds it with 2 M3 into drop-in T-nuts (no tapped M5 in the boom end); v2.19 notch in the cap for the 255 mm rail.
- **y_idler_bracket:** axle slot + `y_idler_slider` pushed by an M3 screw in a lug (3 mm travel).
- **Open belts:** both ends clamp on the carriage (Y clamp 30 mm long with 3 screws, X clamp 42 mm with 3 screws), 6-9 teeth per end.
  Tension is set at the idler sliders; the motors never move.
- Backlash budget: 0.11 mm (Y) and 0.07 mm (X) on reversal (belt stretch, stepper, mounts, tooth clearance) against the 10 mm tolerance.
- Print the load parts with 6 walls and >= 50 % infill.

## Fasteners (v2.2)
All 140 fasteners are in the model (`Fasteners` in the tree): every screw with its head, nut, washer, heat-set insert or T-nut,
341 solids. `out/fastener_bom.csv` is the complete list with quantities. The check (`assembly.py`) found and fixed these:
- **Rubber feet:** a 3 mm foot cannot hold a screw. Now screw-on feet 20 x 7 mm sit 4 mm deep in pockets under the plywood
  (20 mm Forstner bit) and stick out 3 mm, so nothing else moves. Wood screw 3.5x12 from below.
- **Y beam bolts:** a flush M5 countersunk screw was either too short for the T-nut or hit the profile core. Now M5x20 socket caps
  in 9.3 mm counterbores, 7.5 deep, from below.
- **Y idler moved to y 12** (was 22): its axle nut hit the Y block when parked. The beam end plate of the idler bracket is lower
  (z 41.5) to clear the same nut.
- **X idler axle:** the nut would have hit the boom, so the bolt head now sits between the boom and the idler and the nut is outside.
- **Corner brackets:** the centre rib was in the way of the screw heads; modelled with side walls and holes 11 mm from the corner
  (VERIFY on your brackets). The two heads on one bracket touched at 10 mm.
- **Rails:** MGN12 rails now have their counterbored M3 holes (25 mm pitch; VERIFY), M3x8 into T-nuts.
- **Servo tab nuts:** the wrist carriage ribs were cut to 7 mm so the washers and nylocs fit.
- **Trays:** screw heads hit the breadboard and battery tray walls; ears moved out 2.5 / 1.5 mm, the breadboard 2 mm further +Y.
- **Y chain moving end:** button heads (M3x20) so the cable bundle fits over them.
Results: no fastener clips any part at rest or in 16 poses against the moving parts; every screw engages enough
(inserts >= 4 mm, T-nuts >= 2.5..3 mm, nuts fully, tapped metal within its thread depth) and blind screws end inside their target.


## Cable chains and cables (v2.1; printed links since v2.21)
- **Printed chain (v2.21, `frame/chains.py`):** own PETG links instead of a bought chain, same outside 15 x 23 and R18 bend.
  Pitch 22; each link has narrow rear cheeks with d5 snap pins and wide front cheeks with d5.6 holes (the next link
  snaps in). Stops: the bottom bars meet when straight (no sag), the top bars at 75.4 deg per joint (= R18). Cable space
  12.8 x 10. The cables are threaded through the closed links (the end links have an open top). Parts:
  `chain_link_x28` (14 X + 11 Y + 3 spare), `chain_end_fixed_x2`, `chain_end_moving_x2`; the end links keep the old
  screw places (2 M3 at 10 / 20 mm from the pin). X chain 308 mm (bend x 412..494), Y chain 242 mm (bend y 250..418).
- **X chain** (10 x 15 R18; v2.21: 308 mm = 14 printed links): fixed end on the boom top at x 230..255 (2 M3 drop-in T-nuts), lower run lies on the boom,
  U-bend toward +X, upper run back to the moving end on top of `chain_post`. The post top is now at z 208 (boom top 172 + 2 x R18)
  and has a 45 deg brace and a slot for the end link screws (any hole spacing fits).
- **Y chain** (10 x 15 R18; v2.21: 242 mm = 11 printed links): lower run in the printed `y_chain_guide` on the plywood (x 235.5, y 213..421), U-bend toward +Y,
  upper run to the moving end on top of the Y carriage (M3 + nut through a slot). The guide's 17 mm floor (pockets underneath)
  lifts the chain so the upper run meets the carriage top.
- Both chains are rebuilt for every pose: the bend sits where the chain length puts it (it moves at half the carriage speed).
  X bend x 412..494 (v2.21), Y bend y 250..418: the Y bend stays 57 mm inside the polygon edge.
- **Cable tunnel:** the Y beam now sits on four printed risers (10 mm), so the cables from the battery, the panel and the Y motor
  cross under the beam (at y 60 and y 205) to the electronics board. Before this, nothing could reach the board without crossing the
  Y carriage's path. The post is 10 mm shorter (130 mm), so the boom height is unchanged.
- The cable bundles are modelled as tubes (`cable_*`), so the collision check sees them.
- **X travel was pivot X 292..435** (v2.2; 287..430 since v2.8; **287..452 since v2.17**, see below) (magnet X 397..540, the cells need 397..537). Raising the Y axis left the
  wrist carriage 3 mm into the Y carriage at the old minimum (256).

## Whole-device check (`assembly.py`, results in `out/assembly_review.json`)
- no clash between any two parts at rest, and no cable passes through a part;
- no collision in 54 poses: Y 40/124/208/292/376 x X 287/328/369.5/411/452 x face height 5/40 mm, plus wrist +-90/180, chains and cables included;
- parked device inside the 600 x 500 polygon and zones 1+2, feet only in zone 1; during the run parts may leave the polygon (ETZ rules): at PXB 452 the wrist shelf passes 7 mm beyond the 600 mm edge;
- lowest part over the field at face height 5 mm: camera lens at 30 mm (clears a 5-stack);
- every printed part (except the chain links, see `docs/status.md`): walls >= 2.4 mm, no unrounded internal corner, no overhang > 45 deg, widest bridge 9.3 mm, fits 220 x 220.

## Stability and stiffness (`tools/stability.py`, results in `out/stability.json`)
- Mass about 4.1 kg with all screws (base 2.61, Y carriage and boom 1.03, wrist module 0.42, chains 0.08; v2.7).
- Tipping: the centre of mass stays at least 92 mm inside the feet. Tipping would need 31 m/s2 (3.2 g); the design acceleration is 2 m/s2.
- Rail loads: worst moment 1.65 N m on the Y block against 37.5 N m rated (23x margin).
- Sag of the magnet from the aluminium profiles: at most 0.16 mm. The printed socket and the corner brackets add more; calibration takes it out,
  and the placement tolerance is 10 mm.

**Regenerate:** `freecad export_gui.py` (needs the FreeCAD GUI for colours), `./fcpy assembly.py` and `./fcpy tools/stability.py`
with FreeCAD's python. `./fcpy tools/render_pose.py Y X h wrist out.png` renders any pose.

**Frame parts (same rules as the wrist module):** y_carriage (post socket with round relief groove, block screws sunk 5 mm: fit them
before the post; slot for the Y chain end), y_belt_spacer, y_belt_clamp (two belt ends, tooth grooves), y_motor_mount (fixed, gusseted), y_idler_bracket
(idler slot, tension lug, Y home switch post), y_idler_slider, y_beam_riser x4 (tongues locate the beam in its slot), y_chain_guide, x_motor_mount (M5 into the post's +y and -x faces,
X home switch), x_idler_bracket (slotted axle, tension lug), x_idler_slider, post_cap, foot_x4. The control panel and the battery / breadboard trays are no longer printed
(v2.14: Egor places the electronics on the plywood by hand).

**Screws:** `out/fastener_bom.csv` is the complete list (it replaces the screw lists further down where they differ). Zip ties are not modelled.

---

# ETZ plotter v2: component choices and the wrist module

Model v2 follows the design rules: parameters at the top of the script, separate printable parts, rule tolerances, 2.4 mm minimum walls, filleted corners, at most 45 degree overhangs, short bridges, cable-tie features. The CAD is FreeCAD (OpenCascade) Python, so the solids are real B-rep with true fillets.

## Files
- `wrist/wrist_module.py`: the parametric model (all dimensions in sections 1 to 3 at the top).
- `wrist/review.py`: the review that produced the numbers below.
- `wrist/out/*.step`: the wrist parts in print orientation (the same files are in `out/printed/`). `wrist/out/wrist_module_assembly.step`: the whole module with the bought parts.
- `wrist/out/review.json`: all review results. `wrist/out/*.png`: renders.
- `components.csv`: every component of the device, with the reason it was chosen and the data used in the CAD.
- `vendor/`: real models of bought parts (MG996R, 25T aluminium arm horn, 17HS16-2004S1; 11HS12-0674S is no longer used; no model of the 17HS4023S pancake yet; the 684 bearing and MGN12 meshes are kept for reference only). The exported STEP/FCStd use them; the fast checks use simple shapes sized from them, and `assembly.py` also re-checks with the real models (`detailed_*` results).

Run the model yourself: install FreeCAD 1.0 or 1.1 (Linux AppImage or Windows installer), then
`freecadcmd -c "exec(open('wrist_module.py').read())"`, or open the file in the FreeCAD GUI with Macro > Macros > Execute.

## Wrist module: design decisions
- **Carriage and servo plate are one L-part.** This gives a stiff joint with no screws. It prints with the block face down; the servo window has a W-shaped 45 degree roof, so it needs no bridge. The lower pivot boss is a teardrop for the same reason.
- **Parallelogram, 80 mm arms.** The magnet face stays level from 5 to 40 mm. The servo swings +-12.6 degrees and the X shift (up to 1.9 mm) is corrected in software.
- **Bearings in the arms, clamped on the inner ring only.** A nylon spacer 4.2 x 7 x 3 goes through a 7.6 mm shoulder hole on one side and a 7 mm shim washer goes on the other, so nothing touches the outer ring. Moving gaps are 0.5 to 0.8 mm.
- **The top arm bolts to a 25T aluminium single-arm horn**: centre screw into the spline plus one M3 into the horn's tapped hole at r 24, with the horn's arm lying along the top arm.
- **Lightening slots** in both arms remove about 25 % of the web. The two flanges carry the bending, so stiffness hardly drops.
- **Shelf and end plate are separate flat parts.** Both print flat, so the stepper and pivot holes are vertical, round and accurate. They join with two M3 screws into inserts in the end plate's foot pad, which sits clear of the pivot nut.
- **The belt clamp** has half-round grooves at 2 mm pitch that take the belt teeth; it holds both ends of the open X belt (42 mm, 3 screws).
- **No wrist home sensor** (Egor, 12 Oct): the hall switch and the hub's flag magnet were removed. Set the wrist to its mark by hand before power-up; the firmware counts the angle from there.
- **MG996R servo**: M2 bolts with large washers through its 4.5 mm tab holes (M3 would leave only 2 mm of plastic to the window); shallow grooves take the ribs under its tabs.

## Tolerances used
| Feature | Size |
|---|---|
| M3 / M4 clearance holes | 3.25 / 4.25 (+0.25); camera M2 self-tapping pilots 1.8 |
| Wrist NEMA17 pancake screw holes, pilot | 3.2, 22.2 (+0.2) |
| 684ZZ press seat | 9.12 (+0.12) |
| D-bore on the stepper shaft | 5.12 with flat at 4.62 (+0.12) |
| Servo window | case +0.4 per side |
| Spacer in the shoulder hole | 0.3 radial |
| Heat-set insert hole | 4.0 x 6.5 deep |

## Review results
- Interference: none, checked at face height 5, 10, 16, 22.5, 30, 36 and 40 mm and wrist angle 0, 90 and 180 degrees, with every bought part included.
- Smallest moving gaps: 0.3 mm (spacers in the arms) and 0.5 mm (lower arm to its boss and to the shelf). Servo case to window: 0.36 mm.
- Lowest point at face height 5 mm: camera lens 30 mm, which clears a stack of 5 checkers (25 mm).
- Every printed part: walls at least 2.4 mm, no unrounded internal corner, no overhang beyond 45 degrees, widest bridge 6.3 mm, all fit a 220 x 220 bed. About 72 g of PETG.

## Wrist module parts list
| Part | Qty | Print orientation |
|---|---|---|
| wrist_carriage | 1 | block face down |
| x_belt_riser | 1 | standing |
| x_belt_clamp | 1 | grooves up |
| chain_post | 1 | on its -Y face |
| arm_top, arm_bottom | 1 + 1 | flat |
| end_plate | 1 | -Y face down |
| shelf | 1 | stepper face down |
| wrist_hub | 1 | shaft end down |

Suggested settings: PETG, 0.2 mm layers, 4 walls, 40 % gyroid, no supports.

**Bought parts:** MG996R servo + 25T aluminium arm horn, NEMA17 pancake 17HS4023S, KK-P25/11 12 V magnet (d25 x 11, M4 through; in the CAD since v2.22), 3x 684ZZ, 6x nylon spacer 4.2x7x3 (3 pivots, 3 camera), 3x shim 4.2x7x0.8, camera DF-1901A, 10x Ruthex M3x5.7.

**Screws:**
- 4x M3x6 ISO4762: carriage to the rail block.
- 4x M2x12 ISO4762 + DIN 9021 washer under the head + nyloc (no washer under the nut): servo tabs.
- 1x M4x30 ISO4762 + nyloc: lower A pivot.
- 2x M4x20 ISO4762 + washer + nyloc: B pivots.
- 2x M3x10: belt riser. 2x M3x10: chain post. 2x M3x8: belt clamp. 2x M3x12 + nut: X chain end on the post.
- 2x M3x10: shelf to end plate.
- 4x M3x8 ISO7380: wrist NEMA17 pancake, from below the shelf.
- 3x M3x12 ISO4762 + hex nut: camera board, from the top through the board, a nylon spacer and the shelf, nut below.
- 1x M4x12 ISO4762 cap screw: magnet (not longer: a 12 mm screw ends 2.5 mm under the magnet face).
- 1x M3x10 ISO7380: top arm to the horn (r 24 hole, tapped M3 in the horn: VERIFY).

## Assembly order
1. Press the heat-set inserts: riser (2 top, 2 bottom), chain post foot (2), end plate foot (2).
2. Screw the wrist carriage to the rail block (4x M3x6 from below). Do this before the servo goes in: the servo covers two of the screws.
3. Fit the riser and chain post from below (M3x10).
4. Push the servo through the window from the -Y side and bolt the tabs (M2x12, large washer under the head, nyloc).
5. Press the bearings into both arms from the end-plate side (flush).
6. Set the servo to its centre pulse (1500 us), fit the horn with the arm level, and screw the top arm to it.
7. Lower pivot A: M4x30 from the servo side, through the boss, spacer, bearing, shim and nyloc. Snug only: the arm must swing freely.
8. Screw the shelf to the end plate (2x M3x10 from below). Mount the NEMA17 pancake (4x M3x8 from below, connector toward +x, away from the end plate) and the camera on top (3x M3x12 down through board + spacer + shelf, nuts below).
9. B pivots: M4x20 with washer and spacer from the arm side, then bearing, shim, end plate and nyloc.
10. Press the hub onto the stepper shaft (D flat aligned), with the magnet screw already inside it, then screw on the electromagnet.
11. Route the cables (see wiring.md): the harness tie on the end plate, two ties round the top arm, servo lead to the bundle, two ties on the chain post.

## Measure before printing (marked VERIFY in the script)
Wrist stepper 17HS4023S: body height (23), shaft length (20..24; the hub takes up to 23), screw thread depth (4.5), which side the connector is on. Servo (MG996R, taken from a third-party STEP model): tab face to cover top, case height, spline centre to case end, tab hole spacing (48.4), horn face height, horn screw hole thread. Magnet: thread depth. Enter the measured values at the top of `wrist_module.py`; everything else follows.
