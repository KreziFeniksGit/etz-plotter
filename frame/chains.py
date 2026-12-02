"""
ETZ plotter v2: cable chains (FreeCAD Part script)
=================================================
Two 10 x 15 mm cable chains (inner 10 high x 15 wide, outer 15 x 23, bend radius R18,
total bend height 51 mm: vxb.com data for the generic 10x15 R18 open chain).

  X chain: lies on top of the boom. Fixed end on the boom top (2 M3 drop-in T-nuts),
           lower run rests on the boom, U-bend toward +X, upper run back to the moving
           end on top of the wrist module's chain post.
  Y chain: lies in a printed guide on the plywood (y_chain_guide). Fixed end in the guide
           (2 zip ties), lower run in the guide, U-bend toward +Y, upper run back to the
           moving end on top of the Y carriage (M3 + nut in a slot).

Both chains are built for a given pose: the bend sits where the chain length says it must.
    u_bend = (L - pi R + u_fixed + u_moving) / 2      (moves at half the carriage speed)
"""
import math
import FreeCAD as App
import Part
from wrist_module import box, cyl, slot, zip_pair, fillet_all, cut_all, tidy, bolt, rbox, TOL_MOVE, WALL_MIN

V = App.Vector

# =============================================================================
# 1. CHAIN PARAMETERS (generic 10x15 R18 open chain)
# =============================================================================
CH_W, CH_H = 23.0, 15.0           # outer width, outer height
CH_R = 18.0                       # bend radius at the chain centre line (2R + H = 51 mm total bend height)

# v2.21 (Egor, 2 Dec): PRINTED links instead of the bought chain, same outside (23 x 15) and bend (R18), so the
# boom, chain post, guide and carriage stay as they are. Each link: rear end = narrow cheeks with snap pins, front
# end = wide cheeks with holes; the next link's narrow end snaps in between (the wide cheeks spring open over the
# pins' 45 deg lead). Stops are the bars: bottom bars meet at straight (no sag), top bars meet at the R18 bend angle.
# Cheeks 2.4 thick each with a 0.3 gap where they overlap, so the cable space is 12.8 x 10 (bought: 15 x 10).
# Pitch 22 (not the usual 17.5): the middle of the link, where both cheeks are full, needs room for the stops.
# Ideas from the common printable drag chains (snap pins + stop faces, test print before printing all of them).
LK_P = 22.0                       # pin to pin
CH_P = LK_P
LK_T, LK_G = WALL_MIN, 0.3        # cheek thickness, side gap between overlapping cheeks
Y_OUT = (CH_W / 2 - LK_T, CH_W / 2)                        # 9.1..11.5: wide (front) cheeks
Y_IN = (CH_W / 2 - 2 * LK_T - LK_G, CH_W / 2 - LK_T - LK_G)   # 6.4..8.8: narrow (rear) cheeks
CH_WI, CH_HI = 2 * Y_IN[0], CH_H - 2 * 2.5                 # cable space 12.8 x 10
LK_BAR = 2.5                      # top / bottom bar thickness
LK_RE = CH_H / 2                  # round cheek end around a pin (7.5)
LK_RC = LK_RE + 0.3               # the neighbour keeps this far from a pin
LK_THMAX = math.degrees(2 * math.asin(LK_P / (2 * CH_R)))   # 75.4 deg per joint = R18 bend
LK_A_TOP, LK_A_BOT = 60.0, 240.0  # stop faces on rays from the pin (deg from +x, z up): top bars meet at THMAX, bottom at 0
LK_PIN_D, LK_PIN_E = 5.0, 1.0     # pin diameter, how far it goes into the hole (snap height); 0.5 x 45 deg lead
LK_HOLE_D = LK_PIN_D + 2 * 0.3    # 0.3 radial play
LK_END_L = 25.0                   # end links: pin to free end; 2 M3 at 10 and 20 from the pin
LK_END_FLOOR = 4.5

# =============================================================================
# 2. X CHAIN LAYOUT (world X along the boom, at y = PYC)
# =============================================================================
Z_BOOM_TOP = 172.0
XC_V_LOW = Z_BOOM_TOP + CH_H / 2          # lower run centre (rests on the boom)
XC_FIX_U = 255.0                          # fixed end link pin; its body x 230..255 (corner bracket ends at x 229), M3 at 235 / 245
XC_MOVE_DX = 30.0                         # moving end link pin = PXB + 30; body x PXB+5..+30 on the chain post, M3 at +10 / +20
XC_L = 14 * LK_P                          # 308: chain length between the end-link pins (whole links)
XC_POST_TOP = XC_V_LOW + 2 * CH_R - CH_H / 2   # 208: top of the chain post plate

# =============================================================================
# 3. Y CHAIN LAYOUT (world Y, in the lane x = YC_LANE_X)
# =============================================================================
GUIDE_BOLTS_Y = (250.0, 300.0, 350.0, 405.0)  # Y chain guide through-bolts
YC_LANE_X = 235.5                       # between the Y beam (x <= 215) and the electronics board (x >= 246, y <= 210)
Z_PLY1 = 15.0
Z_CARRIAGE_TOP = 68.0                     # Y carriage top (frame.Z_YC1, checked there)
GUIDE_FLOOR = Z_CARRIAGE_TOP - Z_PLY1 - 2 * CH_R    # 17: raises the lower run so the upper run meets the carriage top
GUIDE_WALL_H = 8.0
YC_V_LOW = Z_PLY1 + GUIDE_FLOOR + CH_H / 2
YC_FIX_U = 241.0                          # fixed end link pin; body y 216..241 (2 zip ties at 220 / 231)
YC_MOVE_DY = 33.0                         # moving end link pin = PYC + 33; body PYC+8..+33, M3 at +13 / +23 (carriage slot)
YC_L = 11 * LK_P                          # 242
GUIDE_Y0, GUIDE_Y1 = 213.0, 421.0         # 208 mm: fits the 220 bed

def bend_u(L, u_fix, u_move):
    return (L - math.pi * CH_R + u_fix + u_move) / 2

# =============================================================================
# 4. CHAIN SOLIDS
# =============================================================================
def _path_point(s, u_fix, u_b, v_low):
    """Point and tangent angle at arc length s from the fixed end (lower run first)."""
    L1 = u_b - u_fix
    La = math.pi * CH_R
    if s <= L1:
        return u_fix + s, v_low, 0.0
    if s <= L1 + La:
        phi = -math.pi / 2 + (s - L1) / CH_R
        return u_b + CH_R * math.cos(phi), v_low + CH_R + CH_R * math.sin(phi), phi + math.pi / 2
    return u_b - (s - L1 - La), v_low + 2 * CH_R, math.pi

# ---- the printed link, local frame: x along the chain (rear pin at x 0, front pin at x LK_P), y across, z up
# (bottom bar on the bed, z -7.5). Nose-up bending (toward the bend centre) = rotation by -angle about +y.
def _prism_xz(pts, y0, y1):
    w = Part.makePolygon([V(x, y0, z) for x, z in pts] + [V(pts[0][0], y0, pts[0][1])])
    return Part.Face(w).extrude(V(0, y1 - y0, 0))

def _both(fn, ya, yb):
    return fn(ya, yb).fuse(fn(-yb, -ya))

def _cyl_y(x, r, y0, y1):
    return cyl((x, y0, 0.0), r, y1 - y0, 'y')

def _pin_clear(x, y0, y1):
    """Keep-out around a neighbour's pin end: r LK_RC, squared off near the top and bottom faces so the cheek has
    no knife edge where the circle meets the bed (DFM)."""
    h, zc = CH_H / 2, CH_H / 2 - 2.0
    dx = math.sqrt(LK_RC ** 2 - zc ** 2)
    return _cyl_y(x, LK_RC, y0 - 1, y1 + 1).fuse([box(x - dx, y0 - 1, zc, x + dx, y1 + 1, h + 1),
                                                    box(x - dx, y0 - 1, -h - 1, x + dx, y1 + 1, -zc)])

def _inner(y0, y1):
    """Narrow cheek profile: round rear end on the rear pin, cut clear of the next link's pin."""
    P, h = LK_P, CH_H / 2
    c = LK_RE * math.sqrt(0.5)
    s = _cyl_y(0.0, LK_RE, y0, y1).fuse([box(0, y0, -h, P, y1, h), _prism_xz([(0, 0), (-c, -c), (-c + (h - c), -h), (0, -h)], y0, y1)])
    return s.cut(_pin_clear(P, y0, y1))

def _outer(y0, y1):
    """Wide cheek profile: round front end on the front pin, cut clear of the previous link's pin."""
    P, h = LK_P, CH_H / 2
    c = LK_RE * math.sqrt(0.5)
    s = _cyl_y(P, LK_RE, y0, y1).fuse([box(0, y0, -h, P, y1, h), _prism_xz([(P, 0), (P + c, -c), (P + c - (h - c), -h), (P, -h)], y0, y1)])
    return s.cut(_pin_clear(0.0, y0, y1))

def _profile(fn):
    """The 2D side profile (x-z face at y 0) of a cheek."""
    s = fn(0.0, 1.0).removeSplitter()
    f = [f for f in s.Faces if abs(f.normalAt(0, 0).y) > 0.99 and abs(f.CenterOfMass.y) < 1e-6]
    f = f[0].fuse(f[1:]).removeSplitter() if len(f) > 1 else f[0]
    return f.Faces[0] if len(f.Faces) == 1 else f

def _band(face, y0, y1):
    """Extrude a 2D x-z face (or a fused group of them) over y0..y1."""
    out = []
    for f in face.Faces:
        g = f.copy()
        g.translate(V(0, y0, 0))
        out.append(g.extrude(V(0, y1 - y0, 0)))
    return out[0] if len(out) == 1 else out[0].fuse(out[1:])

_SWEEP = {}
def _sweep2d(prof, which):
    """2D area a neighbour's cheek profile passes through over the bend range (-3 .. THMAX+3 deg, 1.5 deg steps):
    'next' turns nose-up about the front pin, 'prev' about the rear pin. Done in 2D (rotation is about y, so each
    cheek stays a prism): minutes faster than a 3D sweep."""
    key = (prof, which)
    if key not in _SWEEP:
        f0 = _profile(_inner if prof == 'in' else _outer)
        piv, dx, sgn = (LK_P, LK_P, -1) if which == 'next' else (0.0, -LK_P, 1)
        poses, a = [], -3.0
        while a <= LK_THMAX + 3.01:
            c = f0.copy()
            c.translate(V(dx, 0, 0))
            c.rotate(V(piv, 0, 0), V(0, 1, 0), sgn * a)
            poses.append(c)
            a += 1.5
        _SWEEP[key] = poses[0].multiFuse(poses[1:]).removeSplitter()
    return _SWEEP[key]

def _neighbour_sweep(which):
    """3D space the next / previous link's cheeks pass through. Inner cheeks are taken 0.3 wider inward, so bars
    that reach between them get 0.3 side play."""
    si, so = _sweep2d('in', which), _sweep2d('out', which)
    return _band(si, Y_IN[0] - 0.3, Y_IN[1]).fuse([_band(si, -Y_IN[1], -Y_IN[0] + 0.3), _band(so, *Y_OUT), _band(so, -Y_OUT[1], -Y_OUT[0])])

def _bars(bottom_chamfer=False):
    """Top and bottom bars. 45 deg fillets under the top bar (bridge 8.4 mm, rule < 10, instead of 12.8); where a
    neighbour's cheek passes they are trimmed 0.3 inside it (small free 45 deg tip there). bottom_chamfer: the same
    under the bottom bar (moving end link, printed upside down)."""
    P, h, t = LK_P, CH_H / 2, LK_BAR
    yb = Y_IN[0] + 0.5                         # into the cheeks; trimmed where a neighbour passes
    ta, tb = math.tan(math.radians(LK_A_TOP)), math.tan(math.radians(LK_A_TOP + LK_THMAX))
    tc = math.tan(math.radians(LK_A_BOT))
    top = _prism_xz([((h - t) / ta, h - t), (P + (h - t) / tb, h - t), (P + h / tb, h), (h / ta, h)], -yb, yb)
    bot = _prism_xz([(-h / tc, -h), (P - h / tc, -h), (P - (h - t) / tc, -(h - t)), (-(h - t) / tc, -(h - t))], -yb, yb)
    ch = 2.2
    def tri(s, zb, zt):                        # 45 deg triangle against the inner cheek, from the bar face zb toward zt
        return Part.Face(Part.makePolygon([V(-8, s * Y_IN[0], zb), V(-8, s * (Y_IN[0] - ch), zb), V(-8, s * Y_IN[0], zt),
                                           V(-8, s * Y_IN[0], zb)])).extrude(V(P + 16, 0, 0))
    z0 = h - t - ch - 0.1                      # 0.1 steeper than 45 deg: clearly inside the overhang rule
    lim = _prism_xz([(z0 / ta, z0), (P + z0 / tb, z0), (P + h / tb, h), (h / ta, h)], -yb, yb)
    top = top.fuse(tri(1, h - t, z0).fuse(tri(-1, h - t, z0)).common(lim))
    if bottom_chamfer:
        lim = _prism_xz([(-h / tc, -h), (P - h / tc, -h), (P - z0 / tc, -z0), (-z0 / tc, -z0)], -yb, yb)
        bot = bot.fuse(tri(1, -(h - t), -z0).fuse(tri(-1, -(h - t), -z0)).common(lim))
    return top.fuse(bot)

def _cheeks():
    """Both cheek layers plus the 0.3 gap between them filled where both cheeks are whole (joins the wide cheeks to
    the rest of the link; no neighbour runs in the gap band)."""
    gap = _profile(_inner).common(_profile(_outer))
    for w in ('next', 'prev'):
        gap = gap.cut(_sweep2d('in', w)).cut(_sweep2d('out', w))
    return _both(_inner, *Y_IN).fuse([_both(_outer, *Y_OUT), _band(gap, Y_IN[1] - 0.01, Y_OUT[0] + 0.01),
                                       _band(gap, -Y_OUT[0] - 0.01, -Y_IN[1] + 0.01)])

def _pins_holes(s, rear=True, front=True):
    P = LK_P
    if rear:                                   # snap pins on the narrow cheeks, 45 deg lead
        y0, y1 = Y_IN[1] - 0.01, Y_OUT[0] + 0.2
        r = LK_PIN_D / 2
        lead = LK_PIN_E - 0.2
        for sg in (1, -1):
            pin = _cyl_y(0.0, r, y0, y1) if sg > 0 else _cyl_y(0.0, r, -y1, -y0)
            cone = Part.makeCone(r, r - lead, lead, V(0, sg * y1, 0), V(0, sg, 0))
            s = s.fuse(pin.fuse(cone))
    if front:
        s = s.cut(_cyl_y(P, LK_HOLE_D / 2, -CH_W, CH_W))
    return s

_LINK = {}
def link_solid():
    """One printed chain link (local frame, see above)."""
    if 'link' not in _LINK:
        s = _cheeks().fuse(_bars())
        s = s.cut(_neighbour_sweep('next')).cut(_neighbour_sweep('prev'))
        _LINK['link'] = tidy(_pins_holes(s))
    return _LINK['link']

def end_fixed_solid():
    """Fixed-end link (before link 1): the link's wide front around the pin at x 0, a 25 mm body back to x -25
    with a 4.5 mm floor (bottom) and 2 M3 holes at x -10 / -20 (heads inside). Open top: cables go in from above."""
    if 'fixed' not in _LINK:
        P, h = LK_P, CH_H / 2
        front = _cheeks().fuse(_bars())
        front.translate(V(-P, 0, 0))
        front = front.common(box(-9.5, -CH_W, -CH_H, CH_W, CH_W, CH_H))
        body = box(-LK_END_L, -CH_W / 2, -h, -9.0, CH_W / 2, h).cut(box(-LK_END_L - 1, -Y_IN[0], -h + LK_END_FLOOR, -8.0, Y_IN[0], h + 1))
        # floor runs forward to the bottom stop ray (the next link's bottom bar never comes past it): solid wall
        # in front of the M3 hole
        zf, tc = -h + LK_END_FLOOR, math.tan(math.radians(LK_A_BOT))
        ext = _prism_xz([(-9.5, -h), (-h / tc, -h), (zf / tc, zf), (-9.5, zf)], -Y_IN[0], Y_IN[0])
        s = front.fuse([body, ext])
        nxt = _neighbour_sweep('next').copy()
        nxt.translate(V(-P, 0, 0))
        s = s.cut(nxt)
        s.translate(V(P, 0, 0))
        s = _pins_holes(s, rear=False)
        s.translate(V(-P, 0, 0))
        s = s.cut([cyl((x, 0, -h - 1), bolt(3) / 2, LK_END_FLOOR + 2) for x in (-10.0, -20.0)])
        _LINK['fixed'] = tidy(s)
    return _LINK['fixed']

def end_moving_solid():
    """Moving-end link (after the last link; sits on the upper run, so upside down): the link's narrow rear with
    the pins at x 0, a body to x +25, floor on the local TOP (it lies on the chain post / carriage), M3 at x 10 / 20."""
    if 'moving' not in _LINK:
        h = CH_H / 2
        rear = _cheeks().fuse(_bars(bottom_chamfer=True))
        rear = rear.common(box(-CH_W, -CH_W, -CH_H, 9.5, CH_W, CH_H))
        body = box(9.0, -CH_W / 2, -h, LK_END_L, CH_W / 2, h).cut(box(8, -Y_IN[0], -h - 1, LK_END_L + 1, Y_IN[0], h - LK_END_FLOOR))
        zf, ta = h - LK_END_FLOOR, math.tan(math.radians(LK_A_TOP))
        ext = _prism_xz([(zf / ta, zf), (9.5, zf), (9.5, h), (h / ta, h)], -Y_IN[0], Y_IN[0])   # floor back to the top stop ray
        s = rear.fuse([body, ext])
        s = s.cut(_neighbour_sweep('prev'))
        # prints turned over: the swept cut leaves small sloped faces under the narrow cheek tops near the pin;
        # take 1 mm flat off there instead
        s = s.cut([box(-8.0, sg * 6.0 if sg > 0 else -9.0, h - 1.0, 7.5, 9.0 if sg > 0 else -6.0, h + 1) for sg in (1, -1)])
        s = _pins_holes(s, front=False)
        s = s.cut([cyl((x, 0, h - LK_END_FLOOR - 1), bolt(3) / 2, LK_END_FLOOR + 2) for x in (10.0, 20.0)])
        _LINK['moving'] = tidy(s)
    return _LINK['moving']

def printed_chain_parts():
    """name -> (solid in print orientation, quantity). The moving end prints floor down (turned over)."""
    me = end_moving_solid().copy()
    me.rotate(V(0, 0, 0), V(1, 0, 0), 180)
    n = int(round(XC_L / LK_P)) + int(round(YC_L / LK_P))
    return {'chain_link': (link_solid(), n + 3), 'chain_end_fixed': (end_fixed_solid(), 2), 'chain_end_moving': (me, 2)}

def chain_solid(L, u_fix, u_move, v_low, end_links=True):
    """All links of one chain in the local (u, w, v) frame = (x, y, z). Returns (compound, u_bend).
    Pins sit on the path every LK_P; each link lies on the chord between its two pins."""
    u_b = bend_u(L, u_fix, u_move)
    if u_b < u_move - 1e-6:
        raise ValueError('chain too short: bend %.1f behind the moving end %.1f' % (u_b, u_move))
    n = int(round(L / LK_P))
    links = []
    base = link_solid()
    for i in range(n):
        u0, v0, _ = _path_point(i * LK_P, u_fix, u_b, v_low)
        u1, v1, _ = _path_point((i + 1) * LK_P, u_fix, u_b, v_low)
        lk = base.copy()
        lk.rotate(V(0, 0, 0), V(0, 1, 0), -math.degrees(math.atan2(v1 - v0, u1 - u0)))
        lk.translate(V(u0, 0, v0))
        links.append(lk)
    if end_links:
        fe = end_fixed_solid().copy()
        fe.translate(V(u_fix, 0, v_low))
        me = end_moving_solid().copy()
        me.rotate(V(0, 0, 0), V(0, 1, 0), 180)
        me.translate(V(u_move, 0, v_low + 2 * CH_R))
        links += [fe, me]
    return Part.makeCompound(links), u_b

def x_chain(PYC, PXB):
    u_move = PXB + XC_MOVE_DX
    c, u_b = chain_solid(XC_L, XC_FIX_U, u_move, XC_V_LOW)
    c.translate(V(0, PYC, 0))
    return c, u_b

def y_chain(PYC):
    u_move = PYC + YC_MOVE_DY
    c, u_b = chain_solid(YC_L, YC_FIX_U, u_move, YC_V_LOW)
    # local x -> world +y, local y -> world -x: rotate +90 deg about z, then move to the lane
    c.rotate(V(0, 0, 0), V(0, 0, 1), 90)
    c.translate(V(YC_LANE_X, 0, 0))
    return c, u_b

# =============================================================================
# 5. PRINTED PART: Y CHAIN GUIDE (on the plywood)
# =============================================================================
def y_chain_guide():
    """U-channel under the lower run of the Y chain. The 7 mm floor lifts the chain so the
    upper run meets the carriage top. Fixed end held by two zip ties; four M3 through-bolts
    in counterbores (heads below the floor top, nuts under the plywood). Prints floor down."""
    xc = YC_LANE_X
    half_in = CH_W / 2 + TOL_MOVE + 0.1         # 0.5 mm side play
    wall = WALL_MIN + 0.6
    x0, x1 = xc - half_in - wall, xc + half_in + wall
    z0, zf, zt = Z_PLY1, Z_PLY1 + GUIDE_FLOOR, Z_PLY1 + GUIDE_FLOOR + GUIDE_WALL_H
    ear = 4.0                                    # thicker walls at the fixed end carry the zip-tie slots
    body = box(x0, GUIDE_Y0, z0, x1, GUIDE_Y1, zt).fuse(box(x0 - ear, GUIDE_Y0, z0, x1 + ear, GUIDE_Y0 + 25.0, zt))
    body = fillet_all(tidy(body))
    # channel with a round inside edge along the floor (no sharp corner)
    chan = rbox(xc - half_in, GUIDE_Y0 - 1, zf, xc + half_in, GUIDE_Y1 + 1, zt + 1, 1.0, 'y')
    body = body.cut(chan)
    # lightening pockets from below (open to the bed): 9 mm wide roofs bridge, 3 mm skin under the chain
    cut = []
    pk_h = GUIDE_FLOOR - 3.0
    for xs in (xc - 6.0, xc + 6.0):
        for ya, yb in ((258.0, 292.0), (308.0, 342.0), (358.0, 397.0)):
            t = box(xs - 4.5, ya, z0 - 1, xs + 4.5, yb, z0 + pk_h)
            t = t.makeFillet(1.0, [e for e in t.Edges if e.BoundBox.ZMin > z0 - 0.5 or e.BoundBox.ZLength > 1])
            cut.append(t)
    for y in GUIDE_BOLTS_Y:                          # M3x25 button bolts (head 1.65), seat 2.5 mm down, nut under the plywood
        cut.append(cyl((xc, y, z0 - 1), bolt(3) / 2, GUIDE_FLOOR + 2))
        cut.append(cyl((xc, y, zf - 2.5), (7.0 + 2 * TOL_MOVE) / 2, 4.0))      # button head 1.65 mm: top 0.85 under the floor
    for y in (220.0, 231.0):                         # zip ties around the fixed end link: down a wall, under the floor, up the other wall
        for s in (-1, 1):
            xs = xc + s * (half_in + (wall + ear) / 2)
            cut.append(slot((xs, y - (3.0 - 1.8) / 2 - 0.3, z0 - 1), (xs, y + (3.0 - 1.8) / 2 + 0.3, z0 - 1), 0.9 + 0.2, GUIDE_FLOOR + GUIDE_WALL_H + 2))
        cut.append(cyl((x0 - ear - 1, y, z0), 1.4, x1 - x0 + 2 * ear + 2, 'x'))     # half-round groove under the floor
    return cut_all(body, cut)
