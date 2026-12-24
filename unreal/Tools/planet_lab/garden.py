"""Material and instance assembly for Planet Lab's optional surface features."""
import unreal as ue

from planet_lab.botany import mesh
from planet_lab.formations import bridge, stands
from planet_lab.giant import NOISE
from planet_lab.recipe import linear


def _parent(shared, kind):
    edit, assets = shared["EDIT"], shared["ASSETS"]
    connect, output = shared["connect"], shared["connect_property"]
    folder = "/Game/Perihelion/Lab/Shared"
    name = "M_Specimen_" + kind + ("_04" if kind == "arch" else "_03")
    if assets.does_asset_exist(f"{folder}/{name}"):
        return assets.load_asset(f"{folder}/{name}")
    mat = shared["TOOLS"].create_asset(name, folder, ue.Material, ue.MaterialFactoryNew())

    def expr(cls, **properties):
        node = edit.create_material_expression(mat, cls)
        shared["set_all"](node, properties)
        return node

    local = expr(ue.MaterialExpressionVertexInterpolator)
    connect(expr(ue.MaterialExpressionPreSkinnedPosition), "", local, "")
    sources = {"VC": expr(ue.MaterialExpressionVertexColor),
               "Exposure": expr(ue.MaterialExpressionEyeAdaptation),
               "LocalCM": local,
               "ScaleM": expr(ue.MaterialExpressionScalarParameter, parameter_name="ScaleM", default_value=1.),
               "Facing": expr(ue.MaterialExpressionFresnel, exponent=3.)}
    for k in ("BaseTint", "TipTint"):
        sources[k] = expr(ue.MaterialExpressionVectorParameter, parameter_name=k,
                          default_value=ue.LinearColor(.5, .5, .5, 1))
    sources["Glow"] = expr(ue.MaterialExpressionScalarParameter, parameter_name="Glow", default_value=0.)
    inputs = []
    for k in sources:
        slot = ue.CustomInput()
        slot.set_editor_property("input_name", k)
        inputs.append(slot)
    code = NOISE + """
float3 p = LocalCM * (.01 / ScaleM);
float m = jets.flow(p*8.);
float blot = jets.noise3(p*34. + m);
float speck = jets.noise3(p*134.);
float tint = saturate(VC.r + .34*(VC.b-.5));
float lit = VC.g*VC.g;
float3 col = lerp(BaseTint.rgb,TipTint.rgb,tint) * (.61+.55*VC.b);
"""
    if kind == "arch":
        code += """
float layer = p.z*132. + 5.*m + p.x*6. + sin(7.*p.y+1.9*p.x);
float strata = .5+.5*cos(layer);
float shelf = smoothstep(.34,.92,strata) + .26*cos(layer*.43);
float bedding = pow(abs(sin(layer*2.9 + blot)),12.) * (1.-smoothstep(.35,1.2,fwidth(layer)));
col = lerp(BaseTint.rgb,TipTint.rgb,saturate(.13 + .48*shelf + .35*m + .22*tint));
col *= .7 + .22*blot + .12*speck - .27*bedding;
"""
    elif kind == "prism":
        code += """
float agate = .5 + .5*cos(p.z*88.+p.y*41.+m*6.);
float fissure = 1.-smoothstep(.01,.043,abs(blot - .5 + .4*m));
float rim = Facing*Facing;
col *= .72+.45*agate+.46*m;
col += TipTint.rgb*(.22*Facing + .13*fissure);
lit += (.035+.33*rim+.12*fissure+.09*agate)*tint;
"""
    else:
        code += """
float spore = smoothstep(.66,.84,blot + .31*m)*smoothstep(.55,.91,tint);
float fibre = sin(p.z*102.+m*4.)*.08;
col *= .77 + m*.92 + .22*speck + fibre;
col = lerp(col, float3(1.,.83,.48), spore*.85);
lit += .66*spore + .17*Facing;
"""
    code += """
return float4(.36*max(col,0.),lit*Glow/max(Exposure,1.e-6));
"""
    shader = expr(ue.MaterialExpressionCustom, inputs=inputs, code=code,
                  output_type=ue.CustomMaterialOutputType.CMOT_FLOAT4)
    for k, node in sources.items():
        connect(node, "", shader, k)
    output(shader, "", ue.MaterialProperty.MP_BASE_COLOR)
    mask = expr(ue.MaterialExpressionComponentMask, r=False, g=False, b=False, a=True)
    connect(shader, "", mask, "")
    glow = expr(ue.MaterialExpressionMultiply)
    connect(mask, "", glow, "A")
    connect(sources["TipTint"], "", glow, "B")
    output(glow, "", ue.MaterialProperty.MP_EMISSIVE_COLOR)
    rough = expr(ue.MaterialExpressionScalarParameter, parameter_name="Roughness", default_value=.62)
    output(rough, "", ue.MaterialProperty.MP_ROUGHNESS)
    for usage in (ue.MaterialUsage.MATUSAGE_INSTANCED_STATIC_MESHES, ue.MaterialUsage.MATUSAGE_NANITE):
        edit.set_base_material_usage(mat, usage, True)
    edit.layout_material_expressions(mat)
    edit.recompile_material(mat)
    if not assets.save_loaded_asset(mat, only_if_is_dirty=False):
        raise RuntimeError("Cannot save specimen material")
    return mat


def plant(body, folder, recipe, shared, instance):
    builder = ue.PerihelionPlanetBuilder
    seed = recipe["seed"]

    def add(name, kind, geometry, scale, root, tip, glow, dirs, number):
        vertices, colors, indices = geometry
        points = [ue.Vector(scale*x, scale*y, scale*z) for x, y, z in vertices]
        smoothing = {"prism": 0., "arch": .73}.get(kind, .87)
        model = builder.build_specimen(folder, "SM_"+name, points, [ue.LinearColor(*c) for c in colors],
                                       indices, smoothing)
        if not model:
            raise RuntimeError(f"Cannot build {name}")
        parent = _parent(shared, "canopy" if kind == "frond" else kind)
        mat = instance(folder, "MI_"+name, parent, {"BaseTint": linear(root), "TipTint": linear(tip)},
                       {"Glow": glow, "ScaleM": recipe["arch"]["height_m"] if kind == "arch" else scale,
                        "Roughness": {"prism": .22, "arch": .76}.get(kind, .56)})
        samples = [ue.Vector(*d) for d in dirs]
        planted = builder.plant_specimens(body, model, mat, samples, (seed + number) % 2147483648,
                                           {"canopy": 32., "frond": 40.}.get(kind, 56.), kind == "arch")
        ue.log(f"[planet-lab] {name} {planted}/{len(samples)}")
        return planted

    if arch := recipe.get("arch"):
        if not add("Arch", "arch", bridge(arch, seed), 1., arch["stone"], arch["vein"], .0, [arch["direction"]], 0):
            raise RuntimeError("Cannot place arch")
    if habitat := recipe.get("habitat"):
        sites_by_species = stands(habitat, recipe["radius_m"], seed)
        for i, species in enumerate(habitat["species"]):
            kind = species["kind"]
            sites = sites_by_species[i]
            count = 0
            variants = min(3, len(sites))
            for j in range(variants):
                offset = i*3 + j
                count += add(f"{kind}_{offset}", kind, mesh(kind, seed+offset), species["height_m"],
                             species["root"], species["tip"], species["glow"], sites[j::variants], offset)
            if not count:
                raise RuntimeError(f"No viable sites for {kind}. Move habitat inland or away from steep slopes or frost.")
