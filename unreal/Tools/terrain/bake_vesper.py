"""Builds Vesper's terrain offline. Usage: bake_vesper.py <faces n: 256, 512 or 1024> <outdir>

The same offline pipeline as Dawnhollow's bake.py, run on vesper.py's ring-continent design:
stream-power erosion up through resolutions (finest valleys refine at each doubling), valley
floors along the larger rivers, then a short settle. Finally the southern ice cap is laid over
the eroded rock and the fields are written in the "EPHF" format the planet builder imports.

Writes vesper_<n>.ephf, a compressed .npz of the fields, and preview pictures (preview.py —
the same palette the rest of the project is judged with).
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
import vesper

target = int(sys.argv[1])
if target not in (256, 512, 1024):
    raise ValueError("Supported face resolutions: (256, 512, 1024)")
out = sys.argv[2]
started = time.time()
rng = np.random.default_rng(7)


def note(text):
    print(f"[{time.time() - started:5.0f} s] {text}", flush=True)


# (resolution, erosion steps). A ring continent with two mountain ranges needs real incision:
# deeper than the solar bake, lighter than Dawnhollow's lava world, and the last stage settles.
plan = [(256, 64), (512, 38), (1024, 20)]
plan = [stage for stage in plan if stage[0] <= target]

height = None
for n, steps in plan:
    dirs = cube.directions(n)
    design = vesper.build(dirs)
    if height is None:
        height = design["height"] + np.where(design["height"] > 0.0, vesper.roughness(dirs), 0.0)
    else:
        height = erode.upsample(height)
        height += np.where(height > 0.0, rng.normal(0.0, 0.32, height.shape), 0.0).astype(np.float32)
        height = np.where(design["height"] < -60.0, design["height"], height)
    height = cube.weld(height.astype(np.float32))
    common = dict(hard=design["hard"], strata=design["strata"], young=design["young"],
                  phase=vesper.phase(dirs), dt=500.0, radius_m=vesper.RADIUS_M)
    height, area = erode.run(height, steps=steps, sea_level=0.0, **common)
    note(f"{n}: eroded, {height.min():.0f}..{height.max():.0f} m, land {(height > 0).mean() * 100:.1f}%")


@njit(parallel=True, cache=True)
def reaches(dirs, seed):
    out = np.empty(dirs.shape[:3], dtype=np.float32)
    for f in prange(6):
        for j in range(dirs.shape[1]):
            for i in range(dirs.shape[2]):
                x, y, z = dirs[f, j, i]
                out[f, j, i] = 1.0 + 0.50 * noise.fbm(x * 9.0, y * 9.0, z * 9.0, 3, seed)
    return out


height, floor, area = erode.floors(height, np.clip(reaches(dirs, 311), 0.48, 1.65),
                                   radius_m=vesper.RADIUS_M, sea_level=0.0,
                                   source_area=90000.0, width_m=48.0, width_max=210.0)
height, area = erode.run(height, steps=2, dt=60.0, creep=0.01, sea_level=0.0, hard=design["hard"],
                         strata=design["strata"], young=design["young"], phase=vesper.phase(dirs),
                         radius_m=vesper.RADIUS_M)
note(f"valley floors: {(floor > 0).mean() * 100:.1f}% of the grid")

rock = cube.weld(height.astype(np.float32))
surface, ice = vesper.ice(dirs, rock, design["kind"])
flow = np.clip((np.log10(np.maximum(area, 1.0)) - 4.7) / 1.3, 0.0, 1.0) * (surface > 0.0) * (ice < 0.5)
wide = cube.filter_faces(np.where(flow > 0.55, flow, 0.0), 1,
                         lambda tile: ndimage.maximum_filter(tile, size=3))
flow = np.maximum(flow, 0.9 * wide * (floor > 0.55))
flow = np.where(flow > 0.02, flow, 0.0).astype(np.float32)

# What covers the ground, from the kind of land it is: 0 bare sand and gravel, 0.5 lichened lava,
# 1 deep moss. Softened so one kind shades into the next, thinner on high and on steep ground.
by_kind = np.array([0.92, 0.72, 0.88, 0.40, 0.66, 0.10], dtype=np.float32)   # MOSS..ICE_PLATEAU
cover = by_kind[np.clip(design["kind"], 0, 5)]
sigma = 6.0 * max(target, 256) / 1024.0
cover = cube.filter_faces(cover, int(4 * sigma + 0.5), lambda tile: ndimage.gaussian_filter(tile, sigma))
cover = 0.5 + (cover - 0.5) * np.clip(1.25 - np.maximum(surface, 0.0) / 440.0, 0.2, 1.0)
cover = np.where(surface < 4.0, np.minimum(cover, 0.5 - 0.5 * np.clip((4.0 - surface) / 4.0, 0, 1)), cover)
cover = np.where(ice < 0.5, cover - 0.20 * np.clip((floor - 0.45) / 0.4, 0.0, 1.0), cover)
cover = np.clip(cover, 0.0, 1.0).astype(np.float32)


def byte(field):
    return (np.clip(field, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)


low, high = float(surface.min()) - 1.0, float(surface.max()) + 1.0
with open(f"{out}/vesper_{target}.ephf", "wb") as file:
    file.write(b"EPHF")
    file.write(np.array([target], dtype="<i4").tobytes())
    file.write(np.array([low, high], dtype="<f4").tobytes())
    file.write(((surface - low) / (high - low) * 65535.0 + 0.5).astype("<u2").tobytes())
    for field in (flow, design["young"], ice, cover):
        file.write(cube.weld(byte(field), maximum=field is flow).tobytes())
np.savez_compressed(f"{out}/vesper_{target}.npz", surface=surface, rock=rock, area=area.astype(np.float32),
                    floor=floor.astype(np.float32), flow=flow, ice=ice, young=design["young"],
                    hard=design["hard"], kind=design["kind"], base=design["height"].astype(np.float32))
note("saved")

# Previews: six globes and close views (the project's own palette).
views = [
    ("crown", tuple(vesper.RING_C)),
    ("basin", tuple(vesper.SPAWN_HINT)),
    ("blade", tuple(vesper.BLADE_C)),
    ("sentinel", tuple(vesper.SENTINEL)),
    ("south", tuple(vesper.SOUTH)),
    ("far", tuple(-vesper.RING_C)),
]
preview.globes(surface, f"{out}/globes.jpg", flow=flow, ice=ice, young=design["young"], size=380,
               radius_m=vesper.RADIUS_M, views=views)
for name, centre, span in (
    ("crown", vesper.RING_C, 1.0),
    ("blade", vesper.BLADE_C, 0.65),
    ("sentinel", vesper.SENTINEL, 0.62),
    ("heart", vesper.RING_C, 0.55),
):
    preview.close(surface, f"{out}/close_{name}.jpg", centre, flow=flow, ice=ice, young=design["young"],
                  size=720, radius_m=vesper.RADIUS_M, span=span)
note("previews written")
print(f"land {(surface > 0).mean() * 100:.1f}%, relief {low:.0f}..{high:.0f} m, river cells {(flow > 0.6).sum()}")
