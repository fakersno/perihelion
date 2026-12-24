"""Local side-by-side review. Each view links to the unmodified original."""
from html import escape
from pathlib import Path

from planet_lab.recipe import read, validate, key, map_path

MODES = {"orbit": "轨道", "dusk": "晨昏线", "detail": "地标近景", "study": "离线双半球"}
STYLE = """
*{box-sizing:border-box}
body{margin:0 auto;max-width:1750px;background:#080a0f;color:#f4f3ef;
font:15px/1.65 system-ui,"Microsoft YaHei",sans-serif;padding:4vw 4vw 5vw}
header,nav,.meta,footer{display:flex;align-items:center;gap:1rem;flex-wrap:wrap}
header,.meta{justify-content:space-between}
h1,h2,p{margin:0}h1{font-size:clamp(25px,3vw,45px);letter-spacing:.07em}
small,code,footer{color:#98a7b6;font:12px/1.6 ui-monospace,Consolas,monospace;letter-spacing:.05em}
small{color:#8ad6c7;letter-spacing:.18em}
nav{gap:6px}label{padding:8px 14px;color:#b3bfcd;cursor:pointer;border-radius:5px}
label:has(:checked){background:#b8e9dc;color:#102426}
label:focus-within{outline:1px solid #ddd}input{opacity:0;position:absolute;width:0}
main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(270px,100%),1fr));gap:1.6rem;margin:2rem 0}
article{min-width:0;display:flex;flex-direction:column;border-bottom:1px solid #28313b;padding-bottom:1rem}
img{width:100%;display:block;background:black;aspect-ratio:1024/864;object-fit:contain}
.study img{aspect-ratio:2/1}
main a.view{display:none}
.meta{margin-top:1.25rem}h2{font-size:23px;font-weight:600;letter-spacing:.08em}
p{color:#bfccd7;margin:.7rem 0 1.1rem;flex:1}
.palette{display:flex;gap:2px}i{width:15px;height:15px}
footer{margin-top:1rem;gap:.9rem;letter-spacing:0}
a{color:#8ad6c7;text-decoration:none}a:hover{text-decoration:underline}
details{margin-top:.7rem;color:#aebac5;overflow-wrap:anywhere}summary{cursor:pointer}
"""


def gallery(root: Path, labels):
    folders = []
    for label in labels:
        if Path(label).name != label or label in (".", ".."):
            raise ValueError("Use the key from draft or build, not a path")
        folder = root / label
        design = validate(read(folder / "recipe.json"))
        if key(design, b"" if "gas" in design else (folder / "terrain.ephf").read_bytes()) != label:
            raise ValueError(f"Recipe mismatch in {folder}")
        folders.append((label, design, read(folder / "draft.json")))
    captured = all((root / k / "build.json").is_file() and "shots" in read(root / k / "build.json")
                   and all((root / k / (mode + ".png")).is_file() for mode in MODES)
                   for k, _, _ in folders)
    modes = list(MODES) if captured else ["study"]
    css, buttons, cards = STYLE, [], []
    for mode in modes:
        css += f"body:has(#{mode}:checked) a.{mode}{{display:block}}\n"
        buttons.append(f'<label><input id="{mode}" type="radio" name="view" '
                       f'{"checked" if mode == modes[0] else ""}>{MODES[mode]}</label>')
    for label, design, record in folders:
        name, brief = escape(design["name"]), escape(design["brief"])
        views = ""
        for mode in modes:
            src = f"{label}/{mode}.png"
            views += (f'<a class="view {mode}" href="{src}"><img src="{src}" '
                      f'alt="{name} · {MODES[mode]}"></a>')
        swatches = "".join(f'<i style="background:{v}" title="{k} {v}"></i>'
                           for k, v in design["palette"].items())
        if "gas" in design:
            geology = f"气态巨星　半径 {design['radius_m']/1000:g} km　云带 {design['gas']['bands']}"
        else:
            sea = float(record["metrics"]["sea_fraction"])
            low, high = map(float, record["metrics"]["height_m"])
            geology = f"海面 {sea:.1%}　高程 {low:.0f} ～ {high:.0f} m"
        info = f"<details><summary>UE 关卡路径</summary><code>{map_path(label)}</code></details>" if captured else ""
        cards.append(f"""<article>{views}
        <div class="meta"><h2>{name}</h2><div class="palette">{swatches}</div></div>
        <p>{brief}</p><code>{geology}</code>
        <footer>SEED {design["seed"]} · {int(record["resolution"])}² / 面
        <a href="{label}/recipe.json">配方</a><a href="{label}/draft.json">测量</a></footer>{info}</article>""")
    caption = "UE 实机截图与离线选稿" if captured else "离线选稿 · 未模拟体积云和 UE 后期"
    html = f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Perihelion · 星球图鉴</title><style>{css}</style>
    <header><div><small>PERIHELION　/　PLANET LAB</small><h1>星球图鉴</h1></div>
    <nav>{''.join(buttons)}</nav></header><main>{''.join(cards)}</main>
    <footer>{caption}　·　点击图片查看原图　·　双半球背面单独补光</footer></html>"""
    path = root / "gallery.html"
    path.write_text(html, encoding="utf-8")
    return path
