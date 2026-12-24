"""The cube-sphere grid the planet builder uses, in numpy/numba.

Six faces, each with a normal N and two edge directions U and V. A point (u, v) in -1..1 on a face
looks along normalize(N + U tan(u pi/4) + V tan(v pi/4)): the tangent warp makes grid cells nearly
equal in area. The same faces, order and warp as PerihelionPlanetBuilder.cpp, so a height stored at
grid point (face, i, j) is exactly the height of the mesh vertex there.

A height field is an array [6, n+1, n+1] (v index first, then u): grid points, edges shared by
neighbouring faces.
"""
import math
from functools import lru_cache

import numpy as np
from numba import njit, prange

FACES = np.array([
    [[1, 0, 0], [0, 1, 0], [0, 0, 1]], [[-1, 0, 0], [0, 0, 1], [0, 1, 0]],
    [[0, 1, 0], [0, 0, 1], [1, 0, 0]], [[0, -1, 0], [1, 0, 0], [0, 0, 1]],
    [[0, 0, 1], [1, 0, 0], [0, 1, 0]], [[0, 0, -1], [0, 1, 0], [1, 0, 0]],
], dtype=np.float64)                      # [face][N, U, V][xyz]
QUARTER_PI = math.pi / 4.0


def directions(n):
    """Unit directions of every grid point: [6, n+1, n+1, 3]."""
    t = np.tan(np.linspace(-1.0, 1.0, n + 1) * QUARTER_PI)
    out = np.empty((6, n + 1, n + 1, 3))
    for f in range(6):
        normal, u, v = FACES[f]
        p = normal[None, None, :] + u[None, None, :] * t[None, :, None] + v[None, None, :] * t[:, None, None]
        out[f] = p / np.linalg.norm(p, axis=2, keepdims=True)
    return out


@njit(cache=True)
def locate(x, y, z):
    """Direction -> (face, u, v) with u, v in -1..1."""
    ax, ay, az = abs(x), abs(y), abs(z)
    if ax >= ay and ax >= az:
        face = 0 if x > 0 else 1
    elif ay >= az:
        face = 2 if y > 0 else 3
    else:
        face = 4 if z > 0 else 5
    n = FACES[face, 0]
    eu = FACES[face, 1]
    ev = FACES[face, 2]
    along = x * n[0] + y * n[1] + z * n[2]
    u = math.atan((x * eu[0] + y * eu[1] + z * eu[2]) / along) / QUARTER_PI
    v = math.atan((x * ev[0] + y * ev[1] + z * ev[2]) / along) / QUARTER_PI
    return face, u, v


@njit(cache=True)
def sample(field, x, y, z):
    """Bilinear height along a direction."""
    n = field.shape[1] - 1
    face, u, v = locate(x, y, z)
    gu = min(max((u + 1.0) * 0.5 * n, 0.0), n - 1e-9)
    gv = min(max((v + 1.0) * 0.5 * n, 0.0), n - 1e-9)
    i, j = int(gu), int(gv)
    fu, fv = gu - i, gv - j
    a = field[face, j, i] * (1 - fu) + field[face, j, i + 1] * fu
    b = field[face, j + 1, i] * (1 - fu) + field[face, j + 1, i + 1] * fu
    return a * (1 - fv) + b * fv


@lru_cache(maxsize=8)
def edge_indices(n):
    """Group matching edge and corner samples with integer cube coordinates, O(n) storage."""
    line = np.arange(n + 1)
    end = np.full_like(line, n)
    i = np.concatenate((line, line, np.zeros(n - 1, dtype=int), end[1:-1]))
    j = np.concatenate((line * 0, end, line[1:-1], line[1:-1]))
    keys = np.stack([n * normal + (2*i[:, None]-n) * u + (2*j[:, None]-n) * v
                     for normal, u, v in FACES])
    _, inverse = np.unique(keys.reshape(-1, 3), axis=0, return_inverse=True)
    inverse = inverse.ravel()
    return j, i, inverse, np.bincount(inverse)


def weld(field, *, maximum=False):
    """Unify shared vertices. Preserve the stronger channel when joining river masks."""
    j, i, inverse, count = edge_indices(field.shape[1] - 1)
    values = field[:, j, i].ravel()
    if maximum:
        merged = np.full(len(count), -np.inf)
        np.maximum.at(merged, inverse, values)
    else:
        merged = np.bincount(inverse, weights=values) / count
        if np.issubdtype(field.dtype, np.integer):
            merged = np.rint(merged)
    field[:, j, i] = merged[inverse].reshape(6, -1)
    return field


def filter_faces(field, radius, operation):
    """Filter with adjoining faces beyond each edge. The boundary row itself is shared."""
    n = field.shape[1] - 1
    if not 0 < radius < n / 2:
        raise ValueError("Invalid cube filter radius")
    out = np.empty_like(field)
    # Project only the halo to the dominant neighbouring face, including corner wedges.
    coords = np.arange(-radius, n + radius + 1)
    j, i = np.where((coords[:, None] < 0) | (coords[:, None] > n) |
                    (coords[None, :] < 0) | (coords[None, :] > n))
    t = np.tan((coords / n - 0.5) * math.pi / 2)
    for face, (normal, u, v) in enumerate(FACES):
        tile = np.pad(field[face], radius)
        rays = normal + t[i, None] * u + t[j, None] * v
        other = (rays @ FACES[:, 0].T).argmax(axis=1)
        local = np.einsum('ijk,ik->ij', FACES[other], rays)
        uv = (np.arctan2(local[:, 1:], local[:, :1]) * (2 / math.pi) + 0.5) * n
        x, y = np.rint(uv).astype(np.intp).T
        tile[j, i] = field[other, y, x]
        out[face] = operation(tile)[radius:-radius, radius:-radius]
    return weld(out)
