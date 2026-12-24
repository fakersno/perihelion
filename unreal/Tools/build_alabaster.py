"""Builds Alabaster and its moon Lull into the Perihelion project with UnrealEditor -ExecutePythonScript.

Alabaster is the tableland-canyon-saltpan-atoll world (Tools/terrain/alabaster.py, baked by
Tools/terrain/bake_alabaster.py). It runs through the project's own pipeline and rendering: the same
cube-sphere height field and "EPHF" fields, the same PerihelionPlanetBuilder terrain/ocean/depth/
stream/near-ground builders, the same planet material function, ocean, cloud deck, ground-cover and
scatter systems. No polar ice, no volcano, no black sand, no aurora: the palette is pale salt and
sand, dry steppe, layered warm cliff rock. The world is placed in its own map, /Game/Perihelion/Maps/
Alabaster, and added to the System map beside the other worlds. Re-running is safe (stamp-checked);
shared assets (M_Clouds, M_Stream, grass and stone materials, System map) are reused, never rewritten.
"""
import runpy
from pathlib import Path
import hashlib
import unreal

source = Path(__file__).with_name("build_slice.py")
scope = runpy.run_path(str(source))

ROOT = scope["ROOT"]
BAKES = scope["BAKES"]
ASSETS = scope["ASSETS"]
builder = unreal.PerihelionPlanetBuilder
set_all = scope["set_all"]
stamp_of = scope["stamp_of"]
unchanged = scope["unchanged"]
describe = scope["describe"]
log = lambda message: unreal.log(f"[alabaster] {message}")

FOLDER = f"{ROOT}/Planets/Alabaster"
MOON_FOLDER = f"{ROOT}/Planets/Lull"
MAP = f"{ROOT}/Maps/Alabaster"
SURFACES = {
    "moss": "grass_meadow/leafy_grass", "moss_far": "forest_floor/aerial_grass_rock",
    "field": "grass_meadow/rocky_terrain_02", "field_far": "forest_floor/aerial_rocks_02",
    "sand": "iceland/damp_sand", "sand_far": "sand/aerial_beach_01",
    "basalt": "iceland/dark_rock_02", "basalt_far": "rock_cliff/aerial_rocks_04",
    "snow": "snow_ice/snow_02", "snow_far": "snow_ice/snow_01",
    "regolith": "lunar_grey/moon_01", "moonrock": "iceland/dark_rock",
}
# Art direction for the ground material (same five scanned layers as Dawnhollow, different colours):
# dry straw-olive steppe, pale salt/sand, warm layered cliff rock, a little dark-green moss in hollows.
COLOURS = {
    "moss": (0.052, 0.068, 0.030),
    "field": (0.118, 0.108, 0.060),
    "sand": (0.340, 0.315, 0.265),
    "rock": (0.105, 0.080, 0.060),
    "snow": (0.66, 0.70, 0.76),
}


def shared(name):
    asset = ASSETS.load_asset(f"{ROOT}/{name}")
    if not asset:
        raise RuntimeError(f"shared asset missing: {name}")
    return asset


def terrain_attributes(body):
    shape = body.get_editor_property("terrain")
    field = shape.get_editor_property("height_field")
    if not field:
        raise RuntimeError("Alabaster has no imported height field yet")
    resolution = int(shape.get_editor_property("face_resolution"))
    name = "T_alabaster_Attr"
    stamp = stamp_of("terrain-attr-v3", field.get_path_name(), ASSETS.get_metadata_tag(body, "PerihelionBakeStamp"),
                     body.get_editor_property("radius_m"), resolution)
    texture = unchanged(f"{FOLDER}/{name}", stamp)
    if not texture:
        texture = builder.build_terrain_attributes(body, FOLDER, name)
        if not texture:
            raise RuntimeError("the terrain attributes could not be built")
        ASSETS.set_metadata_tag(texture, "PerihelionStamp", stamp)
        ASSETS.save_loaded_asset(texture)
        log(f"terrain attributes: rebuilt ({resolution} cells a face)")
    return texture, resolution


def terrain_heights(body):
    shape = body.get_editor_property("terrain")
    field = shape.get_editor_property("height_field")
    if not field:
        raise RuntimeError("Alabaster has no imported height field yet")
    resolution = int(field.get_editor_property("resolution"))
    name = "T_alabaster_Height"
    stamp = stamp_of("terrain-height-v3", field.get_path_name(), ASSETS.get_metadata_tag(body, "PerihelionBakeStamp"), resolution)
    texture = unchanged(f"{FOLDER}/{name}", stamp)
    if not texture:
        texture = builder.build_terrain_heights(body, FOLDER, name)
        if not texture:
            raise RuntimeError("the terrain heights could not be built")
        ASSETS.set_metadata_tag(texture, "PerihelionStamp", stamp)
        ASSETS.save_loaded_asset(texture)
        log(f"terrain heights: rebuilt ({resolution} cells a face)")
    return texture, resolution


def grass_meshes():
    result = {}
    for habit, count in (("turf", 3), ("meadow", 3), ("tall", 2)):
        meshes = [ASSETS.load_asset(f"{ROOT}/Grass/SM_Grass_{habit}_{variant}") for variant in range(count)]
        if not all(meshes):
            raise RuntimeError(f"grass clumps missing: {habit}")
        result[habit] = meshes
    return result


def dress_ground(body, surfaces):
    """What lies and grows on Alabaster's ground: dry steppe grass in straw and olive tones, pale
    weathered stones, a few outcrop warnings. Same rule system and materials as Dawnhollow, with
    Alabaster's own material instances (dry-biased grass, warm rock) and without the moss cushions."""
    stone = shared("Materials/M_Stone")
    green = shared("Materials/M_Grass")
    instance = scope["material_instance"]
    rock_col = {"RockColour": (0.105, 0.082, 0.062)}
    bare = instance(stone, "MI_Alabaster_Stone_Bare", {"MossAmount": 0.0}, rock_col)
    lichened = instance(stone, "MI_Alabaster_Stone", {"MossAmount": 0.18, "MossEdge": 0.45}, rock_col)
    stones = scope["import_scan"]("rocks/rock_moss_set_01") + scope["import_scan"]("rocks/rock_moss_set_02")
    boulders = scope["import_scan"]("rocks/boulder_01") + scope["import_scan"]("rocks/namaqualand_boulder_02") \
        + scope["import_scan"]("rocks/namaqualand_boulder_03")
    ledges = scope["import_scan"]("rocks/coastal_cliff_04") + scope["import_scan"]("rocks/coast_rocks_05")
    sized_rules, cover_rules = scope["sized_rules"], scope["cover_rules"]
    lie = dict(align_to_ground=1.0, scale_power=2.2)
    rules = []
    rules += sized_rules(stones, 0.55, 0.10, 0.5, material=bare, cover_max=0.15, max_slope_deg=50.0, random_tilt_deg=30.0, sink_fraction=0.22, **lie)
    rules += sized_rules(stones, 0.28, 0.10, 0.5, material=lichened, cover_min=0.15, max_slope_deg=45.0, random_tilt_deg=30.0, sink_fraction=0.3,
                         patch_frequency=600.0, patch_coverage=0.55, **lie)
    rules += sized_rules(stones, 0.06, 0.4, 1.3, material=lichened, max_slope_deg=45.0, random_tilt_deg=18.0, sink_fraction=0.3,
                         patch_frequency=600.0, patch_coverage=0.6, **lie)
    grass = grass_meshes()
    turf = instance(green, "MI_Alabaster_Turf", {"DryBias": 0.50},
                    {"Root": (0.028, 0.024, 0.013), "Tip": (0.078, 0.072, 0.038), "DryTip": (0.118, 0.104, 0.058)})
    meadow = instance(green, "MI_Alabaster_Meadow", {"DryBias": 0.62},
                      {"Root": (0.030, 0.026, 0.014), "Tip": (0.086, 0.078, 0.042), "DryTip": (0.128, 0.112, 0.062)})
    tall = instance(green, "MI_Alabaster_Tall", {"DryBias": 0.72},
                    {"Root": (0.034, 0.030, 0.016), "Tip": (0.096, 0.088, 0.048), "DryTip": (0.142, 0.124, 0.070)})
    rules += cover_rules(grass["turf"], 14.0, material=turf, cover_min=0.05, max_slope_deg=42.0, scale_min=0.9, scale_max=1.7, cast_shadow=False)
    rules += cover_rules(grass["meadow"], 4.0, material=meadow, cover_min=0.1, max_slope_deg=40.0, scale_min=0.8, scale_max=1.6,
                         patch_frequency=420.0, patch_coverage=0.72, cast_shadow=False)
    rules += cover_rules(grass["tall"] + grass["meadow"], 3.4, material=tall, cover_min=0.0, max_slope_deg=36.0, scale_min=0.9, scale_max=1.8,
                         patch_frequency=300.0, patch_coverage=0.45, cast_shadow=False)
    rules += sized_rules(boulders, 0.0034, 1.6, 5.0, material=lichened, far=True, max_slope_deg=45.0, random_tilt_deg=12.0, sink_fraction=0.3,
                         patch_frequency=90.0, patch_coverage=0.6, **lie)
    rules += sized_rules(stones, 0.014, 0.6, 1.7, material=lichened, far=True, max_slope_deg=42.0, random_tilt_deg=18.0, sink_fraction=0.3,
                         patch_frequency=160.0, patch_coverage=0.5, **lie)
    rules += sized_rules(stones + boulders, 0.034, 0.5, 2.2, material=bare, far=True, min_slope_deg=22.0, max_slope_deg=44.0, random_tilt_deg=25.0,
                         sink_fraction=0.25, **lie)
    body.set_editor_property("ground_cover", rules)
    body.set_editor_property("ground_cover_radius_m", 110.0)
    body.set_editor_property("ground_cover_far_radius_m", 650.0)
    log(f"ground cover: {len(rules)} rules")


def dress_rocks(body, surfaces):
    """What stands out of Alabaster's ground and shallows: weathered standing stones, outcrop walls and
    a few sea stacks — no columnar basalt. Same scatter system and rules as Dawnhollow's rocks, with
    Alabaster's warm stone colour."""
    stone = shared("Materials/M_Stone")
    instance = scope["material_instance"]
    radius = float(body.get_editor_property("radius_m"))
    bare = instance(stone, "MI_Alabaster_Stack", {"MossAmount": 0.15, "MossEdge": 0.60, "Macro": 1.0, "SeaRadiusM": radius},
                    {"RockColour": (0.098, 0.076, 0.058)})
    lichened = instance(stone, "MI_Alabaster_Standing", {"MossAmount": 0.20, "MossEdge": 0.50, "Macro": 1.0},
                        {"RockColour": (0.105, 0.082, 0.062)})
    boulders = scope["import_scan"]("rocks/boulder_01") + scope["import_scan"]("rocks/namaqualand_boulder_02") \
        + scope["import_scan"]("rocks/namaqualand_boulder_03")
    walls = scope["import_scan"]("rocks/coastal_cliff_04")
    for mesh in boulders + walls:
        setup = mesh.get_editor_property("body_setup")
        if setup and setup.get_editor_property("collision_trace_flag") != unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE:
            setup.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
            ASSETS.save_loaded_asset(mesh)
    rule = scope["scatter_rule"]
    rules = [
        # sea stacks in the shallows and on the tide line
        rule(boulders, 1.5, material=bare, min_altitude_m=-6.0, max_altitude_m=1.5, max_slope_deg=40.0,
             scale_min=5.0, scale_max=12.0, upright_min=1.5, upright_max=2.4, random_tilt_deg=7.0, sink_cm=0.0, sink_fraction=0.22,
             patch_frequency=70.0, patch_coverage=0.42, plateau_clearance=0.0, collision=True),
        # standing stones on the steppe and the plateau top
        rule(boulders, 1.2, material=lichened, min_altitude_m=6.0, max_altitude_m=360.0, max_slope_deg=16.0,
             scale_min=4.0, scale_max=11.0, upright_min=1.25, upright_max=2.1, random_tilt_deg=5.0, sink_cm=0.0, sink_fraction=0.2,
             patch_frequency=45.0, patch_coverage=0.34, plateau_clearance=1.3, collision=True),
        # low walls of outcrop on the gentler slopes
        rule(walls, 0.18, material=lichened, min_altitude_m=5.0, max_altitude_m=380.0, min_slope_deg=5.0, max_slope_deg=26.0,
             scale_min=0.28, scale_max=0.58, align_to_ground=0.6, random_tilt_deg=3.0, sink_cm=0.0, sink_fraction=0.3,
             patch_frequency=30.0, patch_coverage=0.5, plateau_clearance=1.3, collision=True),
    ]
    scatter_stamp = stamp_of("alabaster-rocks-v1", ASSETS.get_metadata_tag(body, "PerihelionBakeStamp"),
                             body.get_editor_property("radius_m"), body.get_editor_property("micro_relief"),
                             describe(body.get_editor_property("terrain")), describe(rules))
    if len(body.get_editor_property("scatter")) > 0 and ASSETS.get_metadata_tag(body, "PerihelionScatterStamp") == scatter_stamp:
        log("rocks: unchanged, kept")
        return
    count = builder.build_scatter(body, rules)
    ASSETS.set_metadata_tag(body, "PerihelionScatterStamp", scatter_stamp)
    log(f"rocks: {count} instances")


def build_alabaster(surfaces):
    baked = BAKES / "alabaster_1024.ephf"
    if not baked.exists():
        raise RuntimeError(f"{baked} is missing: run Tools/terrain/run.sh bake_alabaster.py 1024 <outdir>")
    bake_stamp = hashlib.sha1(baked.read_bytes()).hexdigest()[:16]

    body = scope["definition"]("DA_Alabaster")
    terrain = unreal.PerihelionTerrainSettings()
    set_all(terrain, {"seed": 7, "face_resolution": 1024, "render_chunks_per_face": 12, "collision_chunks_per_face": 0,
                      "continents": True})
    set_all(body, {"body_id": "alabaster", "radius_m": 5200.0, "terrain": terrain})

    field_path = f"{FOLDER}/HF_alabaster"
    field = ASSETS.load_asset(field_path) if ASSETS.does_asset_exist(field_path) else None
    if field and ASSETS.get_metadata_tag(body, "PerihelionBakeStamp") == bake_stamp:
        terrain.set_editor_property("height_field", field)
        body.set_editor_property("terrain", terrain)
    else:
        if not builder.import_height_field(body, str(baked), FOLDER):
            raise RuntimeError("the baked terrain could not be imported")
        field = ASSETS.load_asset(field_path)
        terrain.set_editor_property("height_field", field)
        body.set_editor_property("terrain", terrain)
        ASSETS.set_metadata_tag(body, "PerihelionBakeStamp", bake_stamp)
        log("baked terrain Alabaster: imported")
    ASSETS.save_loaded_asset(body)

    shape = body.get_editor_property("terrain")
    stamp = f"alabaster-v1|{bake_stamp}|{body.get_editor_property('radius_m')}|{shape.get_editor_property('face_resolution')}|" \
            f"{shape.get_editor_property('render_chunks_per_face')}"
    if body.get_editor_property("terrain_chunks") and ASSETS.get_metadata_tag(body, "PerihelionTerrainStamp") == stamp:
        log("terrain Alabaster: unchanged, kept")
    else:
        if not builder.build_terrain(body, FOLDER):
            raise RuntimeError("terrain build failed: Alabaster")
        ASSETS.set_metadata_tag(body, "PerihelionTerrainStamp", stamp)
        ASSETS.set_metadata_tag(body, "PerihelionOceanStamp", "")
        ASSETS.save_loaded_asset(body)
        log("terrain Alabaster built")

    ocean_stamp = f"ocean-mesh-v4|{stamp}"
    if not body.get_editor_property("ocean_mesh") or ASSETS.get_metadata_tag(body, "PerihelionOceanStamp") != ocean_stamp:
        if not builder.build_ocean(body, FOLDER, 0.0):
            raise RuntimeError("ocean build failed: Alabaster")
        ASSETS.set_metadata_tag(body, "PerihelionOceanStamp", ocean_stamp)
        ASSETS.save_loaded_asset(body)
        log("ocean Alabaster built")

    depth_path = f"{FOLDER}/T_alabaster_Depth"
    depth_stamp = f"depth-v2|{stamp}"
    if not ASSETS.does_asset_exist(depth_path) or ASSETS.get_metadata_tag(body, "PerihelionDepthStamp") != depth_stamp:
        if not builder.build_depth_map(body, FOLDER, 2048):
            raise RuntimeError("depth map build failed: Alabaster")
        ASSETS.set_metadata_tag(body, "PerihelionDepthStamp", depth_stamp)
        ASSETS.save_loaded_asset(body)
        log("depth map Alabaster built")
    depth = ASSETS.load_asset(depth_path)
    body.set_editor_property("ocean_material", scope["make_ocean_material"](depth, "sea", "_Alabaster", 5200.0))
    scope["dress_sea"](body, depth, "_Alabaster")
    log("sea Alabaster dressed")

    stream_stamp = f"streams-v3|{stamp}"
    if not body.get_editor_property("stream_mesh") or ASSETS.get_metadata_tag(body, "PerihelionStreamStamp") != stream_stamp:
        if not builder.build_streams(body, FOLDER, 0.60, 0.22):
            raise RuntimeError("stream build failed: Alabaster")
        ASSETS.set_metadata_tag(body, "PerihelionStreamStamp", stream_stamp)
        log("streams Alabaster built")
    body.set_editor_property("stream_material", shared("Materials/M_Stream"))

    ground = (
        {"moss": surfaces["moss"], "field": surfaces["field"], "sand": surfaces["sand"], "rock": surfaces["basalt"], "snow": surfaces["snow"]},
        {"moss": surfaces["moss_far"], "field": surfaces["field_far"], "sand": surfaces["sand_far"], "rock": surfaces["basalt_far"],
         "snow": surfaces["snow_far"]})
    options = dict(world_suffix="_Alabaster", rock_start=0.34, snow_line_m=480.0, colours=COLOURS, attributes=terrain_attributes(body))
    materials = {
        "planet": scope["make_planet_material"]("M_Planet_Alabaster", *ground, **options),
        "far": scope["make_planet_material"]("M_Planet_Alabaster_Far", *ground, variant="far", **options),
        "near": scope["make_planet_material"]("M_Ground_Alabaster_Near", *ground, variant="near",
                                              land=terrain_heights(body), **options),
    }
    log("materials Alabaster ready")

    set_all(body, {
        "display_name": "Alabaster", "surface_gravity": 10.2, "max_gravity": 38.0,
        "influence_radius_m": 70000.0, "breathable": True, "parent_id": "aubade",
        "orbit_radius_m": 800000.0, "orbit_period_s": 18000.0, "orbit_phase_rad": 1.15, "orbit_tilt_rad": 0.04,
        "spin_period_s": 1800.0, "spin_phase_rad": 0.6, "axial_tilt_rad": 0.14,
        # A clear, dry sky: the same atmosphere model as Dawnhollow, a little thinner and calmer.
        "atmosphere_height_m": 1500.0, "rayleigh_scattering": unreal.LinearColor(0.135, 0.455, 0.90, 1.0),
        "mie_scale": 0.00045, "absorption_scale": 1.8, "absorption": unreal.LinearColor(0.42, 1.0, 0.10, 1.0),
        "rayleigh_scale": 0.0320, "mist_per_km": 0.16, "mist_height_m": 150.0,
        "tide_amplitude_m": 3.5, "tide_body": "lull", "tide_collection": scope["world_parameters"]("_Alabaster"),
        "aurora_material": None,
        "cloud_base_m": 290.0, "cloud_thickness_m": 120.0, "cloud_material": shared("Materials/M_Clouds"),
        "micro_relief": 1.0,
        "terrain_material": materials["planet"], "terrain_mesh_scale": 1.0,
    })
    dress_ground(body, surfaces)
    grid = scope["GROUND_GRID"]
    set_all(body, {"ground_grid_mesh": shared("Planets/SM_GroundGrid"), "ground_grid_material": materials["near"],
                   "terrain_far_material": materials["far"], "ground_grid_rings": grid["rings"],
                   "ground_grid_half_cells": grid["half_cells"], "ground_grid_spacing_m": grid["spacing_m"]})
    dress_rocks(body, surfaces)
    ASSETS.save_loaded_asset(body)
    log("Alabaster body saved")
    return body


def build_lull(surfaces):
    moon = scope["definition"]("DA_Lull")
    craters = unreal.PerihelionCraterSettings()
    set_all(craters, {"enabled": True, "largest_m": 460.0, "smallest_m": 30.0, "saturation": 0.12,
                      "maria_fraction": 0.18, "maria_saturation": 0.08, "maria_depth_m": 8.0})
    terrain = unreal.PerihelionTerrainSettings()
    moon_shape = {
        "seed": 97, "face_resolution": 512, "render_chunks_per_face": 8, "collision_chunks_per_face": 0,
        "layers": [scope["noise"](2.2, 8.0, 3), scope["noise"](30.0, 0.5, 3)],
        "craters": craters, "features": [],
    }
    set_all(terrain, moon_shape)
    set_all(moon, {
        "body_id": "lull", "display_name": "Lull",
        "radius_m": 1150.0, "surface_gravity": 2.6, "max_gravity": 10.0, "influence_radius_m": 4600.0,
        "breathable": False, "parent_id": "alabaster",
        "orbit_radius_m": 23000.0, "orbit_period_s": 900.0, "orbit_phase_rad": 0.8, "orbit_tilt_rad": 0.10,
        "spin_period_s": 900.0, "atmosphere_height_m": 0.0,
        "terrain": terrain, "terrain_mesh_scale": 1.0,
    })
    stamp_m = f"lull-v1|{moon_shape['seed']}|512|8"
    if moon.get_editor_property("terrain_chunks") and ASSETS.get_metadata_tag(moon, "PerihelionTerrainStamp") == stamp_m:
        log("terrain Lull: unchanged, kept")
    else:
        if not builder.build_terrain(moon, MOON_FOLDER):
            raise RuntimeError("terrain build failed: Lull")
        ASSETS.set_metadata_tag(moon, "PerihelionTerrainStamp", stamp_m)
        ASSETS.set_metadata_tag(moon, "PerihelionOceanStamp", "")
        ASSETS.save_loaded_asset(moon)
        log("terrain Lull built")
    if not moon.get_editor_property("ocean_mesh") or ASSETS.get_metadata_tag(moon, "PerihelionOceanStamp") != f"underlay|{stamp_m}":
        offset = moon.get_editor_property("terrain_min_m") - 30.0
        if not builder.build_ocean(moon, MOON_FOLDER, offset):
            raise RuntimeError("underlay build failed: Lull")
        ASSETS.set_metadata_tag(moon, "PerihelionOceanStamp", f"underlay|{stamp_m}")
        log(f"underlay Lull built (offset {offset:.0f} m)")
    moon.set_editor_property("terrain_material", scope["make_moon_material"](
        "M_Planet_Lull", surfaces["regolith"], surfaces["moonrock"],
        highland=(0.110, 0.105, 0.096), mare=(0.048, 0.046, 0.043)))
    moon.set_editor_property("ocean_material", shared("Materials/M_Underlay"))
    set_all(moon, {"scatter": [], "ground_cover": []})
    ASSETS.save_loaded_asset(moon)
    log("Lull body saved")
    return moon


def build_map(body, moon):
    levels = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    if ASSETS.does_asset_exist(MAP):
        if not levels.load_level(MAP):
            raise RuntimeError("could not load the Alabaster map")
        for actor in actors.get_all_level_actors():
            if isinstance(actor, (unreal.PerihelionBody, unreal.PerihelionSkyRig, unreal.PlayerStart)):
                actors.destroy_actor(actor)
    elif not levels.new_level(MAP):
        raise RuntimeError("could not create the Alabaster map")
    star = ASSETS.load_asset(f"{ROOT}/Bodies/DA_Aubade")
    for definition in (star, body, moon):
        actor = actors.spawn_actor_from_class(unreal.PerihelionBody, unreal.Vector())
        actor.set_actor_label(str(definition.get_editor_property("display_name")))
        actor.set_editor_property("definition", definition)
        actor.rebuild()
    rig = actors.spawn_actor_from_class(unreal.PerihelionSkyRig, unreal.Vector())
    rig.set_actor_label("Sky")
    rig.set_editor_property("star_material", shared("Materials/M_Stars"))
    rig.set_editor_property("mist_material", shared("Materials/M_Mist"))
    rig.set_editor_property("motes_mesh", shared("Effects/SM_Motes"))
    rig.set_editor_property("motes_material", shared("Materials/M_Motes"))
    rig.set_editor_property("puff_mesh", shared("Effects/SM_Puff"))
    rig.set_editor_property("puff_material", shared("Materials/M_Puff"))
    rig.set_editor_property("flame_material", shared("Materials/M_JetFlame"))
    rig.set_editor_property("underwater_material", shared("Materials/M_Underwater"))
    start = actors.spawn_actor_from_class(unreal.PlayerStart, unreal.Vector(0, 0, 60000))
    start.set_actor_label("Start")
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    world.get_world_settings().set_editor_property("default_game_mode", unreal.PerihelionSliceGameMode)
    if not levels.save_current_level():
        raise RuntimeError("could not save the Alabaster map")
    log("Alabaster map saved")


def add_to_system(bodies):
    levels = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    if not levels.load_level(f"{ROOT}/Maps/System"):
        raise RuntimeError("System map missing")
    scope["sync_bodies"](unreal, actors, bodies)
    if not levels.save_current_level():
        raise RuntimeError("System save failed")
    log("System map saved")


def main():
    surfaces = {name: scope["import_surface"](name, relative) for name, relative in SURFACES.items()}
    body = build_alabaster(surfaces)
    moon = build_lull(surfaces)
    build_map(body, moon)
    add_to_system((body, moon))
    log("done")


if __name__ == "__main__":
    main()
