"""Find a repeatable land-to-sea walk for the real player's -PerihelionStart."""
import argparse
from pathlib import Path
import struct
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Tools"))
from planet_lab.recipe import read
from terrain.cube import FACES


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


def coast(path):
    """Return a unit vector for a dry start facing a swimmable coast."""
    path = Path(path)
    recipe = read(path.with_name("recipe.json"))
    if not recipe.get("sea_fraction"):
        raise ValueError("Expected a rocky world with an ocean")
    radius = recipe["radius_m"]
    with path.open("rb") as f:
        magic, n, low, high = struct.unpack("<4siff", f.read(16))
        if (magic != b"EPHF" or n not in (128, 256, 512, 1024)
                or path.stat().st_size != 16 + 36*(n+1)**2 or not low < high):
            raise ValueError("Invalid Planet Lab height field")
        raw = np.fromfile(f, "<u2", 6*(n+1)**2).reshape(6, n+1, n+1)
    field = raw.astype(float) * ((high-low)/65535) + low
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
    if not safe.any():
        raise ValueError(f"No walkable coast outside habitats for {path}")
    slope = np.mean(abs(h[1] - (7-metres)*.32), axis=1)
    cross = np.max(abs(h[0] - h[2]), axis=1)
    sun = p @ [.796, .605, 0.]
    best = np.argmin(np.where(safe, slope + cross - 2*sun, np.inf))
    return tuple(_unit(line[best, 2]).tolist())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("field", type=Path, help="Planet Lab terrain.ephf")
    print(",".join(f"{x:.9f}" for x in coast(parser.parse_args().field)))
