"""
Boom camera app (2 Dec): the camera glued on the X idler bracket looks down at the whole width of the field and rides
with the Y carriage; X moves do not move it. The wrist hides part of every picture (it rides with the camera, so
calib finds it as the part that never changes): only the rest is used. One window shows the camera; you type in the terminal. Firmware commands (servo 20, linemm 50 100,
mag on, ...) go straight to the board, plus:
  look      photo now: dots and marks found, saved to laptop/out/bcam_look.png
  calib     lens + camera motion. Needs the empty sheet (no checkers) on the table and the axes zeroed.
            X goes to bcam_photo_x (136 mm: the wrist out of view), Y sweeps the whole travel (about 15 photos) and the printed grid dots are measured.
            Only if bcam_photo_x2 is set in machine_cal.json (off by default): a few photos at that X learn what the
            wrist hides there (second mask), and scan then sweeps at both X.
  offset    camera to magnet, with motor moves. First: clear the sheet, `mag on` and stick ONE checker on the magnet.
            The plotter puts it down at 4 places, finds each with the camera and picks it up again; at the end it
            leaves it at the last place. Prints the real steps/mm of X and Y and the angle between the axes.
  scan      one sweep along Y at X 136 (two if bcam_photo_x2 is set): finds the sheet (where it lies, how it is turned) and every checker / code on it.
            Pictures: laptop/out/scan_mosaic.png, laptop/out/scan_map.png
  goto Д1   magnet over a cell (or `goto 56 84` = field mm), at carry height: to check by eye
  quit
calib and offset are saved in laptop/machine_cal.json (bcam_*): once, again if the camera or the lens moves.
Run:   laptop\\.venv\\Scripts\\python laptop\\boom_cam.py COM5 [camera number, default 0]
       laptop\\.venv\\Scripts\\python laptop\\boom_cam.py --test      (checks the picture part on a real photo)
Close the PlatformIO serial monitor first: only one program can use the port.
Stack heights (4 Dec): the top of a stack looks shifted away from the point under the lens (up to ~15 mm for 5 high
at the picture edge), and the shift changes as the camera moves along Y. The scan takes the photos close enough that
every checker is seen whole in 2+ photos, and solves its height and true position from the shift (stereo): no extra
sensor. Needs the lens height over the sheet (bcam_h, VERIFY with a ruler; 5 % wrong -> ~1 mm at a 5-stack).
Not yet: checker angles. Only the picture part is tested on a real photo; calib / offset / scan run end to end on the
simulated camera (boom_sim.py --test), NOT on the plotter yet.
"""
import math, os, queue, sys, threading, time
import numpy as np
import cv2
import field as F
import machine as M
import grid_dots as G
from cam_app import App, merge_codes, draw_map
from vision import Vision

sys.stdout.reconfigure(encoding='utf-8')
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'out')
H_TABLE = M.CHECKER_H            # magnet face height that puts a held checker on the table
MIN_DOTS = 6                     # a photo with fewer indexed dots uses the camera model instead of its own dots
MASK_FILE = os.path.join(HERE, 'bcam_mask.png')   # picture pixels the wrist hides (black), from calib
MASK_FILE2 = os.path.join(HERE, 'bcam_mask_x2.png')   # the same with X at bcam_photo_x2 (second scan sweep)
DISC_R = 16.0                    # mm: a checker counts as seen whole when this circle round it is clear (a 5-stack top
                                 # looks 15 % bigger than 26 mm)
LINK_MM = 12.0                   # two photos' sightings of one stack agree within this (after the 1-level correction)
BASE_MIN = 15.0                  # mm the lens must move between two sightings to tell the height
BAD_EVENTS =('CRASH', 'HOT ', 'battery stop', 'no answer', 'q stopped', 'watchdog', 'drive power off')   # -> stop everything, abort


SETTLE_MAX = 1.5                  # s: longest wait for the picture to stop shaking after a move
STILL_PX = 1.5                    # mean grey change between frames (1/8-size picture) that counts as still (VERIFY)

def small_grey(img):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    return cv2.resize(g, (g.shape[1] // 8, g.shape[0] // 8), interpolation=cv2.INTER_AREA).astype(np.float32)

def wait_still(frames, still=STILL_PX, need=2):
    """frames: (time, small grey picture) as they come. The boom shakes after a stop: the picture is still when
    `need` frame-to-frame changes in a row are below `still` (mean |difference|). Returns that time, or None.
    Instead of a fixed pause: no blurred / shifted photo when it shakes longer, no wasted time when it does not."""
    prev, calm = None, 0
    for t, g in frames:
        if prev is not None:
            calm = calm + 1 if float(np.abs(g - prev).mean()) < still else 0
            if calm >= need:
                return t
        prev = g
    return None

def h3(A):
    """2x3 affine -> 3x3"""
    return np.vstack([np.asarray(A, float).reshape(2, 3), [0, 0, 1]])

def tr(d):
    return np.array([[1, 0, d[0]], [0, 1, d[1]], [0, 0, 1]], float)

def apply(H, pts):
    return cv2.perspectiveTransform(np.array(pts, np.float64).reshape(-1, 1, 2), H).reshape(-1, 2)

def fit_affine(src, dst):
    """least squares 2x3 affine src -> dst and the largest error"""
    src, dst = np.asarray(src, float), np.asarray(dst, float)
    X = np.hstack([src, np.ones((len(src), 1))])
    A = np.linalg.lstsq(X, dst, rcond=None)[0].T
    err = np.hypot(*(X @ A.T - dst).T)
    return A, float(err.max()), float(np.sqrt((err ** 2).mean()))


class Photo:
    """one picture and what was measured in it. Pixels are lens-corrected once the lens is known."""
    def __init__(self, img, ay, app, ax=None):
        self.ay, self.ax, self.raw = ay, ax, img          # ax: X when taken (the wrist hides a different part at each X)
        K, dist = app.lens()
        self.img = cv2.undistort(img, K, dist, None, K)
        self.raw_dots = G.find_dots(img)
        self.dots = G.undistort_pts(self.raw_dots, K, dist)
        self.Hm, self.mark_seed = G.mark_guess(img, app.v.det, lambda p: G.undistort_pts(p, K, dist))
        self.known = {}
        self.H = None                    # px -> field mm from this photo's own dots

    def index(self, guess=None, seed=None):
        """match dots to cells: by a field mark in view and / or by guess (field -> px) around seed (field mm);
        the one that matches more dots wins"""
        best = {}
        for g, s in ((self.Hm, self.mark_seed), (guess, seed)):
            if g is not None:
                k = G.index_dots(self.dots, g, s)
                if len(k) > len(best):
                    best = k
        self.known = best
        self.H = None
        if len(best) >= MIN_DOTS and len({c[0] for c in best}) > 1 and len({c[1] for c in best}) > 1:
            src = np.float64([best[c] for c in best]); dst = np.float64([F.cell_centre(*c) for c in best])
            self.H, _ = cv2.findHomography(src, dst)
        return bool(best)

    def pairs(self, raw=False):
        """(field mm, px) of the matched dots; raw=True: the camera's own pixels (before the lens correction)"""
        cells = sorted(self.known)
        px = np.float64([self.known[c] for c in cells])
        if raw and len(px):
            px = np.float64([self.raw_dots[np.argmin(np.hypot(*(self.dots - q).T))] for q in px])
        return np.float64([F.cell_centre(*c) for c in cells]), px


def index_sweep(shots, ef_saved=None, log=print):
    """Match the dots of a Y sweep (photos at different Y) to cells. A photo with a field mark in view is matched
    by its mark alone (absolute); the Y motion (field mm per Y mm) is measured from those; every other photo is
    matched from the nearest mark photo, moved by the Y distance - never photo to photo: the grid repeats every
    28 mm, so a one-cell slip would carry on unnoticed (2 Dec calib). Returns the Y motion ef."""
    for p in shots:
        p.known, p.H = {}, None
    anchors = [p for p in shots if p.Hm is not None and p.index() and p.H is not None]
    if not anchors:
        raise RuntimeError('no photo with a field mark (27 / 28 / 29) matched its dots: is the sheet under the camera?')
    h, w = shots[0].img.shape[:2]
    c = np.array([[w / 2, h / 3]])
    ys = np.array([q.ay for q in anchors])
    if ys.max() - ys.min() >= 20.0:
        fy = np.array([apply(q.H, c)[0] for q in anchors])
        ef = np.linalg.lstsq(np.vstack([ys, np.ones_like(ys)]).T, fy, rcond=None)[0][0]
        log('  Y motion from the marks: (%.3f, %.3f) field mm per Y mm' % tuple(ef))
    elif ef_saved is not None:
        ef = np.asarray(ef_saved, float)
        log('  marks seen at one place only: Y motion from the last calib (%.3f, %.3f)' % tuple(ef))
    else:
        raise RuntimeError('a field mark was seen at one Y place only: cannot measure the Y motion')
    for p in shots:
        if any(p is a for a in anchors):
            log('  Y %3.0f: %2d dots (by the mark)' % (p.ay, len(p.known)))
            continue
        near = min(anchors, key=lambda a: abs(a.ay - p.ay))
        d = (p.ay - near.ay) * ef
        p.index(np.linalg.inv(near.H) @ tr(-d), apply(near.H, c)[0] + d)      # field -> px of this photo
        if p.H is None:
            log('  Y %3.0f: %2d dots matched, photo not used (past the end of the sheet?)' % (p.ay, len(p.known)))
        else:
            log('  Y %3.0f: %2d dots (from the mark photo at Y %.0f)' % (p.ay, len(p.known), near.ay))
    return ef


class BoomApp(App):
    def __init__(self, link, cap, cal=None, log=print, speed=1.0):
        super().__init__(link, cap, cal, log, speed)
        c = self.cal
        self.K = np.array(c['bcam_K'], float).reshape(3, 3) if c.get('bcam_K') else None
        self.dist = np.array(c['bcam_dist'], float) if c.get('bcam_dist') else None
        self.band = c.get('bcam_band')                                                      # clear rows [v0, v1]
        self.Tfa = None                    # field mm -> axis mm (2x3) for the sheet as it lies now
        # camera model, measured on the calib sheet: at Y = ay a pixel sees calib-sheet field point
        #   Hc(ay)(px) + (ay - yref) * ef, Hc interpolated from a table of the calib photos (the camera may tilt a
        #   little as the carriage runs along Y: each Y gets its own measured model)
        self.tab = [(r[0], np.array(r[1:], float).reshape(3, 3)) for r in c.get('bcam_tab', [])]
        self.ef = np.array(c['bcam_ef'], float) if c.get('bcam_ef') else None
        self.yref = c.get('bcam_yref', 0.0)
        self.A = np.array(c['bcam_A'], float).reshape(2, 3) if c.get('bcam_A') else None   # calib sheet -> axis mm
        self.abort = None                  # bad event text: everything stopped, the command is aborted
        self.cal_save = True               # False: a test replay / simulation, machine_cal.json and the mask are not written
        self.out = OUT                     # picture folder (a test uses its own, so the real calib photos stay)
        self.levels = []                   # stack height of each self.found (from the stereo)
        m = cv2.imread(MASK_FILE, cv2.IMREAD_GRAYSCALE) if os.path.exists(MASK_FILE) else None
        self.mask = m > 127 if m is not None else None                                     # True = not hidden by the wrist
        # a second sweep with X at the other end sees what the wrist hides in the first (4 Dec: the buffer column and
        # the bottom rows of every picture were under it). {X: mask}; the first X's mask is self.mask.
        self.masks = {}
        m2 = cv2.imread(MASK_FILE2, cv2.IMREAD_GRAYSCALE) if os.path.exists(MASK_FILE2) else None
        if m2 is not None and c.get('bcam_photo_x2') is not None and c.get('bcam_x2') is not None and self.mask is not None and m2.shape == self.mask.shape:
            self.masks = {float(c.get('bcam_x', 0.0)): self.mask, float(c['bcam_x2']): m2 > 127}
        # the motion settings from machine_cal.json, as run.py does: never what the board has saved (4 Dec: the board
        # had X's tuned 143360 steps/s^2 and the held checker flew off at the first move)
        for line in ('speed x %d' % c['speed_x'], 'speed y %d' % c['speed_y'], 'accel x %d' % c['accel_x'],
                     'accel y %d' % c['accel_y'], 'jerk x %d' % c['jerk_ms'], 'jerk y %d' % c['jerk_ms']):
            if link is not None:                                                            # (None: a photo replay)
                link.send(line)

    # ------------------------------------------------------------ board
    def pump(self):
        """board lines to the log; a crash, a driver without power, the battery or the watchdog = abort: stop all"""
        while not self.link.log.empty():
            kind, text = self.link.log.get()
            if kind == 'rx' and text.startswith('event'):
                self.events.put(text)
                # the wrist driver dropping out does not matter here (boom_cam never turns the wrist; 4 Dec it flapped
                # "no answer" / "answered" and aborted every move)
                if self.abort is None and any(b in text for b in BAD_EVENTS) and 'driver w:' not in text:
                    self.abort = text
                    self.link.send('stop')
                    self.log('  ABORT: %s -> stop sent, everything stopped' % text)
            if kind != 'tx':
                self.log('  ' + text)

    def check(self):
        self.pump()
        if self.abort:
            raise RuntimeError('aborted (%s). Check the machine; after a crash zero X and Y again at their ends' % self.abort)

    def run(self, lines, timeout=60.0):
        self.check()
        while not self.events.empty():
            self.events.get()
        self.link.send('qclear')
        for l in lines:
            self.link.send('q ' + l)
        self.link.send('qrun')
        t_end = time.time() + timeout / self.speed
        while time.time() < t_end:
            self.check()
            try:
                e = self.events.get(timeout=0.02)
            except queue.Empty:
                continue
            if 'q done' in e:
                return
        self.link.send('stop')
        raise RuntimeError('timeout: the move did not finish (stop sent)')

    def status(self):
        """a fresh status line with no motor running"""
        t0 = time.time()
        while time.time() - t0 < 3.0:
            self.check()
            s = self.link.state
            if s and self.link.state_time > t0 and not any(a['run'] for a in s['ax']):
                return {a['n']: a for a in s['ax']}
            time.sleep(0.01)
        raise RuntimeError('no fresh status from the board (is it connected?)')

    def axis(self):
        """axis positions (mm) now"""
        ax = self.status()
        return ax['x']['pos'] / self.cal['steps_per_mm_x'], ax['y']['pos'] / self.cal['steps_per_mm_y']

    def servo(self, h):
        return 'servo %d' % round(M.servo_us(h, self.cal))

    def move(self, ax, ay, extra=()):
        """carry height, then a straight line to axis (ax, ay) (clamped to the travel), then the extra queue lines.
        Refused until X and Y are zeroed (the board's soft limits then guard the ends too)."""
        st = self.status()
        if not (st['x'].get('homed') and st['y'].get('homed')):
            raise RuntimeError('X and Y are not zeroed: move each to its zero end by hand / with m, then `zero x`, '
                               '`zero y` (new firmware: that also turns the end limits on)')
        ax = min(max(ax, 0.0), self.cal['travel_x']); ay = min(max(ay, 0.0), self.cal['travel_y'])
        self.run([self.servo(self.cal['h_carry']), 'linemm %.2f %.2f' % (ax, ay)] + list(extra))
        if self.cap is None:
            time.sleep(0.4 / self.speed)
        else:
            t = wait_still(self.new_frames(), self.cal.get('bcam_still', STILL_PX))
            if t is None:
                self.log('  the picture did not stop shaking within %.1f s (photo taken anyway)' % SETTLE_MAX)
        self.check()
        return ax, ay

    def new_frames(self):
        """each new camera frame (small grey copy) with its time, for up to SETTLE_MAX s"""
        t0 = time.time()
        with self.lock:
            n = self.frame_no
        while time.time() - t0 < SETTLE_MAX:
            with self.lock:
                if self.frame_no > n:
                    n, img = self.frame_no, self.frame
                else:
                    img = None
            if img is None:
                time.sleep(0.005); continue
            yield time.time() - t0, small_grey(img)

    def photo(self):
        ax, ay = self.axis()
        p = Photo(self.grab(), ay, self, ax)
        self.check()
        return p

    # ------------------------------------------------------------ camera model
    def lens(self):
        if self.K is not None:
            return self.K, self.dist
        h, w = self.photo_size
        return G.default_lens((w, h))

    def Hc(self, ay):
        """table model at Y = ay: linear between the two nearest calib photos, the end one beyond"""
        ys = [t[0] for t in self.tab]
        if ay <= ys[0]:
            return self.tab[0][1]
        if ay >= ys[-1]:
            return self.tab[-1][1]
        i = int(np.searchsorted(ys, ay))
        (y0, H0), (y1, H1) = self.tab[i - 1], self.tab[i]
        t = (ay - y0) / (y1 - y0)
        return (1 - t) * H0 + t * H1

    def Hcal(self, ay):
        """px -> calib-sheet field mm, photo at Y = ay"""
        return tr((ay - self.yref) * self.ef) @ self.Hc(ay)

    def Gk(self, ay):
        """px -> axis mm for a photo taken at Y = ay"""
        return h3(self.A) @ self.Hcal(ay)

    def mask_for(self, ax):
        """the wrist mask of a photo taken at X = ax (the first X's when there is no other)"""
        if ax is not None and self.masks:
            x = min(self.masks, key=lambda k: abs(k - ax))
            if abs(x - ax) < 2.0:
                return self.masks[x]
        return self.mask

    def clear(self, p, r=0.0, ax=None):
        """points (px) not hidden by the wrist (with r: the whole circle of radius r px round them); ax: the photo's X"""
        p = np.atleast_2d(np.asarray(p, float))
        mask = self.mask_for(ax)
        h, w = mask.shape
        ok = np.ones(len(p), bool)
        for dx, dy in [(0, 0)] + ([(r, 0), (-r, 0), (0, r), (0, -r), (.7 * r, .7 * r), (-.7 * r, .7 * r), (.7 * r, -.7 * r), (-.7 * r, -.7 * r)] if r else []):
            u = np.round(p[:, 0] + dx).astype(int); v = np.round(p[:, 1] + dy).astype(int)
            inside = (u >= 0) & (u < w) & (v >= 0) & (v < h)
            ok &= inside
            ok[inside] &= mask[v[inside], u[inside]]
        return ok

    # ------------------------------------------------------------ commands
    def look(self):
        p = self.photo()
        guess = seed = None
        if self.Tfa is not None and self.A is not None:
            guess = np.linalg.inv(self.Gk(p.ay)) @ h3(self.Tfa)           # field -> axis -> px
            h, w = p.img.shape[:2]
            seed = apply(np.linalg.inv(guess), [(w / 2, h / 3)])[0]
        p.index(guess, seed)
        self.log('look at Y %.1f: %d dots, %d matched to cells (%s), mark %s, lens %s' % (
            p.ay, len(p.dots), len(p.known), ' '.join(sorted(F.cell_name(c) for c in p.known)) or '-',
            'in view' if p.Hm is not None else 'not in view', 'measured' if self.K is not None else 'default guess'))
        out = G.draw(p.img, p.dots, p.known)
        if self.mask is not None:
            out[~self.mask] = (out[~self.mask] * 0.4).astype(np.uint8)          # hidden by the wrist: darkened
        os.makedirs(self.out, exist_ok=True); cv2.imwrite(os.path.join(self.out, 'bcam_look.png'), out)
        self.log('picture: laptop/out/bcam_look.png')

    def calib(self):
        # the dots are matched on lens-corrected photos (the last calib's lens, or the default for this camera),
        # then the lens is measured again from the raw dots
        ty = self.cal['travel_y']
        bx = min(self.cal.get('bcam_photo_x', 0.0), self.cal['travel_x'])   # X where the wrist is out of the picture
        # 1. find a field mark: the camera sees the whole width, so a sweep along Y meets mark 27 or 28
        ym = None
        for ay in np.arange(0.0, ty + 1.0, 40.0):
            self.move(bx, ay)
            p = self.photo()
            if p.Hm is not None:
                ym = p.ay; break
        if ym is None:
            raise RuntimeError('no field mark (27 / 28 / 29) seen along the whole Y travel: is the sheet under the camera?')
        # 2. photos over the whole travel; each is matched to the grid from the mark or from its neighbour photo
        ys = [ym, min(ty, ym + 10.0)] + list(np.arange(ym + 40.0, ty + 0.1, 30.0)) + list(np.arange(ym - 30.0, -0.1, -30.0))
        if ys[-1] > 15.0:
            ys.append(0.0)
        if max(ys) < ty - 15.0:
            ys.append(ty)
        shots = []
        os.makedirs(os.path.join(self.out, 'calib'), exist_ok=True)
        for ay in sorted(set(round(float(a), 1) for a in ys)):
            self.move(bx, ay)
            p = self.photo()
            shots.append(p)
            cv2.imwrite(os.path.join(self.out, 'calib', 'y%03d_raw.jpg' % round(p.ay)), p.raw, [cv2.IMWRITE_JPEG_QUALITY, 92])
        self.calib_from(shots, bx)
        self.calib_x2(sorted(set(round(float(a), 1) for a in ys)), bx)
        self.move(bx, ym)

    def still_mask(self, shots):
        """what the wrist hides in photos taken at one X: it rides with the camera, so it stands still in every photo
        while the sheet slides past. Still AND coloured or dark (white table / paper that never changes stays usable).
        -> picture-size bool array, True = clear"""
        h, w = shots[0].raw.shape[:2]
        stack = np.float32([cv2.resize(cv2.cvtColor(cv2.undistort(q.raw, self.K, self.dist, None, self.K), cv2.COLOR_BGR2GRAY),
                                       (w // 4, h // 4)) for q in shots])
        hsv = cv2.cvtColor(cv2.resize(cv2.undistort(shots[0].raw, self.K, self.dist, None, self.K), (w // 4, h // 4)),
                           cv2.COLOR_BGR2HSV)
        still = (stack.std(axis=0) < 10.0) & ((hsv[..., 1] > 60) | (hsv[..., 2] < 120))
        m = cv2.morphologyEx(still.astype(np.uint8) * 255, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        n, lab, stats, _ = cv2.connectedComponentsWithStats(m)
        hide = np.zeros_like(m)
        for i in range(1, n):
            x, y, bw, bh, area = stats[i]
            if area > 0.005 * m.size and (x == 0 or y == 0 or x + bw >= m.shape[1] or y + bh >= m.shape[0]):
                hide[lab == i] = 255                                 # big and at the picture edge = the wrist
        hide = cv2.dilate(hide, np.ones((9, 9), np.uint8))           # + ~2 mm round it
        return cv2.resize(hide, (w, h), interpolation=cv2.INTER_NEAREST) == 0

    def calib_x2(self, ys, bx):
        """the second X (bcam_photo_x2): a few photos along Y there, only to find what the wrist hides at that X"""
        x2 = self.cal.get('bcam_photo_x2')
        if x2 is None:
            return
        x2 = min(max(float(x2), 0.0), self.cal['travel_x'])
        if abs(x2 - bx) < 20.0:
            return
        shots = []
        for ay in ys[::2]:
            self.move(x2, ay)
            shots.append(self.photo())
        m2 = self.still_mask(shots)
        self.masks = {float(bx): self.mask, x2: m2}
        self.cal['bcam_x2'] = x2
        if self.cal_save:
            cv2.imwrite(MASK_FILE2, (m2 * 255).astype(np.uint8))
            M.save_cal(self.cal)
        both = (~self.mask & ~m2).mean()
        self.log('  second X %.0f: the wrist hides %.0f %% there (mask: laptop/bcam_mask_x2.png); scan sweeps both X' % (
            x2, 100.0 * (1.0 - m2.mean())))
        if both > 0.02:
            self.log('  (%.0f %% of the picture is hidden at both X: the same place in every photo)' % (100.0 * both))

    def calib_from(self, shots, bx):
        """the calib maths on a list of photos (also used to replay saved photos: --replay)"""
        ef = index_sweep(shots, self.ef, self.log)
        for p in shots:
            os.makedirs(os.path.join(self.out, 'calib'), exist_ok=True)
            cv2.imwrite(os.path.join(self.out, 'calib', 'y%03d.jpg' % round(p.ay)), cv2.resize(G.draw(p.img, p.dots, p.known), (960, 540)))
        views = [p for p in shots if p.H is not None]
        if len(views) < 3:
            raise RuntimeError('too few good photos (%d): is the sheet empty and lit?' % len(views))
        # 3. lens from all photos, then a straight-line camera model: field = Hf(px) + (Y - yref) * ef
        h, w = views[0].raw.shape[:2]
        rms, self.K, self.dist = G.lens_fit([q.pairs(raw=True) for q in views], (w, h))
        per = []                                                   # (ay, undistorted px, field mm)
        for q in views:
            src, px = q.pairs(raw=True)
            per.append((q.ay, G.undistort_pts(px, self.K, self.dist), src))
        U = np.vstack([p[1] for p in per]); Fm = np.vstack([p[2] for p in per])
        Y = np.concatenate([np.full(len(p[2]), p[0]) for p in per])
        yref = float(Y.mean())
        for _ in range(6):                    # alternate: picture model with the motion fixed, then the motion
            Hf, _ = cv2.findHomography(U, Fm - np.outer(Y - yref, ef))
            ef = np.linalg.lstsq((Y - yref)[:, None], Fm - apply(Hf, U), rcond=None)[0][0]
        Hf, _ = cv2.findHomography(U, Fm - np.outer(Y - yref, ef))
        # 4. each photo's own model (the camera may tilt a little along Y): a table, interpolated between photos
        tab, ctr = [], np.array([[w / 2, h / 3]])
        self.log('  Y      dots  own fit  straight-line model  drift of the picture centre')
        for ay, u, f in per:
            Hk, _ = cv2.findHomography(u, f)
            own = np.hypot(*(apply(Hk, u) - f).T).max()
            line = np.hypot(*(apply(Hf, u) + (ay - yref) * ef - f).T).max()
            Hck = tr(-(ay - yref) * ef) @ Hk
            Hck = Hck / Hck[2, 2]
            drift = np.linalg.norm(apply(Hck, ctr)[0] - apply(Hf, ctr)[0])
            bad = own > 1.5 or drift > 8.0
            self.log('  %5.0f  %3d   %5.2f mm  %5.2f mm            %5.2f mm%s' % (ay, len(u), own, line, drift,
                     '   <- left out (dots matched wrong?)' if bad else ''))
            if not bad and all(abs(ay - t[0]) > 2.0 for t in tab):
                tab.append((ay, Hck))
        if len(tab) < 2:
            raise RuntimeError('too few good photos for the camera model (pictures: laptop/out/calib/)')
        tab.sort(key=lambda t: t[0])
        # 5. what the wrist hides at this X
        self.mask = self.still_mask(shots)
        self.masks = {}                                              # (a second X's mask is made again by calib)
        if self.cal_save:
            cv2.imwrite(MASK_FILE, (self.mask * 255).astype(np.uint8))
        rows = self.mask[:, w // 4:3 * w // 4].mean(axis=1) > 0.5
        v = np.nonzero(rows)[0]
        self.band = [float(v.min()), float(v.max())]
        self.tab, self.ef, self.yref, self.A = tab, ef, yref, None
        c = self.cal
        for k in ('bcam_G', 'bcam_e', 'bcam_Hf', 'bcam_A', 'bcam_x2'):   # older / now invalid (the sheet may have moved)
            c.pop(k, None)
        c.update(bcam_K=[round(float(x), 4) for x in self.K.flatten()], bcam_dist=[round(float(x), 6) for x in self.dist.ravel()],
                 bcam_band=self.band, bcam_size=[w, h], bcam_x=bx,
                 bcam_tab=[[float(a)] + [float(x) for x in H.flatten()] for a, H in tab],
                 bcam_ef=[float(x) for x in ef], bcam_yref=yref)
        if self.cal_save:
            M.save_cal(c)
        self.log('calib: %d photos (%d in the table), %d dots; lens k1 %.3f k2 %.3f (%.2f px rms); %.1f px/mm' % (
            len(views), len(tab), len(U), self.dist.ravel()[0], self.dist.ravel()[1], rms, self.px_mm(Hf, U)))
        self.log('  the picture moves %.3f field mm per Y mm (1.000 = Y steps/mm right: real Y steps/mm %.2f, '
                 'IF the print is exact: check mark 27 to 28 = 224 mm with a ruler)' % (
                     np.linalg.norm(ef), c['steps_per_mm_y'] / np.linalg.norm(ef)))
        self.log('  the wrist hides %.0f %% of the picture (mask: laptop/bcam_mask.png, white = used). Photos: '
                 'laptop/out/calib/. Next: offset' % (100.0 * (1.0 - self.mask.mean())))

    def px_mm(self, Hf, U):
        c = U.mean(axis=0)
        a = apply(Hf, [c, c + (10.0, 0.0)])
        return 10.0 / np.linalg.norm(a[1] - a[0])

    def find_disc(self, p, Hpf, expect=None):
        """the one coloured checker in the clear band of photo p (Hpf: px -> field) -> field mm, or None"""
        self.v.H = Hpf
        h, w = p.img.shape[:2]
        found = []
        for col, X, Y, cell in self.v.checkers(p.img):
            u, vv = self.v.to_image([(X, Y)])[0]
            r = 14.0 * self.px_mm(Hpf, np.array([[u, vv]]))
            if self.clear([(u, vv)], r)[0]:                       # the whole disc in view, not under the wrist
                found.append((X, Y))
        if not found:
            return None
        if len(found) > 1 and expect is None:
            raise RuntimeError('%d checkers in view: leave only the one on the magnet' % len(found))
        return min(found, key=lambda f: math.dist(f, expect)) if expect is not None else found[0]

    def offset(self):
        if not self.tab or self.K is None or self.mask is None:
            raise RuntimeError('run calib first')
        tx, ty = self.cal['travel_x'], self.cal['travel_y']
        bx = self.cal.get('bcam_x', 0.0)
        drops = [(0.15 * tx, 0.25 * ty), (0.85 * tx, 0.25 * ty), (0.85 * tx, 0.75 * ty), (0.15 * tx, 0.75 * ty)]
        up, down = self.servo(self.cal['h_carry']), self.servo(H_TABLE)
        rel, grab = int(1000 * self.cal['mag_release']) + 200, int(1000 * self.cal['mag_grab']) + 300
        pairs, dy = [], None
        for i, (ax, ay) in enumerate(drops):
            ax, ay = self.move(ax, ay, [down, 'wait 300', 'mag off', 'wait %d' % rel, up])
            tries = ([dy] if dy is not None else []) + [0, 40, -40, 80, -80, 120, -120, 160, -160, 200, -200]
            seen = None
            for d in tries:
                if not 0.0 <= ay + d <= ty:
                    continue
                self.move(bx, ay + d)
                p = self.photo()
                Hq = self.Hcal(p.ay)                               # the calib sheet has not moved
                q = self.find_disc(p, Hq)
                if q is not None:
                    C, hc = self.nadir(Hq)                         # its top is 5 mm up: seen shifted away from C
                    q = tuple(np.asarray(q) - (np.asarray(q) - C) * M.CHECKER_H / hc)
                    seen, dy = q, d; break
            if seen is None:
                raise RuntimeError('the dropped checker was not found (drop %d at X %.0f Y %.0f). It is still there: '
                                   'pick it up by hand' % (i + 1, ax, ay))
            pairs.append((seen, (ax, ay)))
            self.log('  drop %d: magnet at axis (%.1f, %.1f) -> checker at field (%.1f, %.1f) mm' % (i + 1, ax, ay, *seen))
            last = i == len(drops) - 1
            if not last:                                          # pick it up again: it lies exactly under the magnet
                self.move(ax, ay, [down, 'wait 200', 'mag on', 'wait %d' % grab, up])
        A, emax, erms = fit_affine([f for f, a in pairs], [a for f, a in pairs])   # field -> axis
        self.Tfa = A
        L = np.linalg.inv(A[:, :2])                                # axis mm -> field mm
        sx, sy = np.linalg.norm(L[:, 0]), np.linalg.norm(L[:, 1])
        ang = math.degrees(math.acos(np.dot(L[:, 0], L[:, 1]) / sx / sy))
        cy = A[:, :2] @ self.ef                                    # camera motion per Y mm, in axis mm (~ (0, 1))
        self.A = A
        self.cal.update(bcam_A=[float(x) for x in A.flatten()])
        if self.cal_save:                                         # (a simulation must not overwrite the real calib)
            M.save_cal(self.cal)
        self.log('offset: the 4 drops fit within %.2f mm (rms %.2f)%s' % (emax, erms, ' (saved)' if self.cal_save else ''))
        self.log('  X: 1 mm commanded = %.3f mm real -> real X steps/mm %.2f (set %.2f)' % (sx, self.cal['steps_per_mm_x'] / sx,
                                                                                           self.cal['steps_per_mm_x']))
        self.log('  Y: 1 mm commanded = %.3f mm real -> real Y steps/mm %.2f (set %.2f)' % (sy, self.cal['steps_per_mm_y'] / sy,
                                                                                           self.cal['steps_per_mm_y']))
        self.log('  angle between the X and Y axes %.2f deg (90 = square)' % ang)
        self.log('  camera moves with Y: %.3f, %.3f axis mm per Y mm (should be 0, 1)' % tuple(cy))
        self.log('  the checker was left at the last drop place')

    def sweep(self):
        """photos along the whole Y travel. Stereo (bcam_stereo, default): spaced so that every checker is seen whole
        in 2+ photos (half the clear band less a checker); otherwise 3/4 of the clear band (fewer photos, flat only)"""
        if self.K is None or not self.tab or self.mask is None:
            raise RuntimeError('run calib first')
        if self.A is None:
            # no offset yet: the calib sheet is taken to lie where the CAD puts it. Cells, colours, heights and field
            # mm still come from the sheet's own dots; only the axis (magnet) numbers are then nominal.
            f = [(0.0, 0.0), (100.0, 0.0), (0.0, 100.0)]
            a = [M.magnet_to_axis(M.NOMINAL_ORIGIN[0] - Y, M.NOMINAL_ORIGIN[1] + X, self.cal) for X, Y in f]
            self.A, _, _ = fit_affine(np.array(f), np.array(a))
            self.log('no offset yet: magnet / axis positions are the CAD guess (cells, colours, heights are measured)')
        bx = self.cal.get('bcam_x', 0.0)
        w, h = self.cal['bcam_size']
        a = apply(self.Gk(self.yref), [(w / 2, self.band[0]), (w / 2, self.band[1])])
        band = abs(a[1, 1] - a[0, 1])
        if self.cal.get('bcam_stereo', True):
            # the wrist hides more rows on one side: the band where it is narrowest (10 % of the columns are worse)
            clear = self.mask[:, w // 8:7 * w // 8].sum(axis=0)
            narrow = band * float(np.percentile(clear, 10)) / max(1.0, self.band[1] - self.band[0] + 1)
            step = max(10.0, (narrow - 2 * DISC_R) / 2.2)
        else:
            step = max(10.0, 0.75 * band)
        ty = self.cal['travel_y']
        # start one step before the first Y where calib saw the sheet's dots: lower photos show only the table
        # (4 Dec, Egor: the first 4-5 moves scanned nothing). One step of margin covers a sheet laid ~25 mm off.
        y0 = min(max(0.0, self.tab[0][0] - step), ty)
        n = max(1, math.ceil((ty - y0) / step))
        photos = []
        os.makedirs(os.path.join(self.out, 'scan'), exist_ok=True)
        ys = list(np.linspace(y0, ty, n + 1))
        xs = sorted(self.masks, key=lambda x: abs(x - bx)) if self.masks else [bx]     # the calib X first
        for k, x in enumerate(xs):
            for ay in (ys if k % 2 == 0 else ys[::-1]):          # back the other way: no run to the start
                self.move(x, ay)
                photos.append(self.photo())
                cv2.imwrite(os.path.join(self.out, 'scan', 'x%03.0f_y%05.1f_raw.jpg' % (x, photos[-1].ay)), photos[-1].raw,
                            [cv2.IMWRITE_JPEG_QUALITY, 92])      # kept for a replay of the scan maths on the laptop
        return photos

    def locate(self, photos):
        """match every photo's dots to the grid and fit field -> axis (where the sheet lies)"""
        for p in [p for p in photos if p.Hm is not None]:           # a photo with a field mark: where the sheet is
            p.index()
            f, px = p.pairs()
            ok = self.clear(px, ax=p.ax)
            if ok.sum() >= 3 and np.linalg.matrix_rank(np.c_[f[ok], np.ones(ok.sum())], tol=1.0) == 3:   # not all in one row
                self.Tfa, _, _ = fit_affine(f[ok], apply(self.Gk(p.ay), px[ok]))
                break
        if self.Tfa is None:
            raise RuntimeError('no field mark seen and the sheet position is unknown: is the sheet under the camera?')
        Fm, Ax = [], []
        w, h = self.cal['bcam_size']
        for p in photos:
            guess = np.linalg.inv(self.Gk(p.ay)) @ h3(self.Tfa)                    # field -> axis -> px
            seed = apply(np.linalg.inv(guess), [(w / 2, (self.band[0] + self.band[1]) / 2)])[0]
            if not p.known:
                p.index(guess, seed)                    # (a photo with a mark in view uses the mark)
            f, px = p.pairs()
            if len(f):
                ok = self.clear(px, ax=p.ax)
                Fm.append(f[ok]); Ax.append(apply(self.Gk(p.ay), px[ok]))
        Fm, Ax = np.vstack(Fm), np.vstack(Ax)
        self.Tfa, emax, erms = fit_affine(Fm, Ax)
        L = self.Tfa[:, :2]
        turn = math.degrees(math.atan2(L[1, 0], L[0, 0]))
        self.log('sheet: %d dots, fit within %.2f mm (rms %.2f); field X axis at %.2f deg to machine X; cell А0 at axis (%.1f, %.1f)' % (
            len(Fm), emax, erms, turn, *(L @ F.cell_centre(0, 1) + self.Tfa[:, 2])))

    def nadir(self, Hpf):
        """field point straight under the lens (mm) and the lens height over the sheet, for one photo (Hpf: lens-
        corrected px -> field mm). From the homography and the lens: one camera height cannot tell the focal length
        from the distance, so the focal length is scaled until the height is bcam_h (measured with a ruler); the tilt
        (so the point under the lens) comes from the homography itself."""
        hc = float(self.cal.get('bcam_h', M.DEFAULTS['bcam_h']))
        K = self.K.copy()
        Hfp = np.linalg.inv(Hpf)
        for _ in range(4):
            B = np.linalg.inv(K) @ Hfp
            lam = 2.0 / (np.linalg.norm(B[:, 0]) + np.linalg.norm(B[:, 1]))
            if B[2, 2] < 0:
                lam = -lam                               # the sheet is in front of the lens
            r1, r2, t = lam * B[:, 0], lam * B[:, 1], lam * B[:, 2]
            U, _, Vt = np.linalg.svd(np.column_stack([r1, r2, np.cross(r1, r2)]))
            C = -(U @ Vt).T @ t
            K[0, 0] *= hc / abs(C[2]); K[1, 1] = K[0, 0]
        return C[:2], abs(C[2])

    def stacks3d(self, photos, Hs):
        """every checker seen whole, matched across photos, -> [(X, Y, colour, levels, views, fit mm)] in field mm.
        A top at height z is seen at A = P + (A - C) z / hc (C = point under the lens, hc = lens height): with 2+
        photos from different C, P and z come out of a least-squares fit (linear in P and z)."""
        dets = []                                        # (photo, colour, apparent field xy, C, hc)
        for i, (p, Hpf) in enumerate(zip(photos, Hs)):
            C, hc = self.nadir(Hpf)
            self.v.H = Hpf
            for col, X, Y, cell in self.v.checkers(p.img):
                u, vv = self.v.to_image([(X, Y)])[0]
                r = DISC_R * self.px_mm(Hpf, np.array([[u, vv]]))
                if self.clear([(u, vv)], r, ax=p.ax)[0]:
                    dets.append((i, col, np.array([X, Y], float), C, hc))
                elif os.environ.get('BCAM_DEBUG'):
                    self.log('  p%d %s (%.0f, %.0f) at px (%.0f, %.0f) not clear' % (i, col, X, Y, u, vv))
        flat = [d[2] - (d[2] - d[3]) * M.CHECKER_H / d[4] for d in dets]     # as if 1 high
        groups = []
        for j in range(len(dets)):
            best = None
            for g in groups:
                # any colour: one checker can read differently between photos (4 Dec: Egor's teal green as green and
                # blue), and two checkers cannot be this close; the group takes the colour most photos saw
                if any(dets[k][0] == dets[j][0] for k in g):
                    continue
                d = np.linalg.norm(np.mean([flat[k] for k in g], axis=0) - flat[j])
                if d < LINK_MM and (best is None or d < best[0]):
                    best = (d, g)
            if best:
                best[1].append(j)
            else:
                groups.append([j])
        out = []
        if os.environ.get('BCAM_DEBUG'):
            for g in groups:
                self.log('  group %s: %s' % (dets[g[0]][1], ' '.join('p%d(%.0f,%.0f)' % (dets[k][0], *dets[k][2]) for k in g)))
        for g in groups:
            A = np.array([dets[k][2] for k in g]); C = np.array([dets[k][3] for k in g]); hc = np.array([dets[k][4] for k in g])
            base = max((np.linalg.norm(a - b) for a in C for b in C), default=0.0)
            if base >= BASE_MIN:
                rows, rhs = [], []
                for a, c, h in zip(A, C, hc):
                    rows += [[1, 0, (a[0] - c[0]) / h], [0, 1, (a[1] - c[1]) / h]]; rhs += [a[0], a[1]]
                z = float(np.linalg.lstsq(np.array(rows), np.array(rhs), rcond=None)[0][2])
                levels = int(min(5, max(1, round(z / M.CHECKER_H))))
            else:                                         # seen from one place only: from how big the top looks
                k = g[0]
                levels = self.size_levels(photos[dets[k][0]], Hs[dets[k][0]], dets[k][2], hc[0])
            P = A - (A - C) * (levels * M.CHECKER_H / hc)[:, None]
            Pm = P.mean(axis=0)
            fit = float(np.hypot(*(P - Pm).T).max()) if len(P) > 1 else 0.0
            cols = [dets[k][1] for k in g]
            out.append((float(Pm[0]), float(Pm[1]), max(set(cols), key=cols.count), levels, len(g) if base >= BASE_MIN else 1, fit))
        return out

    def size_levels(self, p, Hpf, A, hc):
        """stack height from one photo: the top at height z looks hc / (hc - z) times bigger than 26 mm on the sheet
        (5 high: +15 %). Less sure than the stereo (lighting, a blurred edge); 1 if the disc touches another."""
        self.v.H = Hpf
        top, T = self.v.topdown(p.img)
        hsv = cv2.cvtColor(top, cv2.COLOR_BGR2HSV)
        m = cv2.inRange(hsv, (0, 80, 60), (180, 255, 255))
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))      # the thin red grid lines go
        dist = cv2.distanceTransform(m, cv2.DIST_L2, 5)                 # largest circle inside the top: works
        u, v = (T @ np.array([A[0], A[1], 1.0]))[:2]                     # even when it touches a neighbour
        r = int(0.25 * 26.0 * T[0, 0])
        win = dist[max(0, int(v) - r):int(v) + r + 1, max(0, int(u) - r):int(u) + r + 1]
        if win.size == 0 or win.max() < 0.3 * 13.0 * T[0, 0]:
            return 1
        d = 2.0 * (float(win.max()) + 0.5) / T[0, 0]                     # mm on the sheet (+0.5 px: the edge pixel)
        z = hc * (1.0 - 26.0 / d)
        if os.environ.get('BCAM_DEBUG'):
            self.log('  size: %.1f mm across -> z %.1f' % (d, z))
        return int(min(5, max(1, round(z / M.CHECKER_H))))

    def scan(self):
        t0 = time.time()
        photos = self.sweep()
        self.locate(photos)
        Hs = []
        mosaic = best = Tv = None
        codes = []
        Tinv = np.linalg.inv(h3(self.Tfa))
        w, h = self.cal['bcam_size']
        probe = np.array([[w / 2, (self.band[0] + self.band[1]) / 2], [w / 4, self.band[0]], [3 * w / 4, self.band[1]]])
        for p in photos:
            Hpf = Tinv @ self.Gk(p.ay)                                          # the model...
            f, px = p.pairs()
            ok = self.clear(px, ax=p.ax) if len(px) else np.zeros(0, bool)
            if ok.sum() >= MIN_DOTS and len({tuple(c) for c in f[ok][:, :1]}) > 1 and len({tuple(c) for c in f[ok][:, 1:]}) > 1:
                Ho, _ = cv2.findHomography(px[ok], f[ok])                       # ...or the photo's own clear dots,
                if Ho is not None and np.hypot(*(apply(Ho, probe) - apply(Hpf, probe)).T).max() < 5.0:
                    Hpf = Ho                                                    # when they agree with the model
                    # (4 Dec, simulated second sweep: dots on the wrist gave one photo a wild fit -> fake checkers)
            Hs.append(Hpf)
            self.v.H = Hpf
            codes += [(t, X, Y, cell) for t, X, Y, cell, _ in self.v.qrcodes(p.img)]
            corners, ids, _ = self.v.det.detectMarkers(p.img)
            if ids is not None:
                for c, i in zip(corners, ids.flatten()):
                    if int(i) not in F.MARK_IDS:
                        X, Y = self.v.to_field([c.reshape(4, 2).mean(axis=0)])[0]
                        codes.append(('aruco %d' % int(i), float(X), float(Y), F.cell_of(X, Y)))
            top, Tv = self.v.topdown(p.img)
            # weight: distance from the picture edge or the wrist (pixels nearer the middle of the clear part win)
            m = self.mask_for(p.ax).astype(np.uint8)
            m[0, :] = m[-1, :] = 0; m[:, 0] = m[:, -1] = 0
            wimg = cv2.distanceTransform(m, cv2.DIST_L2, 3).astype(np.float32)
            wtop = cv2.warpPerspective(wimg, Tv @ Hpf, (top.shape[1], top.shape[0]))
            if mosaic is None:
                mosaic, best = np.zeros_like(top), np.zeros(top.shape[:2], np.float32)
            take = wtop > best
            mosaic[take] = top[take]; best[take] = wtop[take]
        self.mosaic = mosaic
        self.v.H = np.linalg.inv(Tv)
        flat = [(X, Y, col, cell) for col, X, Y, cell in self.v.checkers(mosaic)]
        st = self.stacks3d(photos, Hs)
        self.found, self.levels = [], []
        x0, y0, x1, y1 = F.VIEW
        for X, Y, col, levels, views, fit in st:
            if not (math.isfinite(X) and math.isfinite(Y) and x0 <= X <= x1 and y0 <= Y <= y1):
                self.log('  %s at (%.0f, %.0f) is off the sheet: left out (a photo measured wrong?)' % (col, X, Y))
                continue
            self.found.append((X, Y, col, F.cell_of(X, Y))); self.levels.append(levels)
            if views < 2:
                self.log('  %s stack at (%.0f, %.0f) seen from one place only: height %d from its size (less sure)' % (
                    col, X, Y, levels))
            elif fit > 3.0:
                self.log('  %s stack at (%.0f, %.0f): its photos agree only within %.1f mm (height %d?)' % (col, X, Y, fit, levels))
        for X, Y, col, cell in flat:                     # in the mosaic but never seen whole in one photo
            if all(math.dist((X, Y), f[:2]) > 15.0 for f in self.found):
                self.found.append((X, Y, col, cell)); self.levels.append(1)
                self.log('  %s checker at (%.0f, %.0f) never seen whole in one photo: height 1 assumed' % (col, X, Y))
        self.codes = merge_codes(codes)
        blind, r = [], int(13 * 2.5)
        for cell in F.all_cells():
            u, v = (Tv @ np.array([*F.cell_centre(*cell), 1.0]))[:2]
            u, v = int(round(u)), int(round(v))
            patch = best[max(0, v - r):v + r + 1, max(0, u - r):u + r + 1]
            if patch.size == 0 or (patch <= 0).mean() > 0.02:
                blind.append(F.cell_name(cell))
        self.blind = blind
        self.log('scan done in %.1f s (%d photos): %d checkers, %d codes' % (time.time() - t0, len(photos), len(self.found), len(self.codes)))
        if blind:
            self.log('NOT SEEN (outside the camera sweep): %s' % ' '.join(blind))
        for (X, Y, col, cell), n in sorted(zip(self.found, self.levels), key=lambda t: t[0][3] or (99, 99)):
            ax, ay = self.Tfa[:, :2] @ (X, Y) + self.Tfa[:, 2]
            self.log('  %-3s %-8s x%d  field (%.1f, %.1f) mm, axis (%.1f, %.1f)' % (F.cell_name(cell) if cell else '-', col, n,
                                                                                 X, Y, ax, ay))
        for t, X, Y, cell in self.codes:
            self.log('  %-3s code %r' % (F.cell_name(cell) if cell else '-', t))
        os.makedirs(self.out, exist_ok=True)
        cv2.imwrite(os.path.join(self.out, 'scan_mosaic.png'), mosaic)
        cv2.imwrite(os.path.join(self.out, 'scan_map.png'), draw_map(self.found, self.codes))
        self.log('pictures: laptop/out/scan_mosaic.png, laptop/out/scan_map.png')

    def goto(self, args):
        if self.Tfa is None:
            raise RuntimeError('scan first (the sheet position is not known)')
        if len(args) == 1:
            cell = F.parse_cell(args[0])
            if cell is None:
                raise RuntimeError('not a cell: %s' % args[0])
            X, Y = F.cell_centre(*cell)
        else:
            X, Y = float(args[0]), float(args[1])
        ax, ay = self.Tfa[:, :2] @ (X, Y) + self.Tfa[:, 2]
        bx, by = self.move(ax, ay)
        self.log('magnet over field (%.1f, %.1f) = axis (%.1f, %.1f)%s' % (X, Y, ax, ay,
                 '' if (bx, by) == (ax, ay) else ' - OUT OF REACH, stopped at (%.1f, %.1f)' % (bx, by)))

    def tops(self):
        """for run.py: [(mx, my, colour, tag, levels, angle)] in machine mm (levels from the stereo, see stacks3d)"""
        out = []
        for (X, Y, col, cell), n in zip(self.found, self.levels or [1] * len(self.found)):
            ax, ay = self.Tfa[:, :2] @ (X, Y) + self.Tfa[:, 2]
            out.append((*M.axis_to_magnet(ax, ay, self.cal), col, '', n, 0.0))
        return out

    def command(self, line):
        c = line.strip().split()
        if not c:
            return
        self.pump()
        self.abort = None                  # a new command starts clean (a crash still needs X / Y zeroed again)
        try:
            if c[0] in ('look', 'calib', 'offset', 'scan'):
                getattr(self, c[0])()
            elif c[0] == 'goto':
                self.goto(c[1:])
            else:
                self.link.send(line.strip())
        except RuntimeError as e:
            self.log('ERROR %s' % e)


# ---------------------------------------------------------------- window + terminal
def main():
    from esp_link import EspLink, list_ports
    args = [a for a in sys.argv[1:] if not a.startswith('-')]
    if not args:
        for d, desc in list_ports(): print(d, ' ', desc)
        print('run again with the port, e.g.  python boom_cam.py COM5 0'); return
    link = EspLink()
    link.connect(args[0])
    cap = cv2.VideoCapture(int(args[1]) if len(args) > 1 else 0, cv2.CAP_DSHOW)
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG'))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920); cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)
    if not cap.isOpened():
        print('camera not found: try another number'); link.disconnect(); return
    app = BoomApp(link, cap)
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
    warned = False
    while True:
        if not app.read_camera():
            print('camera stopped'); break
        if not busy.is_set():
            app.pump()
        img = app.frame.copy()
        h, w = img.shape[:2]
        if app.cal.get('bcam_size') and list(app.cal['bcam_size']) != [w, h] and not warned:
            print('WARNING: the camera gives %d x %d, calib was made at %d x %d: run calib again' % (w, h, *app.cal['bcam_size']))
            warned = True
        cv2.imshow('boom camera (type commands in the terminal)', cv2.resize(img, (960, 960 * h // w)))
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


def replay(folder, save=True):
    """calib again from saved raw photos (laptop/out/calib/y###_raw.jpg), no board: same maths as `calib`"""
    import glob, re
    files = sorted(glob.glob(os.path.join(folder, '*y[0-9][0-9][0-9]_raw.jpg')))
    if not files:
        print('no y###_raw.jpg photos in', folder); return None
    app = BoomApp(None, None)
    if not save:
        app.cal_save = False
    first = cv2.imread(files[0])
    app.photo_size = first.shape[:2]
    shots = [Photo(cv2.imread(f), float(re.findall(r'y(\d+)_raw', os.path.basename(f))[0]), app) for f in files]
    app.calib_from(shots, app.cal.get('bcam_x', 0.0))
    return app


# ---------------------------------------------------------------- self-test on a real photo (no board)
def self_test():
    ok = True
    def check(name, cond):
        nonlocal ok
        ok &= bool(cond)
        print('  %-66s %s' % (name, 'ok' if cond else 'FAILED'))
    img = cv2.imread(os.path.join(HERE, 'test_data', 'boom_photo_1.jpg'))
    check('test photo loads', img is not None)
    if img is None:
        print('boom_cam self-test: FAIL'); return False
    det = Vision().det
    pts = G.find_dots(img)
    Hm, seed = G.mark_guess(img, det)
    check('mark 27 found (%s)' % (seed,), Hm is not None and seed == F.MARKS[27])
    known = G.index_dots(pts, Hm, seed)
    names = sorted(F.cell_name(c) for c in known)
    want = {'А0', 'А1', 'А2', 'Б0', 'Б1', 'Б2', 'В0', 'В1', 'В2', 'Г1', 'Г2', 'Д2', 'Е0', 'Е1'}   # seen by eye (others under wires)
    check('dots matched to the right cells (%d of %d)' % (len(want & set(names)), len(want)), set(names) == want)
    cells = sorted(known)
    f = np.float64([F.cell_centre(*c) for c in cells]); px = np.float64([known[c] for c in cells])
    def worst(p):
        H, _ = cv2.findHomography(p, f)
        return np.hypot(*(apply(H, p) - f).T).max()
    raw = worst(px)
    rms, K, dist = G.lens_fit([(f, px)], img.shape[1::-1])
    und = worst(G.undistort_pts(px, K, dist))
    check('lens correction: worst dot %.2f mm -> %.2f mm (< 0.6)' % (raw, und), und < 0.6 and und < raw)
    # three real calib photos (2 Dec): Y 70 and 220 have a mark, Y 130 must be matched from them without a slip
    lines = []
    app = BoomApp(None, None, cal=dict(M.DEFAULTS), log=lines.append)
    app.cal_save = False
    app.photo_size = img.shape[:2]
    import glob, re
    files = sorted(glob.glob(os.path.join(HERE, 'test_data', 'sweep_y*_raw.jpg')))
    shots = [Photo(cv2.imread(f), float(re.findall(r'y(\d+)_raw', f)[0]), app) for f in files]
    app.calib_from(shots, 0.0)
    mid = [s for s in shots if s.ay == 130.0][0]
    check('sweep: the photo between the marks matched (%d dots, %s..%s)' % (len(mid.known), min(F.cell_name(c) for c in mid.known),
          max(F.cell_name(c) for c in mid.known)), len(mid.known) >= 15 and {2, 3, 4} <= {c[0] for c in mid.known} <= {1, 2, 3, 4, 5})
    err = max(float(l.split()[4]) for l in lines if l.split() and l.split()[0].isdigit())
    check('sweep: every photo fits the straight-line camera model within 1 mm (%.2f)' % err, err < 1.0)
    check('sweep: wrist mask hides 3..25 %% of the picture (%.0f)' % (100 * (1 - app.mask.mean())), 0.03 < 1 - app.mask.mean() < 0.25)
    # settle: the real photo shaken by a dying 6 px wobble at 30 frames/s (+ sensor noise) must be called still
    # once the wobble is under ~1 px, and never while it is bigger
    rng = np.random.default_rng(1)
    def shaken(k):
        s = 6.0 * math.exp(-k / 4.0) * math.cos(k * 1.9)
        M_ = np.float32([[1, 0, s], [0, 1, 0.5 * s]])
        im = cv2.warpAffine(img, M_, img.shape[1::-1], borderMode=cv2.BORDER_REPLICATE)
        return k / 30.0, small_grey(np.clip(im + rng.normal(0, 3, im.shape), 0, 255).astype(np.uint8))
    t = wait_still(shaken(k) for k in range(45))
    wob = [6.0 * math.exp(-k / 4.0) for k in range(45)]
    k_still = round(t * 30) if t is not None else -1
    check('settle: still at frame %d (wobble there %.1f px, started 6)' % (k_still, wob[k_still] if t else -1),
          t is not None and wob[k_still - 2] < 2.5 and k_still >= 4)
    A, emax, _ = fit_affine([(0, 0), (10, 0), (0, 10), (10, 10)], [(5, 5), (5, 15), (-5, 5), (-5, 15)])
    check('affine fit (a 90 deg turn exactly)', emax < 1e-9)
    # Egor's real scan, 4 Dec: black E0 and E8, white V3, teal green A6 (the green was read twice, black / white missed)
    import vision as VN
    vv = VN.Vision(); x0, y0, x1, y1 = F.VIEW; s = VN.PX_MM
    vv.H = np.linalg.inv(np.array([[s, 0, -x0 * s], [0, -s, y1 * s], [0, 0, 1]]))
    got = sorted((c, cell) for c, X, Y, cell in vv.checkers(cv2.imread(os.path.join(HERE, 'test_data', 'mosaic_bw_4dec.png'))))
    want = sorted([('black', F.parse_cell('Е0')), ('black', F.parse_cell('Е8')), ('white', F.parse_cell('В3')), ('green', F.parse_cell('А6'))])
    check('real scan: black E0 E8, white V3, green A6, nothing else (%s)' % ' '.join('%s %s' % (c, F.cell_name(k, latin=True)) for c, k in got),
          got == want)
    print('boom_cam self-test:', 'PASS' if ok else 'FAIL')
    return ok


if __name__ == '__main__':
    if '--test' in sys.argv:
        sys.exit(0 if self_test() else 1)
    if '--replay' in sys.argv:            # calib again from the saved photos: --replay [folder] [--nosave]
        rest = [a for a in sys.argv[1:] if not a.startswith('-')]
        replay(rest[0] if rest else os.path.join(OUT, 'calib'), save='--nosave' not in sys.argv)
        sys.exit(0)
    main()
