"""Check the fixed views from planet_capture.ps1 -Lighting -Run <run>."""
import argparse
from pathlib import Path

import numpy as np
from PIL import Image


def check(folder):
    def read(name):
        with Image.open(folder / (name + ".png")) as im:
            if im.size != (800, 660):
                raise ValueError(f"Unexpected capture resolution for {name}")
            return np.asarray(im.convert("RGB"), dtype=np.float32).mean(axis=2)

    # In this nadir view the seabed shadow used to cut across the whole sea.
    # Take the median across columns to ignore isolated glints and particles.
    water = read("water")
    jump = np.median(np.abs(np.diff(water, axis=0)).max(axis=0))
    print(f"Water median peak step {jump:.1f}/255, mean {water.mean():.1f}")
    failures = []
    if jump > 20 or water.mean() < 5:
        failures.append("water shadow or black frame")
    for name in ("low", "dark", "glare", "dusk", "approach", "descent", "skim"):
        brightness = read(name)
        white = (brightness >= 249).mean()
        print(f"{name} near-white {white:.2%}, mean {brightness.mean():.1f}")
        if white > 0.04 or brightness.mean() < 3:
            failures.append(name)
    for name in ("noon", "orbit", "line", "line2"):
        if not 15 < read(name).mean() < 180:
            failures.append(name)
    # A black render used to pass the night test. Require actual water detail,
    # and test the luminous strip separately from stars and wave glints.
    if not 2 < read("night").mean() < 24:
        failures.append("night")
    for name in ("n360", "n390", "n450", "n540", "n600"):
        frame = read(name)
        sky = frame[120:308, 50:-50]
        sea = frame[360:620, 60:-60]
        step = np.median(np.abs(np.diff(sky, axis=0)).max(axis=0))
        sky_high = np.percentile(sky, 98)
        sea_mid = np.median(sea)
        contrast = np.percentile(sea, 95) - np.percentile(sea, 25)
        print(f"{name} sky P98 {sky_high:.1f}, step {step:.1f}, water {sea_mid:.1f}, contrast {contrast:.1f}")
        if not (10 < sky_high < 100 and step < 6 and 3 < sea_mid < 35 and contrast > 2):
            failures.append(name)
    if not np.median(read("n390")) < np.median(read("n690")) < np.median(read("n780")):
        failures.append("sunrise")
    if failures:
        raise SystemExit("Lighting regression in " + ", ".join(failures))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    check(Path(__file__).resolve().parents[1] / "Saved/PlanetQA" / parser.parse_args().run / "Alabaster")
