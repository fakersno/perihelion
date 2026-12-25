"""Place existing Nanite scans and native foliage. Never synthesize prop meshes."""
import unreal as ue

from planet_lab.recipe import linear


def populate(body, folder, recipe, shared, instance):
    e = recipe["ecology"]
    coast = e["biome"] == "lagoon"
    exposure = e.get("shore_exposure")
    assets = shared["ASSETS"]
    scatter = shared["scatter_rule"]
    sized = shared["sized_rules"]
    radius = recipe["radius_m"]

    def load(path):
        obj = assets.load_asset(path)
        if not obj:
            raise RuntimeError(f"Missing base asset {path}")
        return obj

    def library(role, default):
        if role not in e:
            return default()
        meshes = [load(path) for path in e[role]]
        if not all(isinstance(m, ue.StaticMesh) and m.get_bounds().box_extent.z > 0. for m in meshes):
            raise ValueError(f"ecology.{role} requires imported static meshes with nonzero height")
        return meshes

    def rock(name):
        return shared["import_scan"]("rocks/" + name)

    def leaves(path):
        # Reuse imported scans. Never change an existing asset's slots when
        # processing a second design. Only first import needs the cutout map.
        name = path.rsplit("/", 1)[1]
        dest = "/Game/Perihelion/Scans/" + name
        if assets.does_directory_exist(dest):
            found = [assets.load_asset(p) for p in assets.list_assets(dest, recursive=True)]
            meshes = sorted((m for m in found if isinstance(m, ue.StaticMesh)), key=lambda m: m.get_name())
            if meshes:
                return meshes
        if not list((shared["MODELS"]/path/"textures").glob("*_alpha_*")):
            raise RuntimeError(f"{name} missing leaf opacity. Run Tools/fetch_polyhaven_alpha.py")
        return shared["import_scan"](path, foliage=True, all_leaf=name != "searsia_lucida")

    # Match the weathered stone and damp margins of the existing shore worlds.
    parent = load("/Game/Perihelion/Materials/M_Stone")
    pigments = {"RockColour": linear(e["bedrock"]), "MossColour": linear(e["moss"])}
    crag = instance(folder, "MI_Wall", parent, pigments,
                    {"Tiling": 7., "Macro": 1., "MossAmount": .63 if coast else .18,
                     "MossEdge": .63, "SeaRadiusM": radius})
    scree = instance(folder, "MI_Talus", parent, pigments,
                     {"Tiling": 1.7, "MossAmount": .36 if coast else .14, "SeaRadiusM": radius})
    boulders = rock("boulder_01") + rock("namaqualand_boulder_02") + rock("namaqualand_boulder_03")
    cliffs = rock("coastal_cliff_04")
    ledges = library("shore_rocks", lambda: rock("coast_rocks_05"))
    scrub = library("scrub", lambda: leaves("plants/searsia_lucida"))
    fronds = library("understory", lambda: leaves("trees/fern_02") if coast else leaves("plants/celandine_01"))
    # Native collisions are used for the large, walkable outcrops. No new
    # collision is imposed on decorative foliage or user-provided scans.
    for model in boulders + cliffs:
        setup = model.get_editor_property("body_setup")
        if not setup or setup.get_editor_property("collision_trace_flag") != ue.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE:
            raise RuntimeError(f"Build Vesper's collidable cliffs before using {model.get_name()}")
    rules = [
        scatter(cliffs, .048 if coast else .084, material=crag, min_altitude_m=-12., max_altitude_m=520.,
                min_slope_deg=7., max_slope_deg=53., scale_min=.49, scale_max=1.26, sink_fraction=.37,
                upright_min=1.1, upright_max=1.85, random_tilt_deg=6., align_to_ground=.23,
                patch_frequency=28., patch_coverage=.59, collision=True),
        scatter(boulders, .68 if coast else .39, material=crag, min_altitude_m=-8., max_altitude_m=5.,
                max_slope_deg=37., scale_min=3.2, scale_max=13., sink_fraction=.29,
                upright_min=1.3, upright_max=2.6, random_tilt_deg=11., patch_frequency=66.,
                patch_coverage=.57, collision=True),
        scatter(boulders, .36, material=scree, min_altitude_m=3., max_altitude_m=670.,
                max_slope_deg=42., scale_min=.85, scale_max=4.6, random_tilt_deg=17.,
                sink_fraction=.29, patch_frequency=102., patch_coverage=.6,
                collision=True, cull_distance_m=890.),
        scatter(scrub, .81 if coast else .49, min_altitude_m=4., max_altitude_m=310.,
                max_slope_deg=32., scale_min=.92, scale_max=2.4, sink_cm=5., align_to_ground=.28,
                patch_frequency=89., patch_coverage=.54, cull_distance_m=390., collision=False),
    ]
    if exposure is not None:
        # The scanned cliff has a cut back. Bury it against a steep wall
        # instead of exposing the rear as an isolated rectangular sea stack.
        rules[0] = scatter(cliffs, .11, material=crag, min_altitude_m=25., max_altitude_m=670.,
                           min_slope_deg=26., max_slope_deg=61., scale_min=.39, scale_max=.91,
                           sink_fraction=.59, upright_min=.93, upright_max=1.33, random_tilt_deg=10.,
                           align_to_ground=.42, patch_frequency=25., patch_coverage=.64, collision=True)
        rules[1] = scatter(boulders, .54 + .29*exposure, material=crag,
                           min_altitude_m=-8., max_altitude_m=6., min_slope_deg=7., max_slope_deg=43.,
                           scale_min=1.47, scale_max=4.8 + 2.6*exposure, sink_fraction=.42,
                           upright_min=.92, upright_max=1.31, random_tilt_deg=19.,
                           patch_frequency=59., patch_coverage=.59, collision=True)
    if not ue.PerihelionPlanetBuilder.build_scatter(body, rules):
        raise RuntimeError("No viable outcrop sites")
    # The rolling patch reuses the System grass assets, independent of the
    # globe's area. Keep dense, short vegetation out of shadow passes.
    blade = load("/Game/Perihelion/Materials/M_Grass")
    meadow = [load(f"/Game/Perihelion/Grass/SM_Grass_meadow_{i}") for i in (0, 1)]
    tall = load("/Game/Perihelion/Grass/SM_Grass_tall_0")
    sedge = instance(folder, "MI_Sedge", blade,
                     {"Root": (.016,.019,.009), "Tip": linear(e["reed"]), "DryTip": (.089,.070,.036)},
                     {"DryBias": .18 if coast else .6})
    eelgrass = instance(folder, "MI_Eelgrass", blade,
                        {"Root": (.012,.019,.009), "Tip": linear(e["shelf"]), "DryTip": (.075,.08,.038)},
                        {"DryBias": .07})
    gravel = rock("rock_moss_set_02")
    ground = sized(gravel[:2], .34, .09, .72, material=scree, altitude_min_m=-58., altitude_max_m=790.,
                   max_slope_deg=49., sink_fraction=.29, align_to_ground=1., random_tilt_deg=15.,
                   patch_frequency=430., patch_coverage=.69, scale_power=1.8, cast_shadow=False)
    # The rolling layer has no collision. Keep it low, leaving walkable
    # rock shelves to the baked collision batches above.
    ground += sized(ledges, .034, .5, 1.24, altitude_min_m=-48., altitude_max_m=2., sink_fraction=.4,
                    align_to_ground=.75, max_slope_deg=44., random_tilt_deg=13., patch_frequency=274.,
                    patch_coverage=.63, cast_shadow=False, **({} if "shore_rocks" in e else {"material": scree}))
    ground += sized(gravel[3:5], .067, .42, 1.19, material=crag, altitude_min_m=-75., altitude_max_m=-2.6,
                    sink_fraction=.38, align_to_ground=.77, max_slope_deg=56.,
                    patch_frequency=281., patch_coverage=.74, cast_shadow=False)
    ground += shared["cover_rules"](meadow, 1.65 if coast else 1.06, material=sedge,
                    scale_min=.48, scale_max=1.44, altitude_min_m=1.2, altitude_max_m=490.,
                    max_slope_deg=38., patch_frequency=612., patch_coverage=.67, cast_shadow=False)
    ground += sized(fronds, .14 if coast else .1, .21, .97 if coast else .62, sink_fraction=.095,
                    altitude_min_m=1.5, altitude_max_m=240., max_slope_deg=34., patch_frequency=380.,
                    patch_coverage=.63, random_tilt_deg=9., cast_shadow=False)
    bottom = library("seabed", lambda: [tall])
    # The taller clumps form sheltered stands. Leave smaller, irregular
    # clearings in the short layer so refracted light can reach bare sand.
    gaps = 0. if "seabed" in e else e.get("seagrass_gaps", 0.)
    ground += sized(bottom, .47, .31, 1.25-.19*gaps, altitude_min_m=-19., altitude_max_m=-1.8, max_slope_deg=34.,
                    patch_frequency=482.+gaps*(radius/6.-482.), patch_coverage=.71-.18*gaps,
                    sink_fraction=.08+.10*gaps, cast_shadow=False,
                    **({} if "seabed" in e else {"material": eelgrass}))
    # Connect the grass to the baked outcrops with a sparse second tier.
    # A fixed radius bounds the cost even on much larger worlds.
    ground += sized(scrub[:2], .0048 if coast else .0021, .72, 2.65 if coast else 1.74,
                    far=True, altitude_min_m=2.8, altitude_max_m=240., max_slope_deg=32.,
                    sink_fraction=.085, align_to_ground=.24, patch_frequency=142.,
                    patch_coverage=.57, cast_shadow=False)
    ground += sized(boulders[:2], .0046, .56, 1.18, material=crag, far=True,
                    altitude_min_m=-10., altitude_max_m=490., max_slope_deg=46.,
                    sink_fraction=.42, align_to_ground=.81, random_tilt_deg=16.,
                    patch_frequency=165., patch_coverage=.58, cast_shadow=False)
    if exposure is not None:
        # Two scales of submerged growth, restricted to the same rolling
        # patch as the original gravel. Never override an imported reef.
        if "seabed" not in e:
            short = eelgrass
            if gaps:
                short = instance(folder, "MI_ShortEelgrass", blade,
                                 {"Root": (.011,.015,.008),
                                  "Tip": tuple(c*(1.-gaps*a) for c,a in zip(linear(e["shelf"]), (.28,.25,.40))),
                                  "DryTip": (.063,.060,.024)}, {"DryBias": .03})
            ground += shared["cover_rules"](meadow, 2.3 - 1.5*exposure, material=short,
                        scale_min=.62-.16*gaps, scale_max=1.61-.31*gaps, altitude_min_m=-13., altitude_max_m=-.78,
                        max_slope_deg=24., patch_frequency=radius/(5.2-2.6*gaps),
                        patch_coverage=.72-.1*exposure-.14*gaps, cast_shadow=False,
                        **({"sink_fraction": .14*gaps, "align_to_ground": .78} if gaps else {}))
        ground += sized(gravel[2:4], .18+.14*exposure, .15, .95, material=crag,
                        altitude_min_m=-15., altitude_max_m=2.9, sink_fraction=.32, align_to_ground=.87,
                        max_slope_deg=37., patch_frequency=radius/3.7, patch_coverage=.61,
                        random_tilt_deg=13., cast_shadow=False)
    body.set_editor_property("ground_cover", ground)
    body.set_editor_property("ground_cover_radius_m", 38.)
    body.set_editor_property("ground_cover_far_radius_m", 160.)
    ue.log(f"[planet-lab] {e['biome']} local cover rules={len(ground)}")
