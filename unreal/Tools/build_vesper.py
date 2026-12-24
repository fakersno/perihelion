"""Builds Vesper and its moon Vigil into the Perihelion project with UnrealEditor -ExecutePythonScript.

Vesper is the ring-continent world (Tools/terrain/vesper.py, baked by Tools/terrain/bake_vesper.py).
It uses the project's own pipeline and look: the same offline height field and "EPHF" fields, the same
PerihelionPlanetBuilder terrain/ocean/depth/stream/near-ground builders, the same planet material
(make_planet_material with Dawnhollow's palette and scans), the same ocean, cloud deck, grass,
stones and basalt scatter. Only the shape — ring continent, inland sea, Heart, Blade, Sentinel, Sisters,
southern cap — is new.

The build is safe to re-run (every step checks its stamp), and it never rewrites assets shared with
Dawnhollow (M_Clouds, M_Stream, grass meshes, basalt meshes, the System map): those are reused as they
are, so it can run while an editor still has the project open. The world is placed in its own map,
/Game/Perihelion/Maps/Vesper (star, Vesper, Vigil).
"""
import runpy
from pathlib import Path
import hashlib
import unreal

# Reuse build_slice's authoring helpers without running its full solar-system build.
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
log = lambda message: unreal.log(f"[vesper] {message}")

FOLDER = f"{ROOT}/Planets/Vesper"
MOON_FOLDER = f"{ROOT}/Planets/Vigil"
MAP = f"{ROOT}/Maps/Vesper"
SURFACES = {
    "moss": "grass_meadow/leafy_grass", "moss_far": "forest_floor/aerial_grass_rock",
    "field": "grass_meadow/rocky_terrain_02", "field_far": "forest_floor/aerial_rocks_02",
    "sand": "iceland/damp_sand", "sand_far": "sand/aerial_beach_01",
    "basalt": "iceland/dark_rock_02", "basalt_far": "rock_cliff/aerial_rocks_04",
    "snow": "snow_ice/snow_02", "snow_far": "snow_ice/snow_01",
    "regolith": "lunar_grey/moon_01", "moonrock": "iceland/dark_rock",
}


def shared(name):
    """Loads an existing shared asset (material, mesh) without rebuilding it."""
    asset = ASSETS.load_asset(f"{ROOT}/{name}")
    if not asset:
        raise RuntimeError(f"shared asset missing: {name}")
    return asset


def terrain_attributes(body):
    """Vesper's own values (slope, flow, young, ice, cover) baked on its cube grid for the ground material."""
    shape = body.get_editor_property("terrain")
    field = shape.get_editor_property("height_field")
    if not field:
        raise RuntimeError("Vesper has no imported height field yet")
    resolution = int(shape.get_editor_property("face_resolution"))
    name = "T_vesper_Attr"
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
    """Vesper's heights on its cube grid for the near ground (UPerihelionGroundSurfaceComponent)."""
    shape = body.get_editor_property("terrain")
    field = shape.get_editor_property("height_field")
    if not field:
        raise RuntimeError("Vesper has no imported height field yet")
    resolution = int(field.get_editor_property("resolution"))
    name = "T_vesper_Height"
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
    """The existing grass clumps (SM_Grass_* under /Game/Perihelion/Grass), by habit."""
    result = {}
    for habit, count in (("turf", 3), ("meadow", 3), ("tall", 2)):
        meshes = [ASSETS.load_asset(f"{ROOT}/Grass/SM_Grass_{habit}_{variant}") for variant in range(count)]
        if not all(meshes):
            raise RuntimeError(f"grass clumps missing: {habit}")
        result[habit] = meshes
    return result


def dress_ground(body, surfaces):
    """What lies and grows on Vesper's ground, around the camera: the same rule set and stone/grass
    materials as Dawnhollow (same one geology, same thufur cushions, heath and sedge), with Vesper's
    own material-instance names so nothing shared is rewritten."""
    stone = shared("Materials/M_Stone")
    green = shared("Materials/M_Grass")
    instance = scope["material_instance"]
    bare = instance(stone, "MI_Vesper_Stone_Bare", {"MossAmount": 0.0})
    lichened = instance(stone, "MI_Vesper_Stone", {"MossAmount": 0.45, "MossEdge": 0.6})
    cushion = instance(stone, "MI_Vesper_Stone_Moss", {"MossAmount": 1.0, "MossEdge": -0.35})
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
    rules += sized_rules(stones + boulders, 0.16, 0.7, 1.9, material=cushion, cover_min=0.3, max_slope_deg=34.0, random_tilt_deg=8.0,
                         sink_fraction=0.62, patch_frequency=260.0, patch_coverage=0.75, **lie)
    grass = grass_meshes()
    heath = instance(green, "MI_Vesper_Heath", {"DryBias": 0.25},
                     {"Root": (0.022, 0.015, 0.011), "Tip": (0.056, 0.030, 0.024), "DryTip": (0.070, 0.046, 0.030)})
    rules += cover_rules(grass["turf"], 15.0, cover_min=0.05, max_slope_deg=42.0, scale_min=0.9, scale_max=1.7, cast_shadow=False)
    rules += cover_rules(grass["meadow"], 4.5, cover_min=0.1, max_slope_deg=40.0, scale_min=0.8, scale_max=1.6,
                         patch_frequency=420.0, patch_coverage=0.72, cast_shadow=False)
    sedge = instance(green, "MI_Vesper_Sedge", {"DryBias": 0.60},
                     {"Root": (0.030, 0.038, 0.016), "Tip": (0.070, 0.076, 0.036), "DryTip": (0.112, 0.100, 0.052)})
    rules += cover_rules(grass["tall"] + grass["meadow"], 3.2, material=sedge, cover_min=0.0, max_slope_deg=36.0, scale_min=0.9, scale_max=1.8,
                         patch_frequency=300.0, patch_coverage=0.45, cast_shadow=False)
    rules += cover_rules(grass["turf"] + grass["meadow"], 4.0, material=heath, cover_min=-0.2, max_slope_deg=42.0, scale_min=0.9, scale_max=1.7,
                         patch_frequency=520.0, patch_coverage=0.45, cast_shadow=False)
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
    """What stands up out of Vesper's land and sea: basalt columns, sea stacks, standing rocks and low
    outcrop walls, placed once for the whole world — Dawnhollow's rules, Vesper's own material instances."""
    stone = shared("Materials/M_Stone")
    instance = scope["material_instance"]
    radius = float(body.get_editor_property("radius_m"))
    bare = instance(stone, "MI_Vesper_Stack", {"MossAmount": 0.5, "MossEdge": 0.82, "Macro": 1.0, "SeaRadiusM": radius},
                    {"RockColour": (0.019, 0.019, 0.022)})
    lichened = instance(stone, "MI_Vesper_Standing", {"MossAmount": 0.45, "MossEdge": 0.6, "Macro": 1.0},
                        {"RockColour": (0.030, 0.030, 0.034)})
    boulders = scope["import_scan"]("rocks/boulder_01") + scope["import_scan"]("rocks/namaqualand_boulder_02") \
        + scope["import_scan"]("rocks/namaqualand_boulder_03")
    walls = scope["import_scan"]("rocks/coastal_cliff_04")
    for mesh in boulders + walls:
        setup = mesh.get_editor_property("body_setup")
        if setup and setup.get_editor_property("collision_trace_flag") != unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE:
            setup.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
            ASSETS.save_loaded_asset(mesh)
    basalt = {"massifs": [shared(f"Rocks/Basalt/SM_Basalt_Massif_{k}") for k in range(3)],
              "causeways": [shared(f"Rocks/Basalt/SM_Basalt_Causeway_{k}") for k in range(3)]}
    columns = instance(stone, "MI_Vesper_Basalt", {"MossAmount": 0.85, "MossEdge": 0.72, "Macro": 0.0, "Tiling": 1.6, "SeaRadiusM": radius},
                       {"RockColour": (0.024, 0.024, 0.027)})
    upright = dict(material=columns, align_to_ground=0.0, sink_fraction=0.0, collision=True)
    rule = scope["scatter_rule"]
    rules = [
        rule(basalt["massifs"], 0.9, min_altitude_m=-5.0, max_altitude_m=40.0, max_slope_deg=18.0,
             scale_min=0.8, scale_max=1.3, random_tilt_deg=3.0, sink_cm=415.0,
             patch_frequency=70.0, patch_coverage=0.45, plateau_clearance=0.0, **upright),
        rule(basalt["causeways"], 2.2, min_altitude_m=-2.5, max_altitude_m=6.0, max_slope_deg=13.0,
             scale_min=0.85, scale_max=1.25, random_tilt_deg=3.0, sink_cm=160.0,
             patch_frequency=60.0, patch_coverage=0.5, plateau_clearance=0.0, **upright),
        rule(basalt["causeways"], 0.35, min_altitude_m=6.0, max_altitude_m=200.0, max_slope_deg=12.0,
             scale_min=0.7, scale_max=1.1, random_tilt_deg=3.0, sink_cm=170.0,
             patch_frequency=40.0, patch_coverage=0.35, plateau_clearance=1.3, **upright),
        rule(boulders, 1.7, material=bare, min_altitude_m=-6.0, max_altitude_m=1.5, max_slope_deg=40.0,
             scale_min=5.0, scale_max=13.0, upright_min=1.5, upright_max=2.6, random_tilt_deg=7.0, sink_cm=0.0, sink_fraction=0.22,
             patch_frequency=70.0, patch_coverage=0.42, plateau_clearance=0.0, collision=True),
        rule(boulders, 1.3, material=lichened, min_altitude_m=6.0, max_altitude_m=300.0, max_slope_deg=16.0,
             scale_min=4.0, scale_max=11.0, upright_min=1.25, upright_max=2.1, random_tilt_deg=5.0, sink_cm=0.0, sink_fraction=0.2,
             patch_frequency=45.0, patch_coverage=0.34, plateau_clearance=1.3, collision=True),
        rule(walls, 0.17, material=lichened, min_altitude_m=5.0, max_altitude_m=320.0, min_slope_deg=5.0, max_slope_deg=26.0,
             scale_min=0.28, scale_max=0.58, align_to_ground=0.6, random_tilt_deg=3.0, sink_cm=0.0, sink_fraction=0.3,
             patch_frequency=30.0, patch_coverage=0.5, plateau_clearance=1.3, collision=True),
    ]
    scatter_stamp = stamp_of("vesper-rocks-v1", ASSETS.get_metadata_tag(body, "PerihelionBakeStamp"),
                             body.get_editor_property("radius_m"), body.get_editor_property("micro_relief"),
                             describe(body.get_editor_property("terrain")), describe(rules))
    if len(body.get_editor_property("scatter")) > 0 and ASSETS.get_metadata_tag(body, "PerihelionScatterStamp") == scatter_stamp:
        log("rocks: unchanged, kept")
        return
    count = builder.build_scatter(body, rules)
    ASSETS.set_metadata_tag(body, "PerihelionScatterStamp", scatter_stamp)
    log(f"rocks: {count} instances")


def build_vesper(surfaces):
    baked = BAKES / "vesper_1024.ephf"
    if not baked.exists():
        raise RuntimeError(f"{baked} is missing: run Tools/terrain/run.sh bake_vesper.py 1024 <outdir>")
    bake_stamp = hashlib.sha1(baked.read_bytes()).hexdigest()[:16]

    body = scope["definition"]("DA_Vesper")
    terrain = unreal.PerihelionTerrainSettings()
    set_all(terrain, {"seed": 7, "face_resolution": 1024, "render_chunks_per_face": 12, "collision_chunks_per_face": 0,
                      "continents": True})
    set_all(body, {"body_id": "vesper", "radius_m": 5200.0, "terrain": terrain})

    field_path = f"{FOLDER}/HF_vesper"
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
        log("baked terrain Vesper: imported")
    ASSETS.save_loaded_asset(body)

    shape = body.get_editor_property("terrain")
    stamp = f"vesper-v1|{bake_stamp}|{body.get_editor_property('radius_m')}|{shape.get_editor_property('face_resolution')}|" \
            f"{shape.get_editor_property('render_chunks_per_face')}"
    if body.get_editor_property("terrain_chunks") and ASSETS.get_metadata_tag(body, "PerihelionTerrainStamp") == stamp:
        log("terrain Vesper: unchanged, kept")
    else:
        if not builder.build_terrain(body, FOLDER):
            raise RuntimeError("terrain build failed: Vesper")
        ASSETS.set_metadata_tag(body, "PerihelionTerrainStamp", stamp)
        ASSETS.set_metadata_tag(body, "PerihelionOceanStamp", "")
        ASSETS.save_loaded_asset(body)
        log("terrain Vesper built")

    ocean_stamp = f"ocean-mesh-v4|{stamp}"
    if not body.get_editor_property("ocean_mesh") or ASSETS.get_metadata_tag(body, "PerihelionOceanStamp") != ocean_stamp:
        if not builder.build_ocean(body, FOLDER, 0.0):
            raise RuntimeError("ocean build failed: Vesper")
        ASSETS.set_metadata_tag(body, "PerihelionOceanStamp", ocean_stamp)
        ASSETS.save_loaded_asset(body)
        log("ocean Vesper built")

    depth_path = f"{FOLDER}/T_vesper_Depth"
    depth_stamp = f"depth-v2|{stamp}"
    if not ASSETS.does_asset_exist(depth_path) or ASSETS.get_metadata_tag(body, "PerihelionDepthStamp") != depth_stamp:
        if not builder.build_depth_map(body, FOLDER, 2048):
            raise RuntimeError("depth map build failed: Vesper")
        ASSETS.set_metadata_tag(body, "PerihelionDepthStamp", depth_stamp)
        ASSETS.save_loaded_asset(body)
        log("depth map Vesper built")
    depth = ASSETS.load_asset(depth_path)
    body.set_editor_property("ocean_material", scope["make_ocean_material"](depth, "sea", "_Vesper", 5200.0))
    scope["dress_sea"](body, depth, "_Vesper")
    log("sea Vesper dressed")

    stream_stamp = f"streams-v3|{stamp}"
    if not body.get_editor_property("stream_mesh") or ASSETS.get_metadata_tag(body, "PerihelionStreamStamp") != stream_stamp:
        if not builder.build_streams(body, FOLDER, 0.60, 0.22):
            raise RuntimeError("stream build failed: Vesper")
        ASSETS.set_metadata_tag(body, "PerihelionStreamStamp", stream_stamp)
        log("streams Vesper built")
    body.set_editor_property("stream_material", shared("Materials/M_Stream"))

    # The ground, three ways: terrain chunks, the same with the near ground's hole, and the near ground itself.
    vesper_ground = (
        {"moss": surfaces["moss"], "field": surfaces["field"], "sand": surfaces["sand"], "rock": surfaces["basalt"], "snow": surfaces["snow"]},
        {"moss": surfaces["moss_far"], "field": surfaces["field_far"], "sand": surfaces["sand_far"], "rock": surfaces["basalt_far"],
         "snow": surfaces["snow_far"]})
    options = dict(world_suffix="_Vesper", rock_start=0.34, snow_line_m=400.0, attributes=terrain_attributes(body))
    materials = {
        "vesper": scope["make_planet_material"]("M_Planet_Vesper", *vesper_ground, **options),
        "vesper_far": scope["make_planet_material"]("M_Planet_Vesper_Far", *vesper_ground, variant="far", **options),
        "vesper_near": scope["make_planet_material"]("M_Ground_Vesper_Near", *vesper_ground, variant="near",
                                                     land=terrain_heights(body), **options),
    }
    log("materials Vesper ready")

    set_all(body, {
        "display_name": "Vesper", "surface_gravity": 10.0, "max_gravity": 38.0,
        "influence_radius_m": 70000.0, "breathable": True, "parent_id": "aubade",
        "orbit_radius_m": 800000.0, "orbit_period_s": 18000.0, "orbit_phase_rad": 1.15, "orbit_tilt_rad": 0.04,
        "spin_period_s": 1800.0, "spin_phase_rad": 0.6, "axial_tilt_rad": 0.12,
        # The same sky as Dawnhollow: teal day, rose and violet dusk, a strong absorbing layer.
        "atmosphere_height_m": 1500.0, "rayleigh_scattering": unreal.LinearColor(0.115, 0.455, 0.90, 1.0),
        "mie_scale": 0.00055, "absorption_scale": 2.2, "absorption": unreal.LinearColor(0.42, 1.0, 0.10, 1.0),
        "rayleigh_scale": 0.0331, "mist_per_km": 0.2, "mist_height_m": 150.0,
        "tide_amplitude_m": 4.0, "tide_body": "vigil", "tide_collection": scope["world_parameters"]("_Vesper"),
        # No aurora on Vesper (as on Alabaster): the sky keeps only its atmosphere, clouds and stars.
        "aurora_material": None,
        "cloud_base_m": 280.0, "cloud_thickness_m": 130.0, "cloud_material": shared("Materials/M_Clouds"),
        "micro_relief": 1.0,
        "terrain_material": materials["vesper"], "terrain_mesh_scale": 1.0,
    })
    dress_ground(body, surfaces)
    # The near ground: the same shared grid mesh and ring numbers as Dawnhollow, Vesper's own materials.
    grid = scope["GROUND_GRID"]
    set_all(body, {"ground_grid_mesh": shared("Planets/SM_GroundGrid"), "ground_grid_material": materials["vesper_near"],
                   "terrain_far_material": materials["vesper_far"], "ground_grid_rings": grid["rings"],
                   "ground_grid_half_cells": grid["half_cells"], "ground_grid_spacing_m": grid["spacing_m"]})
    dress_rocks(body, surfaces)
    ASSETS.save_loaded_asset(body)
    log("Vesper body saved")
    return body


def build_vigil(surfaces):
    moon = scope["definition"]("DA_Vigil")
    craters = unreal.PerihelionCraterSettings()
    set_all(craters, {"enabled": True, "largest_m": 500.0, "smallest_m": 32.0, "saturation": 0.11,
                      "maria_fraction": 0.22, "maria_saturation": 0.10, "maria_depth_m": 8.0})
    terrain = unreal.PerihelionTerrainSettings()
    moon_shape = {
        "seed": 83, "face_resolution": 512, "render_chunks_per_face": 8, "collision_chunks_per_face": 0,
        "layers": [scope["noise"](2.2, 8.0, 3), scope["noise"](30.0, 0.5, 3)],
        "craters": craters, "features": [],
    }
    set_all(terrain, moon_shape)
    set_all(moon, {
        "body_id": "vigil", "display_name": "Vigil",
        "radius_m": 1200.0, "surface_gravity": 2.8, "max_gravity": 10.0, "influence_radius_m": 4800.0,
        "breathable": False, "parent_id": "vesper",
        "orbit_radius_m": 23000.0, "orbit_period_s": 900.0, "orbit_phase_rad": 0.8, "orbit_tilt_rad": 0.10,
        "spin_period_s": 900.0, "atmosphere_height_m": 0.0,
        "terrain": terrain, "terrain_mesh_scale": 1.0,
    })
    stamp_m = f"vigil-v1|{moon_shape['seed']}|512|8"
    if moon.get_editor_property("terrain_chunks") and ASSETS.get_metadata_tag(moon, "PerihelionTerrainStamp") == stamp_m:
        log("terrain Vigil: unchanged, kept")
    else:
        if not builder.build_terrain(moon, MOON_FOLDER):
            raise RuntimeError("terrain build failed: Vigil")
        ASSETS.set_metadata_tag(moon, "PerihelionTerrainStamp", stamp_m)
        ASSETS.set_metadata_tag(moon, "PerihelionOceanStamp", "")
        ASSETS.save_loaded_asset(moon)
        log("terrain Vigil built")
    if not moon.get_editor_property("ocean_mesh") or ASSETS.get_metadata_tag(moon, "PerihelionOceanStamp") != f"underlay|{stamp_m}":
        offset = moon.get_editor_property("terrain_min_m") - 30.0
        if not builder.build_ocean(moon, MOON_FOLDER, offset):
            raise RuntimeError("underlay build failed: Vigil")
        ASSETS.set_metadata_tag(moon, "PerihelionOceanStamp", f"underlay|{stamp_m}")
        log(f"underlay Vigil built (offset {offset:.0f} m)")
    moon.set_editor_property("terrain_material", scope["make_moon_material"](
        "M_Planet_Vigil", surfaces["regolith"], surfaces["moonrock"],
        highland=(0.115, 0.110, 0.100), mare=(0.050, 0.048, 0.045)))
    moon.set_editor_property("ocean_material", shared("Materials/M_Underlay"))
    set_all(moon, {"scatter": [], "ground_cover": []})
    ASSETS.save_loaded_asset(moon)
    log("Vigil body saved")
    return moon


def build_map(body, moon):
    levels = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    if ASSETS.does_asset_exist(MAP):
        if not levels.load_level(MAP):
            raise RuntimeError("could not load the Vesper map")
        for actor in actors.get_all_level_actors():
            if isinstance(actor, (unreal.PerihelionBody, unreal.PerihelionSkyRig, unreal.PlayerStart)):
                actors.destroy_actor(actor)
    elif not levels.new_level(MAP):
        raise RuntimeError("could not create the Vesper map")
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
        raise RuntimeError("could not save the Vesper map")
    log("Vesper map saved")


def main():
    surfaces = {name: scope["import_surface"](name, relative) for name, relative in SURFACES.items()}
    body = build_vesper(surfaces)
    moon = build_vigil(surfaces)
    build_map(body, moon)
    log("done")


main()
