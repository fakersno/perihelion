"""Builds Alabaster's terrain offline. Usage: bake_alabaster.py <faces n: 256, 512 or 1024> <outdir>

Alabaster is the tableland-canyon-saltpan-atoll world (see alabaster.py). Same offline pipeline as
Dawnhollow: stream-power erosion up through resolutions, valley floors along the larger rivers, then
a short settle. No ice and no fresh lava: those channels of the EPHF file are zero. Writes
alabaster_<n>.ephf, a compressed .npz and preview pictures (preview.py, the project's own palette).
"""
import sys
import time

import numpy as np
from numba import njit, prange
from scipy import ndimage

import cube
import erode
import noise
import preview
import alabaster

target = int(sys.argv[1])
if target not in (256, 512, 1024):
    raise ValueError("Supported face resolutions: (256, 512, 1024)")
out = sys.argv[2]
started = time.time()
rng = np.random.default_rng(13)


def note(text):
    print(f"[{time.time() - started:5.0f} s] {text}", flush=True)


plan = [(256, 46), (512, 30), (1024, 18)]
plan = [stage for stage in plan if stage[0] <= target]

height = None
for n, steps in plan:
    dirs = cube.directions(n)
    design = alabaster.build(dirs)
    if height is None:
        height = design["height"] + np.where(design["height"] > 2.0, alabaster.roughness(dirs), 0.0)
    else:
        height = erode.upsample(height)
        height += np.where(height > 2.0, rng.normal(0.0, 0.28, height.shape), 0.0).astype(np.float32)
        height = np.where(design["height"] < -60.0, design["height"], height)
    height = cube.weld(height.astype(np.float32))
    common = dict(hard=design["hard"], strata=design["strata"], young=design["young"],
                  phase=alabaster.phase(dirs), dt=520.0, radius_m=alabaster.RADIUS_M)
    height, area = erode.run(height, steps=steps, sea_level=0.0, **common)
    note(f"{n}: eroded, {height.min():.0f}..{height.max():.0f} m, land {(height > 0).mean() * 100:.1f}%")


@njit(parallel=True, cache=True)
def reaches(dirs, seed):
    out = np.empty(dirs.shape[:3], dtype=np.float32)
    for f in prange(6):
        for j in range(dirs.shape[1]):
            for i in range(dirs.shape[2]):
                x, y, z = dirs[f, j, i]
                out[f, j, i] = 1.0 + 0.45 * noise.fbm(x * 9.0, y * 9.0, z * 9.0, 3, seed)
    return out


height, floor, area = erode.floors(height, np.clip(reaches(dirs, 311), 0.50, 1.60),
                                   radius_m=alabaster.RADIUS_M, sea_level=0.0,
                                   source_area=80000.0, width_m=42.0, width_max=175.0)
height, area = erode.run(height, steps=2, dt=60.0, creep=0.01, sea_level=0.0, hard=design["hard"],
                         strata=design["strata"], young=design["young"], phase=alabaster.phase(dirs),
                         radius_m=alabaster.RADIUS_M)
note(f"valley floors: {(floor > 0).mean() * 100:.1f}% of the grid")

surface = cube.weld(height.astype(np.float32))
rock = surface
young = np.zeros_like(surface)
ice = np.zeros_like(surface)
flow = np.clip((np.log10(np.maximum(area, 1.0)) - 4.55) / 1.30, 0.0, 1.0) * (surface > 0.0)
wide = cube.filter_faces(np.where(flow > 0.55, flow, 0.0), 1,
                         lambda tile: ndimage.maximum_filter(tile, size=3))
flow = np.maximum(flow, 0.9 * wide * (floor > 0.55))
flow = np.where(flow > 0.02, flow, 0.0).astype(np.float32)
alabaster.finish_coast(dirs, surface, design["kind"], flow, alabaster.ATOLLS, alabaster.SCAR_A, alabaster.SCAR_B)
cube.weld(surface)
flow[surface <= 0] = 0

by_kind = np.array([0.86, 0.62, 0.56, 0.05, 0.04, 0.50], dtype=np.float32)   # MOSS, PLAIN, PLATEAU, SAND, REEF, CAY
cover = by_kind[np.clip(design["kind"], 0, 5)]
sigma = 5.0 * max(target, 256) / 1024.0
cover = cube.filter_faces(cover, int(4 * sigma + 0.5), lambda tile: ndimage.gaussian_filter(tile, sigma))
cover = cover * np.clip(1.16 - np.maximum(surface, 0.0) / 700.0, 0.45, 1.0)
cover = np.where(surface > 0.0, cover, 0.0)
cover = np.where(surface > 0.0, np.maximum(cover, 0.80 * flow), cover)
cover = np.clip(cover, 0.0, 1.0).astype(np.float32)


def byte(field):
    return (np.clip(field, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)


low, high = float(surface.min()) - 1.0, float(surface.max()) + 1.0
with open(f"{out}/alabaster_{target}.ephf", "wb") as file:
    file.write(b"EPHF")
    file.write(np.array([target], dtype="<i4").tobytes())
    file.write(np.array([low, high], dtype="<f4").tobytes())
    file.write(((surface - low) / (high - low) * 65535.0 + 0.5).astype("<u2").tobytes())
    for field in (flow, young, ice, cover):
        file.write(cube.weld(byte(field), maximum=field is flow).tobytes())
np.savez_compressed(f"{out}/alabaster_{target}.npz", surface=surface, rock=rock, area=area.astype(np.float32),
                    floor=floor.astype(np.float32), flow=flow, ice=ice, young=young,
                    hard=design["hard"], kind=design["kind"], base=design["height"].astype(np.float32))
note("saved")

views = [
    ("slab", tuple(alabaster.SLAB)),
    ("scar", tuple((alabaster.SCAR_A + alabaster.SCAR_B) / np.linalg.norm(alabaster.SCAR_A + alabaster.SCAR_B))),
    ("lace", tuple(alabaster.LACE_C)),
    ("pan", tuple(alabaster.PAN)),
    ("keel", tuple(alabaster.ISO_A)),
    ("far", tuple(-alabaster.SLAB)),
]
preview.globes(surface, f"{out}/globes.jpg", flow=flow, ice=ice, young=young, size=380,
               radius_m=alabaster.RADIUS_M, views=views)
for name, centre, span in (
    ("slab", alabaster.SLAB, 1.0),
    ("lace", alabaster.LACE_C, 1.0),
    ("pan", alabaster.PAN, 0.55),
    ("keel", alabaster.ISO_A, 0.65),
):
    preview.close(surface, f"{out}/close_{name}.jpg", centre, flow=flow, ice=ice, young=young,
                  size=720, radius_m=alabaster.RADIUS_M, span=span)
note("previews written")
print(f"land {(surface > 0).mean() * 100:.1f}%, relief {low:.0f}..{high:.0f} m, river cells {(flow > 0.6).sum()}")
