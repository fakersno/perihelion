"""Generate the temperate ocean world with the same welded erosion graph as Dawnhollow."""

from pathlib import Path
import numpy as np
from numba import njit, prange
import cube
import erode
import noise


@njit(parallel=True, cache=True)
def fields(points, seed):
    out = np.empty((len(points), 4), np.float32)
    for i in prange(len(points)):
        x, y, z = points[i]
        a = noise.fbm(x * 3, y * 3, z * 3, 5, seed + 3)
        b = noise.fbm(y * 4, z * 4, x * 4, 5, seed + 4)
        u, v, w = x + 0.16 * a, y + 0.16 * b, z + 0.1 * a
        out[i, 0] = noise.fbm(u * 1.85, v * 1.85, w * 1.85, 7, seed)
        out[i, 1] = noise.ridged(u * 6, v * 6, w * 6, 7, seed + 1)
        out[i, 2] = noise.fbm(u * 2.7, v * 2.7, w * 2.7, 4, seed + 2)
        out[i, 3] = b
    return out


def generate(resolution, seed, radius, output):
    dirs = cube.directions(resolution)
    shape = dirs.shape[:-1]
    land, spine, belt, rain = fields(dirs.reshape(-1, 3), seed).T.reshape((4, *shape))
    coast = land - np.quantile(land, 0.65)
    inland = np.clip(coast * 6, 0, 1)
    mountains = spine**3 * np.clip(0.3 + belt * 3, 0, 1)
    rock = 420 * np.tanh(coast * 4) + inland * (850 * mountains + 32 * rain)
    rock = cube.weld(rock.astype(np.float32))
    rock, area = erode.run(rock, steps=30, dt=350, radius_m=radius, hard=spine, sea_level=-22, report=10)
    rock, floor, area = erode.floors(rock, 1 + rain, radius_m=radius)
    rock, area = erode.run(rock, steps=6, dt=150, radius_m=radius, hard=spine)
    # Preserve the shoreline gradient and drainage ordering. Compress the tallest
    # peaks to keep the silhouette round at the playable radius.
    rock -= 0.66 * np.maximum(rock - 40, 0)
    latitude = np.abs(dirs[..., 2])
    ice = np.clip((latitude - 0.87) * 11 + np.maximum(rock - 310, 0) / 145 + rain * 0.6, 0, 1)
    ice *= np.clip(rock / 25, 0, 1)
    flow = np.clip((np.log10(np.maximum(area, 1)) - 4.85) / 1.3, 0, 1) * (rock > 0) * (1 - ice)
    dry = np.exp(-(((latitude - 0.47) / 0.15) ** 2))
    cover = np.clip(0.84 + rain * 1.6 - dry * 0.64 + flow * 0.4 - np.maximum(rock, 0) / 650, 0, 1)
    cover *= np.clip(rock / 10, 0, 1) * (1 - ice)
    low, high = rock.min() - 1, rock.max() + 1
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("wb") as file:
        file.write(b"EPHF")
        file.write(np.array([resolution], dtype="<i4").tobytes())
        file.write(np.array([low, high], dtype="<f4").tobytes())
        file.write(np.rint((rock - low) * 65535 / (high - low)).astype("<u2").tobytes())
        for field in (flow, np.zeros(shape), ice, cover):
            file.write(np.rint(cube.weld(field) * 255).astype("u1").tobytes())
    print(f"land {(rock > 0).mean():.1%}, relief {low:.0f}..{high:.0f} m, river cells {(flow > 0.6).sum()}")


if __name__ == "__main__":
    generate(512, 183, 6371, Path(__file__).resolve().parents[2] / "SourceAssets/Solar/earth.ephf")
