"""Offline contact sheet from cube fields or atmospheric bands, without UE."""
import math
from pathlib import Path

import numpy as np
from numba import njit, prange
from PIL import Image, ImageColor

import cube


@njit(parallel=True, cache=True)
def _project(height, cover, ice, young, size, scale, tilt, azimuth, side):
    # Orthographic projection. The two views are antipodal, north is always up.
    result = np.zeros((size, size, 4), np.float32)
    c, s = math.cos(tilt), math.sin(tilt)
    ca, sa = math.cos(azimuth), math.sin(azimuth)
    for j in prange(size):
        for i in range(size):
            u = (i + 0.5 - size / 2) / scale
            v = (size / 2 - j - 0.5) / scale
            if u * u + v * v >= 1:
                continue
            w = side * math.sqrt(1 - u * u - v * v)
            f = c * w - s * v
            x, y, z = ca * f + side * sa * u, sa * f - side * ca * u, s * w + c * v
            result[j, i, 0] = cube.sample(height, x, y, z)
            result[j, i, 1] = cube.sample(cover, x, y, z)
            result[j, i, 2] = cube.sample(ice, x, y, z)
            result[j, i, 3] = cube.sample(young, x, y, z)
    return result


def _mix(a, b, mask):
    return a + (b - a) * mask[:, :, None]


def _rock(recipe, projected, palette, scale, u, v, w, sun, light_dir):
    sx, sy, sz = light_dir
    h, cover, ice, young = projected.transpose(2, 0, 1)
    radius = recipe["radius_m"]
    sea = (h < 0) & (recipe["sea_fraction"] > 0)
    pigment = _mix(palette["low"], palette["high"], cover)
    pigment = _mix(pigment, palette["ice"], ice)
    pigment = _mix(pigment, palette["accent"], young)
    if recipe["sea_fraction"] > 0:
        shoal = 0.78 * palette["accent"] + 0.22 * palette["ice"]
        pigment = _mix(pigment, _mix(palette["sea"], shoal,
                       np.exp(np.minimum(h, 0) / (0.008 * radius))), sea)

    # Screen-space height derivatives projected back onto the sphere's tangent
    # plane give the slope without introducing seams along cube-face edges.
    dy, dx = np.gradient(np.where(sea, 0, h) / radius, 1 / scale)
    dy = -dy
    radial = dx * u + dy * v
    nx, ny, nz = u * (1 + radial) - dx, v * (1 + radial) - dy, w * (1 + radial)
    diffuse = (nx * sx + ny * sy + nz * sz) / np.sqrt(nx * nx + ny * ny + nz * nz)
    day = np.clip(sun * 6 + 0.5, 0, 1)
    light = 0.016 + day * (0.07 + 1.12 * np.maximum(diffuse, 0))
    color = pigment * light[:, :, None]
    glint = np.clip(2 * w * sun - sz, 0, 1) ** 68
    color += (sea * glint * 0.48)[:, :, None]
    glow = young**2 * (~sea) * recipe["glow"]
    color += palette["accent"] * glow[:, :, None]
    return color


def _globe(recipe, fields, palette, side, size):
    # Match the UE orbit camera and sun at t=0. Relight the back for inspection.
    ring = recipe.get("ring")
    if ring:
        scale = size * .47 / ring["outer"]
        tilt, azimuth = math.atan(.52 / math.hypot(1, .2)), math.atan(-.2)
        # Project the light (.79, .56, -.24) onto camera right, up and forward.
        f = .79 * math.cos(azimuth) + .56 * math.sin(azimuth)
        sx = .79 * math.sin(azimuth) - .56 * math.cos(azimuth)
        sy = -.24 * math.cos(tilt) - f * math.sin(tilt)
        sz = -.24 * math.sin(tilt) + f * math.cos(tilt)
    else:
        scale, tilt, azimuth = size * .45, math.atan(.2), 0.
        sx = -math.sin(.65)
        sy, sz = -math.sin(tilt)*math.cos(.65), math.cos(tilt)*math.cos(.65)
    axis = (np.arange(size, dtype=np.float32) + .5 - size / 2) / scale
    u, v = axis[None, :], -axis[:, None]
    r = np.sqrt(u * u + v * v)
    w = np.sqrt(np.maximum(0, 1 - r * r))
    sun = u * sx + v * sy + w * sz
    camera = size, scale, tilt, azimuth, side
    if gas := recipe.get("gas"):
        from planet_lab.gas_preview import bands
        belt, cloud, storm = bands(*camera, recipe["seed"], gas["bands"], float(gas["turbulence"]),
                                   float(gas["storm"]))
        pigment = _mix(palette["low"], palette["high"], belt)
        pigment = _mix(pigment, palette["ice"], cloud)
        pigment = _mix(pigment, palette["accent"], storm)
        light = .014 + np.clip(sun * 4 + .55, 0, 1) * (.075 + 1.1 * np.maximum(sun, 0)**.78)
        color = pigment * light[:, :, None]
    else:
        projected = _project(fields["height"], fields["cover"], fields["ice"], fields["young"], *camera)
        color = _rock(recipe, projected, palette, scale, u, v, w, sun, (sx, sy, sz))

    edge = np.where(r < 1, (1 - w) ** 3, np.exp(-44 * np.maximum(0, r - 1)))
    haze = recipe["air"] * edge * np.clip(0.24 + sun, 0.02, 1.0)
    color[r >= 1] = (0.0015, 0.0022, 0.0040)
    color += haze[:, :, None] * palette["sky"]
    if ring:
        from planet_lab.gas_preview import composite_ring
        composite_ring(color, ring, _linear(ring["color"]), u, v, w, side * tilt, (sx, sy, sz), sun)
    srgb = np.where(color < 0.0031308, 12.92 * color, 1.055 * color ** (1 / 2.4) - 0.055)
    return Image.fromarray((np.clip(srgb, 0, 1) * 255 + 0.5).astype(np.uint8))


def _linear(value):
    c = np.array(ImageColor.getrgb(value), dtype=np.float32) / 255
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def render(recipe: dict, fields: dict, path: Path):
    """Save a 1024 x 512 front/back study in sRGB, supersampled for narrow ridges."""
    palette = {key: _linear(value) for key, value in recipe["palette"].items()}
    sheet = Image.new("RGB", (1024, 512))
    for i, side in enumerate((1, -1)):
        globe = _globe(recipe, fields, palette, side, 1024)
        sheet.paste(globe.resize((512, 512), Image.Resampling.LANCZOS), (i * 512, 0))
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(path)
