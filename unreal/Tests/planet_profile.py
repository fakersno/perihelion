"""Compare two System runs captured with planet_profile.ps1, first with -Legacy."""
import argparse
import csv
from datetime import datetime
from html import escape
import os
from pathlib import Path
import re

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1] / "Saved/PlanetQA"
VIEWS = ("night", "orbit", "coast", "term", "lullFar")
COUNTERS = ("GameThreadTime", "RenderThreadTime", "GPUTime", "GPUSceneInstanceCount",
            "Exclusive/GameThread/Tickables", "Exclusive/RenderThread/UpdatePrimitiveTransform",
            "Exclusive/RenderThread/PrepareDistanceFieldScene")


def check_run(folder, legacy, start_body="alabaster"):
    log = (folder / "game.log").read_text(encoding="utf-8", errors="replace")
    refs = re.findall(r"Perihelion frame: reference is now (.+)", log)
    if not refs or refs[0] != start_body or refs[-1] != start_body:
        raise ValueError(f"Expected start and finish on {start_body} in {folder}")
    if legacy != ("-PerihelionFullTerrain" in log):
        raise ValueError(f"Wrong render path for {folder}")
    shots = {}
    state = {}
    targets = {line.split("|")[0]: line.split("|")[2]
               for line in (folder / "list.txt").read_text().splitlines()}
    for line in log.splitlines():
        change = re.search(r"Perihelion terrain: (\w+) (detail|orbital)", line)
        if change:
            state[change[1]] = change[2]
        shot = re.search(r"PerihelionShot: (\w+) at time (\d+) s, sun elevation ([-.\d]+) deg, tide ([+-.\d]+) m", line)
        if shot:
            view = shot[1]
            if not legacy and (state.get(targets[view]) != "detail" or
                               (view == "lullFar" and state.get("lull") != "orbital")):
                raise ValueError(f"Wrong terrain detail for {view}: {state}")
            shots[view] = np.array(shot.groups()[1:], dtype=float)
    if list(shots) != list(targets) or (legacy and state):
        raise ValueError(f"Incomplete shots or unexpected LOD in {folder}")
    return refs, shots


def compare_views(before, after, legacy=True, start_body="alabaster"):
    refs, original = check_run(before, legacy, start_body)
    new_refs, optimized = check_run(after, False, start_body)
    if refs != new_refs:
        raise ValueError(f"Reference mismatch: {refs} vs {new_refs}")
    errors = {}
    for view in original:
        delta = abs(original[view] - optimized[view])
        if (delta > [0, 0.11, 0.11]).any():
            raise ValueError(f"Time / sun / tide mismatch in {view}: {delta}")
        images = []
        for folder in (before, after):
            with Image.open(folder / f"{view}.png") as image:
                if image.size != (1348, 1022):
                    raise ValueError(f"Unexpected resolution in {view}")
                images.append(np.asarray(image.convert("RGB"), dtype=np.int16))
        diff = abs(images[0] - images[1])
        errors[view] = (diff.mean(), np.percentile(diff, 99))
    return errors


def report(before, after, old, new, errors, sweep=False, locked=False):
    base = escape(Path(os.path.relpath(before, after)).as_posix())
    with (after / "index.html").open("w", encoding="utf-8") as out:
        scene = "Vesper" if "vesper" in old else "System"
        out.write(f'<!doctype html><meta charset="utf-8"><title>{scene} · 实机回归</title>')
        out.write("""
<style>body{background:#10151c;color:#e1ebf4;font:16px system-ui;margin:4%}
table{border-collapse:collapse}td,th{padding:.6em 1em;text-align:left;border-bottom:1px solid #415165}
img{width:49.6%}a{color:#89e0ee}h2{margin-top:2em}</style>
<h1>""" + scene + """ · 1348 × 1022</h1><p>UE -game 离屏渲染，关闭硬件光追。左侧为优化前，右侧为优化后。
帧时间单位为毫秒。</p>""")
        if locked:
            out.write("<p>固定随机种子和 1/24 秒模拟步长。取切入后第 27–78 帧，统计实际渲染吞吐与耗时。</p>")
        else:
            out.write("<p>每个机位统计切入后 1.1 至 3.25 秒。</p>" if sweep else
                      "<p>每个机位统计截图前 3.5 至 0.1 秒。</p>")
        out.write("""
<table><tr><th>机位<th>平均 FPS<th>中位帧时间<th>P95 帧时间<th>样本帧数</tr>""")
        for view in old:
            out.write(f'<tr><td><a href="#{view}">{view}</a>')
            for i in (1, 2, 3, 0):
                digits = 2 if i else 0
                out.write(f"<td>{old[view][i]:.{digits}f} → {new[view][i]:.{digits}f}")
            out.write("</tr>")
        out.write('</table><p><a href="comparison.csv">逐项性能数据</a> · 点击查看原图。RGB 绝对差按 0–255 统计，含动态水面与时序采样。</p>')
        for view, (mean, p99) in errors.items():
            out.write(f'<h2 id="{view}">{view} · RGB 平均差 {mean:.2f} · P99 {p99:.0f}</h2>')
            for folder, label in ((base, "优化前"), (".", "优化后")):
                src = f"{folder}/{view}.png"
                out.write(f'<a href="{src}"><img loading="lazy" alt="{label}" src="{src}"></a> ')


def samples(folder):
    log = (folder / "game.log").read_text(encoding="utf-8", errors="replace")
    stamps = {}
    for ts, name in re.findall(r"^\[([\d.:-]+)\].*?PerihelionShot: (\w+) at time .*? ->", log, re.M):
        stamps[name] = datetime.strptime(ts, "%Y.%m.%d-%H.%M.%S:%f")
    start = re.search(r"^\[([\d.:-]+)\].*?PerihelionShot: night: csvprofile start", log, re.M)
    if not start or "list finished" not in log:
        raise ValueError(f"Incomplete capture in {folder}")
    zero = datetime.strptime(start[1], "%Y.%m.%d-%H.%M.%S:%f")
    with (folder / "profile.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    # UE appends counters during collection and writes the final header at the end.
    header = rows[-2]
    if header[0] != "EVENTS":
        raise ValueError("Missing final CSV header")
    def values(name):
        i = header.index(name)
        return np.array([float(row[i] or 0) if i < len(row) else 0 for row in rows[1:-2]])

    frames = values("FrameTime")
    clock = frames.cumsum() / 1000
    result = {}
    for view in VIEWS:
        end = (stamps[view] - zero).total_seconds()
        # Skip streaming, camera cuts and the screenshot readback.
        keep = (clock > end - 3.5) & (clock < end - 0.1)
        if keep.sum() < 20:
            raise ValueError(f"Insufficient samples in {view}")
        dt = frames[keep]
        result[view] = [len(dt), 1000 / dt.mean(), np.median(dt), np.percentile(dt, 95)]
        result[view].extend(np.median(values(k)[keep]) for k in COUNTERS if k in header)
    return result, [k for k in COUNTERS if k in header]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before")
    parser.add_argument("after")
    args = parser.parse_args()
    before, after = ROOT / args.before, ROOT / args.after
    if (before / "list.txt").read_bytes() != (after / "list.txt").read_bytes():
        raise ValueError("Different cameras or shot order")
    old, columns = samples(before)
    new, new_columns = samples(after)
    if columns != new_columns:
        raise ValueError("Mismatched profiler counters")
    errors = compare_views(before, after)
    report(before, after, old, new, errors)
    print("RGB MAE", {v: round(float(m), 2) for v, (m, _) in errors.items()})
    with (after / "comparison.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["view", "run", "frames", "fps", "median_ms", "p95_ms", *columns])
        for view in VIEWS:
            for run, stats in (("before", old), ("after", new)):
                line = [view, run, *np.round(stats[view], 2)]
                writer.writerow(line)
                print(*line)
