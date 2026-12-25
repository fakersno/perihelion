"""The portable contract. Shared by the external CLI and Unreal's stdlib-only Python."""
import hashlib
import json
import math
import re


def obj(**properties):
    return dict(type="object", additionalProperties=False, required=list(properties), properties=properties)


def number(lo=0, hi=1, kind="number"):
    return dict(type=kind, minimum=lo, maximum=hi)


def array(items, lo, hi):
    return dict(type="array", items=items, minItems=lo, maxItems=hi)


SCHEMA = obj(
    version=dict(type="integer", enum=[1]),
    id=dict(type="string", pattern="^[a-z][a-z0-9_]{1,23}$"),
    name=dict(type="string", minLength=1, maxLength=48),
    brief=dict(type="string", minLength=1, maxLength=500),
    seed=number(0, 2147483647, "integer"),
    radius_m=number(3500, 8500),
    sea_fraction=number(0, 0.95),
    terrain=obj(
        frequency=number(0.8, 8), relief=number(0.012, 0.12), ridges=number(),
        terraces=number(), warp=number(), frost=number(),
    ),
    landmarks=array(obj(
        kind=dict(type="string", enum=["caldera", "rift", "crown", "vortex", "mesa", "lagoon", "escarpment", "fjord"]),
        direction=array(number(-1, 1), 3, 3),
        radius_deg=number(5, 75), strength=number(0.1, 2), rotation_deg=number(-360, 360),
    ), 1, 12),
    palette=obj(**{k: dict(type="string", pattern="^#[a-fA-F0-9]{6}$")
                   for k in ("low", "high", "accent", "ice", "sea", "sky")}),
    glow=number(), air=number(), clouds=number(0, 0.8),
)
SCHEMA["properties"]["landmarks"]["description"] = (
    "First landmark is the detail camera target. Unit direction, +Z north, +X faces the orbit camera, "
    "sun at (0.796,0.605,0). Radius is angular. Rotate a rift to set its bearing. "
    "A fjord opens east with zero rotation. Positive angles turn its mouth toward north.")
SCHEMA["properties"]["landmarks"]["items"]["properties"]["accent_width"] = dict(
    number(.3, 2), default=1, description="Width of the mineral trace, independent of the landform.")
SCHEMA["properties"]["terrain"]["description"] = (
    "Frequency controls continent count. Relief is a fraction of radius. Warp bends geology. "
    "Ridges, terraces and frost control mountains, strata and bright polar deposits.")
SCHEMA["properties"]["terrain"]["properties"]["erosion"] = dict(
    number(), default=0, description="Watershed incision, talus and alluvial deposits. Requires a sea outlet.")
SCHEMA["properties"]["terrain"]["properties"]["fractures"] = dict(
    number(), default=0, description="Exposed jointed bedrock above the shore. Best at 512 or 1024 samples per face.")
SCHEMA["properties"]["palette"]["description"] = "sRGB hex. Accent traces the geology and shallow water."
SCHEMA["properties"]["brief"]["description"] = "Visual intent and success criteria for the viewing agent."
SCHEMA["properties"]["clouds"]["description"] = "Coverage. Requires air > 0. Zero disables clouds."

# Version 1 rocky worlds keep their original required keys. Gas giants have no
# solid terrain or sea level. Sharing the same namespace would allow dead controls.
ROCKY = SCHEMA
COMMON = ROCKY["properties"]
# Only named, bounded scalars can cross into the cloud material. In particular
# a recipe cannot inject console commands, debugging switches or texture paths.
_FRONT = {
    "extinction_per_m": ("Density", .004, .065),
    "billow_m": ("Billow", 320, 3000),
    "wisp_m": ("Wisp", 35, 400),
    "softness": ("Soft", .08, .45),
    "fill": ("Fill", .65, 1.45),
    "wander": ("Wander", 0, .5),
    "erosion": ("Erode", 0, .93),
    "orbital_fraction": ("FarThin", .02, .25),
    "limb_fade": ("LimbFade", 0, 1),
    "limb_clearance_r": ("LimbClearanceR", .035, .4),
}
COMMON["front_clouds"] = dict(
    obj(**{k: number(lo, hi) for k, (_, lo, hi) in _FRONT.items()}),
    required=["extinction_per_m", "billow_m"],
    description="Local cloud material for fronts weather. Billow and wisp lengths in metres. "
                "Erosion breaks up the edges. Orbital fraction thins the cloud seen from space. "
                "Limb fade reduces detached bright arcs at the silhouette of small planets. "
                "Omitted controls inherit the material or weather preset.")
COMMON["front_clouds"]["properties"]["limb_clearance_r"]["description"] = (
    "Optional distance above the actual cloud top over which detached clouds fade, in planet radii. "
    "Requires a positive limb_fade. Omit for the original distant-orbit transition.")
COMMON["front_clouds"]["properties"]["longitude_deg"] = dict(
    number(-180, 180), default=0,
    description="Shift the fronts east around the spin axis without changing climate bands or terrain.")
COMMON["front_clouds"]["properties"]["weather_seed"] = dict(
    number(0, 2147483647, "integer"),
    description="Bake an independent 3D weather field with mid-latitude spiral storms. "
                "Omit to keep the shared sky. Does not change the terrain seed.")
COMMON["front_clouds"]["properties"]["twilight_ev"] = dict(
    number(0, 16), default=0,
    description="Maximum near-ground attenuation of direct cloud light in stops after sunset. "
                "Only for worlds with a local cloud deck. Does not change daylight or orbital views.")
COLOR = dict(type="string", pattern="^#[a-fA-F0-9]{6}$")
DIRECTION = array(number(-1, 1), 3, 3)
GAS = obj(**{k: COMMON[k] for k in ("version", "id", "name", "brief", "seed", "air")},
          radius_m=number(8000, 32000),
          palette=obj(**{k: COLOR for k in ("low", "high", "ice", "accent", "sky")}),
          gas=obj(bands=number(5, 32, "integer"), turbulence=number(), storm=number()))
RING = obj(inner=number(1.12, 1.65), outer=number(1.7, 2.42),
           gap=number(.1, .9), color=COLOR, opacity=number(.2, 1))
RING["description"] = "Radii in planet radii. Gap as a fraction from the inner to the outer edge."
GAS["properties"]["ring"] = RING
COMMON["ring"] = RING
COMMON["arch"] = obj(direction=DIRECTION, span_m=number(160, 1900), height_m=number(90, 1250),
                     stone=COLOR, vein=COLOR)
COMMON["habitat"] = obj(direction=DIRECTION, radius_deg=number(2, 80), species=array(obj(
    kind=dict(type="string", enum=["prism", "canopy", "frond"]),
    height_m=number(3, 250), count=number(1, 6000, "integer"), root=COLOR, tip=COLOR, glow=number()), 1, 5))
COMMON["vista"] = obj(range_m=number(10, 4500), elevation_m=number(2, 2400),
                      aim_m=number(0, 1400), bearing_deg=number(-360, 360), fov=number(36, 108))
COMMON["vista"]["description"] = "Detail camera relative to the landmark. Bearing is clockwise from local north."
COMMON["habitat"]["description"] = (
    "Clustered planting attempts around a local direction. Sea, frost and steep slopes reject growth.")
COMMON["ecology"] = obj(biome=dict(type="string", enum=["lagoon", "highland"]),
                        direction=DIRECTION, turbidity=number(.12, .6),
                        bedrock=COLOR, moss=COLOR, reed=COLOR, shelf=COLOR)
COMMON["ecology"]["properties"]["substrate"] = dict(
    type="string", enum=["gravel", "sand"],
    description="Use scanned rock normals and a close, damp veneer of gravel or sand on low slopes.")
COMMON["ecology"]["properties"]["shore_exposure"] = dict(
    number(), description="Wave exposure, from sheltered eelgrass beds (0) to rocky surf (1).")
COMMON["ecology"]["properties"]["waterline"] = dict(
    type="string", enum=["depth", "single_layer_water"], default="depth",
    description="Identify the water surface by depth or by the Single Layer Water shading model in the deferred renderer.")
COMMON["ecology"]["properties"]["swash"] = dict(
    obj(fade_m=number(.06, .35), plankton=number()),
    description="Near-shore water. Fade the simulated film into real wet ground over this "
                "water depth in metres. Plankton sets the strength of blue light in breaking surf.")
COMMON["ecology"]["properties"]["swash"]["properties"]["breakup"] = dict(
    number(), default=0, description="How much the receding foam separates into ribbons and patches.")
COMMON["ecology"]["properties"]["caustics"] = dict(
    obj(tile_m=number(3, 15), contrast=number()),
    description="Moving sunlight on the seabed. Wave patch size in metres and contrast of the refracted light.")
COMMON["ecology"]["properties"]["caustics"]["properties"]["surface_chop"] = dict(
    number(), description="Enable the underwater view through a rippled Snell window. 0 is calm, 1 uses full wave slopes.")
COMMON["ecology"]["properties"]["seagrass_gaps"] = dict(
    number(), description="Open gaps in the native seagrass beds to expose sand and gravel. Custom seabed assets keep their own placement.")
for role in ("shore_rocks", "scrub", "understory", "seabed"):
    COMMON["ecology"]["properties"][role] = array(dict(
        type="string", pattern=r"^/Game/(?:[A-Za-z0-9_]+/)+[A-Za-z0-9_]+$"), 1, 6)
COMMON["ecology"]["description"] = (
    "Asset-based ecology for a rocky ocean world. Optional lists override the local "
    "scan library with imported Static Mesh package paths, including Bridge assets.")
SCHEMA = {"oneOf": [ROCKY, GAS]}


def _check(spec, value, path):
    kind = spec["type"]
    if kind == "object":
        if not isinstance(value, dict):
            raise ValueError(f"{path}: expected object")
        keys = spec["properties"]
        for key in sorted((set(spec["required"]) - value.keys()) | (value.keys() - keys.keys())):
            raise ValueError(f"{path}.{key}: {'missing' if key in keys else 'unknown'} field")
        for key, item in value.items():
            _check(keys[key], item, f"{path}.{key}")
    elif kind == "array":
        if not isinstance(value, list) or not spec["minItems"] <= len(value) <= spec["maxItems"]:
            raise ValueError(f"{path}: expected {spec['minItems']}..{spec['maxItems']} elements")
        for i, item in enumerate(value):
            _check(spec["items"], item, f"{path}[{i}]")
    elif kind == "string":
        if (not isinstance(value, str) or not value.strip() or "\x00" in value
                or not spec.get("minLength", 0) <= len(value) <= spec.get("maxLength", 500)
                or ("pattern" in spec and not re.fullmatch(spec["pattern"], value))):
            raise ValueError(f"{path}: invalid string, expected {spec}")
        value.encode("utf-8")
    else:
        if type(value) not in (int, float) or (kind == "integer" and type(value) is not int):
            raise ValueError(f"{path}: expected {kind}")
        if "minimum" in spec and not spec["minimum"] <= value <= spec["maximum"]:
            raise ValueError(f"{path}: expected {spec['minimum']}..{spec['maximum']}")
    if "enum" in spec and value not in spec["enum"]:
        raise ValueError(f"{path}: expected one of {spec['enum']}")


def validate(recipe):
    giant = isinstance(recipe, dict) and "gas" in recipe
    _check(GAS if giant else ROCKY, recipe, "planet")
    if giant:
        return recipe
    if recipe["clouds"] and not recipe["air"]:
        raise ValueError("planet.clouds: clouds require air")
    if "front_clouds" in recipe:
        front = recipe["front_clouds"]
        if not recipe["clouds"]:
            raise ValueError("planet.front_clouds requires positive cloud coverage")
        if front.get("wisp_m", 180) >= front["billow_m"]:
            raise ValueError("planet.front_clouds.wisp_m must be shorter than billow_m")
        if "limb_clearance_r" in front and not front.get("limb_fade", 0):
            raise ValueError("planet.front_clouds.limb_clearance_r requires a positive limb_fade")
    if recipe["terrain"].get("erosion", 0) and not recipe["sea_fraction"]:
        raise ValueError("planet.terrain.erosion requires a sea outlet")
    if "ecology" in recipe and (not recipe["sea_fraction"] or "habitat" in recipe or "arch" in recipe):
        raise ValueError("planet.ecology requires a sea and its own scan-based placement pass")
    for k in ("habitat", "arch", "ecology"):
        if k in recipe and math.hypot(*recipe[k]["direction"]) < .001:
            raise ValueError(f"planet.{k}.direction: zero vector")
    if "arch" in recipe and recipe["arch"]["span_m"] > recipe["radius_m"] * .4:
        raise ValueError("planet.arch.span_m: must not exceed 40% of planet radius")
    for i, feature in enumerate(recipe["landmarks"]):
        if math.hypot(*feature["direction"]) < 0.001:
            raise ValueError(f"planet.landmarks[{i}].direction: zero vector")
    return recipe


def cloud_layer(recipe, peak_m):
    """Bottom altitude and thickness in metres for a Lab rocky world's cloud deck."""
    radius = recipe["radius_m"]
    return max(radius * .095, peak_m + 55), radius * .023 if recipe["clouds"] else 0.


def front_cloud_parameters(recipe):
    front = recipe.get("front_clouds", {})
    return {name: float(front[k]) for k, (name, _, _) in _FRONT.items() if k in front}


def read(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate key: {key}")
            result[key] = value
        return result
    if path.stat().st_size > 65536:
        raise ValueError("recipe is larger than 64 KiB")
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)


def key(recipe, data):
    # A new asset namespace for each edit, resolution and terrain payload.
    canonical = json.dumps(recipe, sort_keys=True, allow_nan=False).encode()
    version = b"lab3" if "gas" in recipe else b"lab14" if "ecology" in recipe else b"lab9"
    if "swash" in recipe.get("ecology", {}):
        version = b"lab15"  # Wet film and surf use a different sky response.
    return recipe["id"] + "_" + hashlib.sha256(version + canonical + data).hexdigest()[:12]


def map_path(label):
    return f"/Game/Perihelion/Lab/{label}/Preview"


def linear(hex_color):
    def channel(x):
        return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4
    return tuple(channel(v / 255) for v in bytes.fromhex(hex_color[1:]))
