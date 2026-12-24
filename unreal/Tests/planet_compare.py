"""Compare two runs from planet_capture.ps1. Inspect large differences in the local HTML viewer."""
from html import escape
from pathlib import Path
import argparse
import numpy as np
from PIL import Image


def compare(root, before, after, output="comparison.html"):
    paths = sorted(p.relative_to(root / before) for p in (root / before).glob("*/*.png"))
    if not paths or set(paths) != {p.relative_to(root / after) for p in (root / after).glob("*/*.png")}:
        raise ValueError("Capture sets are empty or have different views")
    rows = []
    for path in paths:
        old, new = [root / run / path for run in (before, after)]
        with Image.open(old) as a, Image.open(new) as b:
            if a.size != b.size:
                raise ValueError(f"Resolution changed for {path}")
            x, y = [np.asarray(im.convert("RGB"), dtype=np.float32) for im in (a, b)]
        if min(x.std(), y.std()) < 1:
            raise ValueError(f"Blank frame at {path}")
        delta = np.abs(x-y).mean(axis=2)
        metric = f"RGB 平均绝对差 {delta.mean():.2f} / 255　差值大于 25 的像素占 {(delta > 25).mean():.2%}"
        print(path, f"MAE {delta.mean():.2f} / 255, delta > 25 on {(delta > 25).mean():.2%}")
        rows.append(f'<section><h2>{escape(str(path.with_suffix("")))}</h2><p>{metric}</p>'
                    f'<div><img alt="Before" src="{escape(old.relative_to(root).as_posix())}">'
                    f'<img alt="After" src="{escape(new.relative_to(root).as_posix())}"></div></section>')
    page = """<!doctype html><meta charset="utf-8"><title>Perihelion · Planet QA</title>
    <style>body{background:#0b121b;color:#d3e7eb;font:16px system-ui;margin:2% auto;width:94%;max-width:1600px}
    div,header{display:grid;grid-template-columns:1fr 1fr;gap:8px}
    header{position:sticky;top:0;background:#0b121b;padding:12px 0;color:#7cdec9}
    section{margin:12px 0 36px;border-top:1px solid #32404e}img{width:100%}
    p{color:#b1c4d3}h2{font-size:18px}</style>
    <h1>Perihelion · 星球画面对比</h1><p>固定相机和起始时间，800 × 660，关闭光线追踪。
    每个像素取 RGB 三通道绝对差的平均值。动态云层、海浪、自动曝光和时域采样均可产生差异。</p>
    <header><strong>修复前</strong><strong>修复后</strong></header>"""
    (root / output).write_text(page + "".join(rows), encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("before")
    parser.add_argument("after")
    parser.add_argument("--output", default="comparison.html")
    args = parser.parse_args()
    compare(Path(__file__).resolve().parents[1] / "Saved/PlanetQA", args.before, args.after, args.output)
