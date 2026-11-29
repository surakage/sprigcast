// Color Wheel: every colour turns round the wheel, at your speed. SprigCast's own.
uniform float speed<string label = "Speed"; string widget_type = "slider"; float minimum = 0.0; float maximum = 2.0; float step = 0.01;> = 0.2;
uniform float turn<string label = "Start"; string widget_type = "slider"; float minimum = 0.0; float maximum = 360.0; float step = 1.0;> = 0.0;

float4 mainImage(VertData v_in) : TARGET
{
    float4 c = image.Sample(textureSampler, v_in.uv);
    float a = radians(turn) + elapsed_time * speed * 6.2832;
    float3 k = float3(0.57735, 0.57735, 0.57735);
    float ca = cos(a);
    c.rgb = c.rgb * ca + cross(k, c.rgb) * sin(a) + k * dot(k, c.rgb) * (1.0 - ca);
    return c;
}
