"""Planet-local gas and dust shaders for the existing SunLocal dynamic materials."""
import unreal as ue

from planet_lab.recipe import linear


def _color(hex_code):
    return "float3(" + ",".join(f"{v:.8f}" for v in linear(hex_code)) + ")"


def _density(ring):
    # The same optical depth drives the visible disc and the shadow on the clouds.
    return f"""
float u = (r - {float(ring['inner'])}) / {float(ring['outer'] - ring['inner'])};
float gap = abs(u - {float(ring['gap'])});
float du = max(.001, fwidth(u));
""" + """
float veil = smoothstep(.0,.16,u) * (1-smoothstep(.92,1.,u));
veil *= lerp(.48,1.,smoothstep(.215,.235,u)) * lerp(1.,.71,smoothstep(.73,.75,u));
veil *= smoothstep(.026,.041+du,gap) * lerp(.24,1.,smoothstep(.004,.009+du,abs(u-.862)));
float ridges = sin(53*u+Phase) + .8*sin(173*u+2*sin(31*u));
float threads = sin(486*u+Phase) * (1-smoothstep(.002,.011,du));
float dust = veil * saturate(.79 + .115*ridges + .116*threads);
""" + f"dust *= {float(ring['opacity'])};\n"


def ring_attenuation(recipe):
    return f"float Phase={_phase(recipe):.8f};\n" + """
float3 L = normalize(SunDir.rgb);
float t = -n.z / (abs(L.z)<.0001 ? .0001 : L.z);
float r = length(n.xy + t*L.xy);
""" + _density(recipe["ring"]) + """
c *= 1.-.68*dust*smoothstep(.0,.025,t)*smoothstep(.001,.02,abs(L.z));
"""


def _phase(recipe):
    return (recipe["seed"] * .61803398875 % 1.) * 6.283185307


def _ring_shader(ring):
    # Body.cpp scales a 100 cm plane by 5*radius_m. Its edges are at +/-2.5 radii.
    return """
float3 p = float3(Pos.xy * .05, 0);
float r = length(p);
""" + _density(ring) + f"float3 tint = {_color(ring['color'])};\n" + """
float exposureToSun = smoothstep(.96,1.035,length(p - min(0.,dot(p,L))*L));
float2 grid = p.xy * 92;
float2 cell = floor(grid);
float3 seed = frac(cell.xyx * float3(.1031,.1030,.0973));
seed += dot(seed,seed.yzx+33.33);
float3 randoms = frac((seed.xxy+seed.yzz)*seed.zyx);
float2 delta = frac(grid)-.5-.55*(randoms.xy-.5);
float sparkle = pow(randoms.z,4.) * exp(-42.*dot(delta,delta))
              * (1-smoothstep(.003,.014,length(fwidth(p.xy))));
float3 ice = lerp(tint,tint*.71+.29,saturate(.28+.19*ridges+.16*threads+sparkle));
float light = .045 + exposureToSun*(.46+.65*abs(L.z)+sparkle);
return float4(ice * light / max(Exposure,.000001), dust);
"""


NOISE = """
struct Jets {
    float hash(float3 p) {
        p = frac(p * float3(.1031,.1030,.0973));
        p += dot(p,p.yxz+33.33);
        return frac((p.x+p.y)*p.z);
    }
    float noise3(float3 p) {
        float3 i=floor(p), f=frac(p);
        f=f*f*(3.-2.*f);
        float3 x=float3(1,0,0), y=x.zxy, z=x.yzx;
        return lerp(lerp(lerp(hash(i),hash(i+x),f.x),lerp(hash(i+y),hash(i+y+x),f.x),f.y),
                    lerp(lerp(hash(i+z),hash(i+x+z),f.x),lerp(hash(i+y+z),hash(i+y+x+z),f.x),f.y),f.z);
    }
    float flow(float3 p) {
        float s=0, w=.56;
        [unroll] for (int i=0;i<4;i++) {
            s += w*(noise3(p)-.5);
            p = p.yzx*2.08+13.7;
            w *= .52;
        }
        return s;
    }
};
Jets jets;
"""
FLOW = NOISE + """
float3 n=normalize(Pos);
float mu=dot(n,L);
float limb=1.-saturate(dot(n,normalize(ViewDir)));
// Warp in the tangent plane of the storm, then advect in 3D to avoid a longitude seam.
float3 pole=normalize(float3(1,.1,.15));
float3 east=normalize(float3(-.1,1,0)), north=cross(pole,east);
float2 axes=float2(.255,.142);
float2 offset=float2(dot(n,east),dot(n,north))/axes;
float d=length(offset)+4.*saturate(-dot(n,pole));
float curl=Storm*(1.-smoothstep(.02,1.63,d))*(4.25+.17*sin(TimeS*.07));
float2 spun=float2(dot(offset,float2(cos(curl),-sin(curl))),dot(offset,float2(sin(curl),cos(curl))));
float2 delta=(spun-offset)*axes;
float3 q=n+east*delta.x+north*delta.y;
float turn=TimeS*(.00068+.00085*sin(q.z*Bands*2.));
q.xy=float2(q.x*cos(turn)-q.y*sin(turn), q.x*sin(turn)+q.y*cos(turn));
float warp=jets.flow(q*float3(5,5,12)+Phase);
float eddy=jets.flow(q*float3(16,16,45)+warp*4.+Phase);
float lat=q.z+Turbulence*(.102*warp+.023*eddy);
float stripe=lat*Bands*3.141593+Phase+1.08*sin(9.*lat+Phase);
float fine=sin(5.8*stripe+eddy*2.)*(1.-smoothstep(.14,.64,fwidth(stripe)));
float jet=.46+.23*sin(stripe)+.13*sin(2.28*stripe+.54)+.07*fine+.09*sin(14.*lat)+.43*eddy+.24*warp;
float3 color=lerp(Low,High,smoothstep(.04,.62,jet));
color=lerp(color,Ice,smoothstep(.59,.99,jet));
float radius=d+.17*eddy+.085*warp;
float spiral=.5+.5*sin(32.*radius+6.*spun.x+4.*eddy);
float3 wall=lerp(Accent,Ice,.11+.61*spiral*smoothstep(.28,.98,radius));
wall=lerp(Low*.48,wall,smoothstep(.09,.235,radius));
color=lerp(color,wall,Storm*(1.-smoothstep(.66,1.13,radius)));
color*=1.+.35*eddy+.09*fine;
float diffuse=pow(saturate((mu+.105)/1.105),.86);
float3 radiance=color*(float3(.009,.014,.025)+1.03*diffuse);
"""


def _gas_shader(recipe):
    gas = recipe["gas"]
    code = "".join(f"float3 {name.title()}={_color(recipe['palette'][name])};\n"
                   for name in ("low", "high", "ice", "accent", "sky"))
    code += f"float Bands={int(gas['bands'])}, Storm={float(gas['storm'])}, Turbulence={float(gas['turbulence'])};\n"
    code += FLOW
    if recipe.get("ring"):
        code += """
float t = -n.z / (abs(L.z)<.0001 ? .0001 : L.z);
float r = length(n.xy + t*L.xy);
""" + _density(recipe["ring"]) + """
radiance *= 1.-.68*dust*smoothstep(.0,.025,t)*smoothstep(.001,.02,abs(L.z));
"""
    return code + f"float haze={float(recipe['air'])};\n" + """
radiance += Sky*haze*(.09*limb*limb+.83*pow(limb,5.))*smoothstep(-.24,.48,mu);
return float4(radiance/max(Exposure,.000001),1);
"""


def _material(folder, recipe, shared, ring=False):
    assets, edit = shared["ASSETS"], shared["EDIT"]
    set_all, connect, output = shared["set_all"], shared["connect"], shared["connect_property"]
    name = "M_Rings" if ring else "M_Jets"
    path = f"{folder}/{name}"
    mat = (assets.load_asset(path) if assets.does_asset_exist(path) else
           shared["TOOLS"].create_asset(name, folder, ue.Material, ue.MaterialFactoryNew()))
    if not mat:
        raise RuntimeError(f"Cannot create {path}")
    edit.delete_all_material_expressions(mat)
    set_all(mat, {"shading_model": ue.MaterialShadingModel.MSM_UNLIT})

    def expr(cls, **kwargs):
        node = edit.create_material_expression(mat, cls)
        set_all(node, kwargs)
        return node

    coords = ue.MaterialPositionTransformSource
    pos = expr(ue.MaterialExpressionTransformPosition, transform_source_type=coords.TRANSFORMPOSSOURCE_WORLD,
               transform_type=coords.TRANSFORMPOSSOURCE_LOCAL)
    connect(expr(ue.MaterialExpressionWorldPosition), "", pos, "")
    params = {"Pos": pos, "Exposure": expr(ue.MaterialExpressionEyeAdaptation),
              "SunDir": expr(ue.MaterialExpressionVectorParameter, parameter_name="SunLocal",
                             default_value=ue.LinearColor(.796,.558,-.236,1))}
    phase = _phase(recipe)
    code = f"float Phase={phase:.8f}; float3 L=normalize(SunDir.rgb);\n"
    if ring:
        set_all(mat, {"blend_mode": ue.BlendMode.BLEND_TRANSLUCENT, "two_sided": True})
        code += _ring_shader(recipe["ring"])
    else:
        view = expr(ue.MaterialExpressionTransform,
                    transform_source_type=ue.MaterialVectorCoordTransformSource.TRANSFORMSOURCE_WORLD,
                    transform_type=ue.MaterialVectorCoordTransform.TRANSFORM_LOCAL)
        connect(expr(ue.MaterialExpressionCameraVectorWS), "", view, "")
        params.update(ViewDir=view, TimeS=expr(ue.MaterialExpressionTime))
        code += _gas_shader(recipe)
    pins = []
    for key in params:
        pin = ue.CustomInput()
        pin.set_editor_property("input_name", key)
        pins.append(pin)
    shader = expr(ue.MaterialExpressionCustom, inputs=pins, code=code,
                  output_type=ue.CustomMaterialOutputType.CMOT_FLOAT4)
    for key, value in params.items():
        connect(value, "", shader, key)
    output(shader, "", ue.MaterialProperty.MP_EMISSIVE_COLOR)
    if ring:
        alpha = expr(ue.MaterialExpressionComponentMask, r=False, g=False, b=False, a=True)
        connect(shader, "", alpha, "")
        output(alpha, "", ue.MaterialProperty.MP_OPACITY)
    edit.layout_material_expressions(mat)
    edit.recompile_material(mat)
    if not assets.save_loaded_asset(mat, only_if_is_dirty=False):
        raise RuntimeError(f"Cannot save {path}")
    return mat


def build_ring(body, folder, recipe, shared):
    mat = _material(folder, recipe, shared, ring=True) if recipe.get("ring") else None
    body.set_editor_property("ring_material", mat)


def build_giant(body, folder, recipe, shared):
    # Like the solar bake, use the smooth ocean builder for a sphere, without a sea simulation.
    if not ue.PerihelionPlanetBuilder.build_ocean(body, folder, 0.):
        raise RuntimeError("Cannot build gas giant mesh")
    shared["set_all"](body, {
        "terrain_mesh": body.get_editor_property("ocean_mesh"), "ocean_mesh": None,
        "terrain_mesh_scale": 1., "terrain": ue.PerihelionTerrainSettings(),
        "terrain_chunks": [], "collision_chunks": [], "ground_cover": [],
        "gas_giant": True, "globe_lighting": True, "breathable": False,
        "cloud_material": None, "cloud_thickness_m": 0., "atmosphere_height_m": 0.,
        "terrain_material": _material(folder, recipe, shared),
    })
    build_ring(body, folder, recipe, shared)
