// Color Split: red and blue pulled apart, like 3D glasses. SprigCast's own.
uniform float amount<string label = "Amount"; string widget_type = "slider"; float minimum = 0.0; float maximum = 40.0; float step = 0.5;> = 6.0;
uniform float angle<string label = "Angle"; string widget_type = "slider"; float minimum = 0.0; float maximum = 360.0; float step = 1.0;> = 0.0;
uniform float pulse<string label = "Pulse"; string widget_type = "slider"; float minimum = 0.0; float maximum = 5.0; float step = 0.1;> = 0.0;

float4 mainImage(VertData v_in) : TARGET
{
    float a = radians(angle);
    float reach = amount * (pulse > 0.0 ? 0.5 + 0.5 * sin(elapsed_time * pulse * 6.2832) : 1.0);
    float2 off = float2(cos(a), sin(a)) * uv_pixel_interval * reach;
    float4 mid = image.Sample(textureSampler, v_in.uv);
    float4 left = image.Sample(textureSampler, v_in.uv - off);
    float4 right = image.Sample(textureSampler, v_in.uv + off);
    return float4(left.r, mid.g, right.b, max(mid.a, max(left.a, right.a)));
}
