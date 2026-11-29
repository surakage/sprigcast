// Two Tone: the picture in just two colours, dark and light. SprigCast's own.
uniform float4 dark_color<string label = "Dark";> = {0.07, 0.10, 0.16, 1.0};
uniform float4 light_color<string label = "Light";> = {0.38, 0.86, 0.60, 1.0};
uniform float mix_amount<string label = "Amount"; string widget_type = "slider"; float minimum = 0.0; float maximum = 1.0; float step = 0.01;> = 1.0;

float4 mainImage(VertData v_in) : TARGET
{
    float4 c = image.Sample(textureSampler, v_in.uv);
    float3 plain = c.a > 0.0 ? c.rgb / c.a : c.rgb;
    float grey = dot(plain, float3(0.299, 0.587, 0.114));
    float3 toned = lerp(dark_color.rgb, light_color.rgb, grey);
    c.rgb = lerp(plain, toned, mix_amount) * c.a;
    return c;
}
