// Worn Tape: colour bleeding sideways, a wobble, a rolling band of noise. SprigCast's own.
uniform float bleed<string label = "Color bleed"; string widget_type = "slider"; float minimum = 0.0; float maximum = 1.0; float step = 0.01;> = 0.4;
uniform float wobble<string label = "Wobble"; string widget_type = "slider"; float minimum = 0.0; float maximum = 1.0; float step = 0.01;> = 0.3;
uniform float noise<string label = "Noise"; string widget_type = "slider"; float minimum = 0.0; float maximum = 1.0; float step = 0.01;> = 0.25;

float grain(float2 p)
{
    return frac(sin(dot(p, float2(12.9898, 78.233))) * 43758.5453);
}

float4 mainImage(VertData v_in) : TARGET
{
    float2 uv = v_in.uv;
    float t = elapsed_time;
    uv.x += sin(uv.y * 40.0 + t * 6.0) * 0.0015 * wobble;
    float band = frac(uv.y - t * 0.12);
    uv.x += (band < 0.04 ? (grain(float2(t, uv.y)) - 0.5) * 0.02 * wobble : 0.0);
    float shift = bleed * 0.006;
    float4 mid = image.Sample(textureSampler, uv);
    float r = image.Sample(textureSampler, uv + float2(shift, 0.0)).r;
    float b = image.Sample(textureSampler, uv - float2(shift, 0.0)).b;
    float3 c = float3(r, mid.g, b);
    float n = grain(uv * uv_size + fmod(t, 10.0) * 60.0) - 0.5;
    c += n * noise * 0.25 * mid.a;
    c = lerp(c, float3(dot(c, float3(0.299, 0.587, 0.114)), dot(c, float3(0.299, 0.587, 0.114)), dot(c, float3(0.299, 0.587, 0.114))), 0.15);
    return float4(c, mid.a);
}
