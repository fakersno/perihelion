"""Read back generated maps and their saved body definitions in a disposable UE editor."""
import os
from pathlib import Path
import re
import struct
import sys

import unreal as ue

project = Path(ue.Paths.project_dir()).resolve()
sys.path.insert(0, str(project / "Tools"))
from planet_lab.recipe import front_cloud_parameters, key, map_path, read, validate


def check_terrain(body, folder, name, data):
    magic, n = struct.unpack_from("<4si", data)
    assert magic == b"EPHF" and n in (128, 256, 512, 1024)
    get = body.get_editor_property
    terrain = get("terrain").get_editor_property
    field = terrain("height_field")
    assert field.get_path_name() == f"{folder}/HF_{name}.HF_{name}", field
    assert field.get_editor_property("resolution") == terrain("face_resolution") == n
    assert terrain("match_terrain_triangles")
    assert terrain("collision_chunks_per_face") == 0 and not get("collision_chunks")

    def mesh_directory(mesh, stem):
        assert isinstance(mesh, ue.StaticMesh), stem
        directory, filename = mesh.get_path_name().rsplit("/", 1)
        assert filename == f"{stem}.{stem}", mesh.get_path_name()
        slots = mesh.get_editor_property("static_materials")
        assert len(slots) == 1 and not slots[0].get_editor_property("material_interface"), stem
        return directory

    chunks = get("terrain_chunks")
    side = n // 128
    assert terrain("render_chunks_per_face") == side and len(chunks) == 6 * side**2, name
    private = folder + "/Terrain"
    directory = None
    # BuildTerrain iterates faces, rows, then columns, but names columns first.
    for index, mesh in enumerate(chunks):
        face, offset = divmod(index, side**2)
        row, column = divmod(offset, side)
        path = mesh_directory(mesh, f"SM_{name}_Terrain_{face}_{column}_{row}")
        if directory is None:
            assert path == private or re.fullmatch(r"/Game/Perihelion/Lab/Shared/Geo_[0-9a-f]{24}/Terrain", path), path
            directory = path
        assert path == directory, (index, path, directory)
    # Cache hits may rebuild the orbital mesh in the new map's own package.
    orbital = mesh_directory(get("orbital_terrain"), f"SM_{name}_Orbital")
    assert orbital in (private, directory), (orbital, directory)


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
    expected_front = {k.lower(): v for k, v in front_cloud_parameters(design).items()}
    if "limbclearancer" in expected_front:
        expected_front["limbtopr"] = 1. + (get("cloud_base_m") + get("cloud_thickness_m")) / get("radius_m")
    extinction = design.get("front_clouds", {}).get("twilight_ev", 0.)
    assert abs(get("twilight_extinction_ev") - extinction) < .0001
    if extinction:
        assert get("cloud_material").get_path_name().startswith("/Game/Perihelion/Lab/Shared/M_CloudFront_")
    if expected_front:
        cloud = get("cloud_material")
        taper = expected_front.get("limbfade", 0) > 0
        codes = [node.get_editor_property("code") for i in range(16)
                 if (node := ue.find_object(cloud, f"MaterialExpressionCustom_{i}"))]
        assert any("LimbFade" in code for code in codes) == taper, level
        assert any("LimbTopR" in code for code in codes) == ("limbtopr" in expected_front), level
        if taper:
            assert cloud.get_path_name().startswith("/Game/Perihelion/Lab/Shared/M_CloudFront_")
    if "weather_seed" in design.get("front_clouds", {}):
        assert isinstance(get("front_weather"), ue.VolumeTexture)
        assert get("front_weather").get_path_name() == level.rsplit("/", 1)[0] + "/T_CloudFront.T_CloudFront"
        assert get("cloud_material").get_path_name().startswith("/Game/Perihelion/Lab/Shared/M_CloudFront_")
    else:
        assert not get("front_weather")
    assert abs(get("front_longitude_deg") - design.get("front_clouds", {}).get("longitude_deg", 0.)) < .0001
    actual_front = {str(k).lower(): v for k, v in get("front_cloud_parameters").items()}
    assert actual_front.keys() == expected_front.keys(), (actual_front, expected_front)
    assert all(abs(actual_front[k] - v) < 1.e-6 * max(1., v) for k, v in expected_front.items())
    if gas:
        assert get("globe_lighting") and not get("cloud_material")
    else:
        site = get("landing_direction")
        assert abs(site.x**2 + site.y**2 + site.z**2 - 1.) < 1.e-5
        ue.log(f"[planet-lab-qa] {name} saved --start {site.x:.9f} {site.y:.9f} {site.z:.9f}")
        private = level.rsplit("/", 1)[0]
        check_terrain(body, private, name, data)
        if design["sea_fraction"]:
            assert get("sea_grid_mesh")
            swash = design.get("ecology", {}).get("swash")
            for prop in ("ocean_material", "sea_grid_material", "ocean_far_material"):
                material = get(prop)
                assert material and material.get_path_name().startswith(private + "/"), prop
                if swash:
                    glow = ue.MaterialEditingLibrary.get_material_instance_scalar_parameter_value(material, "BioGlow")
                    assert abs(glow - swash["plankton"]) < 1.e-5
            sky, = (a for a in actors if isinstance(a, ue.PerihelionSkyRig))
            assert sky.get_editor_property("underwater_material").get_path_name().startswith("/Game/Perihelion/Lab/")
        if "ecology" in design:
            water = sky.get_editor_property("underwater_material")
            assert water.get_path_name().startswith(private + "/")
            water_id = design["ecology"].get("waterline") == "single_layer_water"
            sources = [node.get_editor_property("scene_texture_id") for i in range(16)
                       if (node := ue.find_object(water, f"MaterialExpressionSceneTexture_{i}"))]
            assert ue.SceneTextureId.PPI_POST_PROCESS_INPUT0 in sources, (private, sources)
            assert (ue.SceneTextureId.PPI_SHADING_MODEL_ID in sources) == water_id, (private, sources)
            code, = (node.get_editor_property("code") for i in range(16)
                     if (node := ue.find_object(water, f"MaterialExpressionCustom_{i}")))
            assert ("SHADINGMODELID_SINGLELAYERWATER" in code) == water_id, private
            assert ("abs(fromCentre - SeaRadiusCm)" in code) != water_id, private
            if "caustics" in design["ecology"]:
                from planet_lab.caustics import NAME, PACKAGE
                flux = design["ecology"]["caustics"]
                for scalar, prop in (("CausticMetres", "tile_m"), ("CausticGain", "contrast")):
                    value = ue.MaterialEditingLibrary.get_material_default_scalar_parameter_value(water, scalar)
                    assert abs(value - flux[prop]) < 1.e-5, (scalar, value)
                registry = ue.AssetRegistryHelpers.get_asset_registry()
                hard = ue.AssetRegistryDependencyOptions(include_hard_package_references=True)
                deps = registry.get_dependencies(private + "/M_Underwater", hard)
                assert PACKAGE + "/" + NAME in map(str, deps), deps
                has_waves = "/Game/Perihelion/Textures/Water/T_Water_ChopAnim" in map(str, deps)
                assert has_waves == ("surface_chop" in flux), deps
                if has_waves:
                    chop = ue.MaterialEditingLibrary.get_material_default_scalar_parameter_value(water, "SurfaceChop")
                    assert abs(chop - flux["surface_chop"]) < 1.e-5, chop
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
