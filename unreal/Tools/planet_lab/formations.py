"""Seeded habitat patches on a sphere and an eroded free-standing stone bridge."""
from itertools import product
from math import cos, dist, floor, hypot, pi, radians, sin, sqrt, tau
from random import Random

from planet_lab.botany import _Mesh


def _unit(p):
    length = hypot(*p)
    return tuple(x / length for x in p)


def _cap(center, radius, rng):
    """Uniform solid angle, including at either pole."""
    x, y, z = center
    east = _unit((-y, x, 0)) if abs(z) < .99 else _unit((0, -z, y))
    a, b, c = east
    north = (y*c-z*b, z*a-x*c, x*b-y*a)
    angle = rng.random() * tau
    height = 1 - rng.random() * (1 - cos(radius))
    width = sqrt(max(0., 1 - height*height))
    return tuple(h*height + width*(u*cos(angle) + v*sin(angle)) for h, u, v in zip(center, east, north))


def colony(habitat, species, seed, index):
    """Shared patch centers, independent offsets. A few pioneers grow between groves."""
    center = _unit(habitat["direction"])
    radius = radians(habitat["radius_deg"])
    rng = Random(seed)
    nodes = [center] + [_cap(center, radius * .8, rng) for _ in range(18)]
    rng = Random(seed + index * 1777)
    for _ in range(species["count"]):
        if rng.random() < .25:
            yield _cap(center, radius, rng)
        else:
            yield _cap(rng.choice(nodes), rng.uniform(.08, .2)*radius, rng)


def stands(habitat, radius, seed):
    """Thin each stratum in 3D. Fronds favor the sheltered edges of large canopies."""
    crowns = []
    result = {}
    species = habitat["species"]
    for i in sorted(range(len(species)), key=lambda j: species[j]["kind"] == "frond"):
        s = species[i]
        rng = Random(seed + 7919*i)
        gap = {"canopy": .71, "prism": .38, "frond": .32}[s["kind"]] * s["height_m"] / radius
        buckets = {}
        kept = []
        for p in colony(habitat, s, seed, i):
            if s["kind"] == "frond" and crowns and rng.random() < .58:
                parent, size = rng.choice(crowns)
                q = _cap(parent, .68*size, rng)
                if dist(q, _unit(habitat["direction"])) < 2*sin(radians(habitat["radius_deg"])*.5):
                    p = q
            cell = tuple(floor(x/gap) for x in p)
            nearby = product(*(range(k-1, k+2) for k in cell))
            if any(dist(p, other) < gap for key in nearby for other in buckets.get(key, ())):
                continue
            buckets.setdefault(cell, []).append(p)
            kept.append(p)
            if s["kind"] == "canopy":
                crowns.append((p, s["height_m"]/radius))
        result[i] = kept
    return result


def bridge(arch, seed):
    """Vary the ribs of an elliptical span and continue both feet below the datum."""
    m = _Mesh()
    rng = Random(seed)
    phase = rng.random()*tau
    half = arch["span_m"] * .5
    rise = arch["height_m"]
    thick = min(.32*half, .25*rise)
    depth = max(half * .45, rise * .66)
    rings = []
    bottom = m.point(half, 0, -depth - 2, 0, 0, .5)
    for i in range(-16, 177):
        t = pi * max(0, min(160, i))/160
        ca, sa = cos(t), sin(t)
        foot = max(-i, i-160, 0) / 16
        bend = .10 * sin(5*t + phase) + .06 * sin(9*t)
        radius = thick * (.61 + .84*ca*ca + bend + .43*foot)
        ring = []
        for j in range(42):
            angle = tau * j/42
            rho = radius * (1 + .12*sin(3*angle+4*t) + .06*cos(7*angle-3*t) + rng.uniform(-.025,.025))
            radial = rho*cos(angle)
            x = ca*(half + radial) + sa*half*.14
            y = rho*sin(angle) + thick*(bend + .36*sin(2*t))
            z = (rise - .62*thick + radial)*sa - depth*foot
            layer = sin(45*z/rise + bend*3) + .58*sin(118*z/rise + 3*ca)
            x += .057 * thick * layer * ca*cos(angle)
            y += .09 * thick * layer * sin(angle)
            tint = .45 + .16*layer + .12*sin(6*angle) + rng.uniform(-.06,.06)
            ring.append(m.point(x, y, z, tint, max(0, layer-.86), .5+.14*ca))
        rings.append(ring)
    tip = m.point(-half, 0, -depth-2, 0, 0, .5)
    m.shell(bottom, rings, tip)
    return m.vertices, m.colors, m.indices
