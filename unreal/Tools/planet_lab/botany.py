"""Seeded, Z-up Planet Lab silhouettes. No editor or scientific Python dependency."""
from math import cos, hypot, sin, tau
from random import Random


class _Mesh:
    def __init__(self):
        self.vertices = []
        self.colors = []
        self.indices = []

    def point(self, x, y, z, pigment, glow, tint):
        self.vertices.append((x, y, z))
        self.colors.append((pigment, glow, tint, 1.0))
        return len(self.vertices) - 1

    def shell(self, bottom, rings, tip):
        """Join CCW sections in growth order. Both poles are single shared vertices."""
        for i in range(len(rings[0])):
            j = (i + 1) % len(rings[0])
            self.indices.extend((bottom, rings[0][j], rings[0][i]))
            for lo, hi in zip(rings, rings[1:]):
                self.indices.extend((lo[i], lo[j], hi[j], lo[i], hi[j], hi[i]))
            self.indices.extend((rings[-1][i], rings[-1][j], tip))


def _prism(m, rng):
    # A tall asymmetric termination, a fan of daughter crystals and short basal teeth.
    phase = rng.uniform(0, tau)
    for k in range(10):
        angle = phase + 2.39996 * k + rng.uniform(-.15, .15)
        dx, dy = cos(angle), sin(angle)
        if k == 0:
            offset, reach, h, width = 0, .085, 1., .128
        elif k <= 5:
            offset, reach = .045, rng.uniform(.22, .34)
            h, width = rng.uniform(.48, .81), rng.uniform(.064, .097)
        else:
            offset, reach = .08, rng.uniform(.29, .40)
            h, width = rng.uniform(.20, .39), rng.uniform(.048, .075)

        n = rng.choice((5, 6, 6, 7))
        spin = rng.uniform(0, tau)
        tint = rng.uniform(.36, .64)
        bottom = m.point(dx * offset, dy * offset, -.15, 0., 0., tint)
        # Preserve straight parallel edges on the shaft. Unequal shoulder heights
        # split the crown into sloping planes with a narrow luminous bevel.
        facets = []
        for j in range(n):
            a = spin + tau * j / n
            w = width * rng.uniform(.91, 1.06)
            facets.append((w * cos(a), w * sin(a), rng.uniform(-.065, .065),
                           rng.uniform(.18, .98), tint + rng.uniform(-.1, .1)))
        rings = []
        for level, scale, bevel, pigment, glint in (
            (-.12, .74, 0., .01, 0.), (.05, 1., 0., .13, .03),
            (.74, 1., 1., .50, .09), (.785, .94, 1., .70, .82),
            (.915, .56, .32, .89, .32),
        ):
            ring = []
            for x, y, step, gleam, shade in facets:
                t = level + bevel * step
                d = offset + (reach - offset) * max(t, 0.)
                z = h * t if t > 0. else level
                ring.append(m.point(dx * d + scale * x, dy * d + scale * y, z,
                                    pigment, gleam * glint, shade))
            rings.append(ring)
        tip = m.point(dx * reach + .26 * facets[0][0], dy * reach + .26 * facets[0][1],
                      h, 1., .94, tint)
        m.shell(bottom, rings, tip)


def _canopy(m, rng):
    # One continuous skin from buttress roots through the gills, rolled lip and dome.
    phase = rng.uniform(0, tau)
    lean = rng.uniform(.033, .066)
    radius = rng.uniform(.35, .376)
    lobes = rng.choice((4, 5, 6))
    bottom = m.point(0., 0., -.15, 0., 0., .5)
    rings = []
    # radius, height, fluting, pigment, vein intensity
    for size, z, flute, pigment, glow in (
        (.123, -.11, .18, .01, 0.), (.112, .03, .27, .05, 0.),
        (.062, .17, .14, .13, .03), (.042, .39, .09, .25, .05),
        (.052, .55, .07, .34, .10), (.096, .61, .12, .50, .34),
        (.078, .636, .08, .37, .08), (.103, .69, .05, .43, .39),
        (.48 * radius, .73, .02, .60, .90), (.75 * radius, .747, 0., .73, 1.),
        (.96 * radius, .724, 0., .85, .76), (radius, .754, 0., .99, .32),
        (.97 * radius, .804, 0., .86, .10), (.75 * radius, .865, 0., .64, .04),
        (.48 * radius, .92, 0., .74, .06), (.24 * radius, .977, 0., .91, .29),
    ):
        ring = []
        bend = min(1., max(z / .69, 0.))
        cx = lean * bend * cos(phase) - .024 * sin(phase) * sin(.5 * tau * bend)
        cy = lean * bend * sin(phase) + .024 * cos(phase) * sin(.5 * tau * bend)
        for j in range(36):
            a = j * tau / 36 + phase + .21 * bend
            vein = j % 2
            fold = sin(lobes * a + phase)
            r = size * (1. + flute * sin(6 * a))
            height = z
            if z >= .69:
                q = size / radius
                r *= 1. + q * (.065 * fold + .026 * cos(3 * a))
                height += q * (.038 * sin(a - phase) + .027 * fold + .012 * sin(3 * a))
                if z <= .747:
                    height -= .022 * vein * q
            ring.append(m.point(cx + r * cos(a), cy + r * sin(a), height, pigment,
                                glow * (.13 + .87 * vein), .48 + .11 * fold + .05 * vein))
        rings.append(ring)
    tip = m.point(lean * cos(phase), lean * sin(phase), 1., 1., .45, .5)
    m.shell(bottom, rings, tip)


def _frond(m, rng):
    # Rolled margins either side of a raised midrib. The first coordinate is
    # thickness, the second is width and the third is the vein mask.
    profile = ((-.49, 0., 1.), (-.22, -.52, .02), (-.38, -1., .32),
               (.08, -.83, .04), (.35, 0., .14), (.08, .83, .04),
               (-.38, 1., .32), (-.22, .52, .02))
    phase = rng.uniform(0, tau)
    for k in range(10):
        if k < 6:
            a = phase + tau * k / 6
            reach, h, hook = rng.uniform(.35, .445), rng.uniform(.4, .62), 1.26
        elif k < 9:
            a = phase + tau * (k - 5.73) / 3
            reach, h, hook = rng.uniform(.19, .29), rng.uniform(.69, .89), .65
        else:
            a, reach, h, hook = phase + 1.3, .068, 1., .36
        a += rng.uniform(-.15, .15)
        dx, dy = cos(a), sin(a)
        twist = rng.uniform(-.52, .52)
        width = rng.uniform(.069, .097) if k < 9 else .061
        tint = rng.uniform(.33, .67)
        base = .12 * reach
        bottom = m.point(base * dx, base * dy, -.15, 0., 0., tint)
        rings = []
        for t, scale in ((0., .31), (.13, .56), (.30, .87), (.49, 1.),
                         (.67, .92), (.82, .66), (.94, .32)):
            # Transport the cross section along the tangent, including drooping tips.
            d = base + (reach - base) * t * t
            z = -.1 + (h + .1) * t * (1. + hook * (1. - t))
            run = 2 * (reach - base) * t
            rise = (h + .1) * (1. + hook * (1. - 2 * t))
            length = hypot(run, rise)
            c, s = cos(twist * t), sin(twist * t)
            ring = []
            for u, v, vein in profile:
                normal = width * scale * (u * c - v * s)
                side = width * scale * (v * c + u * s)
                r = d + normal * rise / length
                ring.append(m.point(dx * r - dy * side, dy * r + dx * side,
                                    z - normal * run / length, t, vein * t, tint + .08 * v))
            rings.append(ring)
        tip = m.point(reach * dx, reach * dy, h, 1., .90, tint)
        m.shell(bottom, rings, tip)


def mesh(kind: str, seed: int):
    """Return vertices, RGBA masks and flat outward CCW triangles, rooted at Z=0.

    R blends root to tip, G marks luminous tissue or crystal facets, B varies
    pigment around 0.5. Each crystal or blade is a separate closed shell.
    """
    builders = {"prism": _prism, "canopy": _canopy, "frond": _frond}
    if kind not in builders:
        raise ValueError(f"Unknown botanical mesh: {kind!r}")
    model = _Mesh()
    builders[kind](model, Random(seed))
    return model.vertices, model.colors, model.indices
