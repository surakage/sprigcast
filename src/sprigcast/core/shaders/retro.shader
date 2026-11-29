// Pocket Pixels: big square pixels and only a few shades of each colour. SprigCast's own.
uniform int size<string label = "Pixel size"; string widget_type = "slider"; int minimum = 1; int maximum = 64; int step = 1;> = 6;
uniform int shades<string label = "Shades"; string widget_type = "slider"; int minimum = 2; int maximum = 32; int step = 1;> = 6;
uniform bool dots<string label = "Dot pattern";> = true;

float4 mainImage(VertData v_in) : TARGET
{
    float2 block = uv_pixel_interval * (float)size;
    float2 uv = (floor(v_in.uv / block) + 0.5) * block;
    float4 c = image.Sample(textureSampler, uv);
    float2 cell = floor(v_in.uv / block);
    float nudge = dots ? (fmod(cell.x + cell.y, 2.0) - 0.5) / (float)shades : 0.0;
    float steps = (float)shades - 1.0;
    c.rgb = floor(saturate(c.rgb + nudge * c.a) * steps + 0.5) / steps;
    return c;
}
