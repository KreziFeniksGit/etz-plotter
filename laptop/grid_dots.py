"""
The printed field's centre dots as a calibration target: every field cell (columns 0..8, rows А..Е) has a black dot
6 mm across at its centre, on an exact 28 mm grid. Found in a photo they give lens distortion, where the camera
looks and how the sheet lies - no chessboard needed. Own code on OpenCV primitives (threshold, contours, homography).
  find_dots(img)                      -> Nx2 dot centres (px)
  index_dots(pts, guess, seed)        -> {(n, k): px} dots matched to their cells, grown out from a seed
  mark_guess(img, det)                -> field -> px guess from an ArUco field mark in view (or None)
"""
import numpy as np
import cv2
import field as F

FILL_MIN = 0.78          # contour area / enclosing circle area: a disc ~0.9+, a square (ArUco cell) 0.64
ROUND_MIN = 0.80         # 4 pi A / P^2: a disc ~0.85..0.9, a square 0.785
DOT_CELLS = [(n, k) for k in range(1, F.ROWS + 1) for n in range(F.COLS)]


def find_dots(img):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    h, w = g.shape
    blk = max(31, (min(h, w) // 8) | 1)
    bw = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, blk, 25)
    # dark AND not coloured (blue wires, a dark blue checker): low saturation only
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV) if img.ndim == 3 else None
    if hsv is not None:
        coloured = (hsv[..., 1] > 110) & (hsv[..., 2] > 70)     # (saturation means nothing in near-black pixels)
        bw[coloured] = 0
    bw = cv2.morphologyEx(bw, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    cs, _ = cv2.findContours(bw, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    cand = []
    for c in cs:
        a = cv2.contourArea(c)
        if a < 30 or a > h * w / 300:
            continue
        (x, y), r = cv2.minEnclosingCircle(c)
        p = cv2.arcLength(c, True)
        if a / (np.pi * r * r) < FILL_MIN or 4 * np.pi * a / (p * p) < ROUND_MIN:
            continue
        m = cv2.moments(c)
        cand.append((m['m10'] / m['m00'], m['m01'] / m['m00'], a))
    if not cand:
        return np.zeros((0, 2))
    a = np.array(cand)
    med = np.median(a[:, 2])
    keep = (a[:, 2] > 0.35 * med) & (a[:, 2] < 2.8 * med)      # all dots are the same size (perspective aside)
    return a[keep, :2]


def mark_guess(img, det, fix=None):
    """(field mm -> px homography, field point of the first mark) from the ArUco field marks in view (each gives
    4 corners), or (None, None). fix: function applied to the corner pixels (lens correction)."""
    corners, ids, _ = det.detectMarkers(img)
    src, dst, seed = [], [], None
    if ids is not None:
        for c, i in zip(corners, ids.flatten()):
            if int(i) in F.MARK_IDS:
                src.extend(F.mark_corners_field(int(i)))
                dst.extend(fix(c.reshape(4, 2)) if fix else c.reshape(4, 2))
                seed = seed or F.MARKS[int(i)]
    if not src:
        return None, None
    Hm, _ = cv2.findHomography(np.float32(src), np.float32(dst))
    return Hm, seed


def _apply(H, pts):
    p = cv2.perspectiveTransform(np.array(pts, np.float64).reshape(-1, 1, 2), H)
    return p.reshape(-1, 2)


def similarity(src, dst, mirror=False):
    """3x3 turn + scale + shift (+ mirror), least squares, src -> dst (works for points in one line too);
    None if degenerate. mirror: the picture shows the sheet mirrored (take it from a guess: det < 0)."""
    s = src[:, 0] + 1j * src[:, 1]; d = dst[:, 0] + 1j * dst[:, 1]
    if mirror:
        s = np.conj(s)
    sc, dc = s - s.mean(), d - d.mean()
    den = (np.abs(sc) ** 2).sum()
    if den < 1e-9:
        return None
    a = (np.conj(sc) * dc).sum() / den
    t = d.mean() - a * s.mean()
    H = np.array([[a.real, -a.imag, t.real], [a.imag, a.real, t.imag], [0, 0, 1]])
    return H @ np.diag([1.0, -1.0, 1.0]) if mirror else H


def index_dots(pts, guess, seed, tol=0.33):
    """Match dots to cells. guess: 3x3 homography field mm -> px (rough: an ArUco mark, or the camera model);
    seed: field point (mm) where the guess is good. Dots within 1.6 cells of the seed are matched by the guess; then
    the match grows one cell at a time, each new cell predicted from a homography of its matched neighbours (so lens
    distortion far from the seed does not break it). Returns {(n, k): (u, v)}."""
    if len(pts) == 0:
        return {}
    pts = np.asarray(pts, float)
    used = np.zeros(len(pts), bool)
    known = {}

    def take(cell, pred, rad):
        d = np.hypot(*(pts - pred).T)
        d[used] = np.inf
        i = int(np.argmin(d))
        if d[i] <= rad:
            used[i] = True; known[cell] = pts[i]
            return True
        return False

    p0, px_, py_ = _apply(guess, [seed, (seed[0] + F.CELL, seed[1]), (seed[0], seed[1] + F.CELL)])
    step = np.linalg.norm(px_ - p0)
    ex, ey = px_ - p0, py_ - p0
    mirror = ex[0] * ey[1] - ex[1] * ey[0] < 0            # the picture shows the sheet mirrored
    near = sorted(DOT_CELLS, key=lambda c: np.hypot(*np.subtract(F.cell_centre(*c), seed)))
    for c in near:
        if np.hypot(*np.subtract(F.cell_centre(*c), seed)) > 1.6 * F.CELL:
            break
        take(c, _apply(guess, [F.cell_centre(*c)])[0], tol * step)
    grew = True
    while grew:
        grew = False
        for c in DOT_CELLS:
            # next to a matched cell, or one cell beyond (a dot hidden by a checker or a wire must not stop the growth)
            if c in known or not any(max(abs(q[0] - c[0]), abs(q[1] - c[1])) <= 2 for q in known):
                continue
            nb = sorted(known, key=lambda q: (q[0] - c[0]) ** 2 + (q[1] - c[1]) ** 2)[:9]
            src = np.float64([F.cell_centre(*q) for q in nb]); dst = np.float64([known[q] for q in nb])
            sv = np.linalg.svd(src - src.mean(axis=0), compute_uv=False)
            spread = len(nb) >= 6 and sv[1] > 0.45 * sv[0]          # spread in both directions, not a line + 1
            Hl = None
            if len(nb) >= 5 and spread:
                Hl, _ = cv2.findHomography(src, dst)
            elif len(nb) >= 2:                       # few or in one line: turn + scale + shift from them
                Hl = similarity(src, dst, mirror)
            if Hl is None:                           # one neighbour: the guess, moved onto it
                off = (dst - _apply(guess, src)).mean(axis=0)
                pred = _apply(guess, [F.cell_centre(*c)])[0] + off
                st = step
            else:
                pred = _apply(Hl, [F.cell_centre(*c)])[0]
                st = np.linalg.norm(pred - _apply(Hl, [np.add(F.cell_centre(*c), (F.CELL, 0))])[0])
            if take(c, pred, tol * st):
                grew = True
    return known


HFOV_GUESS = 72.0        # deg, only sets the focal length the distortion is expressed in (any sensible value works)

def lens_fit(views, size):
    """views: [(field mm Nx2, px Nx2)], size (w, h). Fits only the radial distortion k1, k2 (focal length from
    HFOV_GUESS and the centre fixed): from one camera height the focal length cannot be told apart from the distance,
    and the plane -> picture homography absorbs it anyway. Returns (rms px, K, dist)."""
    w, h = size
    f = w / 2 / np.tan(np.radians(HFOV_GUESS / 2))
    K = np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1]], np.float64)
    obj = [np.hstack([o, np.zeros((len(o), 1))]).astype(np.float32) for o, p in views]
    img = [p.astype(np.float32).reshape(-1, 1, 2) for o, p in views]
    flags = (cv2.CALIB_USE_INTRINSIC_GUESS | cv2.CALIB_FIX_FOCAL_LENGTH | cv2.CALIB_FIX_PRINCIPAL_POINT |
             cv2.CALIB_ZERO_TANGENT_DIST | cv2.CALIB_FIX_K3 | cv2.CALIB_FIX_ASPECT_RATIO)
    rms, K, dist, _, _ = cv2.calibrateCamera(obj, img, (w, h), K, np.zeros(5), flags=flags)
    return rms, K, dist

DIST_GUESS = (-0.27, 0.11)  # k1, k2 of the DF-1901A at HFOV_GUESS, measured by boom_cam calib (2 Dec, two runs)

def default_lens(size):
    """K, dist before any calib: good enough to match the dots, calib then measures the real ones"""
    w, h = size
    f = w / 2 / np.tan(np.radians(HFOV_GUESS / 2))
    return (np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1]], np.float64),
            np.array([DIST_GUESS[0], DIST_GUESS[1], 0, 0, 0], np.float64))

def undistort_pts(pts, K, dist):
    if len(pts) == 0:
        return np.zeros((0, 2))
    return cv2.undistortPoints(np.float64(pts).reshape(-1, 1, 2), K, dist, P=K).reshape(-1, 2)


def draw(img, pts, known=None):
    out = img.copy()
    for u, v in pts:
        cv2.circle(out, (int(u), int(v)), 10, (0, 200, 255), 2)
    for (n, k), (u, v) in (known or {}).items():
        cv2.putText(out, '%s%d' % (F.ROW_LAT[k - 1], n), (int(u) + 8, int(v) - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
    return out
