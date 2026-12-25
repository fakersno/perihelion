"""Revisit Lab coasts, sample underwater light, or track the cloud deck from orbit."""
import argparse
import json
import math
from pathlib import Path
import re
import struct
import sys

import numpy as np
from PIL import Image

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "Tools"))
from planet_lab.capture import SIZE, _launch, photo_plan
from planet_lab.coast import evening_seconds
from planet_lab.recipe import cloud_layer, key, map_path, read, validate

SCENES = (("dry", 9), ("dry", 3), ("dry", 0), ("dry", -5), ("dry", -28),
          ("wade", -6), ("dive", -24), ("detail", 4), ("detail", -5), ("detail", -28))
NIGHT = (("dry", -12), ("dry", -18), ("dry", -36), ("dry", -45), ("dry", None),
         ("wade", -28), ("wade", None), ("dive", None), ("detail", None))


def setting_sun(row, elevation):
    """Estimate the setting time, then measure the actual solar elevation from UE."""
    fields = row.split("|")
    direction = tuple(map(float, fields[3].split(",")))
    fields[1] = f"{evening_seconds(direction, elevation):.3f}"
    fields[0] += "midnight" if elevation is None else ("m" if elevation < 0 else "p") + str(abs(elevation))
    return "|".join(fields)


def bright_surf(rgb):
    """Proxy for uninterrupted white surf. Glints and pale ground also count."""
    mask = (rgb @ np.array([.299, .587, .114])) > 200
    active = mask.any(axis=0).astype(np.int8)
    edges = np.diff(np.r_[0, active, 0])
    runs = np.flatnonzero(edges == -1) - np.flatnonzero(edges == 1)
    return dict(area_px=int(mask.sum()), active_columns=int(active.sum()),
                longest_run_px=int(runs.max(initial=0)))


def horizon_bands(luma):
    """Measure bright ridges in a level, underwater 1440x1080 crossing.

    Search each 40-pixel strip separately to follow a slightly curved rim.
    Require a rise over *both* neighbours so a smooth gradient scores zero.
    The median responds to wide ribbons, P95 also catches short glints.
    This is a comparison aid, not an automatic rejection of natural light.
    """
    y = np.asarray(luma)
    if y.shape != (SIZE[1], SIZE[0]):
        raise ValueError("Expected a full-size grayscale shore capture")
    strips = y[460:622, 80:1360].reshape(162, 32, 40).mean(axis=2)
    smooth = np.lib.stride_tricks.sliding_window_view(strips, 5, axis=0).mean(axis=2)
    center = smooth[36:-36]
    peaks = np.zeros(center.shape[1])
    for d in (9, 14, 19, 24, 29, 34):
        left = smooth[36-d:-36-d]
        right = smooth[36+d:-36+d]
        peaks = np.maximum(peaks, (center - np.maximum(left, right)).max(axis=0))
    median, high = np.percentile(peaks, [50, 95])
    return dict(median=round(float(median), 3), p95=round(float(high), 3))


def seabed_light(tiles):
    """Separate a common change in brightness from moving pools of light.

    A single multiplicative change can make every tile flicker. Remove its
    best-fit gain against the time-averaged scene before measuring variation.
    """
    frames = np.asarray(tiles, dtype=np.float64).reshape(len(tiles), -1)
    reference = frames.mean(axis=0)
    if reference.mean() < 4 or reference.mean() > 250:
        raise ValueError("Seabed exposure out of range")
    gain = frames @ reference / (reference @ reference)
    local = frames - gain[:, None] * reference
    return dict(mean=round(float(reference.mean()), 3),
                gain_range=round(float(np.ptp(gain)), 5),
                local_rms=round(float(np.sqrt(np.mean(local**2))), 4))


def water_window(dive):
    """Tilt from the surveyed seabed up through the critical angle and back at night."""
    for sun in (None, -24):
        for pitch in (25, 50, 70, 90, 110):
            fields = dive.split("|")
            fields[0] = "up" + str(pitch)
            fields[6] = "116" if pitch == 110 else "85"
            fields[7] = f"0,{pitch}"
            row = "|".join(fields)
            yield (row if sun is None else setting_sun(row, sun)), sun


def limb_views(orbit, radius, ground_m, *, top_r=None):
    """Keep the nominal limb near the optical axis while backing away.

    The engine adds camera height to the sampled terrain, not to sea level.
    Use geocentric distances in hundredths of a radius for reproducible poses.
    """
    if not radius > 0 or not math.isfinite(ground_m):
        raise ValueError("Invalid orbital camera datum")
    distances = (120, 125, 140, 160, 180, 200, 270, 455)
    if top_r is not None:
        if not math.isfinite(top_r) or top_r <= 1.04:
            raise ValueError("Invalid cloud-top radius")
        centre = round(100 * top_r)
        distances = range(centre - 3, centre + 7)
    for distance in distances:
        fields = orbit.split("|")
        fields[0] = f"limb{distance}"
        fields[4] = f"{radius * (distance/100 - 1) - ground_m:.3f}"
        fields[6] = "70"
        fields[7] = f"0,{math.degrees(math.asin(100/distance)):.5f}"
        yield "|".join(fields)


def limb_light(luma, distance_r, top_r):
    """Count bright pixels near the projected cloud shell in a limb_views pose.

    Use a fixed band relative to the rounded top so the same sector follows the
    horizon as the camera recedes. Peaks and atmospheric glow can also be bright.
    """
    if luma.shape != SIZE[::-1] or not distance_r > 1 or not top_r > 1:
        raise ValueError("Expected a limb image and geocentric radii")
    width, height = SIZE
    # The unconstrained 16:9 UE camera maintains vertical FOV when the
    # capture is 4:3. Its 70-degree setting refers to the native frame.
    f = (.5 * height * 16 / 9) / math.tan(math.radians(35))
    y, x = np.ogrid[:height, :width]
    # Aim at the sea-sphere tangent. The closest point on each viewing ray
    # is the eye itself when its projection onto the inward axis is negative.
    x, y = (x + .5 - width / 2) / f, (height / 2 - y - .5) / f
    along = np.maximum(math.sqrt(distance_r**2 - 1) - y, 0.)
    impact2 = distance_r**2 - along**2 / (1. + x*x + y*y)
    top = round(100 * top_r) / 100
    band = (impact2 >= (top - .05)**2) & (impact2 < (top + .01)**2)
    return dict(pixels=int(band.sum()), bright=int(np.count_nonzero(band & (luma > 175))))


def sunset_cut(dry):
    """Jump across sunset, then revisit exactly the same pose and solar time."""
    for angle in (9, 3, 0, -5):
        yield setting_sun(dry, angle), angle
    _, spec = setting_sun(dry, -5).split("|", 1)
    for i in range(1, 4):
        yield f"repeat{i}|{spec}", -5


def sunset_drift(first, settled):
    """Measure persistent patches of excess brightness, including below the clip point."""
    if first.shape != SIZE[::-1] or settled.shape != first.shape:
        raise ValueError("Expected a pair of 1440x1080 luminance images")
    # Average 40-pixel squares to limit the influence of moving surf and glints.
    excess = (first.astype(float) - settled).reshape(27, 40, 36, 40).mean(axis=(1, 3))
    row, col = np.unravel_index(excess.argmax(), excess.shape)
    return dict(peak=round(max(float(excess.max()), 0.), 2),
                x=int(col * 40), y=int(row * 40), over60=int((excess > 60).sum()))


def collect(editor, source, run, deep_night=False, surf_window=None, seabed=False, window=False,
            limb=False, cloud_top=False, cut=False, reference=False):
    if reference and not cut:
        raise ValueError("The unaccelerated reference is only for the sunset cut")
    recipe = validate(read(source / "recipe.json"))
    if "ring" in recipe or not recipe.get("sea_fraction"):
        raise ValueError("Sunset route requires an untilted rocky world with an ocean")
    field = (source / "terrain.ephf").read_bytes()
    label = key(recipe, field)
    header = field[:16]
    del field
    if label != source.name or read(source / "build.json")["map"] != map_path(label):
        raise ValueError("Build does not match recipe")
    poses = {s.split("|")[0]: s for s in photo_plan(recipe, source, True)[0].splitlines()}
    limb = limb or cloud_top
    if limb:
        from planet_lab.coast import _surface, read_field
        _, terrain = read_field(source / "terrain.ephf")
        direction = np.array([list(map(float, poses["orbit"].split("|")[3].split(",")))])
        radius = recipe["radius_m"]
        ground = _surface(terrain, direction, radius)[0]
        # Match the builder's EPHF upper bound, which includes a metre of
        # quantization headroom above the highest decoded vertex.
        peak = struct.unpack("<4siff", header)[3]
        top_r = 1. + sum(cloud_layer(recipe, peak)) / radius
        if cloud_top and not recipe["clouds"]:
            raise ValueError("Cloud-top route requires a cloud layer")
        rows = list(limb_views(poses["orbit"], radius, ground, top_r=top_r if cloud_top else None))
        angles = [None] * len(rows)
        settle = 2.
    elif cut:
        rows, angles = zip(*sunset_cut(poses["dry"]))
        settle = 3.5
    elif window:
        rows, angles = zip(*water_window(poses["dive"]))
        settle = 2.
    elif seabed:
        pose = poses["dive"].split("|", 1)[1]
        rows = [f"bed{i}|{pose}" for i in range(10)]
        angles = [None] * len(rows)
        settle = .65
    elif surf_window is not None:
        x0, y0, x1, y1 = surf_window
        if deep_night or not (0 <= x0 < x1 <= SIZE[0] and 0 <= y0 < y1 <= SIZE[1]):
            raise ValueError("Expected a daytime surf window inside the capture")
        # Reuse the exact dry pose. The water follows material time, so
        # space shots across the wave cycle rather than changing solar time.
        pose = poses["dry"].split("|", 1)[1]
        rows = [f"run{i}|{pose}" for i in range(6)]
        angles = [None] * len(rows)
        settle = 1.35
    else:
        scenes = SCENES + NIGHT if deep_night else SCENES
        rows = [setting_sun(poses[view], angle) for view, angle in scenes]
        angles = [angle for _, angle in scenes]
        settle = 3.5
    target = run / label
    target.mkdir(parents=True, exist_ok=False)
    shots = target / "list.txt"
    shots.write_text("\n".join(rows) + "\n", encoding="ascii")
    log = target / "game.log"
    _launch(editor, source, map_path(label), [
        "-game", "-RenderOffscreen", "-NoRayTracing", "-windowed", "-ForceRes", "-PerihelionKeepScatter",
        f"-ini:Game:[/Script/Perihelion.PerihelionSettings]:StartBody=lab_{recipe['id']}",
        f"-ResX={SIZE[0]}", f"-ResY={SIZE[1]}", "-Deterministic", "-FPS=24",
        f"-PerihelionPhotoList={shots.as_posix()}", f"-PerihelionShotDir={target.as_posix()}",
        "-PerihelionShotDelay=5", f"-PerihelionShotSettle={settle}", "-PerihelionWeather=fronts",
        *(["-PerihelionSky=frontgatherframes=0"] if reference else []),
    ], log, f"PerihelionShot: list finished ({len(rows)} shots)")
    text = log.read_text(encoding="utf-8", errors="replace")
    actual = dict(re.findall(r"PerihelionShot: (\w+) at time .*?, sun elevation ([-0-9.]+) deg", text))
    if surf_window is not None or seabed or window or limb or cut:
        pattern = r"\[\s*(\d+)\]LogTemp: Display: PerihelionShot: (\w+) at time [^,\n]+, sun elevation"
        frame_by_name = {name: int(frame) for frame, name in re.findall(pattern, text)}
        if len(frame_by_name) != len(rows):
            raise ValueError("Missing frame indices in capture log")
    data = {}
    tiles = []
    for row, angle in zip(rows, angles):
        name = row.split("|")[0]
        with Image.open(target / (name + ".png")) as image:
            if image.size != SIZE or name not in actual:
                raise ValueError(f"Missing angle or wrong image size for {name}")
            y = np.asarray(image.convert("L"))
            if surf_window is not None:
                rgb = np.asarray(image.convert("RGB"))[y0:y1, x0:x1]
                data[name] = dict(frame=frame_by_name[name], sun=float(actual[name]),
                                  window=surf_window, **bright_surf(rgb))
                continue
        data[name] = dict(target=angle, sun=float(actual[name]), mean=round(float(y.mean()), 2),
                          p95=int(np.percentile(y, 95)), white=round(float((y >= 252).mean()), 5),
                          black=round(float((y < 4).mean()), 4))
        if seabed or window or limb or cut:
            data[name]["frame"] = frame_by_name[name]
        if cut and angle == -5:
            if name == "drym5":
                first = y
            else:
                if actual[name] != actual["drym5"]:
                    raise ValueError("Sun moved between repeated sunset views")
                data[name]["drift"] = sunset_drift(first, y)
        if limb:
            distance_r = int(name[4:]) / 100
            data[name]["limb"] = dict(distance_r=distance_r, top_r=top_r,
                                      **limb_light(y, distance_r, top_r))
        if seabed:
            # 20-pixel cells across the near bed, excluding the frame edges.
            tiles.append(y[600:960, 180:1260].reshape(18, 20, 54, 20).mean(axis=(1, 3)))
    if seabed:
        summary = seabed_light(tiles)
        (target / "light.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (target / "metrics.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("sources", type=Path, nargs="+")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--deep-night", action="store_true", help="also check the late twilight and local midnight")
    mode.add_argument("--seabed", action="store_true", help="sample ten wave phases from the same daytime dive pose")
    mode.add_argument("--window", action="store_true", help="look up from the dive pose by day and after sunset")
    mode.add_argument("--limb", action="store_true", help="track the planet edge from 1.2 to 4.55 radii")
    mode.add_argument("--cloud-top", action="store_true", help="track the horizon in 0.01-radius steps across the cloud top")
    mode.add_argument("--sunset-cut", action="store_true", help="check indirect light after jumping past sunset")
    parser.add_argument("--reference", action="store_true", help="disable the temporary probe boost for --sunset-cut")
    mode.add_argument("--surf-window", nargs=4, type=int, metavar=("X0", "Y0", "X1", "Y1"),
                      help="six daytime shots, measuring bright columns in a half-open shoreline rectangle")
    parser.add_argument("--editor", type=Path, default=PROJECT.parents[1] / "Engine/Binaries/Win64/UnrealEditor-Cmd.exe")
    args = parser.parse_args()
    for source in args.sources:
        metrics = collect(args.editor.resolve(strict=True), source.resolve(), args.run.resolve(),
                          args.deep_night, args.surf_window, args.seabed, args.window, args.limb, args.cloud_top,
                          args.sunset_cut, args.reference)
        print(source.name, json.dumps(metrics), flush=True)
