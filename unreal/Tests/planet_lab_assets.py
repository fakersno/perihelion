"""Read back generated maps and their saved body definitions in a disposable UE editor."""
import os
from pathlib import Path
import re
import sys

import unreal as ue

project = Path(ue.Paths.project_dir()).resolve()
sys.path.insert(0, str(project / "Tools"))
from planet_lab.recipe import key, map_path, read, validate


def check(folder):
    design = validate(read(folder / "recipe.json"))
    gas = "gas" in design
    data = b"" if gas else (folder / "terrain.ephf").read_bytes()
    assert folder.name == key(design, data)
    level = map_path(folder.name)
    assert ue.get_editor_subsystem(ue.LevelEditorSubsystem).load_level(level), level
    actors = ue.get_editor_subsystem(ue.EditorActorSubsystem).get_all_level_actors()
    bodies = [a.get_editor_property("definition") for a in actors if isinstance(a, ue.PerihelionBody)]
    ids = [str(b.get_editor_property("body_id")).lower() for b in bodies]
    name = "lab_" + design["id"]
    assert sorted(ids) == ["aubade", name], ids
    assert sum(isinstance(a, ue.PerihelionSkyRig) for a in actors) == 1
    body = bodies[ids.index(name)]
    get = body.get_editor_property
    assert get("gas_giant") == gas and get("radius_m") == design["radius_m"]
    assert bool(get("ring_material")) == ("ring" in design)
    assert bool(get("ocean_mesh")) == bool(design.get("sea_fraction"))
    assert bool(get("terrain_mesh")) == gas
    assert bool(get("terrain_chunks")) != gas
    assert bool(get("terrain").get_editor_property("height_field")) != gas
    assert get("terrain_material").get_path_name().startswith(level.rsplit("/", 1)[0] + "/")
    if gas:
        assert get("globe_lighting") and not get("cloud_material")
    else:
        site = get("landing_direction")
        assert abs(site.x**2 + site.y**2 + site.z**2 - 1.) < 1.e-5
        ue.log(f"[planet-lab-qa] {name} saved --start {site.x:.9f} {site.y:.9f} {site.z:.9f}")
        assert get("terrain").get_editor_property("match_terrain_triangles")
        if design["sea_fraction"]:
            assert get("ocean_material") and get("sea_grid_mesh") and get("sea_grid_material")
            sky, = (a for a in actors if isinstance(a, ue.PerihelionSkyRig))
            assert sky.get_editor_property("underwater_material").get_path_name().startswith("/Game/Perihelion/Lab/")
        if "ecology" in design:
            assert sky.get_editor_property("underwater_material").get_path_name().startswith(level.rsplit("/", 1)[0] + "/")
            rules = get("ground_cover")
            assert rules and abs(get("ground_cover_radius_m") - 38.) < .001
            assert abs(get("ground_cover_far_radius_m") - 160.) < .001
            assert any(rule.get_editor_property("far") for rule in rules)
            assert any(rule.get_editor_property("altitude_max_m") < 0 for rule in rules)
            assert any(rule.get_editor_property("altitude_min_m") > 0 for rule in rules)
            batches = get("scatter")
            assert batches and any(b.get_editor_property("collision") for b in batches)
            assert all(len(b.get_editor_property("instances")) for b in batches)
            for item in (*rules, *batches):
                mesh = item.get_editor_property("mesh")
                assert mesh and not mesh.get_path_name().startswith("/Game/Perihelion/Lab/")
            count = sum(len(b.get_editor_property("instances")) for b in batches)
            ue.log(f"[planet-lab-qa] PASS {name} grounded scan instances={count} cover rules={len(rules)}")
            return
    expected = {"Arch"} if "arch" in design else set()
    expected.update(s["kind"] for s in design.get("habitat", {}).get("species", []))
    counts = {}
    for batch in get("scatter"):
        model = batch.get_editor_property("mesh")
        assert model and batch.get_editor_property("material")
        assert model.get_path_name().startswith(level.rsplit("/", 1)[0] + "/")
        kind = model.get_name().split("_")[1]
        n = len(batch.get_editor_property("instances"))
        assert n > 0
        counts[kind] = counts.get(kind, 0) + n
    assert set(counts) == expected, (counts, expected)
    ue.log(f"[planet-lab-qa] PASS {name} gas={gas} ring={bool(get('ring_material'))} instances={counts}")


if __name__ == "__main__":
    if "-PlanetIsolatedQA" not in ue.SystemLibrary.get_command_line():
        raise RuntimeError("Run this in an isolated editor with -PlanetIsolatedQA")
    for label in os.environ["PERIHELION_LAB_KEYS"].split(","):
        if not re.fullmatch(r"[a-z][a-z0-9_]{1,23}_[a-f0-9]{12}", label):
            raise ValueError(label)
        check(project / "Saved" / "PlanetLab" / label)
