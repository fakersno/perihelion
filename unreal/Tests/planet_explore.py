"""Exercise the actual character in a generated map, without a photo camera."""
import argparse
from datetime import datetime
import json
import math
import re
import subprocess
import sys
from pathlib import Path
from PIL import Image

if __package__:
    from .planet_coast import coast, survey
    from .planet_twilight import horizon_bands
else:
    from planet_coast import coast, survey
    from planet_twilight import horizon_bands

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT/'Tools'))
from planet_lab.recipe import key, read, map_path, validate
from planet_lab.__main__ import start_config

WALK = 'none:1,w:1,w+shift:1,fly+space:2,fly+w:1,fly:0.6'
RECORD_FROM = .7
RECORD_INTERVAL = .65
SWIM = 'none:1,w:6,w+lookd:2,ctrl+w+lookd:1.6,space+looku:2,looku:1.6,fly+space:2,fly+s:1.85,fly:0.4,none:6'
SAMPLE = re.compile(
    r'Perihelion drive: ([\d.]+) s \[(.*?)\] along ([\d.]+) m/s, rising [-\d.]+ m/s, '
    r'([-\d.]+) m up, fuel [\d.]+%, (.*?), .*?SeaDepthCm=([\d.]+) Submerged=([\d.]+) bEyeUnder=(\d) BodyId=(\w+)')


def check(log, name, shore, realtime=False):
    text = log.read_text(errors='replace')
    data = SAMPLE.findall(text)
    if not data or 'Perihelion drive: done' not in text or any(e in text for e in (
            'Fatal error:', 'Ensure condition failed', 'Failed to compile Material', 'LogTemp: Error:')):
        raise RuntimeError(f'Incomplete game run in {log}')
    if any(row[-1] != name for row in data):
        raise RuntimeError(f'Unexpected player reference in {log}')
    phases = ['walking', 'dive', 'surface', 'flight', 'landing'] if shore else ['walking', 'flight']
    passed, hits = [], 0
    for t, keys, speed, height, mode, depth, submerged, eye, _ in data:
        states = {
            'walking': mode == 'on the ground' and float(speed) > .5 and float(depth) == 0,
            'dive': 'ctrl' in keys and mode != 'free flight' and float(depth) > 200 and eye == '1',
            'surface': mode != 'free flight' and eye == '0' and float(depth) < 140,
            'flight': mode == 'free flight' and float(height) > 12,
            'landing': mode == 'on the ground' and float(depth) == 0 and abs(float(height)) < .45,
        }
        hits = hits + 1 if states[phases[len(passed)]] else 0
        if hits >= 2:
            passed.append(phases[len(passed)])
            hits = 0
            if len(passed) == len(phases):
                break
    print(name, passed, 'max depth (cm)', max(float(d[5]) for d in data),
          'max height (m)', max(float(d[3]) for d in data), flush=True)
    if passed != phases:
        raise RuntimeError(f'Missing {phases[len(passed):]} in {log}')
    if realtime:
        report_fps(log, text, data)
    elif shore:
        # A successful swim can still have a black frame, or a flash upon
        # surfacing. Keep the complete exposure trace for day/night comparisons.
        count = re.search(r'Perihelion record: (\d+) frames', text)
        if not count or int(count[1]) < 32:
            raise RuntimeError("Incomplete first-person capture")
        samples = [(float(row[0]), int(row[-2])) for row in data]
        stats = []
        for i in range(int(count[1])):
            t = round(RECORD_FROM + RECORD_INTERVAL * i, 2)
            under = min(samples, key=lambda s: abs(s[0] - t))[1]
            with Image.open(log.parent / f"f_{i:05d}.png") as image:
                luma = image.convert("L")
                hist = luma.histogram()
            pixels = sum(hist)
            stats.append(dict(frame=i, t=t, under=under,
                              mean=sum(y * n for y, n in enumerate(hist)) / pixels,
                              black=sum(hist[:4]) / pixels, white=sum(hist[252:]) / pixels))
            # Only the first part of SWIM looks straight ahead. Later we
            # deliberately tilt toward rocks and vegetation on the bottom.
            if under and t < 7:
                stats[-1]["horizon"] = horizon_bands(luma)
        (log.parent / "motion.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
        for sample in stats[14:18]:
            if not 8 < sample["mean"] < 246:
                raise RuntimeError(f"Underwater exposure outside range {sample['mean']:.1f} "
                                   f"in frame {sample['frame']} of {log}")


def report_fps(log, text, data):
    """Count UE frames between timestamped drive samples, without screenshot readbacks."""
    stamps = re.findall(r'^\[([\d.:-]+)\]\[\s*(\d+)\].*?Perihelion drive: [\d.]+ s \[', text, re.M)
    if len(stamps) != len(data) or any(log.parent.glob('f_*.png')):
        raise RuntimeError(f'Invalid real-time drive in {log}')
    totals = {}
    last = None
    for (date, frame), row in zip(stamps, data):
        now = datetime.strptime(date, '%Y.%m.%d-%H.%M.%S:%f')
        mode = ('flight' if row[4] == 'free flight' else 'dive' if row[7] == '1' else
                'shore' if float(row[5]) > 0 else 'walking' if 'w' in row[1] else
                'landing' if float(row[0]) > 3 else 'idle')
        if last:
            # UE displays the frame index modulo 1000. Samples are ~0.1 s apart.
            frames = (int(frame) - last[1]) % 1000
            elapsed = (now - last[0]).total_seconds()
            for bucket in ('all', mode if mode == last[2] else 'transition'):
                stat = totals.setdefault(bucket, dict(frames=0, seconds=0.))
                stat['frames'] += frames
                stat['seconds'] += elapsed
        last = now, int(frame), mode
    for stat in totals.values():
        stat['fps'] = round(stat['frames'] / stat['seconds'], 1)
        stat['seconds'] = round(stat['seconds'], 3)
    print(totals, flush=True)
    (log.parent / 'fps.json').write_text(json.dumps(totals, indent=2), encoding='utf-8')


def drive(folder, run, editor, shore, realtime=False, start=None, time_seconds=None):
    recipe = validate(read(folder/'recipe.json'))
    name = 'lab_' + recipe['id']
    level = map_path(folder.name)
    build = read(folder/'build.json')
    if ('gas' in recipe or build['map'] != level or
            key(recipe, (folder/'terrain.ephf').read_bytes()) != folder.name):
        raise ValueError('Expected a built rocky planet')
    start_settings = start_config(name, time_seconds)
    target = run / recipe['id'] / ('shore' if shore else 'fixed' if start else 'spawn')
    target.mkdir(parents=True, exist_ok=False)
    log = target / 'game.log'
    args = [str(editor), str(PROJECT/'Perihelion.uproject'), level, '-game', '-RenderOffscreen',
            '-NoRayTracing', '-NoSound', '-nosplash', '-unattended', '-NoP4', '-windowed', '-ForceRes',
            '-ResX=1440', '-ResY=1080', '-PerihelionWeather=fronts',
            start_settings,
            f'-Abslog={log.as_posix()}', f'-PerihelionRecord={target.as_posix()}',
            f'-PerihelionDrive={SWIM if shore else WALK}']
    # Recording also enables quit-on-completion. Delay the first screenshot
    # beyond the route for timing runs so no readback stalls enter the sample.
    args.extend(['-PerihelionRecordFrom=999'] if realtime else
                ['-Deterministic', '-FPS=30', f'-PerihelionRecordFrom={RECORD_FROM}',
                 f'-PerihelionRecordInterval={RECORD_INTERVAL}'])
    if shore or start:
        if shore and 'dive' in build.get('shots', {}):
            # Recompute the vetted route rather than trusting an editable shot list.
            dry = survey(folder/'terrain.ephf').splitlines()[0]
            direction = tuple(map(float, dry.split('|')[3].split(',')))
        else:
            direction = coast(folder/'terrain.ephf') if shore else start
        if not all(math.isfinite(x) for x in direction) or math.hypot(*direction) < .001:
            raise ValueError('Invalid start direction')
        args.append('-PerihelionStart=' + ','.join(f'{a:.9f}' for a in direction))
    subprocess.run(args, cwd=PROJECT, check=True, timeout=240,
                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    check(log, name, shore, realtime)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    parser.add_argument('sources', nargs='+', type=Path)
    location = parser.add_mutually_exclusive_group()
    location.add_argument('--shore', action='store_true')
    location.add_argument('--start', type=float, nargs=3, help='replay an earlier landing direction')
    parser.add_argument('--realtime', action='store_true', help='measure elapsed-time FPS without screenshots')
    parser.add_argument('--time', type=float, help='initial world time in seconds, e.g. from a twilight camera list')
    parser.add_argument('--editor', type=Path, default=PROJECT.parents[1]/'Engine/Binaries/Win64/UnrealEditor-Cmd.exe')
    args = parser.parse_args()
    for source in args.sources:
        drive(source.resolve(), args.run.resolve(), args.editor, args.shore, args.realtime, args.start, args.time)
