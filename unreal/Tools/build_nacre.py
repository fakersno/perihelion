"""Build Nacre and its companion, preserving the existing System actors."""
import ast
from pathlib import Path
import unreal

source = Path(__file__).with_name("build_slice.py")
tree = ast.parse(source.read_text(encoding="utf-8"))
tree.body.pop()  # Reuse authoring helpers without running the full solar-system build.
scope = {"__file__": str(source)}
exec(compile(tree, str(source), "exec"), scope)
assets = scope["ASSETS"]
edit = scope["EDIT"]
tools = scope["TOOLS"]
set_all = scope["set_all"]


def crystal_material():
    path = "/Game/Perihelion/Materials/M_Nacre"
    material = assets.load_asset(path)
    if not material:
        material = tools.create_asset("M_Nacre", "/Game/Perihelion/Materials", unreal.Material, unreal.MaterialFactoryNew())
    edit.delete_all_material_expressions(material)
    position = edit.create_material_expression(material, unreal.MaterialExpressionWorldPosition)
    local = edit.create_material_expression(material, unreal.MaterialExpressionTransformPosition)
    local.set_editor_property("transform_source_type", unreal.MaterialPositionTransformSource.TRANSFORMPOSSOURCE_WORLD)
    local.set_editor_property("transform_type", unreal.MaterialPositionTransformSource.TRANSFORMPOSSOURCE_LOCAL)
    scope["connect"](position, "", local, "")
    shader = edit.create_material_expression(material, unreal.MaterialExpressionCustom)
    shader.set_editor_property("output_type", unreal.CustomMaterialOutputType.CMOT_FLOAT4)
    pin = unreal.CustomInput()
    pin.set_editor_property("input_name", "P")
    exposure_pin = unreal.CustomInput()
    exposure_pin.set_editor_property("input_name", "Exposure")
    shader.set_editor_property("inputs", [pin, exposure_pin])
    exposure = edit.create_material_expression(material, unreal.MaterialExpressionEyeAdaptation)
    scope["connect"](exposure, "", shader, "Exposure")
    shader.set_editor_property("code", """
float3 n = normalize(P);
float3 q = n * 9.0 + 0.65 * sin(n.yzx * 13.0) + 0.22 * sin(n.zxy * 31.0);
float d = min(abs(sin(q.x + q.y * 0.45)), min(abs(sin(q.y + q.z * 0.7)), abs(sin(q.z - q.x * 0.6))));
float aa = max(fwidth(d), 0.003);
float seam = 1.0 - smoothstep(0.018, 0.018 + aa * 2.0, d);
float halo = 1.0 - smoothstep(0.025, 0.14, d);
float ice = smoothstep(-0.1, 0.65, sin(n.z * 11.0 + sin(n.x * 8.0)) + n.z * 0.6);
float grain = 0.5 + 0.5 * sin(P.x * 0.018) * sin(P.y * 0.021) * sin(P.z * 0.015);
float3 rock = lerp(float3(0.018,0.012,0.035), float3(0.10,0.055,0.16), grain);
float3 color = lerp(rock, float3(0.28,0.48,0.56), ice);
return float4(color * (1.0 - halo * 0.65), (seam * 0.85 + halo * 0.015) / max(Exposure, 0.000001));
""")
    scope["connect"](local, "", shader, "P")
    scope["connect_property"](shader, "", unreal.MaterialProperty.MP_BASE_COLOR)
    mask = edit.create_material_expression(material, unreal.MaterialExpressionComponentMask)
    mask.set_editor_property("a", True)
    for channel in ("r", "g", "b"):
        mask.set_editor_property(channel, False)
    scope["connect"](shader, "", mask, "")
    glow = edit.create_material_expression(material, unreal.MaterialExpressionConstant3Vector)
    glow.set_editor_property("constant", unreal.LinearColor(0.015, 0.55, 1.4, 1))
    multiply = edit.create_material_expression(material, unreal.MaterialExpressionMultiply)
    scope["connect"](mask, "", multiply, "A")
    scope["connect"](glow, "", multiply, "B")
    scope["connect_property"](multiply, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    rough = edit.create_material_expression(material, unreal.MaterialExpressionConstant)
    rough.set_editor_property("r", 0.46)
    scope["connect_property"](rough, "", unreal.MaterialProperty.MP_ROUGHNESS)
    edit.set_base_material_usage(material, unreal.MaterialUsage.MATUSAGE_NANITE, True)
    edit.recompile_material(material)
    assets.save_loaded_asset(material)
    return material


def build():
    levels = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not levels.load_level("/Game/Perihelion/Maps/System"):
        raise RuntimeError("System map missing")
    material = crystal_material()
    body = scope["definition"]("DA_Nacre")
    terrain = unreal.PerihelionTerrainSettings()
    set_all(terrain, {"seed": 812, "face_resolution": 512, "render_chunks_per_face": 8,
                     "collision_chunks_per_face": 0,
                     "layers": [scope["noise"](2.2, 650, 4, 0.92), scope["noise"](9, 230, 4, 0.8)],
                     "features": [scope["feature"]("The Eye", unreal.PerihelionTerrainFeature.CRATER, (1,0,0.2), 2600, 850, 0.8),
                                  scope["feature"]("Crown", unreal.PerihelionTerrainFeature.PLATEAU, (-0.3,0.8,0.5), 1100, 1100, 0.7)]})
    set_all(body, {"body_id": "nacre", "display_name": "Nacre", "radius_m": 7000,
                   "surface_gravity": 6.2, "max_gravity": 22, "influence_radius_m": 42000,
                   "parent_id": "aubade", "orbit_radius_m": 580000, "orbit_period_s": 11000,
                   "orbit_phase_rad": 1.6, "orbit_tilt_rad": 0.18, "spin_period_s": 3400,
                   "axial_tilt_rad": 0.48, "breathable": False, "atmosphere_height_m": 1100,
                   "rayleigh_scattering": unreal.LinearColor(0.35,0.10,0.85,1), "rayleigh_scale": 0.015,
                   "mie_scale": 0.0002, "mist_per_km": 0.015,
                   "terrain": terrain, "terrain_material": material, "micro_relief": 0})
    if not unreal.PerihelionPlanetBuilder.build_terrain(body, "/Game/Perihelion/Planets/Nacre"):
        raise RuntimeError("Nacre terrain build failed")
    assets.save_loaded_asset(body)
    moon = scope["definition"]("DA_NacreShard")
    small = unreal.PerihelionTerrainSettings()
    set_all(small, {"seed": 813, "face_resolution": 128, "render_chunks_per_face": 2,
                   "collision_chunks_per_face": 0, "layers": [scope["noise"](2,180,4,0.8)]})
    set_all(moon, {"body_id": "nacreshard", "display_name": "Nacre Shard", "radius_m": 950,
                   "surface_gravity": 1.2, "max_gravity": 5, "influence_radius_m": 4000,
                   "parent_id": "nacre", "orbit_radius_m": 25000, "orbit_period_s": 1600,
                   "orbit_phase_rad": 0.7, "orbit_tilt_rad": 0.65, "spin_period_s": 1600,
                   "terrain": small, "terrain_material": material})
    if not unreal.PerihelionPlanetBuilder.build_terrain(moon, "/Game/Perihelion/Planets/NacreShard"):
        raise RuntimeError("Shard terrain build failed")
    assets.save_loaded_asset(moon)
    actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    for definition in (body, moon):
        actor = next((a for a in actors.get_all_level_actors() if isinstance(a, unreal.PerihelionBody)
                      and a.get_editor_property("definition") == definition), None)
        if not actor:
            actor = actors.spawn_actor_from_class(unreal.PerihelionBody, unreal.Vector())
        actor.set_editor_property("definition", definition)
        actor.set_actor_label(str(definition.get_editor_property("display_name")))
        actor.rebuild()
    if not levels.save_current_level():
        raise RuntimeError("System save failed")
    unreal.log("[nacre] done")


build()
