"""Build a Planet Lab map, then photograph it through the game's capture subsystem."""
import math
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1] / "Perihelion.uproject"
SIZE = (1440, 1080)
SHOTS = ("orbit", "dusk", "detail")


def check_exposure(folder, shots):
    """Flag blank or clipped captures for review. Space outside the orb is intentionally dark."""
    from PIL import Image
    import numpy as np

    measurements = {}
    for name in shots:
        with Image.open(folder / (name + ".png")) as image:
            y = np.asarray(image.convert("L"))
        if name in ("orbit", "dusk"):
            h, w = y.shape
            y = y[h//4:3*h//4, w//4:3*w//4]
        low, high = np.percentile(y, [5, 95])
        # A smooth underwater gradient can span many levels yet reveal no
        # terrain. Look for local structure at about one percent of screen height.
        step = max(1, y.shape[0] // 90)
        samples = y.astype(np.int16)
        local = np.maximum(abs(samples[step:, :-step] - samples[:-step, :-step]),
                           abs(samples[:-step, step:] - samples[:-step, :-step]))
        contrast = float(np.percentile(local, 98))
        white = float(np.mean(y >= 252))
        flags = []
        if high < 8:
            flags.append("too_dark")
        if high - low < 6 or contrast < 4:
            flags.append("low_contrast")
        if white > .12:
            flags.append("clipped_highlights")
        measurements[name] = dict(p05=float(low), p95=float(high), local_contrast=contrast,
                                  white_fraction=round(white, 5), warnings=flags)
    return measurements


def _photos(recipe, *, terrain=None):
    # The capture subsystem accepts console commands in an optional trailing
    # field. Never splice free-form AI text into this protocol.
    if not re.fullmatch(r"[a-zA-Z0-9_]+", recipe["id"]):
        raise ValueError("Invalid photo body id")
    body = "lab_" + recipe["id"]
    radius = float(recipe["radius_m"])
    if "gas" in recipe:
        feature = {"kind": "storm", "direction": [1, .1, .15]}
    else:
        feature = recipe["landmarks"][0]
    focus = recipe.get("ecology") or recipe.get("arch") or recipe.get("habitat") or feature
    x, y, z = map(float, focus["direction"])
    length = math.hypot(x, y, z)
    if not (0 < radius < math.inf and 0 < length < math.inf):
        raise ValueError("Invalid photo radius or landmark direction")
    x, y, z = x / length, y / length, z / length
    # UE maintains the vertical FOV of a 16:9 camera at our narrower aspect.
    # Leave room for the atmosphere, even if the sub-camera point is a basin.
    # Aim at the rim rather than a mostly empty lake for flooded landmarks.
    latitude = math.asin(z)
    longitude = math.atan2(y, x)
    if focus is feature and feature["kind"] in ("caldera", "crown"):
        latitude -= math.copysign(.68 * math.radians(feature["radius_deg"]), latitude)
        x, y, z = (math.cos(latitude) * math.cos(longitude),
                   math.cos(latitude) * math.sin(longitude), math.sin(latitude))
    offset, elevation, aim, fov = .19, .51 * radius, 0., 72
    if "arch" in recipe:
        arch = recipe["arch"]
        distance = max(1.75 * arch["height_m"], 1.49 * arch["span_m"])
        offset, elevation, aim = distance / radius, .43 * arch["height_m"], .39 * arch["height_m"]
        longitude += .29 * offset
    elif "habitat" in recipe:
        height = max(s["height_m"] for s in recipe["habitat"]["species"])
        leafy = any(s["kind"] == "canopy" for s in recipe["habitat"]["species"])
        offset, elevation, aim, fov = 4.6 * height / radius, (2.3 if leafy else 1.23) * height, .54 * height, 79
    elif "gas" in recipe:
        offset, elevation = .035, .86 * radius
    latitude -= offset
    eye = (math.cos(latitude) * math.cos(longitude),
           math.cos(latitude) * math.sin(longitude), math.sin(latitude))
    if "vista" in recipe:
        v = recipe["vista"]
        az = math.radians(v["bearing_deg"])
        arc = v["range_m"] / radius
        lng, lat = math.atan2(y, x), math.asin(z)
        east = -math.sin(lng), math.cos(lng), 0.
        north = -z*math.cos(lng), -z*math.sin(lng), math.cos(lat)
        eye = tuple(a*math.cos(arc) - math.sin(arc)*(e*math.sin(az)+n*math.cos(az))
                    for a, e, n in zip((x, y, z), east, north))
        elevation, aim, fov = v["elevation_m"], v["aim_m"], v["fov"]
    if terrain is not None:
        from planet_lab.coast import safe_detail
        elevation, aim = safe_detail(terrain, radius, eye, (x, y, z), elevation, aim)
    direction = ",".join(f"{v:.8f}" for v in eye)
    target = f"at:{x:.8f},{y:.8f},{z:.8f},{aim:.3f}"
    orbit, distance = "1,0,0.20", 3.55
    dusk, twilight = "0.65,-0.76,0.22", 2.1
    if "ring" in recipe:
        orbit, distance = "1,-.20,.52", 3.1 * recipe["ring"]["outer"] - 1
        dusk, twilight = "0.65,-.85,-.35", 3.2
    return (
        f"orbit|0|{body}|{orbit}|{distance * radius:.3f}|{body}|55|0,0|0\n"
        f"dusk|0|{body}|{dusk}|{twilight * radius:.3f}|{body}|66|0,0|0\n"
        f"detail|0|{body}|{direction}|{elevation:.3f}|{target}|{fov}|0,0|0\n"
    )


def _launch(editor, folder, level, args, log, marker):
    command = [str(editor), str(PROJECT), level, "-unattended", "-NoSound",
               "-nosplash", "-NoP4", *args, f"-Abslog={log.as_posix()}"]
    startup = None
    if os.name == "nt":
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
    try:
        result = subprocess.run(
            command, cwd=PROJECT.parent, timeout=1800, startupinfo=startup,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            env=dict(os.environ, PERIHELION_LAB_DIR=str(folder)))
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"Unreal timed out after {exc.timeout}s. See {log}") from exc
    content = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
    # -game also loads an unrelated ToolsetRegistry Python test plugin. The
    # Python build script runs only in the editor, never during photography.
    errors = ("Fatal error:", "Ensure condition failed", "Failed to compile Material",
              "LogTemp: Error:", "LogMaterial: Error:", "LogShaderCompilers: Error:")
    if "-NullRHI" in args:
        errors += ("LogPython: Error:", "Python script executed with errors")
    problem = next((line for line in content.splitlines() if any(e in line for e in errors)), "")
    if problem or result.returncode or not any(line.endswith(marker) for line in content.splitlines()):
        raise RuntimeError(f"Unreal failed ({result.returncode}). Expected {marker}. {problem} See {log}")


def photo_plan(recipe, folder, coast=False):
    """The image and performance runs must visit the same terrain-relative poses."""
    if not coast:
        return _photos(recipe), SHOTS
    if not recipe.get("sea_fraction"):
        raise ValueError("Coastal views require a rocky planet with a sea.")
    from planet_lab.coast import read_field, shore_photos, SHOTS as coastal_shots
    design, terrain = read_field(folder / "terrain.ephf")
    if design != recipe:
        raise ValueError("Coastal captures require the terrain's own recipe.")
    return _photos(recipe, terrain=terrain) + shore_photos(recipe, terrain), SHOTS + coastal_shots


def run_editor(editor: Path, folder: Path, game_map: str, recipe: dict, *, capture=True, coast=False):
    """Run in a dedicated recipe output folder. Preserve prior runs on re-render."""
    if not re.fullmatch(r"/Game/(?:[A-Za-z0-9_]+/)*[A-Za-z0-9_]+", game_map):
        raise ValueError("Invalid UE map package path")
    editor, folder = editor.resolve(strict=True), folder.resolve()
    photos, shots = photo_plan(recipe, folder, coast) if capture else (None, SHOTS)
    folder.mkdir(parents=True, exist_ok=True)
    outputs = ["build.json", "build.log", "game.log", "shots.txt", *(f"{shot}.png" for shot in shots)]
    if recipe.get("ecology", {}).get("caustics"):
        from planet_lab import caustics
        outputs.append(caustics.NAME + ".raw")
    paths = [folder / name for name in outputs]
    for path in paths:
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f"Refusing to replace non-file output: {path}")
    prior = [path for path in paths if path.is_file()]
    if prior:
        backup = Path(tempfile.mkdtemp(prefix="previous-", dir=folder))
        for path in prior:
            path.rename(backup / path.name)
    if recipe.get("ecology", {}).get("caustics"):
        caustics.prepare(PROJECT.parent, folder)
    _launch(editor, folder, "/Engine/Maps/Entry",
            ["-NullRHI", f"-ExecutePythonScript={(HERE / 'build.py').as_posix()}"],
            folder / "build.log", f"[planet-lab] built {game_map}")
    if not capture:
        return
    shot_list = folder / "shots.txt"
    shot_list.write_text(photos, encoding="ascii")
    _launch(editor, folder, game_map, [
        "-game", "-RenderOffscreen", "-NoRayTracing", "-windowed", "-ForceRes", "-PerihelionKeepScatter",
        f"-ini:Game:[/Script/Perihelion.PerihelionSettings]:StartBody=lab_{recipe['id']}",
        f"-ResX={SIZE[0]}", f"-ResY={SIZE[1]}", "-Deterministic", "-FPS=24",
        f"-PerihelionPhotoList={shot_list.as_posix()}", f"-PerihelionShotDir={folder.as_posix()}",
        "-PerihelionShotDelay=5", "-PerihelionShotSettle=3.5", "-PerihelionWeather=fronts",
    ], folder / "game.log", f"PerihelionShot: list finished ({len(shots)} shots)")
    for name in shots:
        path = folder / f"{name}.png"
        with path.open("rb") as stream:
            header = stream.read(24)
            if (header[:8] != b"\x89PNG\r\n\x1a\n" or header[16:24] != struct.pack(">II", *SIZE)
                    or not stream.read().endswith(b"IEND\xaeB`\x82")):
                raise RuntimeError(f"Incomplete or incorrectly sized UE screenshot: {path}")
    return shots
