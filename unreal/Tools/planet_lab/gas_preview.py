"""Offline zonal clouds and equatorial rings in the same frame as the rock study."""
import math

import numpy as np
from numba import njit, prange

import noise


@njit(parallel=True, cache=True)
def bands(size, scale, tilt, azimuth, side, seed, count, turbulence, storm):
    """Belt pigment, high cloud and vortex masks in screen coordinates."""
    out = np.zeros((3, size, size), np.float32)
    c, s = math.cos(tilt), math.sin(tilt)
    ca, sa = math.cos(azimuth), math.sin(azimuth)
    phase = (seed * 2.39996323) % (2 * math.pi)
    for j in prange(size):
        for i in range(size):
            u = (i + 0.5 - size / 2) / scale
            v = (size / 2 - j - 0.5) / scale
            if u * u + v * v >= 1:
                continue
            w = side * math.sqrt(1 - u * u - v * v)
            f = c * w - s * v
            x, y, z = ca * f + side * sa * u, sa * f - side * ca * u, s * w + c * v

            # Twist the belts around an oblate storm, using only sphere-local
            # coordinates so that the jets stay continuous across the poles.
            q = noise.fbm(4 * x, 4 * y, 9 * z, 4, seed)
            a = (y - .10) / (.13 + .19 * storm)
            b = (z - .15) / (.08 + .11 * storm)
            r = math.sqrt(a*a + b*b + 16 * (1 - x)**2)
            twist = 7 * storm * math.exp(-.75 * r*r)
            lat = z + (.08 + .11 * storm) * (a * math.sin(twist) + b * (math.cos(twist) - 1))
            flow = lat + .115 * q * turbulence
            filaments = noise.fbm(9 * x + q, 9 * y - q, 42 * flow, 4, seed + 31)
            flow += .031 * filaments * turbulence
            stripe = math.pi * count * flow + phase + 1.6 * math.sin(8 * flow + phase)
            # Wider zones, narrow strands, then wisps advected along both.
            shade = .42 * math.sin(stripe) + .24 * math.sin(1.77 * stripe + phase)
            shade += .14 * math.sin(4.13 * stripe + q) + .10 * math.sin(8 * stripe)
            shade += filaments * (.35 + .48 * turbulence)
            d = r + turbulence * (.09 * q + .07 * filaments)
            wall = math.exp(-((d - .91) / .13)**2)
            shade += storm * (.58 * wall + .4 * math.sin(24 * d + q) * math.exp(-d*d))
            out[0, j, i] = min(1, max(0, .54 + shade))
            out[1, j, i] = min(1, max(0, (shade - .24) * 1.8))
            out[2, j, i] = min(1, storm * (.92 + .24 * filaments) * math.exp(-(d / .78)**4))
    return out


def _density(ring, radius):
    """Use the same radial profile for visible rings and the shadow on the globe."""
    width = ring["outer"] - ring["inner"]
    t = (radius - ring["inner"]) / width
    gap = np.clip((np.abs(t - ring["gap"]) - .021) * 130, 0, 1)
    edges = np.clip(np.minimum(t, 1 - t) * 52, 0, 1)
    dust = .69 + .14 * np.sin(t * 18) + .08 * np.cos(61 * t + np.sin(t * 17))
    # Suppress unresolved strands as designers bring the two edges together.
    dust += min(1, width / .55) * .12 * np.sin(t * 201)
    dust += min(1, width**2) * (.09 * np.cos(t * 431) + .08 * np.cos(t * 557))
    return ring["opacity"] * np.clip(dust, 0, 1) * gap * edges


def composite_ring(color, ring, tint, u, v, w, tilt, light, sun):
    """Intersect both the eye and light rays with the local equatorial plane."""
    sx, sy, sz = light
    c, s = math.cos(tilt), math.sin(tilt)
    distance = -(v * c + w * s) / (sy * c + sz * s)
    crossing = np.sqrt(np.maximum(0, 1 + distance * (2 * sun + distance)))
    shade = _density(ring, crossing) * (distance > 0) * (w > 0)
    color *= (1 - .80 * shade)[:, :, None]

    depth = -v * c / s
    rr = u*u + (v / s)**2
    opacity = _density(ring, np.sqrt(rr)) * ((depth > w) | (w == 0))
    # The planet casts a soft shadow over the far arc.
    along = np.minimum(0, u * sx + v * sy + depth * sz)
    lit = np.clip((rr - along**2 - .92) * 6, 0, 1)
    brightness = (.09 + .86 * lit) * (.50 + .68 * opacity)
    color *= (1 - opacity)[:, :, None]
    color += tint * (brightness * opacity)[:, :, None]
