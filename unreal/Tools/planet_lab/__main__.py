"""python Tools/planet_lab --help (run outside Unreal)."""
import argparse
import json
import math
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "terrain")]
from planet_lab.recipe import SCHEMA, key, map_path, read, validate


def merge(original, patch):
    """Partial edits keep unmentioned fields. Arrays are replaced as a whole."""
    if isinstance(original, dict) and isinstance(patch, dict):
        return {**original, **{k: merge(original.get(k), v) for k, v in patch.items()}}
    return patch


def write(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def start_config(body, time_seconds=None):
    """PlaceAtStart reads Game config. -PerihelionTime is for photo sessions."""
    section = '[/Script/Perihelion.PerihelionSettings]'
    option = f'-ini:Game:{section}:StartBody={body}'
    if time_seconds is not None:
        if not math.isfinite(time_seconds) or time_seconds < 0:
            raise ValueError('Expected a finite, non-negative world time')
        option += f',{section}:StartTimeSeconds={time_seconds:.6f}'
    return option


def play_command(editor, root, label, shore=None):
    """Load only the verified game map. Leave the editor session and defaults alone."""
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,23}_[0-9a-f]{12}", label):
        raise ValueError("Use the key from a completed Lab build")
    folder = root / label
    recipe = validate(read(folder / "recipe.json"))
    if "gas" in recipe:
        raise ValueError("Exploration requires a planet with a surface")
    level = map_path(label)
    if key(recipe, (folder / "terrain.ephf").read_bytes()) != label or read(folder / "build.json")["map"] != level:
        raise ValueError("Stale level. Rebuild this recipe before playing.")
    if not (PROJECT / "Content" / (level.removeprefix("/Game/") + ".umap")).is_file():
        raise ValueError(f"Missing local UE map {level}")
    if not editor.is_file():
        raise ValueError(f"UE editor not found at {editor}")
    command = [str(editor.resolve()), str(PROJECT / "Perihelion.uproject"), level, "-game", "-windowed",
               "-NoRayTracing", "-NoP4", "-nosplash", "-PerihelionWeather=fronts"]
    seconds = None
    if shore is not None:
        from planet_lab.coast import shore_start
        direction, seconds = shore_start(folder / "terrain.ephf", shore)
        command.append("-PerihelionStart=" + ",".join(f"{v:.9f}" for v in direction))
    return [*command, start_config("lab_" + recipe["id"], seconds)]


def draft(recipe, size, root):
    from planet_lab.geology import generate, encode
    from planet_lab.preview import render
    if "gas" in recipe:
        # UE's smooth cloud-top sphere is independent of the solid terrain bake.
        size, data, fields = 256, b"", {}
        metrics = {"bands": recipe["gas"]["bands"], "warnings": []}
    else:
        fields, metrics = generate(recipe, size)
        data = encode(fields)
    label = key(recipe, data)
    folder = root / label
    folder.mkdir(parents=True, exist_ok=True)
    write(folder / "recipe.json", recipe)
    if data:
        (folder / "terrain.ephf").write_bytes(data)
    render(recipe, fields, folder / "study.png")
    record = {"key": label, "resolution": size, "folder": str(folder), "metrics": metrics,
              "recipe": str(folder / "recipe.json"), "study": str(folder / "study.png")}
    write(folder / "draft.json", record)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest="action", required=True)
    cmds.add_parser("schema", help="emit the AI authoring JSON schema")
    play = cmds.add_parser("play", help="launch an existing rocky Lab map with normal player controls")
    play.add_argument("key")
    play.add_argument("--shore", nargs="?", const="day", choices=("day", "sunset", "night", "midnight"),
                      help="start on the surveyed shore at the selected local time, with normal controls")
    play.add_argument("--out", type=Path, default=PROJECT / "Saved/PlanetLab")
    play.add_argument("--editor", type=Path, default=PROJECT.parents[1] / "Engine/Binaries/Win64/UnrealEditor.exe")
    play.add_argument("--dry-run", action="store_true", help="check the map and print the launch arguments")
    review = cmds.add_parser("gallery", help="compare saved candidates in a local HTML page")
    review.add_argument("keys", nargs="+", help="candidate keys from draft or build")
    review.add_argument("--out", type=Path, default=PROJECT / "Saved/PlanetLab")
    for action in ("validate", "draft", "build"):
        sub = cmds.add_parser(action)
        sub.add_argument("recipes", nargs="+", type=Path)
        sub.add_argument("--patch", type=Path, help="JSON object of revisions, arrays replaced in full")
        if action != "validate":
            sub.add_argument("--size", type=int, choices=(128, 256, 512, 1024), default=256)
            sub.add_argument("--out", type=Path, default=PROJECT / "Saved/PlanetLab")
        if action == "draft":
            sub.add_argument("--count", type=int, choices=range(1, 13), default=1, help="consecutive seeds per design")
        if action == "build":
            sub.add_argument("--editor", type=Path, default=PROJECT.parents[1] / "Engine/Binaries/Win64/UnrealEditor-Cmd.exe")
            sub.add_argument("--capture", action="store_true", help="render orbit, dusk and detail in game")
            sub.add_argument("--coast", action="store_true",
                             help="include orbit, dusk, detail and a shoreline transect from dry land to the seabed")
    args = parser.parse_args()
    if args.action == "play":
        command = play_command(args.editor, args.out.resolve(), args.key, args.shore)
        if args.dry_run:
            print(json.dumps(command))
        else:
            process = subprocess.Popen(command, cwd=PROJECT)
            print(json.dumps({"map": command[2], "pid": process.pid}))
        return
    if args.action == "schema":
        print(json.dumps(SCHEMA, indent=2))
        return
    if args.action == "gallery":
        from planet_lab.gallery import gallery
        print(json.dumps({"gallery": str(gallery(args.out.resolve(), args.keys))}))
        return
    patch = read(args.patch) if args.patch else {}
    if not isinstance(patch, dict):
        raise ValueError("patch must be an object")
    designs = []
    for path in args.recipes:
        design = validate(merge(read(path), patch))
        for i in range(getattr(args, "count", 1)):
            designs.append(validate({**design, "seed": (design["seed"] + i) % 2147483648}))
    for recipe in designs:
        if args.action == "validate":
            print(json.dumps({"valid": True, "id": recipe["id"]}))
            continue
        record = draft(recipe, args.size, args.out.resolve())
        if args.action == "build":
            from planet_lab.capture import check_exposure, run_editor
            folder = Path(record["folder"])
            level = map_path(record["key"])
            shots = run_editor(args.editor, folder, level, recipe, capture=args.capture or args.coast, coast=args.coast)
            record["map"] = level
            if shots:
                record["shots"] = {k: str(folder / f"{k}.png") for k in shots}
                record["exposure"] = check_exposure(folder, shots)
            write(folder / "build.json", record)
        print(json.dumps(record, allow_nan=False), flush=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        sys.exit(1)
