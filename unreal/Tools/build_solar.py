"""Generate the playable SolarSystem level with UnrealEditor -ExecutePythonScript."""

from pathlib import Path
import math
import unreal as ue

import sys
import hashlib

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_slice as terrain_tools

ROOT = "/Game/Perihelion/Solar"
LEVEL = "/Game/Perihelion/Maps/SolarSystem"
SOURCE = Path(__file__).resolve().parents[1] / "SourceAssets" / "Solar"
assets = ue.get_editor_subsystem(ue.EditorAssetSubsystem)
tools = ue.AssetToolsHelpers.get_asset_tools()
edit = ue.MaterialEditingLibrary

# Radius, semimajor axis, year, orbital phase, inclination, eccentricity,
# obliquity, spin period, surface gravity, limb tint. Lengths and
# periods are compressed independently to fit the flight and frame system.
WORLDS = {
    "Mercury": (2440, 155000, 1550, 0.2, 7, 0.2056, 0.03, 9100, 3.7, (0, 0, 0)),
    "Venus": (6052, 265000, 3600, 2.3, 3.39, 0.0068, 177.4, 14400, 8.87, (0.68, 0.35, 0.1)),
    "Earth": (6371, 395000, 6100, 4.6, 0, 0.0167, 23.44, 1600, 9.81, (0.045, 0.33, 0.94)),
    "Moon": (1737, 31000, 960, 1.9, 5.15, 0.0549, 6.68, 960, 1.62, (0, 0, 0)),
    "Mars": (3390, 560000, 11100, 3.7, 1.85, 0.0934, 25.19, 1640, 3.71, (0.58, 0.17, 0.055)),
    "Jupiter": (26400, 930000, 23500, 0.9, 1.3, 0.0489, 3.13, 660, 24.79, (0.36, 0.26, 0.16)),
    "Saturn": (22000, 1380000, 44000, 1.6, 2.49, 0.0565, 26.73, 710, 10.44, (0.57, 0.42, 0.22)),
    "Uranus": (13900, 1860000, 76500, 3.1, 0.77, 0.0457, 97.77, 1150, 8.69, (0.15, 0.55, 0.64)),
    "Neptune": (13200, 2420000, 122000, 5.5, 1.77, 0.0113, 28.32, 1070, 11.15, (0.06, 0.19, 0.95)),
}


def configure(obj, **values):
    for key, value in values.items():
        obj.set_editor_property(key, value)
    return obj


builder = ue.PerihelionPlanetBuilder
noise = terrain_tools.noise
feature = terrain_tools.feature
kind = ue.PerihelionTerrainFeature
PARENTS = {"Moon": "earth", "Io": "jupiter", "Europa": "jupiter", "Titan": "saturn"}
WORLDS.update(
    {
        "Io": (1821, 62000, 740, 0.3, 0.04, 0.004, 0, 740, 1.8, (0, 0, 0)),
        "Europa": (1561, 101000, 1480, 2.7, 0.47, 0.009, 0, 1480, 1.31, (0, 0, 0)),
        "Titan": (2575, 92000, 2600, 4.1, 0.35, 0.029, 26.7, 2600, 1.35, (0.73, 0.38, 0.09)),
    }
)
GIANTS = ("Jupiter", "Saturn", "Uranus", "Neptune")


def library(name):
    obj = assets.load_asset("/Game/Perihelion/Materials/M_" + name)
    if not obj:
        raise RuntimeError(name)
    return obj


# Keep world seeds stable when adding or reordering orbits.
SEEDS = {"Mercury": 183, "Venus": 184, "Earth": 185, "Moon": 186, "Mars": 187, "Io": 192, "Europa": 193, "Titan": 194}


def geology(name):
    res = 384 if name in ("Io", "Europa", "Titan") else 512
    land = configure(
        ue.PerihelionTerrainSettings(),
        seed=SEEDS[name],
        face_resolution=res,
        render_chunks_per_face=res // 64,
        collision_chunks_per_face=0,
    )
    if name == "Earth":
        return configure(land, continents=True)
    features = []
    if name in ("Moon", "Mercury", "Mars"):
        largest, smallest, saturation, seas = {
            "Mercury": (785, 48, 0.16, 0.04),
            "Moon": (620, 35, 0.11, 0.32),
            "Mars": (570, 78, 0.032, 0),
        }[name]
        configure(
            land,
            craters=configure(
                ue.PerihelionCraterSettings(),
                enabled=True,
                largest_m=largest,
                smallest_m=smallest,
                saturation=saturation,
                maria_fraction=seas,
                maria_depth_m=12,
            ),
        )
    if name == "Moon":
        layers = [noise(2, 16, 4), noise(23, 2, 3)]
    elif name == "Mercury":
        layers = [noise(2, 33, 4), noise(5, 84, 5, 0.92)]
        features.append(feature("Caloris", kind.IMPACT_BASIN, (0.3, 0.9, 0.3), 590, 90))
    elif name == "Mars":
        layers = [noise(1.3, 185, 4), noise(5, 90, 5, 0.8), noise(28, 18, 4, 0.5)]
        features.extend(
            [
                feature("Olympus", kind.SHIELD_VOLCANO, (1, -0.4, 0.35), 1000, 590),
                feature("Tharsis", kind.SHIELD_VOLCANO, (1, 0.1, 0.12), 690, 320),
                feature("Hellas", kind.IMPACT_BASIN, (-0.6, 0.6, -0.55), 920, 225),
                configure(
                    feature("Valles", kind.RIFT, (1, 0.56, -0.14), 205, 205), axis=ue.Vector(-0.56, 1, 0.07), aspect=7
                ),
            ]
        )
    elif name in ("Venus", "Io"):
        scale = 1 if name == "Venus" else 0.34
        layers = [noise(2, 210 * scale, 5), noise(6, 120 * scale, 5, 0.85), noise(26, 30 * scale, 4)]
        for i in range(26):
            z = (i - 12.5) / 13
            a = math.sqrt(1 - z * z)
            features.append(
                feature(
                    f"Mons {i}",
                    kind.SHIELD_VOLCANO,
                    (a * math.cos(i * 2.4), a * math.sin(i * 2.4), z),
                    scale * (480 + 175 * (i % 5)),
                    scale * (160 + 84 * (i % 4)),
                )
            )
    elif name == "Europa":
        layers = [noise(4, 14, 4), noise(21, 6, 4, 0.7)]
        for i in range(32):
            features.append(
                configure(
                    feature(
                        f"Linea {i}", kind.RIFT, (math.cos(i * 2.4), math.sin(i * 2.4), math.sin(i * 0.8)), 46, 19
                    ),
                    axis=ue.Vector(-math.sin(i * 2.4), math.cos(i * 2.4), math.cos(i * 0.7)),
                    aspect=20,
                )
            )
    else:
        layers = [noise(1.6, 97, 4), noise(8, 61, 5, 0.82), noise(38, 12, 3)]
    return configure(land, layers=layers, features=features)


def rock(body, name, folder):
    land = geology(name)
    field = SOURCE / "earth.ephf"
    stamp = hashlib.sha1(("geo3" + str(WORLDS[name][0]) + land.export_text()).encode())
    if name == "Earth":
        stamp.update(field.read_bytes())
    chunks = body.get_editor_property("terrain_chunks")
    cached = (
        assets.get_metadata_tag(body, "SolarTerrain") == stamp.hexdigest()
        and len(chunks) == 6 * land.get_editor_property("render_chunks_per_face") ** 2
        and all(chunks)
        and body.get_editor_property("ocean_mesh")
    )
    if name == "Earth":
        cached = cached and body.get_editor_property("terrain").get_editor_property("height_field")
        cached = cached and body.get_editor_property("stream_mesh") and assets.does_asset_exist(folder + "/T_earth_Depth")
    if not cached:
        configure(body, terrain=land, terrain_mesh=None, terrain_mesh_scale=1, globe_lighting=False)
        if name == "Earth" and not builder.import_height_field(body, str(field), folder):
            raise RuntimeError("height field")
        if not builder.build_terrain(body, folder):
            raise RuntimeError(name)
        offset = 0 if name == "Earth" else body.get_editor_property("terrain_min_m") - 25
        if not builder.build_ocean(body, folder, offset):
            raise RuntimeError("datum")
        if name == "Earth":
            if not builder.build_depth_map(body, folder, 1024) or not builder.build_streams(body, folder, 0.60, 0.22):
                raise RuntimeError("hydrology")
        assets.set_metadata_tag(body, "SolarTerrain", stamp.hexdigest())
        assets.save_loaded_asset(body, False)
    configure(body, ocean_material=library("Underlay"), micro_relief=1.0)
    template = {"Earth": "Dawnhollow", "Mars": "Cinnabar", "Venus": "Cinnabar", "Titan": "Cinnabar"}.get(
        name, "Mercury"
    )
    donor = assets.load_asset("/Game/Perihelion/Bodies/DA_" + template)
    configure(body, ground_cover=donor.get_editor_property("ground_cover"))
    if name == "Earth":
        earth(body, folder)
    elif name in ("Venus", "Io", "Europa", "Titan"):
        high, low = {
            "Venus": ((0.25, 0.142, 0.052), (0.076, 0.042, 0.022)),
            "Io": ((0.57, 0.38, 0.073), (0.29, 0.055, 0.014)),
            "Europa": ((0.61, 0.71, 0.79), (0.24, 0.107, 0.058)),
            "Titan": ((0.19, 0.105, 0.045), (0.05, 0.029, 0.02)),
        }[name]
        configure(
            body,
            terrain_material=terrain_tools.make_moon_material(
                "M_Solar" + name,
                surface("snow" if name == "Europa" else "regolith"),
                surface("basalt"),
                highland=high,
                mare=low,
            ),
        )
    else:
        configure(body, terrain_material=library("Planet_" + ("Hush" if name == "Moon" else template)))


def surface(key):
    prefix = f"/Game/Perihelion/Surfaces/{key}/T_{key}_"
    return {
        s.lower(): assets.load_asset(prefix + s)
        for s in ("D", "N", "ARM", "H")
        if assets.does_asset_exist(prefix + s)
    }


def earth(body, folder):
    attr = builder.build_terrain_attributes(body, folder, "T_earth_Attr")
    height = builder.build_terrain_heights(body, folder, "T_earth_Height")
    sets = [
        {k: surface(("basalt" if k == "rock" else k) + suffix) for k in ("moss", "field", "sand", "rock", "snow")}
        for suffix in ("", "_far")
    ]
    opts = dict(world_suffix="_Earth", rock_start=0.42, snow_line_m=355.0, attributes=(attr, 512))
    planet = terrain_tools.make_planet_material
    configure(
        body,
        terrain_material=planet("M_SolarEarth", *sets, **opts),
        tide_amplitude_m=3,
        tide_body="moon",
        tide_collection=terrain_tools.world_parameters("_Earth"),
        stream_material=library("Stream"),
        aurora_material=library("Aurora"),
    )
    terrain_tools.dress_ground_grid(
        body,
        planet("M_SolarEarthNear", *sets, variant="near", land=(height, 512), **opts),
        planet("M_SolarEarthFar", *sets, variant="far", **opts),
    )
    depth = assets.load_asset(folder + "/T_earth_Depth")
    configure(body, ocean_material=terrain_tools.make_ocean_material(depth, suffix="_Earth", radius_m=6371))
    terrain_tools.dress_sea(body, depth, "_Earth")


def atmosphere(body, name, tint):
    if not any(tint):
        return
    height, ray, mie, mist, base = {
        "Earth": (1450, 0.025, 0.00045, 0.15, 145),
        "Mars": (720, 0.012, 0.001, 0.05, 0),
        "Venus": (1850, 0.043, 0.003, 1.3, 330),
        "Titan": (970, 0.04, 0.002, 0.6, 135),
    }.get(name, (2100, 0.014, 0.0007, 0.25, 230))
    configure(
        body,
        atmosphere_height_m=height,
        rayleigh_scattering=ue.LinearColor(*tint, 1),
        rayleigh_scale=ray,
        mie_scale=mie,
        mist_per_km=mist,
        mist_height_m=height * 0.17,
        cloud_coverage={"Venus": 1.02, "Titan": 0.83, "Earth": 0.55}.get(name, 0.22),
        cloud_base_m=base,
        cloud_thickness_m=(145 if name == "Earth" else height * 0.16) if base else 0,
        cloud_material=library("Clouds") if base else None,
    )


TURBULENCE = """
struct FlowField {
    float hash(float3 p) {
        p = frac(p * float3(.1031,.1030,.0973));
        p += dot(p,p.yxz+33.33);
        return frac((p.x+p.y)*p.z);
    }
    float value(float3 p) {
        float3 i=floor(p), f=frac(p);
        f=f*f*(3-2*f);
        float3 x=float3(1,0,0), y=x.zxy, z=x.yzx;
        return lerp(lerp(lerp(hash(i),hash(i+x),f.x),lerp(hash(i+y),hash(i+y+x),f.x),f.y),
                    lerp(lerp(hash(i+z),hash(i+x+z),f.x),lerp(hash(i+y+z),hash(i+y+x+z),f.x),f.y),f.z);
    }
    float fbm(float3 p) {
        float a=.52, sum=0;
        [unroll] for(int j=0;j<5;j++) {
            sum+=a*(value(p)-.5);
            p=p.yzx*2.07+14.8; a*=.52;
        }
        return sum;
    }
};
FlowField field;
float3 n=normalize(Pos), v=normalize(ViewDir);
float edge=pow(1-saturate(dot(v,n)),3.5);
"""
CONVECTION = """
float3 q=n*19+TimeS*.012;
float hot=field.fbm(q);
float cell=field.fbm(n*172+hot*5+TimeS*.06);
float3 fire=lerp(float3(.96,.19,.023),float3(3.7,2.38,.68),saturate(.53+hot+cell));
return float4(fire*(1-.64*edge)/max(Exposure,.000001),1);
"""
CIRCULATION = """
float3 l=normalize(SunDir.rgb);
float mu=dot(n,l);
float a=TimeS*(.00082+.0014*sin(n.z*24));
float3 q=float3(n.x*cos(a)-n.y*sin(a),n.y*cos(a)+n.x*sin(a),n.z);
float3 center=normalize(float3(-.7,.71,-.37));
float2 vortex=float2(dot(n,normalize(float3(.71,.7,0))),n.z-center.z)*float2(4.3,8.7);
float dist=length(vortex)+4*saturate(-dot(n,center));
float storm=Strength*(1-smoothstep(.36,1.6,dist));
float spin=storm*(2.6+sin(TimeS*.052)*.27);
q=lerp(q,center+float3(.71,.7,0)*dot(vortex,float2(cos(spin),-sin(spin)))*.23
          +float3(0,0,.115)*dot(vortex,float2(sin(spin),cos(spin))),storm);
float warp=field.fbm(q*float3(7,7,18));
float detail=field.fbm(q*float3(20,20,58)+warp*3.4);
float lat=q.z+.046*warp+.019*detail;
float jet=.51+.21*sin(36*lat+1.4)+.12*sin(84*lat)+.058*sin(215*lat+warp);
jet+=.4*detail+.28*warp+.1*sin(lat*13);
float3 clouds=lerp(Dark,Light,smoothstep(.04,.96,jet));
clouds=lerp(clouds,Spot*(1+detail+.15*sin(29*dist+4*warp)),Strength*(1-smoothstep(.61,.98,dist+.23*warp)));
clouds+=Light*.27*smoothstep(.23,.46,detail+warp*.55);
float3 radiance=clouds*(float3(.012,.017,.032)+1.16*pow(saturate((mu+.075)/1.075),.82));
"""
# Deep clouds, high ammonia/methane clouds, storm, vortex weight.
WEATHER = {
    "Jupiter": ((0.205, 0.072, 0.029), (0.93, 0.79, 0.6), (0.71, 0.184, 0.059), 1),
    "Saturn": ((0.42, 0.267, 0.128), (0.92, 0.806, 0.54), (0.8, 0.7, 0.53), 0),
    "Uranus": ((0.184, 0.54, 0.59), (0.39, 0.76, 0.8), (0.4, 0.77, 0.78), 0),
    "Neptune": ((0.019, 0.08, 0.34), (0.115, 0.35, 0.79), (0.014, 0.052, 0.19), 0.87),
}


def giant(body, name, folder):
    configure(
        body,
        terrain_chunks=[],
        collision_chunks=[],
        ground_cover=[],
        terrain=ue.PerihelionTerrainSettings(),
        gas_giant=True,
        globe_lighting=True,
        terrain_material=material(name),
        terrain_mesh_scale=1,
        ring_material=material("Rings", True) if name == "Saturn" else None,
    )
    # A cloud top has no bedrock, walking patch or sea simulation.
    if assets.get_metadata_tag(body, "CloudTop") != str(WORLDS[name][0]) or not body.get_editor_property(
        "terrain_mesh"
    ):
        if not builder.build_ocean(body, folder, 0):
            raise RuntimeError(name)
        configure(body, terrain_mesh=body.get_editor_property("ocean_mesh"), ocean_mesh=None)
        assets.set_metadata_tag(body, "CloudTop", str(WORLDS[name][0]))


SHADOW = """
float t = -n.z / (abs(l.z) < .0001 ? .0001 : l.z);
float r = length(n.xy + t*l.xy);
if(t>0) radiance *= 1 - .54*smoothstep(1.21,1.49,r)*(1-smoothstep(2.18,2.32,r));
"""
RINGS = """
float3 p = float3(Pos.xy * .05,0);
float r = length(p);
float3 l = normalize(SunDir.rgb);
float bands = .82 + .07*sin(r*87) + .06*sin(r*226) + .04*sin(r*483);
float density = smoothstep(1.22,1.53,r)*(1-smoothstep(2.23,2.32,r));
density *= 1 - .96*smoothstep(1.925,1.94,r)*(1-smoothstep(1.99,2.005,r));
density *= 1 - .72*smoothstep(2.198,2.203,r)*(1-smoothstep(2.211,2.22,r));
density *= lerp(.42,1,smoothstep(1.49,1.53,r)) * lerp(1,.65,smoothstep(2,2.03,r));
float shadow = smoothstep(.97,1.04,length(p - min(dot(p,l),0)*l));
float3 dust = lerp(float3(.34,.24,.16),float3(.85,.72,.53),bands*density);
return float4(dust * (.035 + shadow*(.25+.56*abs(l.z))) / max(Exposure,.000001), density*bands);
"""


def material(name, ring=False):
    label = "M_" + name if ring else "M_Flow_" + name
    path = ROOT + "/" + label
    mat = (
        assets.load_asset(path)
        if assets.does_asset_exist(path)
        else tools.create_asset(label, ROOT, ue.Material, ue.MaterialFactoryNew())
    )
    edit.delete_all_material_expressions(mat)
    configure(mat, shading_model=ue.MaterialShadingModel.MSM_UNLIT)
    if ring:
        configure(mat, blend_mode=ue.BlendMode.BLEND_TRANSLUCENT, two_sided=True)

    def node(cls, **kwargs):
        return configure(edit.create_material_expression(mat, cls), **kwargs)

    def wire(src, dst, pin=""):
        if not edit.connect_material_expressions(src, "", dst, pin):
            raise RuntimeError(f"Pin {pin} on {name}")

    coords = ue.MaterialPositionTransformSource
    pos = node(
        ue.MaterialExpressionTransformPosition,
        transform_source_type=coords.TRANSFORMPOSSOURCE_WORLD,
        transform_type=coords.TRANSFORMPOSSOURCE_LOCAL,
    )
    wire(node(ue.MaterialExpressionWorldPosition), pos)
    params = {"Pos": pos, "Exposure": node(ue.MaterialExpressionEyeAdaptation)}
    if name != "Sun":
        params["SunDir"] = node(
            ue.MaterialExpressionVectorParameter, parameter_name="SunLocal", default_value=ue.LinearColor(1, 0, 0, 1)
        )
    if ring:
        code = RINGS
    else:
        view = node(
            ue.MaterialExpressionTransform,
            transform_source_type=ue.MaterialVectorCoordTransformSource.TRANSFORMSOURCE_WORLD,
            transform_type=ue.MaterialVectorCoordTransform.TRANSFORM_LOCAL,
        )
        wire(node(ue.MaterialExpressionCameraVectorWS), view)
        params["ViewDir"] = view
        params["TimeS"] = node(ue.MaterialExpressionTime)
        if name == "Sun":
            code = TURBULENCE + CONVECTION
        else:
            dark, light, spot, weight = WEATHER[name]
            palette = f"float3 Dark=float3{dark}, Light=float3{light}, Spot=float3{spot}; float Strength={weight};\n"
            code = TURBULENCE + palette + CIRCULATION
            if name == "Saturn":
                code += SHADOW
            tint = WORLDS[name][-1]
            code += f"radiance += float3{tint} * edge * smoothstep(-.25,.55,mu);\n"
            code += "return float4(radiance/max(Exposure,.000001),1);"
        edit.set_base_material_usage(mat, ue.MaterialUsage.MATUSAGE_NANITE, True)
    custom = node(
        ue.MaterialExpressionCustom,
        code=code,
        output_type=ue.CustomMaterialOutputType.CMOT_FLOAT4,
        inputs=[configure(ue.CustomInput(), input_name=k) for k in params],
    )
    for key, value in params.items():
        wire(value, custom, key)
    if not edit.connect_material_property(custom, "", ue.MaterialProperty.MP_EMISSIVE_COLOR):
        raise RuntimeError(name)
    if ring:
        alpha = node(ue.MaterialExpressionComponentMask, r=False, g=False, b=False, a=True)
        wire(custom, alpha)
        if not edit.connect_material_property(alpha, "", ue.MaterialProperty.MP_OPACITY):
            raise RuntimeError("Ring opacity")
    edit.layout_material_expressions(mat)
    edit.recompile_material(mat)
    assets.save_loaded_asset(mat)
    return mat


def definition(name):
    path = ROOT + "/DA_" + name
    if assets.does_asset_exist(path):
        return assets.load_asset(path)
    factory = configure(ue.DataAssetFactory(), data_asset_class=ue.PerihelionBodyDefinition)
    return tools.create_asset("DA_" + name, ROOT, ue.PerihelionBodyDefinition, factory)


def generate():
    levels = ue.get_editor_subsystem(ue.LevelEditorSubsystem)
    actors = ue.get_editor_subsystem(ue.EditorActorSubsystem)
    sun = configure(
        definition("Sun"),
        body_id="sun",
        display_name="Sun",
        is_star=True,
        radius_m=27000,
        surface_gravity=274,
        max_gravity=45,
        influence_radius_m=1e9,
        terrain_mesh=None,
        terrain_material=None,
        ocean_material=material("Sun"),
    )
    # Reuse the smooth, continuous datum sphere for the luminous photosphere.
    if not sun.get_editor_property("ocean_mesh"):
        if not ue.PerihelionPlanetBuilder.build_ocean(sun, ROOT + "/Sun", 0.0):
            raise RuntimeError("Sun mesh")
    assets.save_loaded_asset(sun)
    bodies = [sun]
    for name, values in WORLDS.items():
        radius, axis, year, phase, inc, ecc, tilt, spin, gravity, tint = values
        ue.log("[Solar] " + name)
        body = configure(
            definition(name),
            body_id=name.lower(),
            display_name=name,
            radius_m=radius,
            surface_gravity=gravity,
            max_gravity=gravity * 3,
            breathable=name == "Earth",
            influence_radius_m=50000 if name == "Earth" else radius * 6,
            parent_id=PARENTS.get(name, "sun"),
            orbit_radius_m=axis,
            orbit_period_s=year,
            orbit_phase_rad=phase,
            orbit_tilt_rad=math.radians(inc),
            orbit_eccentricity=ecc,
            axial_tilt_rad=math.radians(tilt),
            spin_period_s=spin,
        )
        folder = ROOT + "/" + name
        atmosphere(body, name, tint)
        if name in GIANTS:
            giant(body, name, folder)
        else:
            rock(body, name, folder)
        assets.save_loaded_asset(body)
        bodies.append(body)
    if assets.does_asset_exist(LEVEL):
        if not levels.load_level(LEVEL):
            raise RuntimeError(LEVEL)
        for actor in actors.get_all_level_actors():
            if isinstance(actor, (ue.PerihelionBody, ue.PerihelionSkyRig, ue.PlayerStart)):
                actors.destroy_actor(actor)
    elif not levels.new_level(LEVEL):
        raise RuntimeError(LEVEL)
    for body in bodies:
        actor = actors.spawn_actor_from_class(ue.PerihelionBody, ue.Vector())
        actor.set_actor_label(str(body.get_editor_property("display_name")))
        configure(actor, definition=body)
        actor.rebuild()
    sky = actors.spawn_actor_from_class(ue.PerihelionSkyRig, ue.Vector())
    configure(
        sky, star_material=library("Stars"), mist_material=library("Mist"), underwater_material=library("Underwater")
    )
    actors.spawn_actor_from_class(ue.PlayerStart, ue.Vector(0, 0, 60000))
    world = ue.get_editor_subsystem(ue.UnrealEditorSubsystem).get_editor_world()
    configure(world.get_world_settings(), default_game_mode=ue.PerihelionSliceGameMode)
    if not levels.save_current_level():
        raise RuntimeError("Could not save SolarSystem")
    ue.log("[Solar] ready")


generate()
