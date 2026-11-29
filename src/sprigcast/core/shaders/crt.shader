// Old Tube: a curved glass tube with scan lines, a soft glow and dark corners. SprigCast's own.
uniform float curve<string label = "Curve"; string widget_type = "slider"; float minimum = 0.0; float maximum = 1.0; float step = 0.01;> = 0.25;
uniform float lines<string label = "Scan lines"; string widget_type = "slider"; float minimum = 0.0; float maximum = 1.0; float step = 0.01;> = 0.35;
uniform float glow<string label = "Glow"; string widget_type = "slider"; float minimum = 0.0; float maximum = 1.0; float step = 0.01;> = 0.2;
uniform float corners<string label = "Dark corners"; string widget_type = "slider"; float minimum = 0.0; float maximum = 1.0; float step = 0.01;> = 0.4;

float2 bend(float2 uv)
{
    float2 c = uv * 2.0 - 1.0;
    float2 off = abs(c.yx) * curve * 0.35;
    c = c + c * off * off;
    return c * 0.5 + 0.5;
}

float4 mainImage(VertData v_in) : TARGET
{
    float2 uv = bend(v_in.uv);
    if (uv.x < 0.0 || uv.x > 1.0 || uv.y < 0.0 || uv.y > 1.0)
        return float4(0.0, 0.0, 0.0, 0.0);
    float4 c = image.Sample(textureSampler, uv);
    float2 px = uv_pixel_interval;
    float4 soft = image.Sample(textureSampler, uv + float2(px.x * 2.0, 0.0))
        + image.Sample(textureSampler, uv - float2(px.x * 2.0, 0.0))
        + image.Sample(textureSampler, uv + float2(0.0, px.y * 2.0))
        + image.Sample(textureSampler, uv - float2(0.0, px.y * 2.0));
    c.rgb = lerp(c.rgb, max(c.rgb, soft.rgb * 0.25), glow);
    float rows = min(uv_size.y / 3.0, 320.0);
    float line_at = sin(uv.y * rows * 3.14159);
    c.rgb = c.rgb * (1.0 - lines * 0.5 * (1.0 - line_at * line_at));
    float2 d = uv - 0.5;
    c.rgb = c.rgb * saturate(1.0 - dot(d, d) * corners * 2.0);
    return c;
}
