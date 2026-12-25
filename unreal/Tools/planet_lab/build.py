"""UE editor entry point, launched by the external Planet Lab CLI on /Engine/Maps/Entry."""
import math
import os
from pathlib import Path
import runpy
import struct
import sys

import unreal as ue

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
from planet_lab.recipe import cloud_layer, front_cloud_parameters, key, linear, map_path, read, validate

shared = runpy.run_path(str(TOOLS / "build_slice.py"))
assets, tools, edit = shared["ASSETS"], shared["TOOLS"], shared["EDIT"]
set_all, connect, output = shared["set_all"], shared["connect"], shared["connect_property"]
builder = ue.PerihelionPlanetBuilder
ROOT = "/Game/Perihelion"

# Local xyz in cm. UV0 holds elevation and signed cover. Vertex B/A carry
# mineral and frost respectively. Fade fine strata before they alias in orbit.
ROCK = """
float3 p = P * .01;
float3 n = normalize(p);
float w = sin(dot(p, float3(.065,.033,.027))) * 1.7 + sin(dot(p.yzx,float3(.19,-.15,.12))) * .46;
float band = TerrainUV.x * .52 + w + dot(n, float3(51,-32,19));
float footprint = length(fwidth(p));
float grain = 0.;
[branch] if (footprint < 3.4)
{
    float grit = sin(p.x*.94+w) * sin(p.y*.73-w) * sin(p.z*1.12);
    grain = grit * (1-smoothstep(.6,3.4,footprint));
}
float layers = sin(band) * (1-smoothstep(.7,3.1,fwidth(band)));
float rock = saturate(TerrainUV.y*.5+.5 + layers*.10 + grain*.06);
float3 c = lerp(LowTint.rgb, HighTint.rgb, rock);
c = lerp(c, FrostTint.rgb, FrostMask);
float ore = saturate(VC3.b * (1 + .26*layers + .21*grain));
c = lerp(c, OreTint.rgb, ore);
c *= (1 + .115*layers + .08*grain) * (1 - .36*smoothstep(.06,.48,VC3.r));
// The palette represents lit sRGB swatches. Keep diffuse reflectance below chalk.
return float4(c * .33, GlowStrength * ore * ore / max(Exposure, .000001));
"""


def load(path):
    asset = assets.load_asset(path)
    if not asset:
        raise RuntimeError(f"Missing {path}. Build the base Perihelion content first.")
    return asset


def save(asset):
    if not assets.save_loaded_asset(asset, only_if_is_dirty=False):
        raise RuntimeError(f"Save failed: {asset.get_path_name()}")


def create(folder, name, cls, factory):
    asset = tools.create_asset(name, folder, cls, factory)
    if not asset:
        raise RuntimeError(f"Cannot create {folder}/{name}")
    return asset


SHORE = """
// Grazing waves darken the first metre of sand. Rock faces retain their
// mineral colour and a broken salt fringe separates the beach from the turf.
float slopeMask = smoothstep(.042,.25,VC3.r);
float beach = TerrainUV.x + 1.5*sin(.18*w+dot(p,float3(.028,.017,.021))) + .5*grain;
float shell = (1.-smoothstep(3.,11.,beach))*(1.-slopeMask);
float beds = jets.noise3(p*.023);
float scatter = jets.noise3(p*.091+2.*beds);
float pigment = smoothstep(.32,.74,.55*beds+.45*scatter+.13*grain);
c *= lerp(float3(.65,.73,.81),float3(1.17,1.15,.98),pigment);
float3 sand = lerp(OreTint.rgb, FrostTint.rgb,.26)*(.59+.13*grain+.065*layers);
c = lerp(c, sand*(.54+.46*smoothstep(.1,1.85,beach)),shell);
c *= 1.-.17*slopeMask*(1.-layers);
"""


# Use the existing tiling CC0 ground scans in two frequency bands. Divide
# each by its broad mip to suppress baked shading and keep the recipe hue.
SOIL = """
struct FSoilScan
{
    float3 weights;
    float3 detail(Texture2D tex, SamplerState ss, float3 pos, float3 dx, float3 dy)
    {
        float3 base = Texture2DSampleGrad(tex, ss, pos.zy, dx.zy, dy.zy).rgb * weights.x
                    + Texture2DSampleGrad(tex, ss, pos.xz, dx.xz, dy.xz).rgb * weights.y
                    + Texture2DSampleGrad(tex, ss, pos.xy, dx.xy, dy.xy).rgb * weights.z;
        uint tw, th;
        tex.GetDimensions(tw, th);
        float mip = max(log2((float)tw)-3., 0.);
        float3 broad = Texture2DSampleLevel(tex, ss, pos.zy, mip).rgb * weights.x
                     + Texture2DSampleLevel(tex, ss, pos.xz, mip).rgb * weights.y
                     + Texture2DSampleLevel(tex, ss, pos.xy, mip).rgb * weights.z;
        return clamp((base - broad)/(broad + .012), -.72, .91);
    }
};
FSoilScan surface;
float3 N = normalize(LocalNormal);
float3 dx = ddx(p), dy = ddy(p);
float3 wt = N*N;
wt = wt*wt*wt;
surface.weights = wt/(wt.x + wt.y + wt.z);
float relief = 0.;
Rough = .72;
[branch] if (footprint < 1.8)
{
    float fade = 1.-smoothstep(.34,1.8,footprint);
    float wet = 1.-smoothstep(-.3,1.6,TerrainUV.x);
    float drift = max(shell, wet*(1.-smoothstep(.20,.52,VC3.r)));
    // Broad outcrops extend to the distant valley walls. The asymmetric
    // local warp breaks up repetitions without any camera-space sliding.
    float3 q = p + float3(4.1,-2.2,5.3)*beds + float3(-.44,1.3,.87)*scatter;
    float3 stone = surface.detail(Outcrop, View.MaterialTextureBilinearWrapedSampler,
                                  q/63., dx/63., dy/63.);
    float3 luma = float3(.3,.58,.12);
    float ledge = dot(stone,luma);
    float exposed = saturate(.21+.71*slopeMask+.33*grain+.21*ledge-.25*drift);
    float eroded = smoothstep(.21,.88,exposed);
    c *= 1. + fade*(.31+.56*eroded)*stone;
    c *= 1. - fade*(.11*eroded+.18*max(-ledge,0.));
    relief = fade*(.027+.093*eroded)*ledge;
    Rough += fade*(.05-.11*wet-.05*ledge);
    [branch] if (footprint < .23)
    {
        float fine = 1.-smoothstep(.048,.23,footprint);
        float3 soilPos = p + float3(-.11,.19,.24)*grain + float3(1.52,-.2,.29)*scatter;
        float3 fines = surface.detail(Scree, View.MaterialTextureBilinearWrapedSampler,
                                      soilPos/5.7, dx/5.7, dy/5.7);
        float silt = dot(luma,fines);
        float shoal = smoothstep(-.30,.34,.51*grain+.34*silt+.24*ledge+.28*scatter-.1);
        // Patchy dark algal mats pool in sheltered hollows. On exposed
        // sand, shallow ripple trains fade into the scanned grit.
        float sandWeight = drift*(1.-shoal);
        float phase = dot(p,float3(5.18,13.52,-9.17)) + 3.2*grain
                    + 1.64*sin(dot(p,float3(-1.7,2.2,3.1)) + 4.*scatter);
        float ripple = sin(phase)*sandWeight*(1.-smoothstep(.029,.10,footprint));
        c *= lerp(float3(1.,1.,1.),float3(.54,.76,.72),fine*wet*shoal);
        c *= 1. + fine*((.79-.29*eroded-.28*sandWeight)*fines + .09*ripple);
        Rough = clamp(Rough + fine*(.07*silt+.05*shoal),.52,.94);
        relief += fine*((.012-.007*sandWeight)*silt + .007*ripple);
    }
}
// Reconstruct the slope in metres. Take derivatives outside the branch
// and limit very steep changes at silhouettes and grazing angles.
float3 rx = cross(dy,N), ry = cross(N,dx);
float det = dot(dx,rx);
float3 grad = (ddx(relief)*rx + ddy(relief)*ry)*(sign(det)/max(abs(det),1.e-9));
Nrm = normalize(N - grad * rsqrt(1.+2.*dot(grad,grad)));
"""


def land_parent(recipe):
    folder = ROOT + "/Lab/Shared"
    code = ROCK
    soil = "ecology" in recipe
    substrate = recipe.get("ecology", {}).get("substrate")
    coast = soil or (recipe["sea_fraction"] and any(f["kind"] in ("lagoon", "escarpment") for f in recipe["landmarks"]))
    if "arch" in recipe or "habitat" in recipe or coast:
        from planet_lab.giant import NOISE
        grain = "(jets.noise3(p*.44+w*.2)-.5)*1.36" if soil else "jets.flow(p*.44+w*.2)*2.4"
        code = NOISE + code.replace("sin(p.x*.94+w) * sin(p.y*.73-w) * sin(p.z*1.12)",
                                    grain)
    if coast:
        strata = ("sin(band*.73+.87*grain) * (.035+.14*smoothstep(.1,.44,VC3.r)) *" if soil
                  else "sin(band) * (.12+.65*smoothstep(.1,.44,VC3.r)) *")
        code = code.replace("sin(band) *", strata)
        code = code.replace("return float4(c *", SHORE + "return float4(c *")
    if soil:
        # Use one filtered volume read for each near-scale field instead of
        # evaluating eight procedural corner hashes per field and pixel.
        code = code.replace("jets.noise3(p*.44+w*.2)",
                            "Texture3DSampleLevel(Cells,View.MaterialTextureBilinearWrapedSampler,p*.121+w*.063,0).r")
        code = code.replace("jets.noise3(p*.091+2.*beds)",
                            "Texture3DSampleLevel(Cells,View.MaterialTextureBilinearWrapedSampler,p*.031+float3(.6,.32,.18)*beds,0).r")
        surface_code = SOIL
        if substrate:
            from planet_lab.lithology import HEADLAND, SOIL as scanned_soil
            surface_code = scanned_soil
            if "shore_exposure" in recipe["ecology"]:
                surface_code = surface_code.replace("Rough = .77", HEADLAND + "Rough = .77")
            code = code.replace("p*.121+w*.063", "p*.019+w*.004").replace("p*.031+", "p*.0063+")
        code = code.replace("return float4(c *", surface_code + "return float4(c *")
    if recipe["terrain"].get("erosion", 0):
        # Flow is the existing, interpolated vertex green channel. Wet stone
        # darkens inland. Fine sediment collects on low banks near sea level.
        code = code.replace("return float4(c *", """
float runoff = smoothstep(.08,.69, VC3.g) * (1.-FrostMask);
float alluvium = runoff * (1.-smoothstep(1.,13.,abs(TerrainUV.x))) * (1.-smoothstep(.03,.16,VC3.r));
c *= 1.-.18*runoff;
c = lerp(c, .58*lerp(LowTint.rgb,OreTint.rgb,.5), .43*alluvium);
return float4(c *""")
    if "ring" in recipe:
        from planet_lab.giant import ring_attenuation
        code = code.replace("return float4(c *", ring_attenuation(recipe) + "return float4(c *")
    stamp = shared["stamp_of"]("v2", code, substrate) if substrate else shared["stamp_of"]("v1", code)
    name = "M_Lithology_" + stamp[:10]
    if assets.does_asset_exist(f"{folder}/{name}"):
        return load(f"{folder}/{name}")
    mat = create(folder, name, ue.Material, ue.MaterialFactoryNew())

    def expr(cls, **kwargs):
        node = edit.create_material_expression(mat, cls)
        set_all(node, kwargs)
        return node

    local = expr(ue.MaterialExpressionTransformPosition,
                 transform_source_type=ue.MaterialPositionTransformSource.TRANSFORMPOSSOURCE_WORLD,
                 transform_type=ue.MaterialPositionTransformSource.TRANSFORMPOSSOURCE_LOCAL)
    connect(expr(ue.MaterialExpressionWorldPosition), "", local, "")
    vc = expr(ue.MaterialExpressionVertexColor)
    params = {"P": local, "TerrainUV": expr(ue.MaterialExpressionTextureCoordinate), "VC3": vc, "FrostMask": vc,
              "Exposure": expr(ue.MaterialExpressionEyeAdaptation),
              "GlowStrength": expr(ue.MaterialExpressionScalarParameter, parameter_name="GlowStrength", default_value=0.)}
    if soil:
        mat.set_editor_property("tangent_space_normal", False)
        params["Cells"] = expr(ue.MaterialExpressionTextureObject, texture=load(ROOT + "/Textures/Clouds/T_CloudDetail"))
        fine_scan = "sand" if substrate == "sand" else "field"
        for param, scan in (("Outcrop", "basalt_far"), ("Scree", fine_scan)):
            params[param] = expr(ue.MaterialExpressionTextureObject,
                                 texture=load(f"{ROOT}/Surfaces/{scan}/T_{scan}_D"))
            if substrate:
                params[param + "N"] = expr(ue.MaterialExpressionTextureObject,
                                           texture=load(f"{ROOT}/Surfaces/{scan}/T_{scan}_N"),
                                           sampler_type=ue.MaterialSamplerType.SAMPLERTYPE_NORMAL)
        params["LocalNormal"] = expr(ue.MaterialExpressionTransform,
                                     transform_source_type=ue.MaterialVectorCoordTransformSource.TRANSFORMSOURCE_WORLD,
                                     transform_type=ue.MaterialVectorCoordTransform.TRANSFORM_LOCAL)
        connect(expr(ue.MaterialExpressionVertexNormalWS), "", params["LocalNormal"], "")
    if "ring" in recipe:
        params["SunDir"] = expr(ue.MaterialExpressionVectorParameter, parameter_name="SunLocal",
                                default_value=ue.LinearColor(.796,.558,-.236,1))
    for tint in ("LowTint", "HighTint", "FrostTint", "OreTint"):
        params[tint] = expr(ue.MaterialExpressionVectorParameter, parameter_name=tint,
                            default_value=ue.LinearColor(.1, .1, .1, 1))
    pins = []
    for param in params:
        pin = ue.CustomInput()
        pin.set_editor_property("input_name", param)
        pins.append(pin)
    shader = expr(ue.MaterialExpressionCustom, inputs=pins, code=code,
                  output_type=ue.CustomMaterialOutputType.CMOT_FLOAT4)
    if soil:
        outputs = []
        for name, shape in (("Nrm", ue.CustomMaterialOutputType.CMOT_FLOAT3),
                            ("Rough", ue.CustomMaterialOutputType.CMOT_FLOAT1)):
            pin = ue.CustomOutput()
            set_all(pin, {"output_name": name, "output_type": shape})
            outputs.append(pin)
        shader.set_editor_property("additional_outputs", outputs)
    for param, node in params.items():
        connect(node, "A" if param == "FrostMask" else "", shader, param)
    output(shader, "", ue.MaterialProperty.MP_BASE_COLOR)
    mask = expr(ue.MaterialExpressionComponentMask, r=False, g=False, b=False, a=True)
    connect(shader, "", mask, "")
    emission = expr(ue.MaterialExpressionMultiply)
    connect(mask, "", emission, "A")
    connect(params["OreTint"], "", emission, "B")
    output(emission, "", ue.MaterialProperty.MP_EMISSIVE_COLOR)
    if soil:
        normal = expr(ue.MaterialExpressionTransform,
                      transform_source_type=ue.MaterialVectorCoordTransformSource.TRANSFORMSOURCE_LOCAL,
                      transform_type=ue.MaterialVectorCoordTransform.TRANSFORM_WORLD)
        connect(shader, "Nrm", normal, "")
        output(normal, "", ue.MaterialProperty.MP_NORMAL)
        output(shader, "Rough", ue.MaterialProperty.MP_ROUGHNESS)
    else:
        output(expr(ue.MaterialExpressionConstant, r=.72), "", ue.MaterialProperty.MP_ROUGHNESS)
    edit.set_base_material_usage(mat, ue.MaterialUsage.MATUSAGE_NANITE, True)
    edit.layout_material_expressions(mat)
    edit.recompile_material(mat)
    save(mat)
    return mat


def instance(folder, name, parent, colors, scalars):
    path = f"{folder}/{name}"
    mi = load(path) if assets.does_asset_exist(path) else create(
        folder, name, ue.MaterialInstanceConstant, ue.MaterialInstanceConstantFactoryNew())
    mi.set_editor_property("parent", parent)
    # UE 5.8's setters return false even after a successful write. Read back instead.
    for k, v in colors.items():
        edit.set_material_instance_vector_parameter_value(mi, k, ue.LinearColor(*v, 1))
        actual = edit.get_material_instance_vector_parameter_value(mi, k)
        if any(abs(a - b) > 1e-5 for a, b in zip(v, (actual.r, actual.g, actual.b))):
            raise RuntimeError(f"{name} missing vector {k}")
    for k, v in scalars.items():
        edit.set_material_instance_scalar_parameter_value(mi, k, float(v))
        if abs(v - edit.get_material_instance_scalar_parameter_value(mi, k)) > 1e-5:
            raise RuntimeError(f"{name} missing scalar {k}")
    save(mi)
    return mi


def ocean(body, folder, palette, radius, n, ecology):
    if not builder.build_ocean(body, folder, 0.) or not builder.build_depth_map(body, folder, min(2048, 4*n)):
        raise RuntimeError("Ocean mesh or depth map failed")
    depth = load(f"{folder}/T_{body.get_editor_property('body_id')}_Depth")
    collection = load(ROOT + "/Materials/MPC_World")
    waves = {k: load(ROOT + "/Textures/Water/T_Water_" + k.title().replace("_", ""))
             for k in ("chop", "swell", "chop_anim", "swell_anim")}
    set_all(body, {"sea_grid_mesh": load(ROOT + "/Planets/SM_SeaGrid"), "tide_collection": collection})
    shared["configure_sea_bands"](body)
    shelf = tuple(.34*a + .07*b for a, b in zip(palette["accent"], palette["ice"]))
    bed = palette["low"]
    exposure = ecology.get("shore_exposure")
    if exposure is not None:
        # Match the wet sediment reflectance at the actual land/water seam.
        # Raw inland pigment makes a bright red triangle at the wave edge.
        bed = tuple((.74*a + .26*b)*.105*(1.-.22*exposure)
                    for a, b in zip(palette["accent"], palette["ice"]))
    swash = ecology.get("swash", {})
    controls = {"ShelfDepth": min(24., radius * .004)}
    if swash:
        controls["BioGlow"] = swash["plankton"]
    for variant, prop in (("sea", "ocean_material"), ("near", "sea_grid_material"), ("far", "ocean_far_material")):
        parent = shared["make_ocean_material"](depth, variant, radius_m=radius, folder=folder,
                                                waves=waves, collection=collection, swash_fade_m=swash.get("fade_m"),
                                                swash_breakup=swash.get("breakup", 0.))
        mat = instance(folder, "MI_" + variant, parent,
                       {"Deep": tuple(.5*v for v in palette["sea"]), "Shelf": shelf, "Bed": bed},
                       controls)
        body.set_editor_property(prop, mat)


def build_body(recipe, field, n, peak, folder, data):
    path = folder + "/DA_Planet"
    if assets.does_asset_exist(path):
        body = load(path)
    else:
        factory = ue.DataAssetFactory()
        factory.set_editor_property("data_asset_class", ue.PerihelionBodyDefinition)
        body = create(folder, "DA_Planet", ue.PerihelionBodyDefinition, factory)
    radius = recipe["radius_m"]
    set_all(body, {
        "body_id": "lab_" + recipe["id"], "display_name": recipe["name"], "radius_m": radius,
        "parent_id": "aubade", "orbit_radius_m": 800000., "orbit_period_s": 18000.,
        "orbit_phase_rad": math.pi - .65, "orbit_tilt_rad": 0., "axial_tilt_rad": .4 if "ring" in recipe else 0.,
        "spin_period_s": 1800., "spin_phase_rad": 0., "surface_gravity": 9.8, "max_gravity": 38.,
        "influence_radius_m": max(70000., 7 * radius), "scatter": [],
    })
    if "gas" in recipe:
        from planet_lab.giant import build_giant
        build_giant(body, folder, recipe, shared)
        save(body)
        return body
    palette = {k: linear(v) for k, v in recipe["palette"].items()}
    air, clouds = recipe["air"], recipe["clouds"]
    front = recipe.get("front_clouds", {})
    front_weather = None
    cloud_material = None
    limb_fade = front.get("limb_fade", 0) > 0
    from_cloud_top = "limb_clearance_r" in front
    if "weather_seed" in front or front.get("twilight_ev", 0) or limb_fade:
        cloud_material = shared["make_cloud_material"](lab_front=True, limb_fade=limb_fade,
                                                      from_cloud_top=from_cloud_top)
    elif clouds:
        cloud_material = load(ROOT + "/Materials/M_Clouds")
    if "weather_seed" in front:
        if not ue.PerihelionCloudBuilder.build_weather_texture(folder, front["weather_seed"], True):
            raise RuntimeError("Failed to bake local planetary weather")
        front_weather = load(folder + "/T_CloudFront")
    land = instance(folder, "MI_Land", land_parent(recipe),
                    {"LowTint": palette["low"], "HighTint": palette["high"],
                     "FrostTint": palette["ice"], "OreTint": palette["accent"]},
                    {"GlowStrength": recipe["glow"]})
    terrain = ue.PerihelionTerrainSettings()
    sea = recipe["sea_fraction"] > 0
    settings = {"seed": recipe["seed"], "face_resolution": n, "render_chunks_per_face": n // 128,
                "collision_chunks_per_face": 0, "continents": sea}
    set_all(terrain, settings)
    base_m, thickness_m = cloud_layer(recipe, peak)
    front_parameters = front_cloud_parameters(recipe)
    if from_cloud_top:
        front_parameters["LimbTopR"] = 1. + (base_m + thickness_m) / radius
    set_all(body, {
        "terrain": terrain, "terrain_material": land, "micro_relief": 0.,
        "atmosphere_height_m": radius * .29 if air else 0.,
        "rayleigh_scattering": ue.LinearColor(*palette["sky"], 1), "rayleigh_scale": .045 * air,
        "mie_scale": .0007 * air, "mist_per_km": .14 * air,
        "cloud_base_m": base_m, "cloud_thickness_m": thickness_m,
        "cloud_coverage": clouds, "cloud_material": cloud_material, "front_weather": front_weather,
        "front_cloud_parameters": front_parameters,
        "front_longitude_deg": front.get("longitude_deg", 0.),
        "twilight_extinction_ev": front.get("twilight_ev", 0.),
    })
    from planet_lab.terrain_cache import bake
    if not builder.import_height_field(body, str(field), folder) or field.read_bytes() != data:
        raise RuntimeError("Failed to import EPHF or field changed during import")
    if not bake(ue, body, folder, data, settings):
        raise RuntimeError("Failed to build terrain")
    if sea:
        ocean(body, folder, palette, radius, n, recipe.get("ecology", {}))
    if "ring" in recipe:
        from planet_lab.giant import build_ring
        body.set_editor_property("globe_lighting", True)
        build_ring(body, folder, recipe, shared)
    place_on_surface(body, folder, recipe)
    return body


def place_on_surface(body, folder, recipe):
    # The terrain bake uses the original height samples and their smooth
    # normals. Only contact queries need the actual piecewise planar surface.
    terrain = body.get_editor_property("terrain")
    terrain.set_editor_property("match_terrain_triangles", True)
    set_all(body, {"terrain": terrain, "scatter": [], "ground_cover": []})
    if "ecology" in recipe:
        from planet_lab.ecology import populate
        populate(body, folder, recipe, shared, instance)
    elif "habitat" in recipe or "arch" in recipe:
        from planet_lab.garden import plant
        plant(body, folder, recipe, shared, instance)
    focus = recipe.get("ecology") or recipe.get("arch") or recipe.get("habitat") or recipe["landmarks"][0]
    if not builder.choose_landing_site(body, ue.Vector(*focus["direction"])):
        raise RuntimeError("No accessible landing site. Check steep slopes or sea coverage.")
    ue.log(f"[planet-lab] landing {body.get_editor_property('landing_direction')}")
    save(body)


def underwater(body, recipe, folder):
    if body.get_editor_property("ocean_mesh"):
        # Each ecology has its own attenuation. Keep the old map and other
        # planets' post-process defaults intact when building several at once.
        ecology = recipe.get("ecology")
        caustics = ecology.get("caustics") if ecology else None
        if caustics:
            from planet_lab.caustics import NAME, PACKAGE, SIZE
            path = PACKAGE + "/" + NAME
            if assets.does_asset_exist(path):
                waves = load(path)
            else:
                raw = Path(os.environ["PERIHELION_LAB_DIR"]) / (NAME + ".raw")
                waves = ue.PerihelionCloudBuilder.import_wave_volume(PACKAGE, NAME, str(raw), SIZE, SIZE)
                if not waves:
                    raise RuntimeError("Failed to import refracted light volume")
        else:
            waves = load(ROOT + "/Textures/Water/T_Water_ChopAnim")
        surface = None
        if caustics and "surface_chop" in caustics:
            surface = load(ROOT + "/Textures/Water/T_Water_ChopAnim")
        return shared["make_underwater_material"](
            folder if ecology else ROOT + "/Lab/Shared", waves,
            turbidity=ecology["turbidity"] if ecology else .42, caustics=caustics, surface=surface,
            use_water_id=(ecology or {}).get("waterline") == "single_layer_water")
    return None


def scene(level, body, recipe):
    levels = ue.get_editor_subsystem(ue.LevelEditorSubsystem)
    actors = ue.get_editor_subsystem(ue.EditorActorSubsystem)
    star = load(ROOT + "/Bodies/DA_Aubade")
    rig_assets = {"star_material": "Materials/M_Stars", "mist_material": "Materials/M_Mist",
                  "motes_mesh": "Effects/SM_Motes", "motes_material": "Materials/M_Motes",
                  "puff_mesh": "Effects/SM_Puff", "puff_material": "Materials/M_Puff",
                  "flame_material": "Materials/M_JetFlame"}
    rig_values = {k: load(f"{ROOT}/{v}") for k, v in rig_assets.items()}
    rig_values["underwater_material"] = underwater(body, recipe, level.rsplit("/", 1)[0])
    if not levels.new_level(level):
        raise RuntimeError(f"Cannot create {level}")
    shared["sync_bodies"](ue, actors, [star, body])
    rig = actors.spawn_actor_from_class(ue.PerihelionSkyRig, ue.Vector())
    set_all(rig, rig_values)
    actors.spawn_actor_from_class(ue.PlayerStart, ue.Vector(0, 0, 60000))
    world = ue.get_editor_subsystem(ue.UnrealEditorSubsystem).get_editor_world()
    world.get_world_settings().set_editor_property("default_game_mode", ue.PerihelionSliceGameMode)
    if not levels.save_current_level():
        raise RuntimeError(f"Cannot save {level}")


def main():
    root = Path(os.environ["PERIHELION_LAB_DIR"])
    recipe = validate(read(root / "recipe.json"))
    field = root / "terrain.ephf"
    data, n, peak = b"", 0, 0
    if "gas" not in recipe:
        data = field.read_bytes()
        magic, n, low, peak = struct.unpack_from("<4siff", data)
        if (magic != b"EPHF" or n not in (128, 256, 512, 1024) or len(data) != 16 + 36*(n+1)**2
                or not -2000 < low < peak < 2000):
            raise ValueError("Invalid Planet Lab field")
    if root.name != key(recipe, data):
        raise ValueError("Mismatched Planet Lab recipe and field")
    level = map_path(root.name)
    folder = level.rsplit("/", 1)[0]
    if not assets.does_asset_exist(level):
        scene(level, build_body(recipe, field, n, peak, folder, data), recipe)
    else:
        body = load(folder + "/DA_Planet")
        if "gas" not in recipe and not body.get_editor_property("terrain").get_editor_property("match_terrain_triangles"):
            place_on_surface(body, folder, recipe)
        # Shading-only upgrades do not require another terrain bake.
        water = underwater(body, recipe, folder)
        if water:
            levels = ue.get_editor_subsystem(ue.LevelEditorSubsystem)
            if not levels.load_level(level):
                raise RuntimeError(f"Cannot open {level}")
            actors = ue.get_editor_subsystem(ue.EditorActorSubsystem).get_all_level_actors()
            rig, = (a for a in actors if isinstance(a, ue.PerihelionSkyRig))
            if rig.get_editor_property("underwater_material") != water:
                rig.set_editor_property("underwater_material", water)
                if not levels.save_current_level():
                    raise RuntimeError(f"Cannot save {level}")
        ue.log("[planet-lab] using existing map")
    ue.log("[planet-lab] built " + level)


if __name__ == "__main__":
    main()
