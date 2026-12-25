"""One shared, looping light pattern for submerged surfaces.

The external CLI bakes the volume. Unreal only needs the package and file
names from this module, so keep numeric libraries out of editor imports.
"""
from pathlib import Path


PACKAGE = "/Game/Perihelion/Lab/Shared"
NAME = "T_RefractedWaves_01"
SIZE = 128


def irradiance(sx, sy):
    """Refract vertical rays through a periodic height field onto four planes."""
    import numpy as np
    from scipy.ndimage import gaussian_filter, map_coordinates

    n = sx.shape[0]
    if sx.shape != (n, n) or sy.shape != sx.shape:
        raise ValueError("Expected two square slope maps")
    # Three rays per axis per pixel. Subpixel splats wrap at both edges.
    line = (np.arange(3*n, dtype=np.float32) + .5) / 3 - .5
    y, x = np.meshgrid(line, line, indexing="ij")
    u, v = (map_coordinates(a, (y, x), order=1, mode="grid-wrap") for a in (sx, sy))
    # Snell's law for air to water. Divide lateral ray velocity by its
    # vertical component to get the displacement per unit of depth.
    eta = .75
    norm2 = 1 + u*u + v*v
    bend = (np.sqrt(eta*eta + (1-eta*eta)*norm2) - eta) / norm2
    slope = bend / (eta + bend)
    u, v = u*slope, v*slope
    levels = []
    for depth in (.12, .27, .47, .75):
        px, py = x + (n*depth)*u, y + (n*depth)*v
        ix, iy = np.floor(px).astype(np.int32), np.floor(py).astype(np.int32)
        fx, fy = px-ix, py-iy
        flux = np.zeros(n*n)
        for dx, wx in ((0, 1-fx), (1, fx)):
            for dy, wy in ((0, 1-fy), (1, fy)):
                index = ((iy+dy) % n)*n + (ix+dx) % n
                flux += np.bincount(index.ravel(), (wx*wy).ravel(), minlength=n*n)
        # Finite solar disc. Preserve average energy throughout the loop.
        flux = gaussian_filter(flux.reshape(n, n)/9, .62 + .5*depth, mode="wrap")
        levels.append(flux / flux.mean())
    return np.stack(levels, axis=-1)


def prepare(project, folder):
    """Prepare the first build only. Later maps reference the same UE asset."""
    if (project / "Content" / PACKAGE.removeprefix("/Game/") / (NAME + ".uasset")).is_file():
        return
    import numpy as np
    from terrain import water

    # Use the sea's existing spectrum and deterministic 24-second loop.
    _, sx, sy = water.animated(seed=11, peak=.22, spread=2., against=.25, shortest=.09, rms_slope=.25)
    if sx.shape != (SIZE, SIZE, SIZE):
        raise ValueError("Unexpected wave animation size")
    path = Path(folder) / (NAME + ".raw")
    with path.open("xb") as stream:
        for u, v in zip(sx, sy):
            flux = irradiance(u, v)
            # BGRA8, linear energy. The spare headroom above white carries
            # the focused highlights; no display gamma is applied here.
            pixels = np.rint(np.clip(flux * 32, 0, 255)).astype(np.uint8)
            stream.write(pixels[:, :, [2, 1, 0, 3]].tobytes())
