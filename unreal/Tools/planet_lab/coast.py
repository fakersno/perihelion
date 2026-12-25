"""Choose a sunlit coastal route and sample it with Perihelion's real camera."""
import math
from pathlib import Path
import struct

import numpy as np

from planet_lab.recipe import read, validate
from terrain.cube import FACES

SHOTS = ("dry", "wade", "dive")
SUN = np.array([.796, .605, 0.])  # Planet Lab at capture time zero


def evening_seconds(direction, elevation):
    """Approximate local sunset on an untilted Lab world. None selects midnight."""
    x, y, _ = direction
    hour = math.pi
    if elevation is not None:
        projection = math.hypot(x, y)
        vertical = math.sin(math.radians(elevation))
        if not -90 <= elevation <= 90 or projection < 1.e-6 or abs(vertical) > projection:
            raise ValueError(f"Sun cannot reach {elevation} degrees at this latitude")
        hour = math.acos(vertical / projection)
    # Retrograde revolution and spin both contribute to the apparent day.
    phase = (.65 - math.atan2(y, x) + hour) % math.tau
    return round(phase / (math.tau/1800 + math.tau/18000), 3)


def shore_start(field, period):
    """Recompute the walkable, dry end of the route from the verified height field."""
    recipe, terrain = read_field(field)
    if "ring" in recipe:
        raise ValueError("Coastal time presets require an untilted world")
    dry = shore_photos(recipe, terrain).splitlines()[0]
    direction = tuple(map(float, dry.split('|')[3].split(',')))
    angles = {"sunset": -5, "night": -28, "midnight": None}
    if period == "day":
        return direction, 0.
    if period not in angles:
        raise ValueError("Unknown time of day")
    return direction, evening_seconds(direction, angles[period])


def _unit(v):
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


def _shore(field):
    """Seed the search at every sea-level crossing along either grid axis."""
    n = field.shape[-1] - 1
    crossings = []
    for swap in (False, True):
        grid = field.swapaxes(1, 2) if swap else field
        f, j, i = np.nonzero(np.diff(grid > 0, axis=2))
        a, b = grid[f, j, i], grid[f, j, i + 1]
        u, v = np.tan((np.array([i + a/(a-b), j]) / n - .5) * np.pi/2)
        normal, x, y = FACES[f].transpose(1, 0, 2)
        if swap:
            u, v = v, u
        crossings.append(_unit(normal + x * u[:, None] + y * v[:, None]))
    return np.concatenate(crossings)


def _heights(field, directions):
    """Estimate candidate heights with Catmull-Rom. The real player tests mesh contact."""
    n = field.shape[-1] - 1
    face = np.argmax(directions @ FACES[:, 0].T, axis=-1)
    local = np.einsum("...ij,...j->...i", FACES[face], directions)
    uv = (.5 + 2/np.pi * np.arctan(local[..., 1:] / local[..., :1])) * n
    ij = uv.astype(int)
    t = uv - ij
    w = np.stack([t*(-.5+t*(1-.5*t)), 1+t*t*(-2.5+1.5*t),
                  t*(.5+t*(2-1.5*t)), t*t*(-.5+.5*t)], axis=-1)
    i, j = np.moveaxis(ij.clip(1, n-2), -1, 0)
    h = sum(field[face, j+b-1, i+a-1] * w[..., 0, a] * w[..., 1, b]
            for a in range(4) for b in range(4))
    return np.where(((ij >= 1) & (ij <= n-2)).all(axis=-1), h, np.nan)


def _surface(field, directions, radius):
    """Match TriangleHeightM: interpolate reciprocal depth in the projected quad."""
    n = field.shape[1] - 1
    d = _unit(directions)
    face = np.argmax(d @ FACES[:, 0].T, axis=-1)
    local = np.einsum("...ij,...j->...i", FACES[face], d)
    depth = local[..., 0]
    uv = local[..., 1:] / depth[..., None]
    step = np.pi / (2*n)
    ij = np.floor((np.arctan(uv) + np.pi/4) / step).astype(int).clip(0, n-1)
    lo = np.tan(ij * step - np.pi/4)
    hi = np.tan((ij + 1) * step - np.pi/4)
    u, v = np.moveaxis((uv - lo) / (hi - lo), -1, 0)
    i, j = np.moveaxis(ij, -1, 0)

    def inv(a, b):
        length = np.sqrt(1 + (lo, hi)[a][..., 0]**2 + (lo, hi)[b][..., 1]**2)
        return length / (radius + field[face, j+b, i+a])

    edge = np.where(u > v, inv(1, 0), inv(0, 1))
    weighted = (1-np.maximum(u, v))*inv(0, 0) + abs(u-v)*edge + np.minimum(u, v)*inv(1, 1)
    return 1/(weighted*depth) - radius


def read_field(path):
    path = Path(path)
    recipe = read(path.with_name("recipe.json"))
    if not recipe.get("sea_fraction"):
        raise ValueError("Expected a rocky world with an ocean")
    with path.open("rb") as f:
        header = f.read(16)
        if len(header) != 16:
            raise ValueError("Truncated Planet Lab height field")
        magic, n, low, high = struct.unpack("<4siff", header)
        if (magic != b"EPHF" or n not in (128, 256, 512, 1024)
                or path.stat().st_size != 16 + 36*(n+1)**2 or not -2000 < low < high < 2000):
            raise ValueError("Invalid Planet Lab height field")
        raw = np.fromfile(f, "<u2", 6*(n+1)**2).reshape(6, n+1, n+1)
    return recipe, raw.astype(float) * ((high-low)/65535) + low


def safe_detail(field, radius, eye, target, elevation, aim):
    """Translate the vista's clearances to UE's two solid-surface offsets."""
    dirs = _unit(np.array([eye, target], dtype=float))
    bed = _surface(field, dirs, radius)
    # Keep the intended height over the visible surface. A submerged zero
    # aim also needs to clear the waves.
    offsets = np.array([elevation, aim], dtype=float)
    offsets = np.where(bed < 0, np.maximum(offsets, [2., 1.]) - bed, offsets)

    # Sample the entire chord at intervals of about half a metre. At each
    # fixed direction the chord radius is a weighted harmonic mean times
    # the length of the unnormalised direction. Raising both endpoints by
    # delta increases that mean by at least delta, preserving the height
    # difference and both landmark directions.
    steps = max(2, int(np.ceil(2 * radius * np.linalg.norm(dirs[1]-dirs[0]))))
    t = np.linspace(0., 1., steps + 1)
    weights = np.column_stack((1-t, t))
    line = weights @ dirs
    scale = np.linalg.norm(line, axis=1)
    chord = scale / (weights @ (1 / (radius + bed + offsets)))
    barrier = radius + np.maximum(_surface(field, line, radius), 0.)
    # Taper the two-metre ridge margin to zero at the endpoints so a
    # clear sight line can still aim exactly at a ground feature.
    margin = np.minimum(2., np.minimum(t, 1-t) * steps * .5)
    lift = max(0., np.max((barrier + margin - chord) / scale))
    return tuple(offsets + lift)


def _candidates(recipe, field):
    radius = recipe["radius_m"]
    p = _shore(field)
    if habitat := (recipe.get("habitat") or recipe.get("ecology")):
        # Keep the route away from the landmark. The original two coast
        # baselines excluded 17 degrees around the same local direction.
        avoid = np.deg2rad(habitat.get("radius_deg", 17) + 5) + 45/radius
        p = p[p @ _unit(np.asarray(habitat["direction"])) < np.cos(avoid)]
    # PlaceAtStart faces the projection of local +X onto the tangent plane.
    p = p[np.abs(p[:, 0]) < .99]
    front = _unit(np.array([1, 0, 0]) - p * p[:, :1])
    # Most shorelines face the wrong way or are too shallow. Reject them
    # before allocating the full three-track profile at high resolutions.
    keep = ((_heights(field, p - front * (7/radius)) > 1)
            & (_heights(field, p + front * (6/radius)) < -1)
            & (_heights(field, p + front * (17/radius)) < -3))
    p, front = p[keep], front[keep]
    right = np.cross(p, front)
    # Start 7 m inland. Leave room for a return landing and a swim past the surf.
    metres = np.array([-10, -4, 0, 4, 7, 10, 13, 18, 24, 31])
    line = p[:, None, :] + front[:, None, :] * ((metres-7)/radius)[None, :, None]
    h = np.stack([_heights(field, line + right[:, None, :] * (d/radius)) for d in (-2, 0, 2)])
    safe = (np.isfinite(h).all(axis=(0, 2)) & (h[:, :, 2] > 1).all(axis=0)
            & (h[:, :, 6] < -1).all(axis=0) & (h[:, :, 8:] < -3).all(axis=(0, 2))
            & (np.abs(np.diff(h, axis=2)/np.diff(metres)) < .6).all(axis=(0, 2)))
    slope = np.mean(abs(h[1] - (7-metres)*.32), axis=1)
    cross = np.max(abs(h[0] - h[2]), axis=1)
    sun = p @ SUN
    ranked = np.argsort(slope + cross - 2*sun, kind="stable")
    return _unit(line[ranked[safe[ranked]], 2])


def coast(path):
    """Dry start for the real player's -PerihelionStart. Preserve existing drive baselines."""
    starts = _candidates(*read_field(path))
    if not len(starts):
        raise ValueError(f"No walkable coast outside habitats for {path}")
    return tuple(starts[0].tolist())


def survey(path):
    """UE PhotoList rows on a single sunlit walk from dry land into the ocean."""
    return shore_photos(*read_field(path))


def shore_photos(recipe, field):
    validate(recipe)  # Only a schema-checked body id may enter the capture protocol.
    radius = recipe["radius_m"]
    starts = _candidates(recipe, field)
    # Verify the actual triangles every half metre along the walk and 2 m
    # either side. A smooth spline can hide steep faces or a second crossing.
    step = .5
    metres = np.arange(0., 30. + step, step)
    surf, dive = np.searchsorted(metres, (16, 24))
    offsets = np.array([-2., 0., 2.])
    for start in starts[starts @ SUN > .35]:
        front = _unit(np.array([1., 0., 0.]) - start * start[0])
        line = _unit(start + front * (metres[:, None]/radius))
        tracks = line + np.cross(start, front) * (offsets[:, None, None]/radius)
        h = _surface(field, tracks, radius)
        if (np.min(h[:, 0]) < 1 or np.max(h[:, dive:]) > -3.5
                or np.max(abs(np.diff(h, axis=1))) > .6 * step
                or np.max(abs(np.diff(h, axis=0))) > .45 * (offsets[1]-offsets[0])
                or np.any(np.count_nonzero(np.diff(h > 0, axis=1), axis=1) != 1)):
            continue
        floor = h[1]
        # Stand in knee-deep water with at least three metres of open
        # water before the sight line reaches the surf.
        wade = np.argmin(abs(floor[metres <= 13] + .65))
        if not -.85 <= floor[wade] <= -.45:
            continue

        def direction(i):
            return ",".join(f"{v:.9f}" for v in line[i])

        def shot(name, eye, target, aim):
            # Both heights are relative to the local solid surface, including
            # the seabed. Keep the first two sights just above mean sea level.
            return (f"{name}|0|lab_{recipe['id']}|{direction(eye)}|1.650|"
                    f"at:{direction(target)},{aim:.3f}|85|0,0|0\n")

        return (shot(SHOTS[0], 0, surf, .1 - floor[surf])
                + shot(SHOTS[1], wade, surf, .1 - floor[surf])
                + shot(SHOTS[2], dive, -1, .35))
    raise ValueError(f"No sunlit, walkable land-to-sea route for {recipe['id']}")
