"""Collect real-time Lab frame costs separately from fixed-clock image regression."""
import argparse
import csv
import json
from pathlib import Path
import re
import shutil
import sys

import numpy as np

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / 'Tools'))
from planet_lab.capture import _launch, photo_plan, SIZE
from planet_lab.recipe import read, validate, map_path, key
if __package__:
    from .planet_twilight import setting_sun, sunset_cut, water_window
else:
    from planet_twilight import setting_sun, sunset_cut, water_window


def metrics(target, cut=False):
    with (target/'profile.csv').open(encoding='utf-8-sig') as f:
        rows = list(csv.reader(f))
    header, rows = rows[-2], rows[1:-2]
    names = [line.split('|')[0] for line in (target/'list.txt').read_text().splitlines()][1:]
    marks = {m[1]: i for i, row in enumerate(rows) if (m := re.search(r'View:(\w+)', row[0]))}
    if header[0] != 'EVENTS' or names != list(marks) or names[-1] != 'end':
        raise ValueError(f'Missing camera markers for {target}')
    keys = ['FrameTime', 'GPUTime', 'GameThreadTime', 'RenderThreadTime']
    keys.extend(k for k in header if k.startswith('GPU/'))
    columns = [header.index(k) for k in keys]
    stats = {}
    for view, end in zip(names, names[1:]):
        section = rows[marks[view]:marks[end]]
        frames = np.array([[float(row[i] or 0) if i < len(row) else 0 for i in columns] for row in section])
        elapsed = np.cumsum(frames[:, 0])
        steady = (elapsed > 1100) & (elapsed < 3250)
        if cut:
            # At lower frame rates 1.1 s can still be inside the refresh.
            # Leave the same guard interval on the unaccelerated reference.
            steady[:84] = False
        stable = frames[steady]
        if len(stable) < 20 or elapsed[-1] < 3400 or np.median(stable[:, 1]) <= 0:
            raise ValueError(f'Insufficient performance samples for {view}')
        values = dict(zip(keys, np.median(stable, axis=0).round(4).tolist()))
        values.update(samples=len(stable), fps=round(1000/np.mean(stable[:, 0]), 2),
                      p95=round(float(np.percentile(stable[:, 0], 95)), 3))
        if cut:
            entry = frames[elapsed <= 1000]
            if not len(entry):
                raise ValueError(f"No samples during first second of {view}")
            values["entry"] = dict(samples=len(entry), fps=round(1000/np.mean(entry[:, 0]), 2),
                                   p95=round(float(np.percentile(entry[:, 0], 95)), 3),
                                   gpu=round(float(np.median(entry[:, 1])), 3))
        stats[view] = values
    return stats


def night_cameras(rows):
    """Use the same views and world times as the twilight image regression."""
    poses = {s.split('|', 1)[0]: s for s in rows}
    views = (('detail', -28), ('dry', -28), ('wade', -28), ('dive', -24))
    if any(view not in poses for view, _ in views):
        raise ValueError("Night profiling requires all coastal cameras")
    return [setting_sun(poses[view], angle) for view, angle in views]


def window_cameras(rows):
    """Profile grazing reflection and sky transmission using the visual test poses."""
    dive = next((row for row in rows if row.startswith('dive|')), None)
    if not dive:
        raise ValueError("Window profiling needs a surveyed dive camera")
    return [row for row, _ in water_window(dive)
            if row.split('|')[0] in ('up25', 'up70', 'up110', 'up110m24')]


def collect(editor, source, run, passes, night_coast=False, window=False, cut=False, reference=False):
    if reference and not cut:
        raise ValueError("The unaccelerated reference is only for the sunset cut")
    recipe = validate(read(source / 'recipe.json'))
    label = key(recipe, b'' if 'gas' in recipe else (source/'terrain.ephf').read_bytes())
    build = read(source/'build.json')
    if label != source.name or build['map'] != map_path(label):
        raise ValueError('Build does not match recipe')
    coast = 'dive' in build.get('shots', {})
    if (night_coast or window or cut) and ('ring' in recipe or not coast or not recipe.get('sea_fraction')):
        raise ValueError("Water profiling requires an untilted rocky world built with --coast")
    photos, _ = photo_plan(recipe, source, coast=coast)
    cameras = photos.splitlines()
    if cut:
        dry = next(row for row in cameras if row.startswith("dry|"))
        cameras = [row for row, _ in sunset_cut(dry)]
    elif window:
        cameras = window_cameras(cameras)
    elif night_coast:
        cameras = night_cameras(cameras)
    target = run / recipe['id']
    target.mkdir(parents=True, exist_ok=False)
    lines = ['warm|' + cameras[0].split('|', 1)[1] + '|csvprofile start']
    for i in range(passes):
        for line in cameras:
            view, spec = line.split('|', 1)
            lines.append(f'{view}{i}|{spec}')
    lines.append('end|' + cameras[-1].split('|', 1)[1] + '|csvprofile stop')
    shots = target / 'list.txt'
    shots.write_text('\n'.join(lines) + '\n', encoding='ascii')
    log = target / 'game.log'
    _launch(editor, source, map_path(label), [
        '-game', '-RenderOffscreen', '-NoRayTracing', '-windowed', '-ForceRes',
        '-csvGpuStats', '-csvcategories=RHI,DrawCall', '-PerihelionNoReadback', '-PerihelionKeepScatter',
        f"-ini:Game:[/Script/Perihelion.PerihelionSettings]:StartBody=lab_{recipe['id']}",
        f'-ResX={SIZE[0]}', f'-ResY={SIZE[1]}', f'-PerihelionPhotoList={shots.as_posix()}',
        f'-PerihelionShotDir={target.as_posix()}', '-PerihelionShotDelay=5',
        '-PerihelionShotSettle=3.5', '-PerihelionWeather=fronts',
        *(['-PerihelionSky=frontgatherframes=0'] if reference else []),
    ], log, f'PerihelionShot: list finished ({len(lines)} shots)')
    files = re.findall(r'Writing CSV to file : (.+\.csv)', log.read_text(errors='replace'))
    if not files:
        raise ValueError(f'Missing CSV output in {log}')
    shutil.copyfile(PROJECT / 'Saved/Profiling/CSV' / Path(files[-1]).name, target / 'profile.csv')
    (target / 'results.json').write_text(json.dumps(metrics(target, cut), indent=2), encoding='utf-8')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('run', type=Path)
    p.add_argument('sources', type=Path, nargs='+')
    p.add_argument('--passes', type=int, choices=range(1, 6), default=2)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--night-coast', action='store_true', help='profile the twilight night views without screenshots')
    mode.add_argument('--window', action='store_true', help='profile underwater reflection and refraction without screenshots')
    p.add_argument('--editor', type=Path, default=PROJECT.parents[1] / 'Engine/Binaries/Win64/UnrealEditor-Cmd.exe')
    mode.add_argument('--sunset-cut', action='store_true', help='profile the first second and steady state after a sunset cut')
    p.add_argument('--reference', action='store_true', help='disable temporary probe refresh for --sunset-cut')
    args = p.parse_args()
    for source in args.sources:
        collect(args.editor, source.resolve(), args.run.resolve(), args.passes, args.night_coast, args.window,
                args.sunset_cut, args.reference)
        print(source.name, 'complete', flush=True)
