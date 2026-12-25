"""Opt-in ground shading for scanned rocky worlds. All coordinates are planet-local metres."""

# Preserve bedding across the gap between near gravel and orbital colours.
# Sample the outcrop at the scale of a headland using the same local frame.
HEADLAND = """
[branch] if (footprint < 9.)
{
    float3 field = (p + float3(6.,-4.,2.)*(beds-.5)) / 173.;
    float3 rockTone = scan.colour(Outcrop, View.MaterialTextureBilinearWrapedSampler,
                                  field, dx/173., dy/173.);
    float3 rockSlope = scan.relief(OutcropN, View.MaterialTextureBilinearWrapedSampler,
                                  field, dx/173., dy/173., normal);
    float shelter = saturate(1.-slopeMask*.87-FrostMask*.39);
    float weight = (1.-smoothstep(3.,9.,footprint))*(1.-.84*shelter)*(1.-.76*shell);
    float exposure = smoothstep(.02,.31,wetness);
    float bedLine = sin(TerrainUV.x*.22+1.35*beds+.64*w+dot(n,float3(24.,-43.,9.)));
    float bedShadow = smoothstep(.46,.91,bedLine+.23*rockTone.r);
    c *= 1. + weight*(.88*rockTone - .21*bedShadow - .13*exposure);
    bump += weight*.79*rockSlope;
}
"""

SOIL = """
struct FSurface
{
    float3 weights;
    float3 colour(Texture2D tex, SamplerState ss, float3 pos, float3 dx, float3 dy)
    {
        float3 albedo = Texture2DSampleGrad(tex, ss, pos.zy, dx.zy, dy.zy).rgb * weights.x
                      + Texture2DSampleGrad(tex, ss, pos.xz, dx.xz, dy.xz).rgb * weights.y
                      + Texture2DSampleGrad(tex, ss, pos.xy, dx.xy, dy.xy).rgb * weights.z;
        // Divide out the scan's average colour while retaining its local minerals.
        float3 mean = Texture2DSampleLevel(tex, ss, float2(.5,.5), 14.).rgb;
        return clamp((albedo + .014)/(mean + .014) - 1., -.7, .95);
    }
    float3 relief(Texture2D tex, SamplerState ss, float3 pos, float3 dx, float3 dy, float3 normal)
    {
        // Each plane supplies tangent slopes, reoriented around the actual
        // geometric normal. A flat scan leaves curved terrain unchanged.
        float2 tx = UnpackNormalMap(Texture2DSampleGrad(tex, ss, pos.zy, dx.zy, dy.zy)).xy;
        float2 ty = UnpackNormalMap(Texture2DSampleGrad(tex, ss, pos.xz, dx.xz, dy.xz)).xy;
        float2 tz = UnpackNormalMap(Texture2DSampleGrad(tex, ss, pos.xy, dx.xy, dy.xy)).xy;
        float3 slope = float3(0.,tx.yx)*weights.x + float3(ty.x,0.,ty.y)*weights.y + float3(tz,0.)*weights.z;
        return slope - normal*dot(normal,slope);
    }
};
FSurface scan;
float3 normal = normalize(LocalNormal);
float3 dx = ddx(p), dy = ddy(p);
float3 w4 = normal*normal;
w4 *= w4;
scan.weights = w4/(w4.x+w4.y+w4.z);
float3 bump = 0.;
float wetness = 1.-smoothstep(-.25,1.8,TerrainUV.x+.25*grain);
Rough = .77 - .17*wetness;
[branch] if (footprint < 1.6)
{
    float visible = 1.-smoothstep(.28,1.6,footprint);
    float3 uvw = (p + float3(3.8,-1.7,2.6)*beds) / 34.;
    float3 stone = scan.colour(Outcrop, View.MaterialTextureBilinearWrapedSampler, uvw, dx/34., dy/34.);
    float seam = dot(stone, float3(.24,.64,.12));
    float fines = smoothstep(.03,.76, .22+.65*shell+.38*wetness+.2*grain-.75*slopeMask-.32*seam);
    float rock = visible*(1.-.8*fines);
    c *= 1. + rock*(.92*stone + .055*layers);
    bump += rock*.84*scan.relief(OutcropN, View.MaterialTextureBilinearWrapedSampler, uvw, dx/34., dy/34., normal);
    Rough += rock*(.05-.1*seam);
    [branch] if (footprint < .23)
    {
        float close = 1.-smoothstep(.037,.23,footprint);
        // Offset by a slow geological field, never by a texel-scale height.
        // Differentiating raw albedo across pixel quads produced square facets.
        float3 uv = (p + float3(2.12,-.75,.92)*beds) / 3.65;
        float3 grit = scan.colour(Scree, View.MaterialTextureBilinearWrapedSampler, uv, dx/3.65, dy/3.65);
        float3 small = scan.relief(ScreeN, View.MaterialTextureBilinearWrapedSampler, uv, dx/3.65, dy/3.65, normal);
        float algae = smoothstep(.20,.74,grain*.42 + scatter*.51 + .15*seam) * wetness;
        float veil = close*(.36+.56*fines);
        c *= (1.+veil*.74*grit) * lerp(float3(1.,1.,1.),float3(.59,.74,.62),close*algae);
        bump += veil*.81*small;
        // Orbital sand ripples are restricted to gently sloping submerged shelves.
        float3 direction = float3(7.73,14.51,-9.27);
        float phase = dot(p,direction) + 1.7*sin(dot(p,float3(-1.13,1.83,.64)) + 1.6*beds) + .71*grain;
        float ripple = wetness*fines*(1.-algae)*(1.-smoothstep(.022,.092,footprint));
        c *= 1.+.051*ripple*sin(phase);
        bump -= .006*ripple*cos(phase)*(direction-normal*dot(direction,normal));
        Rough += close*(.05*grit.g-.08*algae);
    }
}
Nrm = normalize(normal + bump);
Rough = clamp(Rough,.44,.96);
"""
