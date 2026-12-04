"""
Simulated boom camera (4 Dec): draws what the camera on the X idler bracket would see in the digital twin's world, so
boom_cam.py (calib, offset, scan) and run.py can run end to end with no plotter and no camera.
A real pinhole camera: lens height, small tilt, the lens distortion, 1920 x 1080; it rides with the Y carriage.
Checkers are drawn as 3D stacks (top disc + side), so a stack's top shows the parallax the real camera sees; the wrist
shelf is a dark box that hides the bottom of the picture (as on the real camera, 2 Dec).
The numbers below are the CAD / first-photo values, not measured: they only have to be realistic, the camera code
must measure everything itself (that is what the test checks).
Run:  laptop\\.venv\\Scripts\\python laptop\\boom_sim.py --test     (calib + offset + scan + full runs, no hardware)
"""
import math, os, random, sys, tempfile, threading, time
import numpy as np
import cv2
import field as F
import machine as M
import grid_dots as G

sys.stdout.reconfigure(encoding='utf-8')

LENS = (499.0, 14.0, 187.0)        # lens centre in machine mm at PYC 40 (CAD v2.20 camera_mount); moves with PYC
TILT = (1.2, -0.8, 0.6)            # deg: camera tilt about its x, y axes and turn about the vertical (glued by hand)
SIZE = (1920, 1080)
TABLE_BGR = (150, 165, 175)        # the table round the sheet
SIDE_BGR = (70, 70, 70)            # side of a checker: dark grey (VERIFY: the real checkers' side colour)
CHECKER_SIDE = 5.0                 # mm per level
SHEET_PX = 6.0                     # px per mm of the drawn sheet


def _rot(ax, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    if ax == 'x':
        return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
    if ax == 'y':
        return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


class BoomSimCamera:
    """looks like cv2.VideoCapture (read / release / isOpened / set). The picture: u along machine -x (long side),
    v along machine +y (the wrist, +y of the lens, hides the bottom rows)."""
    def __init__(self, twin, lens=LENS, tilt=TILT, size=SIZE, noise=2.0, seed=3):
        self.tw, self.lens, self.size = twin, lens, size
        w, h = size
        self.K, self.dist = G.default_lens(size)                     # the camera's true lens (calib must measure it)
        self.dist = self.dist * np.array([1.05, 0.9, 1, 1, 1])        # not exactly the default guess
        base = np.array([[-1, 0, 0], [0, 1, 0], [0, 0, -1]], float).T  # columns: camera x, y, z in machine axes
        self.Rwc = _rot('z', tilt[2]) @ base @ _rot('x', tilt[0]) @ _rot('y', tilt[1])
        uu, vv = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
        n = cv2.undistortPoints(np.stack([uu, vv], -1).reshape(-1, 1, 2), self.K, self.dist).reshape(h, w, 2)
        rays = np.dstack([n, np.ones((h, w), np.float32)])           # camera frame
        self.rays = rays @ self.Rwc.T.astype(np.float32)               # machine frame
        self.sheet = F.render(SHEET_PX)
        self.rng = np.random.default_rng(seed)
        self.noise = noise
        self.cache = (None, None)
        self.lock = threading.Lock()

    # ------------------------------------------------------------ VideoCapture look-alike
    def isOpened(self):
        return True

    def set(self, *a):
        return True

    def release(self):
        pass

    def centre(self):
        """lens centre in machine mm now"""
        tw = self.tw
        with tw.lock:
            ay = tw.pos('y') / tw.spm('y')
        pyc = tw.cal['home_pyc'] + ay
        return np.array([self.lens[0], self.lens[1] + pyc - 40.0, self.lens[2]])

    def project(self, pts, C):
        """machine points (N x 3) -> picture px (with the lens distortion)"""
        rv, _ = cv2.Rodrigues(self.Rwc.T)
        t = -self.Rwc.T @ C
        p, _ = cv2.projectPoints(np.float64(pts).reshape(-1, 1, 3), rv, t, self.K, self.dist)
        return p.reshape(-1, 2)

    def objects(self):
        """[(top z, kind, data)] what stands on the table, machine mm"""
        tw = self.tw
        out = []
        with tw.lock:
            for s in tw.world.stacks:
                if s.checkers:
                    out.append((CHECKER_SIDE * len(s.checkers), 'stack', (s.mx, s.my, s.checkers[-1].colour)))
            ax = tw.pos('x') / tw.spm('x'); ay = tw.pos('y') / tw.spm('y')
        pxb, pyc = tw.cal['home_pxb'] + ax, tw.cal['home_pyc'] + ay
        h = M.face_h_from_servo(tw.servo, tw.cal) if hasattr(M, 'face_h_from_servo') else tw.face_h()
        # shelf (wrist_module SH_X0..SH_X1, SH_Y0..SH_Y1, bottom 31 mm over the magnet face) + wrist stepper on top
        out.append((h + 31.0 + 55.0, 'wrist', (pxb + 58.0, pxb + 168.0, pyc - 3.0, pyc + 40.0, h + 31.0)))
        return sorted(out, key=lambda o: o[0])

    def render(self):
        C = self.centre()
        objs = self.objects()
        key = (tuple(np.round(C, 3)), tuple((round(z, 2), k, tuple(np.round(d, 2) if k == 'wrist' else
                                                                    (round(d[0], 2), round(d[1], 2), d[2]))) for z, k, d in objs),
               tuple(round(v, 4) for v in (self.tw.world.sheet.a, self.tw.world.sheet.ox, self.tw.world.sheet.oy)))
        if self.cache[0] == key:
            return self.cache[1]
        w, h = self.size
        r = self.rays
        t = -C[2] / r[..., 2]
        mx = C[0] + t * r[..., 0]; my = C[1] + t * r[..., 1]
        sh = self.tw.world.sheet
        c, s = math.cos(sh.a), math.sin(sh.a)
        dx, dy = mx - sh.ox, my - sh.oy
        X, Y = c * dx + s * dy, -s * dx + c * dy                       # field mm
        Wm, Hm = F.SHEET; ox, oy = F.ORIGIN_ON_SHEET
        mapx = ((X + ox) * SHEET_PX).astype(np.float32); mapy = ((Hm - (Y + oy)) * SHEET_PX).astype(np.float32)
        img = cv2.remap(self.sheet, mapx, mapy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=TABLE_BGR)
        a = np.linspace(0, 2 * math.pi, 72, endpoint=False)
        for z, kind, d in objs:
            if kind == 'stack':
                x0, y0, col = d
                ring = lambda zz, rr=13.0: np.column_stack([x0 + rr * np.cos(a), y0 + rr * np.sin(a), np.full(len(a), zz)])
                bot, top = self.project(ring(0.0), C), self.project(ring(z), C)
                cv2.fillConvexPoly(img, cv2.convexHull(np.vstack([bot, top]).astype(np.int32)), SIDE_BGR, cv2.LINE_AA)
                cv2.fillConvexPoly(img, top.astype(np.int32), F.BGR[col], cv2.LINE_AA)
            else:
                x0, x1, y0, y1, zb = d
                corners = [(x, y, zz) for x in (x0, x1) for y in (y0, y1) for zz in (zb, z)]
                p = self.project(corners, C)
                if np.all(np.isfinite(p)):
                    cv2.fillConvexPoly(img, cv2.convexHull(p.astype(np.int32)), (45, 45, 50))
        img = cv2.GaussianBlur(img, (0, 0), 0.7)
        if self.noise:
            img = np.clip(img + self.rng.normal(0, self.noise, img.shape), 0, 255).astype(np.uint8)
        self.cache = (key, img)
        return img

    def read(self):
        time.sleep(0.02)
        return True, self.render().copy()

    # ------------------------------------------------------------ truth, for the tests
    def nadir_field(self):
        """the field point straight under the lens now (what boom_cam should measure)"""
        C = self.centre()
        return self.tw.world.sheet.to_field(C[0], C[1]), C[2]


# ---------------------------------------------------------------- self-test: the whole camera chain with no hardware
def self_test():
    import boom_cam as B
    from esp_link import EspLink
    from twin import Checker
    ok = [True]
    def check(name, cond):
        print(('  ok    ' if cond else '  FAIL  ') + name)
        ok[0] &= bool(cond)

    out = tempfile.mkdtemp(prefix='boom_sim_')
    link = EspLink(); link.connect(None, fake=True, speed=4.0)
    tw = link.ser
    cal = M.load_cal()
    cal = {k: v for k, v in cal.items() if not k.startswith('bcam_') or k in M.DEFAULTS}   # fresh: no saved camera calib
    cal['bcam_h'] = LENS[2]                                                  # as if measured with a ruler
    cal['bcam_photo_x'] = 0.0             # the simulated wrist box is not checked against the real one: keep X 0 here
    cal['bcam_photo_x2'] = 120.0          # and the second sweep: the wrist box moves 120 mm across the picture
    cal.update(home_pxb=287.0, home_pyc=40.0, travel_x=165.0, travel_y=336.0)
    tw.cal.update(cal)
    cam = BoomSimCamera(tw)
    app = B.BoomApp(link, cam, cal, log=(lambda t: print('    | ' + t.strip()) if 'event' not in t and 'ok ' not in t
                                         else None) if '-v' in sys.argv else (lambda t: None), speed=4.0)
    app.cal_save, app.out = False, out
    app.mask, app.masks = None, {}
    stop = [False]
    def frames():
        while not stop[0]:
            app.read_camera()
    threading.Thread(target=frames, daemon=True).start()
    for l in ('zero x', 'zero y', 'mag off'):
        link.send(l)
    time.sleep(0.5)
    try:
        # 1. calib on the empty sheet (lying 2 mm / 1 deg off the nominal place)
        tw.world.sheet = M.FieldTransform(math.pi / 2 + math.radians(1.0), M.NOMINAL_ORIGIN[0] + 2.0, M.NOMINAL_ORIGIN[1] - 1.5)
        t0 = time.time()
        app.calib()
        check('calib: lens k1 %.3f (true %.3f), %d photos in the table, wrist hides %.0f %% (%.0f s)' % (
            app.dist.ravel()[0], cam.dist[0], len(app.tab), 100 * (1 - app.mask.mean()), time.time() - t0),
            abs(app.dist.ravel()[0] - cam.dist[0]) < 0.05 and len(app.tab) >= 4 and 0.03 < 1 - app.mask.mean() < 0.6)
        C, hc = app.nadir(app.Hcal(app.axis()[1]))
        (tX, tY), th = cam.nadir_field()
        check('point under the lens from the photo: %.1f mm off, height %.1f (true %.1f)' % (
            math.dist(C, (tX, tY)), hc, th), math.dist(C, (tX, tY)) < 3.0)
        # 2. offset: one checker on the magnet (put under it, picked up)
        mx, my = tw.magnet_xy()
        X, Y = tw.world.sheet.to_field(mx, my)
        tw.world.put(X, Y, 'red')
        app.run([app.servo(B.H_TABLE), 'mag on', 'wait 400', app.servo(cal['h_carry'])])
        check('offset: checker held', tw.held is not None)
        app.offset()
        truthA = None
        errs = []
        for f, axs in [((50.0, 50.0), None), ((200.0, 140.0), None)]:
            ax, ay = app.Tfa[:, :2] @ f + app.Tfa[:, 2]
            mxy = M.axis_to_magnet(ax, ay, cal)
            errs.append(math.dist(tw.world.sheet.to_field(*mxy), f))
        check('offset: field -> axis map within %.2f mm of the truth' % max(errs), max(errs) < 1.5)
        # 3. the sheet moves (as for a run: 4 mm, -2.5 deg), checkers and stacks put out, scan
        tw.world.stacks = []
        tw.world.sheet = M.FieldTransform(math.pi / 2 - math.radians(2.5), M.NOMINAL_ORIGIN[0] - 3.0, M.NOMINAL_ORIGIN[1] + 4.0)
        rng = random.Random(5)
        truth = []
        cols = ['red', 'green', 'blue', 'yellow']
        spots = [(n, k) for n in range(0, 9) for k in range(1, 7)]
        rng.shuffle(spots)
        for n, k in spots:
            if len(truth) == 12:
                break
            Xc, Yc = F.cell_centre(n, k)
            Xc += rng.uniform(-4, 4); Yc += rng.uniform(-4, 4)
            if any(math.dist((Xc, Yc), t[:2]) < 27.0 for t in truth):
                continue                                         # real discs cannot overlap
            i = len(truth)
            levels = 1 + i % 5
            for j in range(levels):
                tw.world.put(Xc, Yc, cols[(i + j) % 4])
            truth.append((Xc, Yc, levels, cols[(i + levels - 1) % 4]))
        t0 = time.time()
        app.scan()
        found = list(zip(app.found, app.levels))
        perr, lv_ok, col_ok, miss = [], 0, 0, []
        for Xc, Yc, levels, col in truth:
            near = [(math.dist((f[0], f[1]), (Xc, Yc)), f, n) for f, n in found]
            d, f, n = min(near, key=lambda t: t[0]) if near else (99, None, 0)
            if '-v' in sys.argv:
                print('    truth (%5.1f, %5.1f) x%d %-6s  found %5.1f mm off x%d %s' % (Xc, Yc, levels, col, d, n, f and f[2]))
            if d > 6.0:
                miss.append((round(Xc), round(Yc), levels)); continue
            perr.append(d); lv_ok += n == levels; col_ok += f[2] == col
        check('scan: %d / %d stacks found, %d extra (%.1f s)' % (len(truth) - len(miss), len(truth),
              len(found) - (len(truth) - len(miss)), time.time() - t0), not miss and len(found) == len(truth))
        check('scan: stack positions within %.2f mm of the truth (1..5 high, parallax corrected)' % max(perr or [99]),
              perr and max(perr) < 2.5)
        check('scan: stack heights right %d / %d, top colours right %d / %d' % (lv_ok, len(truth), col_ok, len(truth)),
              lv_ok == len(truth) and col_ok == len(truth))
        sim_cal, sim_mask, sim_masks = dict(app.cal), app.mask, dict(app.masks)
        check('two X sweeps: a mask for each X (%s)' % ', '.join('%.0f' % x for x in sorted(app.masks)), len(app.masks) == 2)
    finally:
        stop[0] = True
        time.sleep(0.1)
        link.disconnect()
    # 4. run.py end to end: the boom camera (simulated) finds the sheet and the stacks, the task is built and moved
    import run as R
    class SimBoom(R.BoomCamera):
        wants_link = True                       # run._twin_run passes the link too
        def __init__(self, twin, link):
            twin.cal.update(sim_cal)
            super().__init__(link, cal=dict(sim_cal), cap=BoomSimCamera(twin), out=out, mask=sim_mask, masks=sim_masks)
    for name, number, setup, params, check_fn in _run_cases():
        r, tw2, lines, vt = R._twin_run(setup, number, params, sheet=(3.0, -2.0, 2.0), speed=4.0, camera=SimBoom,
                                        cal=dict(sim_cal), verify=True, before=('zero x', 'zero y'))
        good = r.phase == 'done' and check_fn(tw2)
        check('run.py + simulated boom camera: %s (%s, %.0f s virtual)%s' % (name, r.phase, vt,
              '' if good else ' | ' + ' / '.join(t for k, t in lines if k == 'err')[:300]), good)
    print('boom_sim self-test:', 'PASS' if ok[0] else 'FAIL', '(pictures in %s)' % out)
    return ok[0]


def _run_cases():
    """(name, task number, setup(world), params, check(twin))"""
    import run as R
    def one(w):
        w.put_cell('Д1', 'red')
    def stack3(w):
        for c in ('green', 'blue', 'red'):
            w.put_cell('Б2', c)
    return [
        ('debug task 1: Д1 -> Д5', 1, one, {'from': 'Д1', 'to': 'Д5'}, lambda tw: R._placed(tw, (5, 5), 0, 'red')),
        ('take the top of a 3-stack Б2 -> Г6', 1, stack3, {'from': 'Б2', 'to': 'Г6'},
         lambda tw: R._placed(tw, (6, 4), 0, 'red') and R._placed(tw, (2, 2), 1, 'blue')),
    ]


if __name__ == '__main__':
    if '--test' in sys.argv:
        sys.exit(0 if self_test() else 1)
    print(__doc__)
