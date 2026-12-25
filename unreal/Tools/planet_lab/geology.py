"""Continuous planet-local geology, sampled on Perihelion's welded cube sphere."""
import math
import struct

import numpy as np
from numba import njit, prange

import cube
import noise


@njit(parallel=True, cache=True)
def _base(dirs, seed, frequency, warp):
    out = np.empty((4, *dirs.shape[:3]), np.float32)
    for j in prange(dirs.shape[0] * dirs.shape[1]):
        f, row = divmod(np.int64(j), dirs.shape[1])
        for i in range(dirs.shape[2]):
            x, y, z = dirs[f, row, i]
            q = noise.fbm(x * 4, y * 4, z * 4, 5, seed + 1013)
            r = noise.fbm(z * 5, x * 5, y * 5, 4, seed + 337)
            u = x * frequency + warp * q
            v = y * frequency + warp * r
            w = z * frequency + warp * (r - q)
            out[0, f, row, i] = noise.fbm(u, v, w, 6, seed)
            out[1, f, row, i] = noise.ridged(u * 2.8, v * 2.8, w * 2.8, 5, seed + 593)
            out[2, f, row, i] = q
            out[3, f, row, i] = r
    return out


def smooth(lo, hi, x):
    t = np.clip((x - lo) / (hi - lo), 0, 1)
    return t * t * (3 - 2 * t)


def _fjord(u, v, q, r, width):
    """Glacial trough, from an inland cirque at -u to the open shelf at +u."""
    # The glacier overdeepens its middle reach, widening towards the coast.
    # Round the headwall and leave a broad floor between the steep flanks.
    across = v - .117*np.sin(3.6*u + .72*q) - .035*np.sin(7*u + 1.4*r)
    mouth = smooth(.28, 1.06, u + .19*q)
    half = .165 + .091*mouth + .024*np.sin(3.3*u + 2*r) + .052*q
    edge = np.hypot(across / half, np.minimum(0., u + .66) / .25)
    bed = -.80 + .16*mouth + .13*smooth(.3, .9, -u) + .08*r
    massif = (.55 + .45*r - .19*q) * (1 - smooth(.22, .97, np.abs(across)))
    massif *= 1 - .82*mouth
    # Lateral moraines follow the ice margin but break up at the outlet.
    ridge = np.exp(-((edge - 1.06 - .14*r) / .17)**2)
    ridge *= (1 - mouth) * smooth(-.36, .17, q - .34*r)
    massif += .16*ridge
    mineral = .64*ridge
    # Smaller tributary glaciers leave higher beds. Their cirques close
    # inland and the meltwater drops onto fans at the main valley wall.
    for side, junction, reach, skew, breadth in (
            (1., -.31, .65, .49, .127), (-1., .08, .53, .83, .097), (1., .46, .42, .63, .082)):
        t = side*across
        along = u - junction + t*(skew + .23*r + .24*t) - .12*q
        branch = np.hypot(along / breadth, np.maximum(0., t - reach) / .16)
        cut = smooth(.08, .24, t) * (1 - smooth(.1, 1.36, branch))
        sill = .04 + .32*t + .11*r
        massif -= cut * np.maximum(0., massif - sill)
        fan = np.exp(-((t / half - .68) / .39)**2 - ((along - .026) / (.9*breadth))**2)
        bed += .26*fan
        mineral += fan
    wall = smooth(.13, 1.3, edge)
    form = bed + wall*(massif - bed)
    # A submerged sill carries an asymmetric outwash bar. Preserve a
    # deeper passage along the opposite bank as the channel reaches sea.
    shoal = np.exp(-((u - .79 + .26*across + .18*q) / .22)**2)
    shoal *= np.exp(-((across / half + .56) / .5)**2)
    form += .32*shoal
    mineral += shoal + .36*np.exp(-((edge - .73) / (.14*width))**2)
    return form, mineral


def _feature(dirs, feature, q, r, warp):
    axis = np.asarray(feature["direction"], dtype=float)
    axis /= np.linalg.norm(axis)
    east = np.cross([0, 0, 1] if abs(axis[2]) < .99 else [1, 0, 0], axis)
    east /= np.linalg.norm(east)
    north = np.cross(axis, east)
    angle = math.radians(feature["rotation_deg"])
    right = east * math.cos(angle) + north * math.sin(angle)
    up = np.cross(axis, right)
    span = math.radians(feature["radius_deg"])
    # Azimuthal equidistant coordinates keep every feature continuous across faces.
    dot = dirs @ axis.astype("f")
    dist = np.arccos(np.clip(dot, -1, 1))
    scale = dist / (span * np.maximum(np.sin(dist), 1e-5))
    u, v = (dirs @ right.astype("f")) * scale, (dirs @ up.astype("f")) * scale
    u += q * warp * .38
    v += r * warp * .38
    d = np.hypot(u, v)
    fade = 1 - smooth(1.0, 1.45, dist / span)
    kind = feature["kind"]
    width = feature.get("accent_width", 1)
    if kind == "rift":
        y = np.abs(v + .14 * np.sin(4 * u) + .11 * q)
        form = .29 * np.exp(-((y - .24) / .14)**2) - .94 * np.exp(-(y / .13)**2)
        mineral = np.exp(-(y / (.055 * width))**2)
    elif kind == "caldera":
        form = .85 * np.exp(-((d - .78) / .18)**2) - .79 * (1 - smooth(.37, .76, d))
        form += .52 * np.exp(-(d / .15)**2)
        mineral = np.exp(-((d - .51) / (.09 * width))**2) + .6 * np.exp(-(d / (.13 * width))**2)
    elif kind == "crown":
        wave = np.cos(11 * np.arctan2(v, u) + 2 * d + 2 * q)
        form = (.62 + .39 * wave + .36 * r) * np.exp(-((d - .73) / .13)**2) - .28 * np.exp(-(d / .5)**2)
        mineral = .4 * np.exp(-((d - .60) / (.06 * width))**2)
    elif kind == "lagoon":
        # A breached crescent reef with two broken sand bars, a tidal cut
        # on the lee side and a shallow central basin.
        rad = np.hypot(u, v * 1.19)
        theta = np.arctan2(v, u)
        rim = rad - .71 - .045*np.sin(4*theta + q*3) - .052*np.sin(7*theta + 2*r)
        edge = smooth(.26, .48, rad)
        breakwater = edge * smooth(-.74, -.28, v + .36*u + .39*q)
        form = -.59 * (1-smooth(.36, .69, rad))
        form += (.79 + .62*r + .26*np.sin(14*theta)) * np.exp(-(rim/.135)**2) * breakwater
        form += .19*np.exp(-((rim-.2)/.065)**2) * edge
        mineral = np.exp(-((rim+.095)/(.082*width))**2) * breakwater
    elif kind == "escarpment":
        # The valley tapers into a fork between offset, stepped walls.
        along = u + .19*q
        bend = .14*np.sin(4*along) + .06*np.sin(9*along + 3*r)
        delta = v - bend + .15*r
        branch = .56 * np.maximum(0., along+.24)**1.32
        edge = np.minimum(np.abs(delta), np.abs(delta-branch))
        bench = smooth(.12, .175, edge) + .4*smooth(.29, .325, edge)
        form = (.65*bench-.4) * (1-smooth(.39,.87,edge)) * (1 + .57*q)
        mineral = np.exp(-((edge-.145)/(.038*width))**2) + .56*np.exp(-(edge/(.04*width))**2)
    elif kind == "fjord":
        # Limit the extra work to the spherical cap. The broad ice flow
        # follows less of the high frequency terrain warp than a rift.
        mask = fade > 0
        form = np.zeros_like(fade)
        mineral = np.zeros_like(fade)
        qa = np.broadcast_to(q, mask.shape)[mask]
        ra = np.broadcast_to(r, mask.shape)[mask]
        form[mask], mineral[mask] = _fjord(
            u[mask] - .25*warp*qa, v[mask] - .24*warp*ra, qa, ra, width)
    elif kind == "mesa":
        edge = (np.abs(u)**3 + np.abs(v * 1.25)**3)**(1/3)
        form = .68 * (1 - smooth(.53, .76, edge)) + .3 * (1 - smooth(.74, 1, edge))
        mineral = np.exp(-((edge - .71) / (.075 * width))**2)
    elif kind == "vortex":
        spiral = np.sin(3 * np.arctan2(v, u) + d * 17 + q * 2)
        arms = smooth(.06, .23, d) * (1 - smooth(.67, 1.08, d))
        form = arms * (.24 + .45 * spiral) - .62 * np.exp(-(d / .14)**2)
        mineral = arms * smooth(1 - .38 * width**2, 1, spiral)
    else:
        raise ValueError(kind)
    # Break up the seam into outcrops, using a continuous planetary field.
    return form * fade * feature["strength"], mineral * fade * np.clip(.88 + .94*r + .46*q, .23, 1)


def _area_weights(n):
    # Solid angle Jacobian of the tangent-warped cube. Trapezoid weights
    # avoid counting the welded borders twice in coverage measurements.
    t = np.tan(np.linspace(-np.pi/4, np.pi/4, n + 1))**2
    area = (1 + t[:, None]) * (1 + t) / (1 + t[:, None] + t)**1.5
    area[[0, -1]] *= .5
    area[:, [0, -1]] *= .5
    return area / (6 * area.sum())


@njit(parallel=True, cache=True)
def _outcrops(dirs, height, radius, amount, seed):
    # Fracture planes cut the exposed beds. A low-frequency fold deflects
    # them, so the same joint orientation carries across an entire headland.
    # Do not cut beaches, submerged shelves or the lowest valley floors.
    n = dirs.shape[1] - 1
    freq = min(radius / 165., n * .12)
    for j in prange(6 * (n+1)):
        f, row = divmod(np.int64(j), n+1)
        for i in range(n+1):
            h = height[f, row, i]
            if h <= 5.:
                continue
            t = min(1., (h - 5.) / 62.)
            x, y, z = dirs[f, row, i]
            fold = noise.perlin(x*9., y*9., z*9., seed+677)
            u, v, w = x*freq+fold, y*freq-.4*fold, z*freq+.72*fold
            crest = noise.ridged(u, v, w, 3, seed+1427)
            cleft = noise.perlin(2.1*u+.4*w, .62*v, w-.9*u, seed+1777)
            joint = math.exp(-abs(cleft)*16.)
            # At full intensity the deepest crack is shallower than the
            # overlying bed. The adjustment cannot create new islands.
            strength = amount * t*t*(3.-2.*t) * min(32., .65*h)
            height[f, row, i] += strength * (.94*(crest-.58) - .41*joint)


def _set_sea_level(height, area, sea):
    # Use the true surface area of the cube sphere, including after erosion.
    lo, hi = float(height.min()), float(height.max())
    for _ in range(23):
        mid = (lo + hi) * .5
        if ((height < mid) * area).sum() < sea:
            lo = mid
        else:
            hi = mid
    height -= (lo + hi) * .5


def _watersheds(height, q, r, veins, recipe, area):
    """Bake drainage once. The runtime consumes the existing height and flow channels."""
    import erode

    t, radius = recipe["terrain"], recipe["radius_m"]
    amount = t["erosion"]
    # Bound Priority-Flood memory on high resolution worlds. Carry the incision
    # back to the fine grid, preserving the original ridges between channels.
    stride = 1
    while (height.shape[1] - 1) // stride > 512 and (height.shape[1] - 1) % (2 * stride) == 0:
        stride *= 2
    sample = np.s_[:, ::stride, ::stride]
    old = height[sample]
    incised, drainage = erode.run(
        old, steps=6, dt=620., radius_m=radius, sea_level=-.002 * radius,
        hard=.65 * smooth(-.15, .32, q[sample]), phase=r[sample] * (.006 * radius),
        spacing=radius * .0048, strata=np.full_like(old, t["terraces"]),
        young=.5 * np.clip(veins[sample], 0, 1), quiet=True)
    # Weight by catchment area in m², never by raw texel count.
    cell = 4 * np.pi * radius**2 / (6 * (old.shape[1] - 1)**2 + 2)
    source = max(4 * cell, .00065 * radius**2)
    flow = smooth(0, 1, np.log(np.maximum(1, drainage / source)) / np.log(40.))
    delta = incised - old
    while stride > 1:
        delta, flow = erode.upsample(delta), erode.upsample(flow)
        stride //= 2
    # Sediment settles on the submerged shelf and low banks at river mouths.
    apron = flow * (1 - smooth(0, radius * .003, abs(height)))
    height += amount * (delta + apron * (.00049 * radius))
    _set_sea_level(height, area, recipe["sea_fraction"])
    return amount * flow


def generate(recipe, n):
    dirs = cube.directions(n).astype("f")
    t = recipe["terrain"]
    base, ridges, q, r = _base(dirs, recipe["seed"], t["frequency"], t["warp"])
    peaks = smooth(-.09, .28, base + q * .26) * (ridges - .28)
    h = 1.68 * base + peaks * t["ridges"] * 1.3 + .08 * r
    veins = np.zeros_like(h)
    for feature in recipe["landmarks"]:
        delta, mineral = _feature(dirs, feature, q, r, t["warp"])
        h += delta
        veins = np.maximum(veins, mineral)
    # Continuous steps with exposed layers, no discontinuous floor() cliffs.
    phase = 2 * np.pi * (h * 6 + q * .48)
    strata = (.5 + .5 * np.cos(phase))**5
    h -= t["terraces"] * np.sin(phase) / (12 * np.pi)
    h = cube.weld(h)
    sea = recipe["sea_fraction"]
    area = _area_weights(n)
    if sea:
        _set_sea_level(h, area, sea)
    relief = t["relief"]
    height = recipe["radius_m"] * .15 * np.tanh(h * (relief / .15))
    flow = np.zeros_like(h)
    if t.get("erosion", 0):
        flow = _watersheds(height, q, r, veins, recipe, area)
    if t.get("fractures", 0):
        _outcrops(dirs, height, recipe["radius_m"], t["fractures"], recipe["seed"])
    if t.get("erosion", 0) or t.get("fractures", 0):
        # Keep frost, soil and the erosion-adjusted shoreline in the same frame.
        h = np.arctanh(np.clip(height / (recipe["radius_m"] * .15), -.99999, .99999)) * (.15 / relief)
    cover = smooth(-.41, .62, h + .39 * q + .14 * r + .13 * strata)
    cap = np.abs(dirs[..., 2]) + .27 * h + .23 * q
    ice = smooth(1.18 - .78 * t["frost"], 1.38 - .78 * t["frost"], cap) * min(1, 4 * t["frost"])
    young = np.maximum(veins, strata * .38 * t["terraces"] * smooth(-.4, .24, r))
    fields = dict(height=height, flow=flow, young=young, ice=ice, cover=cover)
    for k, field in fields.items():
        if not np.isfinite(field).all():
            raise ValueError(f"Non-finite field: {k}")
        fields[k] = cube.weld(field if k == "height" else np.clip(field, 0, 1))
    exposed = height > 0 if sea else np.ones_like(height, dtype=bool)
    metrics = {
        "sea_fraction": round(float((area * ~exposed).sum()), 5),
        "accent_fraction": round(float((area * exposed * (young > .25)).sum()), 5),
        "height_m": [round(float(v), 2) for v in (height.min(), height.max())],
        "warnings": [],
    }
    if metrics["accent_fraction"] < .002:
        metrics["warnings"].append("Little visible accent. Check if the sea hides the landmark.")
    return fields, metrics


def encode(fields):
    h = fields["height"]
    lo, hi = float(h.min()) - 1, float(h.max()) + 1
    data = struct.pack("<4siff", b"EPHF", h.shape[1]-1, lo, hi)
    data += np.rint((h - lo) * (65535 / (hi - lo))).astype("<u2").tobytes()
    return data + b"".join(np.rint(fields[k] * 255).astype("u1").tobytes()
                           for k in ("flow", "young", "ice", "cover"))
