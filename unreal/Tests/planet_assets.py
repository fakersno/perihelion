"""Run via UnrealEditor -ExecutePythonScript in a separate process. Never save the test level."""
from pathlib import Path
import runpy
import hashlib
import unreal

project = Path(unreal.Paths.project_dir()).resolve()
build = runpy.run_path(str(project / "Tools/build_slice.py"))
registry = runpy.run_path(str(project / "Tools/planet_registry.py"))
assets = build["ASSETS"]
root = build["ROOT"]
edit = unreal.MaterialEditingLibrary


def load(name):
    obj = assets.load_asset(f"{root}/{name}")
    assert obj, name
    return obj


def check_materials(body):
    get = body.get_editor_property
    collection = get("tide_collection")
    assert collection
    for prop in ("terrain_material", "ground_grid_material", "terrain_far_material",
                 "ocean_material", "ocean_far_material", "sea_grid_material"):
        mat = get(prop)
        ocean = prop in ("ocean_material", "ocean_far_material", "sea_grid_material")
        param = "SkyState" if ocean else "MoonTide"
        nodes = [node for i in range(32)
                 if (node := unreal.find_object(mat, f"MaterialExpressionCollectionParameter_{i}"))
                 and str(node.get_editor_property("parameter_name")) == param]
        assert nodes and all(node.get_editor_property("collection") == collection for node in nodes), mat
        if registry["body_id"](body) == "alabaster":
            if ocean:
                expected = build["alabaster_water"](build["ocean_code"]())
            else:
                expected = build["alabaster_surface"](build["NEAR_PIXEL_CODE" if prop == "ground_grid_material" else "PLANET_CODE"])
            assert any(node.get_editor_property("code").strip() == expected.strip() for i in range(12)
                       if (node := unreal.find_object(mat, f"MaterialExpressionCustom_{i}"))), mat
        if ocean:
            output = unreal.find_object(mat, "MaterialExpressionSingleLayerWaterMaterialOutput_0")
            scatter = edit.get_inputs_for_material_expression(mat, output)[0]
            assert scatter.get_editor_property("code").strip() == build["OCEAN_SCATTER_CODE"].strip(), mat
            inputs = edit.get_inputs_for_material_expression(mat, scatter)
            assert len(inputs) == 4 and str(inputs[-1].get_editor_property("parameter_name")) == "Scatter"
    key = registry["body_id"](body)
    if key != "earth":
        data = project / "SourceAssets/terrain" / f"{key}_1024.ephf"
        assert hashlib.sha1(data.read_bytes()).hexdigest()[:16] == assets.get_metadata_tag(body, "PerihelionBakeStamp")
    return collection


def test_system():
    levels = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    assert levels.load_level(f"{root}/Maps/System")
    core = [load(f"Bodies/DA_{key}") for key in ("Aubade", "Dawnhollow", "Hush", "Cinnabar", "Mercury")]
    bodies = registry["system_bodies"](assets, root, core)
    by_id = {registry["body_id"](d): d for d in bodies}
    assert set(by_id) == set("aubade dawnhollow hush cinnabar mercury nacre nacreshard alabaster lull".split())
    registry["validate_bodies"](bodies)
    vesper = load("Bodies/DA_Vesper")
    vigil = load("Bodies/DA_Vigil")
    registry["validate_bodies"]([core[0], vesper, vigil])
    try:
        registry["validate_bodies"](bodies + [vesper, vigil])
    except RuntimeError as exc:
        assert "Coincident orbits" in str(exc), exc
    else:
        raise AssertionError("Overlapping orbits were accepted")
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    collections = [check_materials(d) for d in (by_id["dawnhollow"], by_id["alabaster"], vesper, load("Solar/DA_Earth"))]
    library = unreal.MaterialLibrary
    for index, collection in enumerate(collections):
        library.set_vector_parameter_value(world, collection, "MoonTide", unreal.LinearColor(1, 0, 0, index + 1))
    for index, collection in enumerate(collections):
        assert library.get_vector_parameter_value(world, collection, "MoonTide").a == index + 1

    def members():
        return sorted((registry["body_id"](a.get_editor_property("definition")), a.get_name())
                      for a in actors.get_all_level_actors() if isinstance(a, unreal.PerihelionBody))

    before = members()
    assert [key for key, _ in before] == sorted(by_id)
    # Exercise both update and missing-pair recovery in memory, without writing to System.
    registry["sync_bodies"](unreal, actors, bodies)
    assert members() == before
    for actor in actors.get_all_level_actors():
        if isinstance(actor, unreal.PerihelionBody) and actor.get_editor_property("definition") in (by_id["alabaster"], by_id["lull"]):
            assert actors.destroy_actor(actor)
    registry["sync_bodies"](unreal, actors, bodies)
    assert [key for key, _ in members()] == sorted(by_id)
    unreal.log("[planet-qa] PASS System, orbits, tide isolation, 24 materials and bake fingerprints")


if __name__ == "__main__":
    if "-PlanetIsolatedQA" not in unreal.SystemLibrary.get_command_line():
        raise RuntimeError("Run in a disposable editor process with -PlanetIsolatedQA -ExecutePythonScript=...")
    test_system()
