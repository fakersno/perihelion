"""Compare two planet_profile.ps1 -Sweep or -Five runs. Use -NoReadback for cut timings."""
import argparse
import csv
import re

import numpy as np

from planet_profile import ROOT, check_run, compare_views, report


COUNTERS = ("FrameTime", "GameThreadTime", "RenderThreadTime", "GPUTime",
            "GPU/VolumetricCloud", "GPU/VolumetricCloudShadow",
            "GPU/SingleLayerWater", "GPU/SingleLayerWaterDepthPrepass",
            "GameThread/PlanetLOD", "GameThread/PlanetRebase")


def measure(folder, locked=False, shuttle=False):
    with (folder / "profile.csv").open(encoding="utf-8-sig") as file:
        rows = list(csv.reader(file))
    header, rows = rows[-2], rows[1:-2]
    if header[0] != "EVENTS":
        raise ValueError("Truncated capture")
    views = {match[1]: i for i, row in enumerate(rows)
             if (match := re.search(r"View:(\w+)", row[0]))}
    order = [line.split("|")[0] for line in (folder / "list.txt").read_text().splitlines()]
    if list(views) != order[1:]:
        raise ValueError(f"Camera marker mismatch in {folder}")
    # UE only registers LOD/rebase timers when invoked. Leave absent counters blank in reports.
    values = np.full((len(rows), len(COUNTERS)), np.nan)
    for col, key in enumerate(COUNTERS):
        if key in COUNTERS[-2:] and key not in header:
            continue
        i = header.index(key)
        values[:, col] = [float(row[i] or 0) if i < len(row) else 0.0 for row in rows]
    results = {}
    for name, following in zip(order[1:-1], order[2:]):
        data = values[views[name]:views[following]]
        ms = data[:, 0]
        if locked:
            # CSV FrameTime is wall-clock time. Match by simulation frame for the fixed-step rerun.
            if len(ms) not in range(97, 102):
                raise ValueError(f"Unexpected fixed timestep: {folder}/{name} ({len(ms)} frames)")
            cut, stable = data[:12], data[26:78]
        else:
            elapsed = np.cumsum(ms)
            cut = data[elapsed - ms < 500]
            # The screenshot is requested 3.5s after the marker. Leave margin for GPU latency.
            stable = data[(elapsed > 1100) & (elapsed < 3250)]
        if shuttle:
            results[name] = [np.max(cut[:, 0]), np.max(cut[:, 1]), np.max(cut[:, 2]),
                             *np.sum(cut[:, -2:], axis=0)]
            continue
        if len(stable) < 20 or (not locked and elapsed[-1] < 3400):
            raise ValueError(f"Unstable capture: {folder}/{name}")
        dt = stable[:, 0]
        results[name] = [len(dt), 1000 / dt.mean(), np.median(dt), np.percentile(dt, 95),
                         *np.median(stable[:, 1:-2], axis=0), np.max(cut[:, 0]),
                         np.max(cut[:, 1]), np.max(cut[:, 2]), *np.sum(cut[:, -2:], axis=0)]
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before")
    parser.add_argument("after")
    args = parser.parse_args()
    a, b = ROOT / args.before, ROOT / args.after
    if any((folder / "System").is_dir() for folder in (a, b)):
        for world in ("System", "Vesper"):
            print(world)
            compare(a / world, b / world)
    else:
        compare(a, b)


def csv_values(stats):
    return ["" if np.isnan(v) else v for v in np.round(stats, 4)]


def compare(a, b):
    if (a / "list.txt").read_bytes() != (b / "list.txt").read_bytes():
        raise ValueError("Camera lists differ")
    logs = [(folder / "game.log").read_text(errors="replace") for folder in (a, b)]
    if any("list finished" not in log for log in logs):
        raise ValueError("Incomplete sweep")
    if any("-NullRHI" in log for log in logs):
        raise ValueError("CPU smoke captures have no GPU counters")
    for option in ("-PerihelionNoReadback", "-Deterministic", r"-FPS=\d+", r"-PerihelionWeather=\w+",
                   r"-ResX=\d+", r"-ResY=\d+", "-PerihelionKeepScatter", r":StartBody=\w+"):
        if re.findall(option, logs[0]) != re.findall(option, logs[1]):
            raise ValueError(f"Different {option} settings")
    locked = "-Deterministic" in logs[0]
    shuttle = "nacre10|" in (a / "list.txt").read_text()
    old, new = measure(a, locked, shuttle), measure(b, locked, shuttle)
    if shuttle:
        # Starting from Nacre, each leg should fit only its target atmosphere.
        for index, log in enumerate(logs):
            refs = re.findall(r"Perihelion frame: reference is now (.+)", log)
            if refs != ["alabaster"] + ["nacre", "alabaster"] * 10:
                raise ValueError(f"Incorrect shuttle route in {(a,b)[index]}")
            fitted = re.findall(r"Sky: fit atmosphere to (\w+)", log.split("PerihelionShot: warm at time")[-1])
            print((a, b)[index].name, "unexpected atmosphere fits", [v for v in fitted if v not in refs])
            if index == 1 and fitted != refs[1:]:
                raise ValueError(f"Unexpected intermediate atmosphere: {fitted}")
        with (b / "comparison.csv").open("w", encoding="utf-8-sig", newline="") as out:
            writer = csv.writer(out)
            writer.writerow(["view", "run", "cut_max_ms", "cut_game_max_ms", "cut_render_max_ms",
                             "lod_sum_ms", "rebase_sum_ms"])
            for name in old:
                for run, stats in (("before", old), ("after", new)):
                    writer.writerow([name, run, *csv_values(stats[name])])
        return
    start_body = "vesper" if ":StartBody=vesper" in logs[0] else "alabaster"
    if "-PerihelionNoReadback" in logs[0]:
        if any(list(folder.glob("*.png")) for folder in (a, b)):
            raise ValueError("Unexpected screenshot readback")
        if check_run(a, False, start_body)[0] != check_run(b, False, start_body)[0]:
            raise ValueError("Reference sequence changed")
    else:
        errors = compare_views(a, b, legacy=False, start_body=start_body)
        report(a, b, old, new, errors, sweep=True, locked=locked)
        print("RGB MAE", {v: round(float(m), 2) for v, (m, _) in errors.items()})
    with (b / "comparison.csv").open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["view", "run", "frames", "fps", "median_ms", "p95_ms", *COUNTERS[1:-2],
                         "cut_max_ms", "cut_game_max_ms", "cut_render_max_ms", "lod_sum_ms", "rebase_sum_ms"])
        for name in old:
            for run, stats in (("before", old), ("after", new)):
                writer.writerow([name, run, *csv_values(stats[name])])
            print(name, *(f"{key} {old[name][i]:.2f}->{new[name][i]:.2f}"
                          for key, i in (("FPS", 1), ("cloud", 7), ("water", 9), ("cut", 11))))


if __name__ == "__main__":
    main()
