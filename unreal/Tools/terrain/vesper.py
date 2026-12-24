"""Vesper's designed shape, before erosion: a ring-shaped world around a drowned sea.

Where Dawnhollow is a broad world of scattered provinces (a shield caldera, fjord highlands,
table lands, a rift, a polar ice cap), Vesper has one unforgettable silhouette: a great ring
continent — The Crown — curving almost all the way round a deep inland sea, The Basin, with a
small volcanic isle, The Heart, at the centre of that sea. Two straits break the ring, so the
Basin meets the outer ocean. Beyond the ring lie a long crescent island (The Blade), a lone
volcanic cone (The Sentinel), the Sister Isles in the south, a southern ice cap, and a
scattering of low islets (The Beads).

The look is the same as the rest of Perihelion: the same rock kinds (moss lowlands, ridged
highlands, black sand, basalt, snow, glacier ice), the same offline erosion (bake_vesper.py),
and the same engine materials, ocean, cloud deck, aurora and ground cover that build_slice.py
uses for Dawnhollow. Only the shape is new.
"""
import math

import numpy as np
from numba import njit, prange

import noise
from world import angle, bearing, frame, offset, segment, smoothstep, unit

RADIUS_M = 5200.0


def around(c, theta, b):
    """The direction `theta` radians from c, towards bearing b at c."""
    ex, ey, ez, nx, ny, nz = frame(c)
    tx = ex * math.cos(b) + nx * math.sin(b)
    ty = ey * math.cos(b) + ny * math.sin(b)
    tz = ez * math.cos(b) + nz * math.sin(b)
    px = c[0] * math.cos(theta) + tx * math.sin(theta)
    py = c[1] * math.cos(theta) + ty * math.sin(theta)
    pz = c[2] * math.cos(theta) + tz * math.sin(theta)
    return unit(px, py, pz)


# ---- Places (unit directions). -------------------------------------------------------------
RING_C = unit(0.92, 0.36, 0.12)      # axis of the ring continent / centre of the inland sea
RING_THETA = 0.480                   # angular radius of the ring's centreline (rad; ~2496 m)
RING_HALF = 0.222                    # half width of the ring land (rad; ~1154 m)
SPAWN_BEARING = 1.42                 # a low mossy pass on the inner shore, where a traveller lands
STRAIT_A = 0.78                      # bearing around the ring of the narrow strait
STRAIT_B = 3.66                      # ... and of the wider one
SPAWN_HINT = around(RING_C, RING_THETA - RING_HALF * 0.55, SPAWN_BEARING)

# The Blade: a long, narrow crescent island on the far side of the planet.
BLADE_C = unit(-0.60, 0.68, -0.42)
BLADE_A = around(BLADE_C, 0.31, 0.30)
BLADE_B = around(BLADE_C, 0.31, 2.20)

# The Sentinel: a lone stratovolcano on the opposite hemisphere from the ring's centre.
SENTINEL = unit(-0.80, -0.35, 0.48)

# The Sister Isles: three large islands and satellites in the southern ocean.
SISTER_A = unit(0.15, -0.90, 0.25)
SISTER_B = unit(0.35, -0.72, -0.48)
SISTER_C = unit(0.02, -0.78, 0.62)

# The southern ice cap.
SOUTH = unit(0.0, 0.0, -1.0)

# The Heart: the small volcanic isle at the centre of the Basin (centre === RING_C).
HEART_R_M = 660.0

# What a piece of land is like.
MOSS, HIGHLAND, PLAIN, VOLCANO, ISLET, ICE_PLATEAU = range(6)

# Islands smaller than the Crown: centre, angular radius (rad), interior height (m), kind.
# The Sister Isles first, then the cays and islets (The Beads) round the outside of the Crown,
# in the Basin, and far out at sea.
HALO_C = [around(RING_C, RING_THETA + 0.36, 0.35 + k * 0.61) for k in range(6)]
BASIN_C = [around(RING_C, 0.20, 1.55 + k * 1.25) for k in range(3)]

ISLANDS = np.array([
    # The Sister Isles (southern ocean)
    [*SISTER_A, 0.165, 150.0, MOSS],
    [*around(SISTER_A, 0.095, 0.9), 0.085, 72.0, MOSS],
    [*SISTER_B, 0.150, 130.0, HIGHLAND],
    [*around(SISTER_B, 0.082, 3.6), 0.075, 64.0, PLAIN],
    [*SISTER_C, 0.125, 78.0, PLAIN],
    [*around(SISTER_C, 0.078, 2.2), 0.064, 54.0, ISLET],
    # outside the Crown, trailing away from its outer shore
    [*HALO_C[0], 0.045, 46.0, ISLET],
    [*HALO_C[1], 0.032, 28.0, PLAIN],
    [*HALO_C[2], 0.052, 58.0, MOSS],
    [*HALO_C[3], 0.038, 34.0, ISLET],
    [*HALO_C[4], 0.060, 66.0, MOSS],
    [*HALO_C[5], 0.036, 30.0, PLAIN],
    # inside the Basin, low islets off the inner shore
    [*BASIN_C[0], 0.030, 22.0, PLAIN],
    [*BASIN_C[1], 0.040, 34.0, ISLET],
    [*BASIN_C[2], 0.026, 18.0, PLAIN],
    # scattered far out in the ocean
    [*around(BLADE_C, 0.55, 0.8), 0.040, 36.0, ISLET],
    [*around(BLADE_C, 0.58, 2.3), 0.033, 26.0, PLAIN],
    [*around(SENTINEL, 0.40, 0.4), 0.042, 40.0, ISLET],
    [*around(SENTINEL, 0.44, 2.9), 0.030, 24.0, PLAIN],
    [*around(RING_C, 0.92, 2.2), 0.050, 52.0, MOSS],
    [*around(SISTER_A, 0.42, 4.2), 0.038, 32.0, PLAIN],
])


@njit(cache=True)
def _wrap0(a):
    while a > math.pi:
        a -= 2.0 * math.pi
    while a < -math.pi:
        a += 2.0 * math.pi
    return a


@njit(cache=True)
def design(x, y, z, ring_c, blade_a, blade_b, sentinel, south, islands,
           ring_theta, ring_half, spawn_bearing, strait_a, strait_b, seed):
    """Returns height (m), hard, strata, young (each 0..1) and the land's kind."""
    hard, strata, young = 0.0, 0.15, 0.0

    # ---- The sea floor: deep ocean everywhere until something stands in it.
    ocean_floor = -122.0 - 44.0 * (0.5 + 0.5 * noise.fbm(x * 3.2, y * 3.2, z * 3.2, 3, seed + 1))
    h = ocean_floor
    kind = PLAIN

    # Coastlines wander; every land edge is ragged at slow, medium and fine scales.
    wx = x + 0.10 * noise.fbm(x * 1.8 + 3.1, y * 1.8, z * 1.8, 4, seed + 11)
    wy = y + 0.10 * noise.fbm(x * 1.8, y * 1.8 + 7.7, z * 1.8, 4, seed + 12)
    wz = z + 0.10 * noise.fbm(x * 1.8, y * 1.8, z * 1.8 + 5.3, 4, seed + 13)
    wl = math.sqrt(wx * wx + wy * wy + wz * wz)
    wx, wy, wz = wx / wl, wy / wl, wz / wl

    # ===================================================================== The Crown ===
    # A great ring continent: rolling moss lowlands under ranges of ridged highlands, cut by
    # two straits, its outer shore steep toward the open ocean and its inner shore shelving
    # gently into the Basin. One stretch of the inner shore (at spawn_bearing) is left low and
    # calm — a mossy pass from the Basin side up onto the ring.
    theta = angle(wx, wy, wz, ring_c)
    b = bearing(x, y, z, ring_c)
    rr = (theta - ring_theta) * RADIUS_M                         # metres outside the centreline (signed)
    ragged = 0.55 * noise.fbm(math.cos(b) * 3.1, math.sin(b) * 3.1, 1.3, 4, seed + 21) \
        + 0.26 * noise.fbm(math.cos(b) * 8.2, math.sin(b) * 8.2, 4.0, 3, seed + 22) \
        + 0.13 * noise.fbm(math.cos(b) * 21.0, math.sin(b) * 21.0, 2.0, 2, seed + 23)
    width = ring_half * RADIUS_M * (1.0 + 0.26 * ragged)          # half width, metres (varies round the ring)
    xrs = abs(rr + 70.0 * noise.fbm(x * 3.0, y * 3.0, z * 3.0, 3, seed + 24)) / max(width, 120.0)
    xr = abs(rr) / max(width, 120.0)

    if xrs < 2.7:
        # A shelf around the Crown: shallow at the coast, blending into the deep floor by ~2.6 widths.
        t = min(max((xrs - 1.0) / 1.65, 0.0), 1.0)
        sm = t * t * (3.0 - 2.0 * t)
        shelf = -17.0 + (ocean_floor + 17.0) * sm + 2.5 * noise.fbm(x * 14.0, y * 14.0, z * 14.0, 2, seed + 25) * (1.0 - sm)
        if shelf > h:
            h = shelf

        if xr < 1.0:
            # soft coastal ramp (0 at the shore, 1 inland)
            land = 1.0 - smoothstep(0.66, 1.0, xr)
            # Where the two straits cut the ring: a channel 46 m below the datum, meandering a little.
            bm = b + 0.045 * math.sin(rr / 380.0 + 0.8) + 0.05 * noise.fbm(x * 5.0, y * 5.0, z * 5.0, 2, seed + 26)
            gap = max(math.exp(-(_wrap0(bm - strait_a) / 0.070) ** 2),
                      math.exp(-(_wrap0(bm - strait_b) / 0.088) ** 2))
            cut = smoothstep(0.06, 0.52, gap) * smoothstep(1.10, 0.86, xr)
            # Mountains: two long ranges round the ring, low at the spawn pass and in the straits.
            ranges = 0.30 + 0.70 * (0.5 + 0.5 * math.sin(b * 2.0 + 0.55 + 0.35 * math.sin(b * 3.1)))
            calm = smoothstep(0.20, 0.60, abs(_wrap0(b - spawn_bearing)))
            ranges *= calm * (1.0 - 0.75 * smoothstep(0.05, 0.45, gap))
            ridge = noise.ridged(x * 4.6, y * 4.6, z * 4.6, 5, seed + 31)
            spur = noise.ridged(x * 9.6, y * 9.6, z * 9.6, 4, seed + 32)
            peak = (440.0 * ridge ** 1.35 + 88.0 * spur) * ranges
            base = 52.0 + 34.0 * noise.fbm(x * 6.8, y * 6.8, z * 6.8, 4, seed + 33)
            # Low ground is broad and gentle; the mountains rise inside it with their own crests.
            land_h = (base * (0.45 + 0.55 * land) + peak) * land + 3.0 * smoothstep(0.0, 0.06, land)
            if cut > 0.0:
                chan = -46.0 + 7.0 * noise.fbm(x * 22.0, y * 22.0, z * 22.0, 2, seed + 34)
                land_h = land_h * (1.0 - cut) + chan * cut
            if land_h > h:
                h = land_h
            if h > 2.0 and cut < 0.5:
                if peak > 150.0:
                    kind = HIGHLAND
                elif peak > 30.0 or base > 64.0:
                    kind = MOSS
                else:
                    kind = PLAIN
                hard = max(hard, 0.78 * smoothstep(90.0, 330.0, peak))
                strata = 0.36 if kind == HIGHLAND else 0.18

    # ===================================================================== The Basin ===
    # The inland sea inside the Crown: ~85 m deep in the middle, shallowing to 15 m at the ring's
    # inner shore (measured from the ragged inner coast, so the shallows follow it); and at its
    # very centre, The Heart — a small volcanic isle with a crater.
    inner_edge = ring_theta - width / RADIUS_M
    blend_in = smoothstep(inner_edge + 0.006, inner_edge - 0.030, theta)
    if blend_in > 0.0:
        din = (inner_edge - theta) * RADIUS_M                     # metres inside from the local inner coast
        basin = -15.0 - 30.0 * smoothstep(10.0, 380.0, din) - 36.0 * smoothstep(380.0, 1500.0, din) \
            + 5.0 * noise.fbm(x * 8.0, y * 8.0, z * 8.0, 3, seed + 41)
        r = angle(x, y, z, ring_c) * RADIUS_M
        if r < HEART_R_M:
            hw = 1.0 + 0.22 * noise.fbm(x * 16.0, y * 16.0, z * 16.0, 3, seed + 42)
            rr_h = r * hw
            cone = 250.0 * (1.0 - smoothstep(60.0, 560.0, rr_h)) ** 1.5
            bowl = 62.0 * (1.0 - smoothstep(18.0, 100.0, r))
            rim = 21.0 * math.exp(-((r - 118.0) / 40.0) ** 2)
            bump = 1.0 + 0.22 * noise.ridged(x * 12.0, y * 12.0, z * 12.0, 3, seed + 43)
            heart = -15.0 + (cone + rim - bowl) * bump
            if heart > basin:
                basin = heart
        h = h * (1.0 - blend_in) + basin * blend_in
        if blend_in > 0.9 and h > 3.0:
            kind = VOLCANO if r < 480.0 else MOSS
            hard = max(hard, 0.75 * smoothstep(80.0, 230.0, h))
            strata = max(strata, 0.30)
        elif blend_in > 0.9 and h > 0.0 and kind != HIGHLAND:
            kind = PLAIN

    # ===================================================================== The Blade ===
    # A long crescent island on the far side of the world: a narrow ridged spine rising straight
    # out of the sea, snow on its crest, moss on its lower flanks, black sand at the waterline.
    off, t = segment(x, y, z, blade_a, blade_b)
    dm = abs(off) * RADIUS_M
    if -0.12 < t < 1.12 and dm < 1400.0:
        ends = smoothstep(-0.08, 0.12, t) * (1.0 - smoothstep(0.88, 1.08, t))
        taper = smoothstep(-0.08, 0.12, t) * (1.0 - smoothstep(0.86, 1.06, t))
        bw = (215.0 + 85.0 * noise.fbm(x * 9.0, y * 9.0, z * 9.0, 3, seed + 51)) * (0.45 + 0.55 * ends)
        bw = max(bw, 45.0)
        # shelf: shallow at the coast, blending into the deep floor (never clipped by a box)
        ts = min(max((dm - bw * 0.65) / 760.0, 0.0), 1.0)
        sms = ts * ts * (3.0 - 2.0 * ts)
        shelf_b = -16.0 + (ocean_floor + 16.0) * sms + 2.5 * noise.fbm(x * 15.0, y * 15.0, z * 15.0, 2, seed + 52) * (1.0 - sms)
        if shelf_b > h and ts < 1.0:
            h = shelf_b
        coast = 1.0 - smoothstep(bw * 0.72, bw * 1.25, dm)
        if coast > 0.0:
            spine = noise.ridged(x * 6.8, y * 6.8, z * 6.8, 5, seed + 53)
            flanks = noise.fbm(x * 13.0, y * 13.0, z * 13.0, 4, seed + 54)
            bh = taper * coast * (52.0 + 480.0 * spine ** 1.25 + 52.0 * flanks)
            if bh > h:
                h = bh
            if h > 2.0 and taper * coast > 0.12:
                kind = HIGHLAND if spine > 0.42 else MOSS
                hard = max(hard, 0.72 * smoothstep(0.20, 0.78, spine * coast))
                strata = 0.30

    # ===================================================================== The Sentinel ===
    # A lone stratovolcano on the opposite hemisphere: an irregular shield island, a steep cone
    # with a blown-in crater and a breached rim, buttresses cut by ridged noise, three lava tongues.
    inland = 1.0 - angle(wx, wy, wz, sentinel) / 0.225 \
        + 0.30 * noise.fbm(x * 2.6 + 1.3, y * 2.6, z * 2.6, 4, seed + 61) \
        + 0.15 * noise.fbm(x * 7.0, y * 7.0 + 2.1, z * 7.0, 3, seed + 62) \
        + 0.08 * noise.fbm(x * 17.0, y * 17.0, z * 17.0, 2, seed + 63) + 0.08
    if inland > -1.0:
        tsm = min(max((-inland) / 1.0, 0.0), 1.0)
        sms = tsm * tsm * (3.0 - 2.0 * tsm)
        shelf_s = -16.0 + (ocean_floor + 16.0) * sms + 2.5 * noise.fbm(x * 13.0, y * 13.0, z * 13.0, 2, seed + 64) * (1.0 - sms)
        if shelf_s > h and tsm < 1.0:
            h = shelf_s
    r = angle(x, y, z, sentinel) * RADIUS_M
    if r < 1900.0:
        base_l = -1.0
        if inland > 0.0:
            deep_in = smoothstep(0.05, 0.58, inland)
            base_l = 165.0 * smoothstep(0.0, 0.30, inland) ** 1.10 + 1.5 * smoothstep(0.0, 0.03, inland)
            base_l += deep_in * (34.0 * noise.fbm(x * 7.0, y * 7.0, z * 7.0, 4, seed + 65)
                                 + 22.0 * noise.ridged(x * 9.0, y * 9.0, z * 9.0, 3, seed + 66))
        if r < 1650.0:
            bs = bearing(x, y, z, sentinel)
            cone = 590.0 * (1.0 - smoothstep(95.0, 1330.0, r)) ** 1.65
            cone *= 1.0 + 0.12 * noise.fbm(x * 3.3, y * 3.3, z * 3.3, 2, seed + 67)
            breach = math.exp(-(_wrap0(bs - 2.30) / 0.20) ** 2) * (1.0 - smoothstep(120.0, 480.0, r))
            bowl = 108.0 * (1.0 - smoothstep(30.0, 205.0, r)) * (1.0 - 0.55 * breach)
            rim = 33.0 * math.exp(-((r - 240.0) / 74.0) ** 2) * (1.0 - 0.86 * breach)
            buttress = 1.0 + 0.16 * noise.ridged(x * 8.6, y * 8.6, z * 8.6, 4, seed + 68) \
                + 0.05 * noise.fbm(x * 18.0, y * 18.0, z * 18.0, 3, seed + 69)
            volcano = (cone + rim - bowl) * buttress
            vs = max(base_l, 0.0) * smoothstep(1750.0, 1050.0, r) + volcano
            # (The cone's own formula reaches zero well beyond its foot; without the 0.5 m floor it
            # would plant a sea-level plateau a few hundred metres wide round the island.)
            if vs > 0.5 and vs > h:
                h = vs
            if h > 3.0:
                kind = VOLCANO if (r < 1250.0 and h > 40.0) else (MOSS if h < 240.0 else HIGHLAND)
                hard = max(hard, 0.86 * (1.0 - smoothstep(1050.0, 1500.0, r)))
                strata = max(strata, 0.34)
            if 220.0 < r < 1300.0 and h > 10.0:
                for k in range(3):
                    fb = 0.45 + k * 2.05 + 0.40 * math.sin(k * 2.7)
                    wander = 0.09 * math.sin(r * 0.0042 + k * 1.9) + 0.07 * noise.fbm(x * 10.0, y * 10.0, z * 10.0, 2, seed + 70)
                    db = _wrap0(bs - fb - wander)
                    tongue = math.exp(-(db / (0.085 + 0.016 * k)) ** 2)
                    flow = tongue * smoothstep(240.0, 420.0, r) * (1.0 - smoothstep(780.0 + 120.0 * (k % 2), 1240.0 + 70.0 * k, r))
                    flow *= 0.60 + 0.40 * noise.fbm(x * 24.0, y * 24.0, z * 24.0, 2, seed + 71)
                    if flow > 0.06:
                        young = max(young, flow)
                        hard = max(hard, 0.75 * flow)
                        h += flow * (4.0 + 3.0 * noise.fbm(x * 55.0, y * 55.0, z * 55.0, 2, seed + 72))
                        kind = VOLCANO

    # ===================================================================== The Ice Cap ===
    # A low ice-plateau island at the south pole; vesper.ice (below) lays the glacier dome over it.
    if z < -0.50:
        ic = 1.0 - angle(wx, wy, wz, south) / 0.37 \
            + 0.40 * noise.fbm(x * 3.0 + 5.1, y * 3.0, z * 3.0, 4, seed + 81) \
            + 0.17 * noise.fbm(x * 8.0, y * 8.0 + 1.7, z * 8.0, 3, seed + 82) + 0.10
        if ic > -1.0:
            tsm = min(max((-ic) / 1.0, 0.0), 1.0)
            sms = tsm * tsm * (3.0 - 2.0 * tsm)
            shelf_i = -16.0 + (ocean_floor + 16.0) * sms + 2.0 * noise.fbm(x * 14.0, y * 14.0, z * 14.0, 2, seed + 83) * (1.0 - sms)
            if shelf_i > h and tsm < 1.0:
                h = shelf_i
        if ic > 0.0:
            island = (95.0 + 150.0 * smoothstep(0.0, 0.6, ic) + 30.0 * noise.fbm(x * 7.0, y * 7.0, z * 7.0, 4, seed + 84)) \
                * smoothstep(0.0, 0.58, ic) ** 1.15 + 2.5 * smoothstep(0.0, 0.05, ic)
            if island > h:
                h = island
                kind = ICE_PLATEAU
                strata = 0.25

    # ===================================================================== Islands ===
    # The Sister Isles and The Beads: each an island of its own kind, with its own shelf
    # blending into the deep floor.
    for k in range(islands.shape[0]):
        c = 1.0 - angle(wx, wy, wz, islands[k, :3]) / islands[k, 3] \
            + 0.38 * noise.fbm(x * 2.7 + k * 0.7, y * 2.7, z * 2.7, 4, seed + 90) \
            + 0.17 * noise.fbm(x * 7.5, y * 7.5 + k * 0.3, z * 7.5, 3, seed + 91) \
            + 0.09 * noise.fbm(x * 19.0, y * 19.0, z * 19.0 + k, 2, seed + 92) + 0.10
        if c > -1.05:
            tsm = min(max((-c) / 1.05, 0.0), 1.0)
            sms = tsm * tsm * (3.0 - 2.0 * tsm)
            shelf_m = -15.0 + (ocean_floor + 15.0) * sms + 2.0 * noise.fbm(x * 15.0, y * 15.0, z * 15.0, 2, seed + 93) * (1.0 - sms)
            if shelf_m > h and tsm < 1.0:
                h = shelf_m
        if c > 0.0:
            kk = int(islands[k, 5])
            land_m = 1.0 - smoothstep(0.58, 1.0, 1.0 - c)
            deep_in = smoothstep(0.05, 0.58, c)
            base = islands[k, 4] * smoothstep(0.0, 0.58, c) ** 1.20 * land_m + 2.5 * smoothstep(0.0, 0.05, c)
            if kk == MOSS:
                base += deep_in * (58.0 * noise.ridged(x * 5.8, y * 5.8, z * 5.8, 4, seed + 101 + k)
                                   + 26.0 * noise.fbm(x * 9.0, y * 9.0, z * 9.0, 4, seed + 131 + k))
            elif kk == HIGHLAND:
                base += deep_in * (200.0 * noise.ridged(x * 5.2, y * 5.2, z * 5.2, 5, seed + 101 + k)
                                   + 48.0 * noise.fbm(x * 8.5, y * 8.5, z * 8.5, 4, seed + 131 + k))
            elif kk == PLAIN:
                base += deep_in * 14.0 * noise.fbm(x * 8.0, y * 8.0, z * 8.0, 4, seed + 101 + k)
            elif kk == ISLET:
                base += deep_in * (24.0 * noise.ridged(x * 6.5, y * 6.5, z * 6.5, 4, seed + 101 + k)
                                   + 12.0 * noise.fbm(x * 10.0, y * 10.0, z * 10.0, 3, seed + 131 + k))
            if base > h:
                h = base
                if h > 2.0:
                    kind = kk
                    if kk == HIGHLAND:
                        hard = max(hard, 0.72 * deep_in)
                        strata = 0.32
                    elif kk == MOSS:
                        strata = 0.20
                    else:
                        strata = 0.10

    return h, hard, strata, young, kind


@njit(parallel=True, cache=True)
def _build(dirs, ring_c, blade_a, blade_b, sentinel, south, islands,
           ring_theta, ring_half, spawn_bearing, strait_a, strait_b, seed):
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
                    d[0], d[1], d[2], ring_c, blade_a, blade_b, sentinel, south, islands,
                    ring_theta, ring_half, spawn_bearing, strait_a, strait_b, seed)
    return height, hard, strata, young, kind


def build(dirs, seed=7):
    """The designed world as fields over the cube grid: height, hard, strata, young, kind."""
    names = ("height", "hard", "strata", "young", "kind")
    return dict(zip(names, _build(dirs, RING_C, BLADE_A, BLADE_B, SENTINEL, SOUTH, ISLANDS,
                                  RING_THETA, RING_HALF, SPAWN_BEARING, STRAIT_A, STRAIT_B, seed)))


@njit(parallel=True, cache=True)
def _roughness(dirs, seed):
    out = np.empty(dirs.shape[:3], dtype=np.float32)
    for f in prange(6):
        for j in range(dirs.shape[1]):
            for i in range(dirs.shape[2]):
                x, y, z = dirs[f, j, i]
                out[f, j, i] = 8.0 * noise.fbm(x * 36.0, y * 36.0, z * 36.0, 4, seed + 70) \
                    + 3.0 * noise.fbm(x * 140.0, y * 140.0, z * 140.0, 3, seed + 71)
    return out


@njit(parallel=True, cache=True)
def _phase(dirs, seed):
    out = np.empty(dirs.shape[:3], dtype=np.float32)
    for f in prange(6):
        for j in range(dirs.shape[1]):
            for i in range(dirs.shape[2]):
                x, y, z = dirs[f, j, i]
                out[f, j, i] = 55.0 * noise.fbm(x * 2.6, y * 2.6, z * 2.6, 3, seed + 75)
    return out


def phase(dirs, seed=7):
    """How far the rock layers are shifted up or down from place to place, in metres."""
    return _phase(dirs, seed)


def roughness(dirs, seed=7):
    """Metres of small-scale unevenness, for erosion to work on."""
    return _roughness(dirs, seed)


@njit(parallel=True, cache=True)
def _ice(dirs, height, kind, south, seed):
    """Lays the southern ice cap over the eroded rock: a dome thickest at the pole, thinning to a
    margin that reaches further down where the ground under it is low (outlet glaciers)."""
    surface = height.copy()
    ice = np.zeros(height.shape, dtype=np.float32)
    for f in prange(6):
        for j in range(dirs.shape[1]):
            for i in range(dirs.shape[2]):
                x, y, z = dirs[f, j, i]
                if kind[f, j, i] != 5 and height[f, j, i] < 250.0:
                    continue
                a = angle(x, y, z, south) + 0.045 * noise.fbm(x * 6.0, y * 6.0, z * 6.0, 3, seed + 80)
                if a > 0.40:
                    continue
                rock = height[f, j, i]
                top = 170.0 + 265.0 * math.sqrt(max(1.0 - (a / 0.40) ** 2, 0.0)) \
                    + 3.0 * noise.fbm(x * 50.0, y * 50.0, z * 50.0, 3, seed + 81)
                top = top + (rock - top) * smoothstep(0.31, 0.40, a)
                top = rock + (top - rock) * smoothstep(110.0, 220.0, rock)
                if top > rock + 0.5:
                    surface[f, j, i] = top
                    ice[f, j, i] = min((top - rock) / 10.0, 1.0)
    return surface, ice


def ice(dirs, height, kind, seed=7):
    """Lays the ice cap over the eroded rock. Returns the surface and where it is ice (0..1)."""
    return _ice(dirs, height, kind, SOUTH, seed)
