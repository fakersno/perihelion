"""Alabaster's designed shape, before erosion: a tableland cut by a great canyon, a salt pan and a lace of ring atolls.

The third kind of world in Perihelion, with the same rendering as the rest (same scans, same planet
material, ocean, cloud, sky, grass and stone rules) but none of Dawnhollow's motifs — no polar ice
cap, no volcanic cone, no black-sand lava field, no columnar basalt coast. Instead:

  * The Slab — a high tableland of layered pale rock (~300 m), three overlapping lobes with a cliff
    rim of strata and a rolling dry steppe on top, cut by gullies.
  * The Scar — a canyon ~3.7 km long and up to ~350 m deep crossing the whole Slab, wandering on
    its way, with a river on its floor draining to the sea at one end and six hanging side canyons
    joining it obliquely from both walls.
  * The Pan — a flat salt pan on the Slab's low shore: pale, dry, its outline bitten uneven, with a
    shallow brine pool just below the datum at its centre.
  * The Lace — seven breached ring atolls on a broad shallow bank on the far side of the world:
    porous rings of pale sand and sparse scrub round shallow lagoons, every one different in size
    and in where the tide opened it.
  * The Keel, The Ledge (a small mesa island) and a scatter of low cays.

The fields written to disk (bake_alabaster.py) are the same EPHF layout the planet builder imports:
height, flow, young (all zero: no fresh lava), ice (all zero: no glacier) and cover.
"""
import math

import numpy as np
from numba import njit, prange

import noise
from world import angle, bearing, frame, offset, segment, smoothstep, unit

RADIUS_M = 5200.0


def around(c, theta, b):
    ex, ey, ez, nx, ny, nz = frame(c)
    tx = ex * math.cos(b) + nx * math.sin(b)
    ty = ey * math.cos(b) + ny * math.sin(b)
    tz = ez * math.cos(b) + nz * math.sin(b)
    return unit(c[0] * math.cos(theta) + tx * math.sin(theta),
                c[1] * math.cos(theta) + ty * math.sin(theta),
                c[2] * math.cos(theta) + tz * math.sin(theta))


def slerp(a, b, t):
    omega = math.acos(max(-1.0, min(1.0, float(np.dot(a, b)))))
    return unit(*(a * math.sin((1.0 - t) * omega) + b * math.sin(t * omega)) / math.sin(omega))


# ---- Places (unit directions). -------------------------------------------------------------
SLAB = unit(0.86, 0.12, 0.32)                # centre of the tableland, The Slab
SCAR_A = around(SLAB, 0.40, 0.0)             # where the canyon's river enters the high valley
SCAR_B = around(SLAB, 0.40, 2.8)             # where The Scar opens into the sea
PAN_BEARING = 4.55                           # on the Slab's low shore (south-west): the salt pan
PAN = around(SLAB, 0.42, PAN_BEARING)
LACE_C = unit(-0.62, 0.55, 0.22)             # centre of the shallow bank with The Lace
ISO_A = unit(0.25, -0.75, -0.60)             # The Keel, a low steppe island in the south
ISO_B = around(ISO_A, 0.21, 1.10)            # a companion islet beside it
LEDGE = unit(-0.30, -0.55, -0.78)            # The Ledge: a small mesa island, the Slab in miniature
ISO_C = unit(-0.15, -0.35, 0.92)             # a low island in the far north

# ---- What a piece of ground is like. -------------------------------------------------------
MOSS, PLAIN, PLATEAU, SAND, REEF, CAY = range(6)
KINDS = 6

# The Scar's floor: a river's gradient, falling from 150 m at the head (A) to below the datum at the mouth (B).
SCAR_DEPTH_HEAD_M = 150.0
SCAR_DEPTH_MOUTH_M = -26.0
BRANCH_RISE_M = 120.0

# The Pan.
PAN_R = 0.112

# The Slab's lobes: centre, angular radius (rad), plateau height (m).
SLAB_LOBES = np.array([
    [*SLAB, 0.370, 300.0],
    [*around(SLAB, 0.215, 3.55), 0.250, 265.0],
    [*around(SLAB, 0.185, 1.35), 0.220, 250.0],
])

# Islands smaller than the Slab: centre, angular radius (rad), interior height (m), kind.
ISLANDS = np.array([
    [*ISO_A, 0.135, 95.0, MOSS],
    [*ISO_B, 0.070, 52.0, PLAIN],
    [*LEDGE, 0.095, 185.0, PLATEAU],
    [*ISO_C, 0.080, 62.0, PLAIN],
    [*around(ISO_C, 0.15, 2.4), 0.048, 36.0, MOSS],
    [*around(LACE_C, 0.50, 0.75), 0.032, 10.0, CAY],
    [*around(LACE_C, 0.50, 2.05), 0.028, 8.0, CAY],
    [*around(LACE_C, 0.50, 3.25), 0.036, 12.0, PLAIN],
    [*around(LACE_C, 0.50, 4.55), 0.025, 7.0, CAY],
    [*around(LACE_C, 0.50, 5.55), 0.030, 9.0, CAY],
    [*around(SLAB, 0.50, 0.7), 0.030, 10.0, CAY],
    [*around(SLAB, 0.50, 1.9), 0.026, 8.0, CAY],
    [*around(SLAB, 0.50, 3.15), 0.034, 12.0, PLAIN],
    [*around(SLAB, 0.50, 5.45), 0.024, 7.0, CAY],
    [*around(ISO_A, 0.46, 0.4), 0.030, 9.0, CAY],
    [*around(LACE_C, 0.78, 1.5), 0.034, 11.0, PLAIN],
])

# Shallow banks (centre, angular reach, weight).
BANKS = np.array([
    [*SLAB, 0.620, 1.0],
    [*LACE_C, 0.680, 1.0],
    [*ISO_A, 0.500, 0.85],
    [*LEDGE, 0.340, 0.75],
    [*ISO_C, 0.340, 0.72],
])

# The Lace: ring atolls. centre x,y,z | ring radius m | rim half-width m | crest height m |
# gap 1 bearing, sigma rad | gap 2 bearing, sigma rad.  (sigma 0 = no gap)
ATOLLS = np.array([
    [*LACE_C, 700.0, 160.0, 15.0, 1.15, 0.085, 0.0, 0.0],
    [*around(LACE_C, 0.34, 0.45), 430.0, 110.0, 13.0, 2.70, 0.105, 0.0, 0.0],
    [*around(LACE_C, 0.29, 1.68), 540.0, 115.0, 14.0, 0.55, 0.075, 4.10, 0.095],
    [*around(LACE_C, 0.33, 2.75), 390.0, 100.0, 12.0, 5.25, 0.110, 0.0, 0.0],
    [*around(LACE_C, 0.30, 3.85), 310.0, 88.0, 11.0, 1.95, 0.100, 0.0, 0.0],
    [*around(LACE_C, 0.38, 5.00), 255.0, 74.0, 10.0, 0.30, 0.115, 3.55, 0.085],
    [*around(LACE_C, 0.40, 5.95), 205.0, 64.0, 9.0, 4.60, 0.130, 0.0, 0.0],
])


@njit(parallel=True, cache=True)
def finish_coast(dirs, surface, kind, flow, atolls, scar_a, scar_b, seed=7):
    """Post-erosion reef growth, rock benches and bars. All distances are metres."""
    for f in prange(6):
        for j in range(surface.shape[1]):
            for i in range(surface.shape[2]):
                x, y, z = dirs[f, j, i]
                h = surface[f, j, i]
                if x < -0.15 and y > 0.08:
                    # Pick the strongest reef influence where the banks overlap.
                    best = 0.0
                    for k in range(len(atolls)):
                        a = atolls[k]
                        r = angle(x, y, z, a[:3]) * RADIUS_M
                        if r > a[3] + 3.8 * a[4]:
                            continue
                        b = bearing(x, y, z, a[:3])
                        patch = noise.fbm(x*94, y*94, z*94, 3, seed+407)
                        drift = noise.fbm(x*32, y*32, z*32, 3, seed+408)
                        edge = (r - a[3]) / a[4] + 0.42 * drift
                        lee = 0.5 + 0.5 * math.cos(b - 2.35)
                        # Ragged submarine apron. Keep the original navigable passes open.
                        bank = 1.0 - smoothstep(1.1, 3.6, abs(edge))
                        if bank <= best:
                            continue
                        best = bank
                        pass_weight = 0.0
                        for g in (6, 8):
                            if a[g+1] > 0:
                                bend = 0.21 * math.sin(edge*1.6+k) * smoothstep(0.0, 1.9, abs(edge))
                                delta = abs(math.atan2(math.sin(b-a[g]-bend), math.cos(b-a[g]-bend)))
                                pass_weight = max(pass_weight, 1.0-smoothstep(0.65*a[g+1], 2.7*a[g+1], delta))
                        pass_weight *= 1.0-smoothstep(0.45, 2.15, abs(edge))
                        reef = -6.6 + 6.8*drift + 3.5*patch + 2.2*lee
                        platform = max(h, min(-0.45, reef))
                        # Erode exposed arcs into islets, with a few surviving high crests.
                        breach = smoothstep(0.05, 0.51, drift + 0.52*patch + 0.22*math.cos(3*b+k))
                        loss = (5.0 if k == 0 else 13.0) * breach * (1.1 - 0.45*lee)
                        platform -= loss * smoothstep(-6.0, 2.0, h)
                        shoal = math.exp(-((edge+1.08+0.5*drift)/0.48)**2)
                        platform += (3.4 + 2.5*patch) * lee * shoal
                        value = h + bank * (1.0-pass_weight) * (platform-h)
                        surface[f, j, i] = value
                        if value < 2.0 and bank > 0.25:
                            kind[f, j, i] = REEF
                elif x > 0.7 and z > 0.09:
                    off, t = segment(x, y, z, scar_a, scar_b)
                    if not 0.02 < t < 1.06 or abs(off)*RADIUS_M > 980:
                        continue
                    cross = off * RADIUS_M
                    influence = smoothstep(0.02, 0.12, t) * (1-smoothstep(0.97, 1.06, t))
                    influence *= 1-smoothstep(670.0, 980.0, abs(cross))
                    # Resistant beds weather more slowly. A monotone height warp keeps drainage.
                    tilt = 0.011 * cross + 9.0 * math.sin(5*t) + 2.5 * noise.fbm(x*23, y*23, z*23, 2, seed+417)
                    bed = (h+tilt) * (2*math.pi/29.0)
                    ledge = (2.7*math.sin(bed)+0.65*math.sin(2*bed)) * smoothstep(38.,75.,h) * (1-smoothstep(205.,265.,h))
                    # Tapered alluvial lobes along the estuary, leaving a deep thalweg.
                    bar = 0.0
                    if 0.67 < t < 1.01 and -18 < h < 12:
                        along = smoothstep(0.67,0.79,t)*(1-smoothstep(0.91,1.01,t))
                        lateral = cross - 264 - 66*math.sin(18*t) - 15*math.sin(51*t)
                        ripple = noise.fbm(x*80, y*80, z*80, 3, seed+420)
                        fans = math.exp(-((lateral+120+24*ripple)/74)**2) + 0.72*math.exp(-((lateral-153)/48)**2)
                        # Reserve a continuous outlet through the bars, including at low tide.
                        centre = 182 + 32*math.sin((t-0.79)*56) * smoothstep(0.78,0.84,t)
                        channel = cross-centre
                        bar = along * fans * (7.0+2.8*ripple) * smoothstep(-18.,-9.,h)*(1-smoothstep(1.,12.,h))
                        bar *= smoothstep(36.,108.,abs(channel))
                        bar -= 5.2 * math.exp(-(channel/37.)**2) * smoothstep(0.756,0.79,t) * (1-smoothstep(0.83,0.87,t)) * (1-smoothstep(2.,10.,h))
                        if bar * influence > 1:
                            kind[f, j, i] = SAND
                    surface[f, j, i] = h + influence * (ledge*(1-smoothstep(0.08,0.48,flow[f,j,i]))+bar)


@njit(cache=True)
def _wrap(a):
    while a > math.pi:
        a -= 2.0 * math.pi
    while a < -math.pi:
        a += 2.0 * math.pi
    return a


def _scar_floor(t):
    u = min(max(t, 0.0), 1.0)
    return SCAR_DEPTH_HEAD_M * (1.0 - u) ** 1.25 + SCAR_DEPTH_MOUTH_M * u


@njit(cache=True)
def _scar_floor_n(t):
    u = min(max(t, 0.0), 1.0)
    return 150.0 * (1.0 - u) ** 1.25 - 26.0 * u


def _build_branches():
    """Hanging side canyons, joining the Scar obliquely: [attach xyz, end xyz, floor at attach m, half-width m]."""
    out = []
    for t, side, skew, length_m, half_w in ((0.13, -1.0, 0.75, 520.0, 48.0), (0.27, 1.0, 0.60, 900.0, 72.0),
                                            (0.41, -1.0, 0.55, 1040.0, 82.0), (0.55, 1.0, 0.70, 760.0, 62.0),
                                            (0.69, -1.0, 0.45, 640.0, 58.0), (0.83, 1.0, 0.65, 470.0, 46.0)):
        p = slerp(SCAR_A, SCAR_B, t)
        p2 = slerp(SCAR_A, SCAR_B, t + 0.02)
        tangent = unit(*(p2 - p))
        lateral = unit(*np.cross(p, tangent)) * side
        streak = unit(*(lateral + tangent * skew))
        theta = length_m / RADIUS_M
        e = unit(*(p * math.cos(theta) + streak * math.sin(theta)))
        out.append([*p, *e, _scar_floor(t), half_w])
    return np.array(out, dtype=np.float64)


BRANCHES = _build_branches()


@njit(cache=True)
def design(x, y, z, slab, slab_lobes, scar_a, scar_b, pan, lace_c, iso_a, islands, banks, atolls, branches, seed):
    """Returns height (m), hard, strata, young (each 0..1) and the land's kind."""
    hard, strata, young = 0.0, 0.10, 0.0

    # ---- Sea floor: deep ocean, with broad shallow banks at -7..-16 m round the tableland and the Lace.
    deep = -118.0 - 46.0 * (0.5 + 0.5 * noise.fbm(x * 3.2, y * 3.2, z * 3.2, 3, seed + 1))
    bx = x + 0.26 * noise.fbm(x * 1.25 + 3.1, y * 1.25, z * 1.25, 4, seed + 101)
    by = y + 0.26 * noise.fbm(x * 1.25, y * 1.25 + 7.7, z * 1.25, 4, seed + 102)
    bz = z + 0.26 * noise.fbm(x * 1.25, y * 1.25, z * 1.25 + 5.3, 4, seed + 103)
    bl = math.sqrt(bx * bx + by * by + bz * bz)
    bx, by, bz = bx / bl, by / bl, bz / bl
    bank = -9.0
    for k in range(banks.shape[0]):
        c = 1.0 - angle(bx, by, bz, banks[k, :3]) / banks[k, 3]
        bank = max(bank, (c + 0.34) * banks[k, 4])
    bank += 0.30 * noise.fbm(x * 1.7 + 1.7, y * 1.7, z * 1.7, 4, seed + 2) \
        + 0.14 * noise.fbm(x * 4.6, y * 4.6, z * 4.6, 3, seed + 3) \
        + 0.055 * noise.fbm(x * 11.0, y * 11.0, z * 11.0, 2, seed + 4)
    shelf = -7.0 - 9.0 * (0.5 + 0.5 * noise.fbm(x * 5.4, y * 5.4, z * 5.4, 3, seed + 5)) \
        - 2.5 * smoothstep(0.10, 0.50, bank) * (0.5 + 0.5 * noise.fbm(x * 16.0, y * 16.0, z * 16.0, 2, seed + 6)) \
        + 1.2 * noise.fbm(x * 23.0, y * 23.0, z * 23.0, 3, seed + 7)
    h = deep + (shelf - deep) * smoothstep(0.10, 0.60, bank)
    kind = CAY if h > -20.0 else SAND

    # ---- Coasts wander and are ragged at several scales.
    wx = x + 0.10 * noise.fbm(x * 1.8 + 3.1, y * 1.8, z * 1.8, 4, seed + 11)
    wy = y + 0.10 * noise.fbm(x * 1.8, y * 1.8 + 7.7, z * 1.8, 4, seed + 12)
    wz = z + 0.10 * noise.fbm(x * 1.8, y * 1.8 + 5.3, z * 1.8, 4, seed + 13)
    wl = math.sqrt(wx * wx + wy * wy + wz * wz)
    wx, wy, wz = wx / wl, wy / wl, wz / wl
    ragged = 0.24 * noise.fbm(x * 3.6, y * 3.6, z * 3.6, 4, seed + 14) \
        + 0.13 * noise.fbm(x * 10.0, y * 10.0, z * 10.0, 4, seed + 15) \
        + 0.06 * noise.fbm(x * 28.0, y * 28.0, z * 28.0, 3, seed + 16) \
        + 0.03 * noise.fbm(x * 72.0, y * 72.0, z * 72.0, 2, seed + 17) + 0.10

    # ---- The Slab: three overlapping plateau lobes give it bays and headlands; its rim is a layered
    # cliff (hard, high strata), its top a rolling steppe with a folded ridge on the north-east side.
    slab_inland, slab_height = -9.0, 0.0
    bt, bh = 0.0, 0.0
    for k in range(slab_lobes.shape[0]):
        c = 1.0 - angle(wx, wy, wz, slab_lobes[k, :3]) / slab_lobes[k, 3] + ragged
        slab_inland = max(slab_inland, c)
        if c > -0.25:
            w = (c + 0.25) ** 2
            bt += w
            bh += w * slab_lobes[k, 4]
    if bt > 0.0:
        slab_height = bh / bt
    if slab_inland > 0.0:
        cs = slab_inland
        land = 1.0 - smoothstep(0.72, 1.0, 1.0 - cs)
        ramp = smoothstep(0.0, 0.24, cs) ** 0.85
        deep_in = smoothstep(0.04, 0.46, cs)
        top = slab_height * ramp * land + 24.0 * deep_in * noise.fbm(x * 6.5, y * 6.5, z * 6.5, 4, seed + 21) \
            + 30.0 * deep_in * noise.fbm(x * 2.9, y * 2.9, z * 2.9, 3, seed + 22) + 2.0 * smoothstep(0.0, 0.04, cs)
        north = smoothstep(-0.15, 0.45, (x - slab[0]) * (-0.35) + (y - slab[1]) * 0.85 + (z - slab[2]) * 0.25)
        top += deep_in * north * (128.0 * noise.ridged(x * 4.4, y * 4.4, z * 4.4, 5, seed + 23) ** 1.2
                                  + 26.0 * noise.fbm(x * 11.0, y * 11.0, z * 11.0, 3, seed + 24))
        if top > h:
            h = top
            if h > 1.5:
                kind = PLATEAU
                hard = max(hard, 0.80 * land)
                strata = max(strata, 0.92 * land)

    # ---- The Scar: a great canyon crossing the whole Slab. It wanders on its way; its walls are
    # cliff strata, its floor a river valley falling to below the datum at the mouth.
    off, t = segment(x, y, z, scar_a, scar_b)
    if -0.10 < t < 1.14:
        meander = 320.0 * math.sin(t * 5.0 + 0.6) + 170.0 * noise.fbm(t * 3.0 + 1.3, 0.7, 0.2, 3, seed + 31) \
            + 80.0 * math.sin(t * 11.0 + 2.0)
        dm = abs(off * RADIUS_M + meander * smoothstep(-0.04, 0.10, t))
        if dm < 1050.0:
            w = 190.0 + 85.0 * noise.fbm(t * 5.0, 3.1, 0.6, 3, seed + 32) + 60.0 * math.sin(t * 8.0 + 0.5) \
                + 250.0 * smoothstep(0.78, 1.02, t)
            w = max(w, 105.0)
            inside = 1.0 - smoothstep(w * 0.86, w * 1.42, dm)
            inside *= smoothstep(-0.04, 0.05, t) * (1.0 - smoothstep(1.05, 1.14, t))
            if inside > 0.0:
                floor_h = _scar_floor_n(t) + 7.0 * noise.fbm(x * 22.0, y * 22.0, z * 22.0, 3, seed + 33)
                floor_h = min(floor_h, 30.0 * (1.0 - smoothstep(0.92, 1.06, t)) - 6.0 * smoothstep(0.90, 1.02, t))
                h = h * (1.0 - inside) + floor_h * inside
                if inside > 0.03:
                    kind = SAND if inside > 0.75 and h < 60.0 else (PLATEAU if kind == PLATEAU else kind)
                    hard = max(hard, 0.86 * inside)
                    strata = max(strata, 0.95 * inside)

    # ---- Side canyons: six hanging branches joining the Scar obliquely, wandering a little themselves.
    for k in range(branches.shape[0]):
        ob, tb = segment(x, y, z, branches[k, 0:3], branches[k, 3:6])
        if -0.06 < tb < 1.12:
            wander = 85.0 * noise.fbm(tb * 4.2, 2.2 + k, 0.5, 3, seed + 40 + k) * smoothstep(0.0, 0.2, tb)
            dmb = abs(ob * RADIUS_M + wander)
            wb = branches[k, 7] * (1.0 + 0.30 * noise.fbm(tb * 4.0, 2.2 + k, 0.5, 3, seed + 48 + k))
            if dmb < wb * 2.7:
                ib = 1.0 - smoothstep(wb * 0.84, wb * 1.45, dmb)
                ib *= smoothstep(-0.04, 0.06, tb) * (1.0 - smoothstep(0.95, 1.06, tb))
                if ib > 0.0:
                    fb = branches[k, 6] + 120.0 * tb ** 1.25 + 66.0 * noise.fbm(tb * 3.0 + k, 1.1, 0.4, 2, seed + 45 + k) \
                        + 6.0 * noise.fbm(x * 24.0, y * 24.0, z * 24.0, 2, seed + 55 + k)
                    if fb < h:
                        h = h * (1.0 - ib) + fb * ib
                    if ib > 0.04:
                        hard = max(hard, 0.82 * ib)
                        strata = max(strata, 0.95 * ib)

    # ---- The Pan: a flat salt pan on the Slab's low shore, its outline bitten uneven, a low rim round
    # it and a shallow brine pool below the datum at its centre.
    pp = 1.0 - angle(wx, wy, wz, pan) / 0.112
    if pp > -0.45:
        rp = 1.0 - pp
        rp_w = rp * (1.0 + 0.30 * noise.fbm(x * 6.0 + 1.7, y * 6.0, z * 6.0, 3, seed + 51) \
                     + 0.13 * noise.fbm(x * 15.0, y * 15.0, z * 15.0, 2, seed + 53))
        pmask = 1.0 - smoothstep(0.74, 1.04, rp_w)
        if pmask > 0.0:
            pan_h = 2.4 + 1.3 * noise.fbm(x * 16.0, y * 16.0, z * 16.0, 3, seed + 52)
            pan_h += 7.0 * smoothstep(0.72, 0.90, rp_w) * (1.0 - smoothstep(0.98, 1.14, rp_w))
            pan_h -= 3.6 * (1.0 - smoothstep(0.15, 0.38, rp_w))
            h = h * (1.0 - pmask) + pan_h * pmask
            if pmask > 0.5:
                kind = SAND
                hard = min(hard, 0.25)
                strata = min(strata, 0.20)

    # ---- Islands (The Keel, The Ledge, the northern islets and the cays).
    for k in range(islands.shape[0]):
        c = 1.0 - angle(wx, wy, wz, islands[k, :3]) / islands[k, 3] + ragged * 1.15
        if c > 0.0:
            kk = int(islands[k, 5])
            deep_in = smoothstep(0.05, 0.58, c)
            if kk == PLATEAU:
                land_m = 1.0 - smoothstep(0.72, 1.0, 1.0 - c)
                base = islands[k, 4] * smoothstep(0.0, 0.26, c) ** 0.85 * land_m + 2.0 * smoothstep(0.0, 0.05, c)
                base += deep_in * (22.0 * noise.fbm(x * 7.0, y * 7.0, z * 7.0, 4, seed + 101 + k)
                                   + 18.0 * noise.ridged(x * 8.0, y * 8.0, z * 8.0, 3, seed + 121 + k))
                if base > h:
                    h = base
                    if h > 1.5:
                        kind = PLATEAU
                        hard = max(hard, 0.80 * land_m)
                        strata = max(strata, 0.90 * land_m)
            else:
                land_m = 1.0 - smoothstep(0.60, 1.0, 1.0 - c)
                base = islands[k, 4] * smoothstep(0.0, 0.58, c) ** 1.20 * land_m + 2.0 * smoothstep(0.0, 0.05, c)
                if kk == MOSS:
                    base += deep_in * (42.0 * noise.ridged(x * 5.8, y * 5.8, z * 5.8, 4, seed + 101 + k)
                                       + 22.0 * noise.fbm(x * 9.0, y * 9.0, z * 9.0, 4, seed + 131 + k))
                    strata = 0.30
                    hard = max(hard, 0.45 * deep_in)
                elif kk == PLAIN:
                    base += deep_in * 18.0 * noise.fbm(x * 8.0, y * 8.0, z * 8.0, 4, seed + 101 + k)
                    strata = 0.22
                elif kk == CAY:
                    base += deep_in * 7.0 * noise.fbm(x * 16.0, y * 16.0, z * 16.0, 3, seed + 101 + k)
                    hard = max(hard, 0.35 * deep_in)
                    strata = 0.08
                if base > h:
                    h = base
                    if h > 1.2:
                        kind = kk

    # ---- The Lace: seven breached ring atolls on the far bank. Each ring has its own wandering radius,
    # rim width and crest height, one or two tidal channels, and a shallow lagoon inside; outside, the
    # bank's shallow floor runs on.
    for a in range(atolls.shape[0]):
        d = angle(x, y, z, atolls[a, 0:3]) * RADIUS_M
        r0 = atolls[a, 3]
        if d < r0 * 1.75 + 260.0:
            b = bearing(x, y, z, atolls[a, 0:3])
            rc = r0 * (1.0 + 0.13 * noise.fbm(math.cos(b) * 2.2, math.sin(b) * 2.2, 1.6, 3, seed + 201 + a)) \
                + 20.0 * noise.fbm(x * 18.0, y * 18.0, z * 18.0, 2, seed + 211 + a)
            width = atolls[a, 4] * (1.0 + 0.28 * noise.fbm(math.cos(b) * 3.2, math.sin(b) * 3.2, 4.2, 3, seed + 221 + a))
            rim = math.exp(-((d - rc) / width) ** 2)
            crest = atolls[a, 5] * (0.72 + 0.52 * noise.fbm(math.cos(b) * 3.0, math.sin(b) * 3.0, 2.0, 3, seed + 231 + a)) \
                + 1.6 * noise.fbm(x * 50.0, y * 50.0, z * 50.0, 2, seed + 241 + a)
            gap = 0.0
            for g in range(2):
                gb = atolls[a, 6 + g * 2]
                gsig = atolls[a, 7 + g * 2]
                if gsig > 0.0:
                    gap = max(gap, math.exp(-(_wrap0(b - gb) / gsig) ** 2))
            crest = crest * (1.0 - smoothstep(0.0, 0.30, gap)) - 16.0 * smoothstep(0.0, 0.42, gap)
            bowl = 2.6 * (1.0 - smoothstep(0.08, 0.55, d / rc))
            base = h - bowl
            h_ring = base * (1.0 - rim) + crest * rim
            if d < rc * 1.72:
                h = h_ring
                if rim > 0.22 and h > 0.4:
                    kind = MOSS if crest > 13.0 and rim > 0.45 else CAY
                    hard = max(hard, 0.45 * rim)
                    strata = max(strata, 0.35 * rim)
                elif h > -2.0:
                    kind = CAY
                    hard = max(hard, 0.25 * rim)
                    strata = max(strata, 0.15 * rim)

    return h, hard, strata, young, kind


@njit(cache=True)
def _wrap0(a):
    while a > math.pi:
        a -= 2.0 * math.pi
    while a < -math.pi:
        a += 2.0 * math.pi
    return a


@njit(parallel=True, cache=True)
def _build(dirs, slab, slab_lobes, scar_a, scar_b, pan, lace_c, iso_a, islands, banks, atolls, branches, seed):
    shape = dirs.shape[:3]
    height = np.empty(shape, dtype=np.float32)
    hard = np.empty(shape, dtype=np.float32)
    strata = np.empty(shape, dtype=np.float32)
    young = np.empty(shape, dtype=np.float32)
    kind = np.empty(shape, dtype=np.int8)
    for f in prange(6):
        for j in range(shape[1]):
            for i in range(shape[2]):
                d = dirs[f, j, i]
                height[f, j, i], hard[f, j, i], strata[f, j, i], young[f, j, i], kind[f, j, i] = design(
                    d[0], d[1], d[2], slab, slab_lobes, scar_a, scar_b, pan, lace_c, iso_a, islands, banks, atolls, branches, seed)
    return height, hard, strata, young, kind


def build(dirs, seed=7):
    names = ("height", "hard", "strata", "young", "kind")
    return dict(zip(names, _build(dirs, SLAB, SLAB_LOBES, SCAR_A, SCAR_B, PAN, LACE_C, ISO_A, ISLANDS, BANKS, ATOLLS, BRANCHES, seed)))


@njit(parallel=True, cache=True)
def _roughness(dirs, seed):
    out = np.empty(dirs.shape[:3], dtype=np.float32)
    for f in prange(6):
        for j in range(dirs.shape[1]):
            for i in range(dirs.shape[2]):
                x, y, z = dirs[f, j, i]
                out[f, j, i] = 6.0 * noise.fbm(x * 36.0, y * 36.0, z * 36.0, 4, seed + 70) \
                    + 2.5 * noise.fbm(x * 140.0, y * 140.0, z * 140.0, 3, seed + 71)
    return out


@njit(parallel=True, cache=True)
def _phase(dirs, seed):
    out = np.empty(dirs.shape[:3], dtype=np.float32)
    for f in prange(6):
        for j in range(dirs.shape[1]):
            for i in range(dirs.shape[2]):
                x, y, z = dirs[f, j, i]
                out[f, j, i] = 40.0 * noise.fbm(x * 2.6, y * 2.6, z * 2.6, 3, seed + 75)
    return out


def phase(dirs, seed=7):
    """Vertical shift of the rock layers, metres: the strata wander a little from place to place."""
    return _phase(dirs, seed)


def roughness(dirs, seed=7):
    """Metres of small-scale unevenness for erosion to work on."""
    return _roughness(dirs, seed)


@njit(cache=True)
def _kind_cover(k):
    if k == MOSS:
        return 0.86
    if k == PLAIN:
        return 0.62
    if k == PLATEAU:
        return 0.56
    if k == CAY:
        return 0.50
    if k == SAND:
        return 0.05
    return 0.04


def cover_of_kind(kind):
    table = np.array([_kind_cover(k) for k in range(KINDS)], dtype=np.float32)
    return table[np.clip(kind, 0, KINDS - 1)]
