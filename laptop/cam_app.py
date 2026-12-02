"""
Camera app: the wrist camera together with the plotter. One window shows the camera with what it sees; you type in the
terminal. Firmware commands (servo 20, gomm x 50, r x 1, ...) go straight to the board, plus these camera commands:
  look      photo now: marks, checkers and codes in view (with field positions once 'find' has run)
  calib     camera scale and turn. First jog the camera so a field mark (27, 28 or 29) is in the picture.
            The plotter moves 15 mm in X and in Y and watches the mark move.
  offset    camera to magnet distance. First centre a checker under the magnet by hand and lower the magnet onto it
            (servo to the 1-stack angle). The app lifts, moves the camera over the checker and measures it.
  find      finds the sheet: visits the marks 27, 28, 29 and works out where the field is and how it is turned
  scan      photographs the whole field and makes the map: every checker (colour, cell) and code.
            Map picture: laptop/out/scan_map.png
  quit
calib and offset are saved in laptop/machine_cal.json (cam_*), so they are done once (again if the camera moves).
Run:   laptop\\.venv\\Scripts\\python laptop\\cam_app.py COM5 [camera number, default 1]
       laptop\\.venv\\Scripts\\python laptop\\cam_app.py --demo      (simulator board + simulated camera)
       laptop\\.venv\\Scripts\\python laptop\\cam_app.py --test      (self-test, no window)
Close the PlatformIO serial monitor first: only one program can use the port.
Not yet: stack heights (the camera sees only the top checker; reported as 1), AprilTags, pictures.
"""
import math, os, queue, sys, threading, time
import numpy as np
import cv2
import field as F
import machine as M
from esp_link import EspLink
from vision import Vision

sys.stdout.reconfigure(encoding='utf-8')
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'out')
CAM_MODEL = (40.0, -6.5)        # lens centre from the magnet axis, machine mm (wrist_module CAM_X 150 / lens y 12 vs MAG 110 / 18.5)
SETTLE = 0.4                    # s to wait after a move before the photo (boom and arm stop shaking)
SAT_MIN, VAL_MIN = 80, 60


class Cam:
    """the camera picture -> machine mm. A = 2x3 (pixel u, v, 1) -> machine offset from the magnet axis."""
    def __init__(self, cal):
        self.A = np.array(cal['cam_A'], float).reshape(2, 3) if cal.get('cam_A') else None

    def to_machine(self, mag, uv):
        return np.array(mag) + self.A @ np.array([uv[0], uv[1], 1.0])

    def px_per_mm(self):
        return 1.0 / math.sqrt(abs(np.linalg.det(self.A[:, :2])))

    def H_field(self, mag, T):
        """3x3 homography image pixel -> field mm for the photo taken with the magnet at mag"""
        src = np.float32([[0, 0], [100, 0], [0, 100]])
        dst = np.float32([T.to_field(*self.to_machine(mag, p)) for p in src])
        return np.vstack([cv2.getAffineTransform(src, dst), [0, 0, 1]])


class App:
    def __init__(self, link, cap, cal=None, log=print, speed=1.0):
        self.link, self.cap, self.log, self.speed = link, cap, log, speed
        self.cal = cal or M.load_cal()
        self.cam = Cam(self.cal)
        self.v = Vision()
        self.T = None                      # field -> machine, from 'find'
        self.events = queue.Queue()
        self.frame, self.frame_no = None, 0
        self.lock = threading.Lock()
        self.found = []                    # last map: [(X, Y, colour, cell)]
        self.codes = []

    # ------------------------------------------------------------ board
    def pump(self):
        while not self.link.log.empty():
            kind, text = self.link.log.get()
            if kind == 'rx' and text.startswith('event'):
                self.events.put(text)
            if kind != 'tx':
                self.log('  ' + text)

    def mag(self):
        """magnet position now, from a status line sent after this call (a stale one would be from before the move)"""
        t0 = time.time()
        while time.time() - t0 < 3.0:
            s = self.link.state
            if s and self.link.state_time > t0 and not any(a['run'] for a in s['ax']):
                break
            time.sleep(0.01)
        else:
            raise RuntimeError('no fresh status from the board (is stream on?)')
        ax = {a['n']: a for a in s['ax']}
        return M.axis_to_magnet(ax['x']['pos'] / self.cal['steps_per_mm_x'], ax['y']['pos'] / self.cal['steps_per_mm_y'], self.cal)

    def run(self, lines, timeout=60.0):
        while not self.events.empty():
            self.events.get()
        self.link.send('qclear')
        for l in lines:
            self.link.send('q ' + l)
        self.link.send('qrun')
        t_end = time.time() + timeout / self.speed
        while time.time() < t_end:
            self.pump()
            try:
                e = self.events.get(timeout=0.02)
            except queue.Empty:
                continue
            if 'q done' in e:
                return
            if any(w in e for w in ('q stopped', 'CRASH', 'battery stop', 'err')):
                raise RuntimeError(e)
        raise RuntimeError('timeout: the move did not finish')

    def scan_servo(self):
        return 'servo %d' % round(M.servo_us(self.cal['h_carry'], self.cal))

    def go_mag(self, mx, my):
        """magnet axis to machine (mx, my) at scan height; a target outside the travel is clamped to its end.
        Returns how far (mm) the clamp moved it."""
        ax, ay = M.magnet_to_axis(mx, my, self.cal)
        cx = min(max(ax, 0.0), self.cal['travel_x']); cy = min(max(ay, 0.0), self.cal['travel_y'])
        self.run([self.scan_servo(), 'linemm %.2f %.2f' % (cx, cy)])
        time.sleep(SETTLE / self.speed)
        return math.hypot(cx - ax, cy - ay)

    def go_cam(self, mx, my):
        """camera picture centre over machine (mx, my); returns the clamp distance (0 = got there)"""
        h, w = self.photo_size
        off = self.cam.A @ np.array([w / 2, h / 2, 1.0])
        return self.go_mag(mx - off[0], my - off[1])

    # ------------------------------------------------------------ camera
    def grab(self):
        """a picture taken after now (not one from the camera's buffer)"""
        with self.lock:
            n0 = self.frame_no
        t_end = time.time() + 5.0
        while time.time() < t_end:
            with self.lock:
                if self.frame_no >= n0 + 3:
                    return self.frame.copy()
            time.sleep(0.01)
        raise RuntimeError('no picture from the camera')

    def read_camera(self):
        """main loop: one picture from the camera into self.frame"""
        ok, img = self.cap.read()
        if ok:
            with self.lock:
                self.frame, self.frame_no = img, self.frame_no + 1
            self.photo_size = img.shape[:2]
        return ok

    def marks_px(self, img):
        corners, ids, _ = self.v.det.detectMarkers(img)
        out = {}
        if ids is not None:
            for c, i in zip(corners, ids.flatten()):
                out[int(i)] = c.reshape(4, 2).mean(axis=0)
        return out

    def centre_disc(self, img):
        """centre (px) of the coloured checker nearest the picture centre (whole discs only), or None"""
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        mask = cv2.inRange(hsv, (0, SAT_MIN, VAL_MIN), (180, 255, 255))
        k = max(5, int(8.0 * self.cam.px_per_mm())) if self.cam.A is not None else 15   # removes the red grid lines (~1 mm)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
        cs, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        h, w = img.shape[:2]
        a_min = 0.6 * math.pi * (13.0 * self.cam.px_per_mm()) ** 2 if self.cam.A is not None else 200
        best = None
        for c in cs:
            m = cv2.moments(c)
            x, y, bw, bh = cv2.boundingRect(c)
            if m['m00'] < a_min or x <= 1 or y <= 1 or x + bw >= w - 1 or y + bh >= h - 1:
                continue
            p = (m['m10'] / m['m00'], m['m01'] / m['m00'])
            d = math.hypot(p[0] - w / 2, p[1] - h / 2)
            if best is None or d < best[0]:
                best = (d, p)
        return best[1] if best else None

    # ------------------------------------------------------------ commands
    def look(self):
        img = self.grab()
        mk = self.marks_px(img)
        self.log('marks in view: %s' % (', '.join('%d at px (%.0f, %.0f)' % (i, p[0], p[1]) for i, p in sorted(mk.items())) or 'none'))
        if self.cam.A is None or self.T is None:
            d = self.centre_disc(img)
            self.log('checker nearest the centre at px (%.0f, %.0f)' % d if d else 'no coloured spot')
            self.log('(positions in mm after calib + find)')
            return
        found, codes = self.detect(img, self.mag())
        for X, Y, col, cell, _ in found:
            self.log('  %-8s %s  (%.1f, %.1f) mm' % (col, F.cell_name(cell) if cell else 'off-grid', X, Y))
        for t, X, Y, cell in codes:
            self.log('  code %r %s' % (t, F.cell_name(cell) if cell else '(%.0f, %.0f)' % (X, Y)))

    def calib(self, d=15.0):
        img = self.grab(); m0 = self.mag()
        mk = self.marks_px(img)
        ids = [i for i in mk if i in F.MARK_IDS]
        if not ids:
            raise RuntimeError('no field mark in the picture: jog the camera over mark 27 first')
        i = ids[0]
        c = [mk[i]]; mags = [m0]
        for dx, dy in ((d, 0.0), (0.0, d)):
            self.go_mag(m0[0] + dx, m0[1] + dy)
            mk = self.marks_px(self.grab())
            if i not in mk:
                raise RuntimeError('mark %d left the picture after a %.0f mm move: start with it nearer the middle' % (i, d))
            c.append(mk[i]); mags.append(self.mag())
        self.go_mag(*m0)
        D = np.column_stack([np.subtract(mags[1], mags[0]), np.subtract(mags[2], mags[0])])
        C = np.column_stack([c[1] - c[0], c[2] - c[0]])
        L = -D @ np.linalg.inv(C)
        h, w = self.photo_size
        t = np.array(CAM_MODEL) - L @ np.array([w / 2, h / 2])     # model guess until 'offset'
        if self.cam.A is not None and self.cal.get('cam_offset_done'):
            t = self.cam.A[:, 2] + (self.cam.A[:, :2] - L) @ np.array([w / 2, h / 2])   # keep the measured centre
        self.cam.A = np.column_stack([L, t])
        self.cal['cam_A'] = [round(float(x), 6) for x in self.cam.A.flatten()]
        self.cal['cam_servo'] = self.scan_servo()
        M.save_cal(self.cal)
        ang = math.degrees(math.atan2(L[1, 0], L[0, 0]))
        self.log('calib: %.2f px/mm, picture %.0f x %.0f mm, picture x axis at %.1f deg to machine x (saved)' % (
            self.cam.px_per_mm(), w / self.cam.px_per_mm(), h / self.cam.px_per_mm(), ang))

    def offset(self):
        if self.cam.A is None:
            raise RuntimeError('run calib first')
        m0 = self.mag()                                   # the checker is centred under the magnet here
        self.go_cam(*m0)
        img = self.grab()
        d = self.centre_disc(img)
        if d is None:
            os.makedirs(OUT, exist_ok=True); cv2.imwrite(os.path.join(OUT, 'offset_photo.png'), img)
            raise RuntimeError('no whole checker in the picture (colour too pale? camera not over it?) - '
                               'photo: laptop/out/offset_photo.png')
        m1 = self.mag()
        self.log('offset: checker at px (%.1f, %.1f), magnet was at (%.2f, %.2f), now (%.2f, %.2f)' % (*d, *m0, *m1))
        L = self.cam.A[:, :2]
        t = np.array(m0) - np.array(m1) - L @ np.array(d)
        h, w = self.photo_size
        self.log('offset: camera centre %.1f, %.1f mm from the magnet (model %.1f, %.1f)' % (
            *(L @ np.array([w / 2, h / 2]) + t), *CAM_MODEL))
        self.cam.A = np.column_stack([L, t])
        self.cal['cam_A'] = [round(float(x), 6) for x in self.cam.A.flatten()]
        self.cal['cam_offset_done'] = True
        M.save_cal(self.cal)

    def find(self):
        if self.cam.A is None:
            raise RuntimeError('run calib first')
        guess = self.T or M.FieldTransform()
        pairs = []
        for mid in F.MARK_IDS:
            seen = None
            for ox, oy in ((0, 0), (12, 0), (-12, 0), (0, 12), (0, -12), (12, 12), (-12, -12), (12, -12), (-12, 12)):
                p = guess.to_machine(*F.MARKS[mid])
                self.go_cam(p[0] + ox, p[1] + oy)
                img = self.grab(); mag = self.mag()
                mk = self.marks_px(img)
                if mid in mk:
                    seen = self.cam.to_machine(mag, mk[mid]); break
            if seen is None:
                self.log('mark %d not found near where it should be' % mid); continue
            pairs.append((F.MARKS[mid], tuple(seen)))
            if len(pairs) == 1:          # move the guess onto the first mark: the next ones are then found at once
                d = np.subtract(seen, guess.to_machine(*F.MARKS[mid]))
                guess = M.FieldTransform(guess.a, guess.ox + d[0], guess.oy + d[1])
        if len(pairs) < 2:
            raise RuntimeError('need at least 2 marks to find the sheet')
        self.T = M.FieldTransform.fit(pairs)
        self.log('find: %s, marks fit within %.2f mm (%d marks)' % (self.T.describe(), self.T.residual(pairs), len(pairs)))

    def detect(self, img, mag):
        """checkers and codes in one photo -> ([(X, Y, colour, cell, distance from the picture centre px)], codes)"""
        self.v.H = self.cam.H_field(mag, self.T)
        h, w = img.shape[:2]
        margin = 14.0 * self.cam.px_per_mm()
        out = []
        for col, X, Y, cell in self.v.checkers(img):
            u, vv = self.v.to_image([(X, Y)])[0]
            if margin <= u <= w - margin and margin <= vv <= h - margin:     # whole disc in the picture
                out.append((X, Y, col, cell, math.hypot(u - w / 2, vv - h / 2)))
        codes = [(t, X, Y, cell) for t, X, Y, cell, _ in self.v.qrcodes(img)]
        corners, ids, _ = self.v.det.detectMarkers(img)
        if ids is not None:
            for c, i in zip(corners, ids.flatten()):
                if int(i) not in F.MARK_IDS:
                    X, Y = self.v.to_field([c.reshape(4, 2).mean(axis=0)])[0]
                    codes.append(('aruco %d' % int(i), float(X), float(Y), F.cell_of(X, Y)))
        return out, codes

    def scan(self):
        if self.T is None:
            self.find()
        h, w = self.photo_size
        L = self.cam.A[:, :2]
        cx = np.abs(L @ np.array([w, 0.0])) + np.abs(L @ np.array([0.0, h]))      # picture size along machine x, y
        # picture size along the field axes (the field is turned about 90 deg to the machine)
        fw = abs(math.cos(self.T.a)) * cx[0] + abs(math.sin(self.T.a)) * cx[1]
        fh = abs(math.sin(self.T.a)) * cx[0] + abs(math.cos(self.T.a)) * cx[1]
        # the photos are stitched into one straightened field picture, so they only need a small overlap
        sx, sy = max(10.0, fw - 6.0), max(10.0, fh - 6.0)
        X0, X1, Y0, Y1 = -17.0, F.CELL * 9.5 + 3.0, F.CELL / 2 - 3.0, F.CELL * 6.5 + 3.0   # 3 mm spare round the cells
        nx = max(1, math.ceil((X1 - X0 - fw) / sx) + 1); ny = max(1, math.ceil((Y1 - Y0 - fh) / sy) + 1)
        xs = np.linspace(X0 + fw / 2, X1 - fw / 2, nx) if nx > 1 else [(X0 + X1) / 2]
        ys = np.linspace(Y0 + fh / 2, Y1 - fh / 2, ny) if ny > 1 else [(Y0 + Y1) / 2]
        self.log('scan: %d x %d = %d photos (picture %.0f x %.0f mm on the field)' % (nx, ny, nx * ny, fw, fh))
        mosaic = best = None
        codes = []
        t0 = time.time()
        for j, Y in enumerate(ys):
            for X in (xs if j % 2 == 0 else xs[::-1]):
                self.go_cam(*self.T.to_machine(X, Y))
                img = self.grab()
                _, c = self.detect(img, self.mag())         # sets self.v.H for this photo
                codes += c
                top, Tv = self.v.topdown(img)
                hh, ww = img.shape[:2]
                yy, xx = np.mgrid[0:hh, 0:ww]
                wimg = np.minimum(np.minimum(xx, ww - 1 - xx), np.minimum(yy, hh - 1 - yy)).astype(np.float32) + 1.0
                wtop = cv2.warpPerspective(wimg, Tv @ self.v.H, (top.shape[1], top.shape[0]))   # pixel nearer a picture centre wins
                if mosaic is None:
                    mosaic, best = np.zeros_like(top), np.zeros(top.shape[:2], np.float32)
                take = wtop > best
                mosaic[take] = top[take]; best[take] = wtop[take]
        self.mosaic = mosaic
        self.v.H = np.linalg.inv(Tv)                         # the mosaic is already the straightened view
        self.found = [(X, Y, col, cell) for col, X, Y, cell in self.v.checkers(mosaic)]
        self.codes = merge_codes(codes)
        # cells never fully photographed (a checker there would be missed)
        blind = []
        r = int(13 * 2.5)
        for cell in F.all_cells():
            u, v = (Tv @ np.array([*F.cell_centre(*cell), 1.0]))[:2]
            u, v = int(round(u)), int(round(v))
            patch = best[max(0, v - r):v + r + 1, max(0, u - r):u + r + 1]
            if patch.size == 0 or (patch <= 0).mean() > 0.02:
                blind.append(F.cell_name(cell))
        self.blind = blind
        self.log('scan done in %.1f s: %d checkers, %d codes' % ((time.time() - t0) * self.speed, len(self.found), len(self.codes)))
        if blind:
            self.log('NOT SEEN (camera cannot get over them): %s' % ' '.join(blind))
        os.makedirs(OUT, exist_ok=True)
        cv2.imwrite(os.path.join(OUT, 'scan_mosaic.png'), mosaic)
        for X, Y, col, cell in sorted(self.found, key=lambda t: t[3] or (99, 99)):
            self.log('  %-3s %-8s (%.1f, %.1f) mm' % (F.cell_name(cell) if cell else '-', col, X, Y))
        for t, X, Y, cell in self.codes:
            self.log('  %-3s code %r' % (F.cell_name(cell) if cell else '-', t))
        os.makedirs(OUT, exist_ok=True)
        cv2.imwrite(os.path.join(OUT, 'scan_map.png'), draw_map(self.found, self.codes))
        self.log('map picture: laptop/out/scan_map.png')

    def tops(self):
        """for run.py: [(mx, my, colour, tag, levels, angle)] (levels unknown from above: 1)"""
        return [(*self.T.to_machine(X, Y), col, '', 1, 0.0) for X, Y, col, cell in self.found]

    def command(self, line):
        c = line.strip().split()
        if not c:
            return
        try:
            if c[0] in ('look', 'calib', 'offset', 'find', 'scan'):
                getattr(self, c[0])()
            else:
                self.link.send(line.strip())
        except RuntimeError as e:
            self.log('ERROR %s' % e)


def merge_codes(codes, r=10.0):
    out = []
    for c in codes:
        if all(c[0] != o[0] or math.hypot(c[1] - o[1], c[2] - o[2]) > r for o in out):
            out.append(c)
    return out

def draw_map(found, codes, s=3.0):
    img = F.render(s)
    W, H = F.SHEET; ox, oy = F.ORIGIN_ON_SHEET
    P = lambda x, y: (int(round((x + ox) * s)), int(round((H - (y + oy)) * s)))
    for X, Y, col, cell in found:
        cv2.circle(img, P(X, Y), int(13 * s), F.BGR.get(col, (128, 128, 128)), -1, cv2.LINE_AA)
        cv2.circle(img, P(X, Y), int(13 * s), (0, 0, 0), 1, cv2.LINE_AA)
    for t, X, Y, cell in codes:
        cv2.putText(img, t[:10], P(X - 12, Y), cv2.FONT_HERSHEY_SIMPLEX, 0.12 * s, (0, 0, 0), 1)
    return img


# ---------------------------------------------------------------- simulated camera (demo and self-test)
class SimCamera:
    """renders what a camera on the wrist would see in the twin's world. turn = picture x axis vs machine x, deg."""
    def __init__(self, twin, size=(640, 360), px_mm=8.0, turn=90.0, off=CAM_MODEL):
        self.tw, self.w, self.h, self.s, self.turn, self.off = twin, size[0], size[1], px_mm, math.radians(turn), off
        self.base = F.render(px_mm)

    def true_A(self):
        c, s = math.cos(self.turn), math.sin(self.turn)
        R = np.array([[c, -s], [s, c]]) @ np.diag([1.0, -1.0]) / self.s     # picture y runs down: seen from above

        t = np.array(self.off) - R @ np.array([self.w / 2, self.h / 2])
        return np.column_stack([R, t])

    def read(self):
        tw = self.tw
        img = self.base.copy()
        W, H = F.SHEET; ox, oy = F.ORIGIN_ON_SHEET; s = self.s
        sheet_px = lambda X, Y: ((X + ox) * s, (H - (Y + oy)) * s)
        with tw.lock:
            for st in tw.world.stacks:
                if st.checkers:
                    X, Y = tw.world.sheet.to_field(st.mx, st.my)
                    p = tuple(int(round(v)) for v in sheet_px(X, Y))
                    cv2.circle(img, p, int(13 * s), F.BGR[st.checkers[-1].colour], -1, cv2.LINE_AA)
            mag = tw.magnet_xy()
        A = self.true_A()
        src = np.float32([[0, 0], [100, 0], [0, 100]])
        dst = np.float32([sheet_px(*tw.world.sheet.to_field(*(np.array(mag) + A @ np.array([u, v, 1.0])))) for u, v in src])
        Mx = cv2.getAffineTransform(src, dst)
        out = cv2.warpAffine(img, Mx, (self.w, self.h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                             borderValue=(40, 40, 40))
        time.sleep(0.01)
        return True, out


# ---------------------------------------------------------------- window + terminal
def main():
    args = [a for a in sys.argv[1:] if not a.startswith('-')]
    demo = '--demo' in sys.argv
    link = EspLink()
    if demo:
        link.connect(None, fake=True)
        cap = SimCamera(link.ser)
        link.send('home all')
    else:
        if not args:
            from esp_link import list_ports
            for d, desc in list_ports(): print(d, ' ', desc)
            print('run again with the port, e.g.  python cam_app.py COM5 1'); return
        link.connect(args[0])
        cap = cv2.VideoCapture(int(args[1]) if len(args) > 1 else 1, cv2.CAP_DSHOW)
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG'))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280); cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        if not cap.isOpened():
            print('camera not found: try another number (0 = the laptop camera)'); link.disconnect(); return
    app = App(link, cap)
    lines = queue.Queue()
    def typing():
        while True:
            try:
                lines.put(input())
            except EOFError:
                lines.put('quit'); return
    threading.Thread(target=typing, daemon=True).start()
    busy = threading.Event()
    def worker(line):
        busy.set()
        try:
            app.command(line)
        finally:
            busy.clear()
    print(__doc__.split('Run:')[0])
    while True:
        if not app.read_camera():
            print('camera stopped'); break
        if not busy.is_set():
            app.pump()
        img = app.frame.copy()
        for i, p in app.marks_px(img).items():
            cv2.circle(img, (int(p[0]), int(p[1])), 8, (0, 0, 255) if i in F.MARK_IDS else (255, 0, 0), 2)
            cv2.putText(img, str(i), (int(p[0]) + 10, int(p[1])), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
        h, w = img.shape[:2]
        cv2.drawMarker(img, (w // 2, h // 2), (0, 255, 255), cv2.MARKER_CROSS, 30, 1)
        cv2.imshow('camera (type commands in the terminal)', cv2.resize(img, (960, 960 * h // w)))
        if (cv2.waitKey(1) & 0xFF) == 27:
            break
        try:
            line = lines.get_nowait()
        except queue.Empty:
            continue
        if line.strip() in ('quit', 'q', 'exit'):
            break
        if busy.is_set():
            print('busy - wait for the last command to finish'); continue
        threading.Thread(target=worker, args=(line,), daemon=True).start()
    link.disconnect()
    cv2.destroyAllWindows()


# ---------------------------------------------------------------- self-test on the simulator
def self_test():
    import twin as TW
    ok = True
    def check(name, cond):
        nonlocal ok
        ok &= bool(cond)
        print('  %-62s %s' % (name, 'ok' if cond else 'FAILED'))
    cal = dict(M.load_cal()); cal.pop('cam_A', None); cal.pop('cam_offset_done', None)
    cal['travel_x'], cal['travel_y'] = 165.0, 336.0          # the twin's soft limits
    sheet = M.FieldTransform(math.pi / 2 + math.radians(1.5), M.NOMINAL_ORIGIN[0] + 3.0, M.NOMINAL_ORIGIN[1] - 2.0)
    world = TW.World(sheet=sheet)
    truth = [('Д1', 'red'), ('Б3', 'blue'), ('В4', 'green'), ('Е8', 'yellow'), ('А0', 'magenta'), ('Г6', 'red')]
    for cell, col in truth:
        world.put_cell(cell, col)
    world.put(140.0, 100.0, 'blue')                       # one off-centre checker (between Г4 / Г5)
    link = EspLink()
    link.ser = TW.Twin(world=world, speed=40.0)
    link._stop.clear()
    threading.Thread(target=link._reader, daemon=True).start()
    threading.Thread(target=link._pinger, daemon=True).start()
    time.sleep(0.2)
    for c in ('echo 0', 'stream 100', 'wd 0', 'home all'):
        link.send(c)
    cam = SimCamera(link.ser)
    app = App(link, cam, cal=cal, log=(print if '-v' in sys.argv else (lambda *a: None)), speed=40.0)
    M_save = M.save_cal
    M.save_cal = lambda *a, **k: None                  # do not touch the real machine_cal.json
    stop = threading.Event()
    def camloop():
        while not stop.is_set():
            app.read_camera(); app.pump() if False else None
    threading.Thread(target=camloop, daemon=True).start()
    try:
        t_end = time.time() + 5
        while (not link.state or any(a['run'] for a in link.state['ax'])) and time.time() < t_end:
            time.sleep(0.05)
        time.sleep(0.3)
        # start: camera roughly over mark 27 (with the model camera numbers)
        app.cam.A = cam.true_A() + np.array([[0, 0, 4.0], [0, 0, -3.0]])   # model is a few mm off
        h, w = app.photo_size
        p = M.FieldTransform().to_machine(0, 0)
        app.go_cam(*p)
        app.cam.A = None
        app.calib()
        L_err = np.abs(app.cam.A[:, :2] - cam.true_A()[:, :2]).max() * app.cam.px_per_mm()
        check('calib: scale and turn match the camera (%.3f rel. error)' % L_err, L_err < 0.01)
        # offset: a checker centred under the magnet, on an empty part of the field (Б7)
        app.go_mag(*sheet.to_machine(*F.cell_centre(*F.parse_cell('Б7'))))
        m = link.ser.magnet_xy()
        world.put(m[0], m[1], 'green', field=False)
        app.offset()
        err = np.abs(app.cam.A[:, 2] - cam.true_A()[:, 2]).max()
        check('offset: camera-to-magnet within 0.5 mm (%.2f)' % err, err < 0.5)
        world.stacks.pop()                                  # take the test checker away again
        app.find()
        da = abs(math.degrees(app.T.a - sheet.a)); dd = math.dist((app.T.ox, app.T.oy), (sheet.ox, sheet.oy))
        check('find: sheet turn within 0.2 deg (%.3f), origin within 0.5 mm (%.2f)' % (da, dd), da < 0.2 and dd < 0.5)
        app.scan()
        print('  (cells the camera could not see: %s)' % (' '.join(app.blind) or 'none'))
        want = {F.parse_cell(c): col for c, col in truth if c not in app.blind}
        got = {cell: col for X, Y, col, cell in app.found if cell}
        check('scan: every checker in a seen cell found, right colour and cell (%d of %d)' % (
            sum(got.get(k) == v for k, v in want.items()), len(want)), all(got.get(k) == v for k, v in want.items()))
        missed = [c for c, col in truth if F.parse_cell(c) not in got and c not in app.blind]
        check('scan: no checker missed without a NOT SEEN warning', not missed)
        off = [f for f in app.found if math.dist(f[:2], (140.0, 100.0)) < 3.0]
        check('scan: off-centre checker within 3 mm', len(off) == 1)
        seen = [f for f in app.found if not f[3] or F.cell_name(f[3]) not in app.blind]   # a find in a half-seen cell is a bonus
        check('scan: nothing extra', len(seen) == len(want) + 1)
        pos = max(math.dist(f[:2], F.cell_centre(*f[3])) for f in app.found if f[3] in want)
        check('scan: positions within 1.5 mm of the truth (%.2f)' % pos, pos < 1.5)
    finally:
        stop.set(); M.save_cal = M_save
        link._stop.set()
    print('cam_app self-test:', 'PASS' if ok else 'FAIL')
    return ok


if __name__ == '__main__':
    if '--test' in sys.argv:
        sys.exit(0 if self_test() else 1)
    main()
