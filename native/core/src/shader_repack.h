// A planar picture repacked on the card (nv12_source.cpp).
// Baked into bytecode when the engine is built (tools/shader_bake.cpp): nothing is compiled at run time.
#pragma once

static const char REPACK_HLSL[] = R"HLSL(
cbuffer Repack : register(b0) {
    int width;    // the picture's, in pixels (even)
    int height;
    int2 from;    // the picture that came: the same, or up to twice as big each way, shrunk here
};
Texture2D<float> luma : register(t0);
Texture2D<float2> chroma : register(t1);
SamplerState soft : register(s0);

float4 vs_main(uint id : SV_VertexID) : SV_Position {
    float2 p = float2((id << 1) & 2, id & 2);  // one triangle over the whole target
    return float4(p * float2(2.0, -2.0) + float2(-1.0, 1.0), 0.0, 1.0);
}

// Along one side: output pixel x covers `ratio` (1 to 2) pixels of the picture that came, so at most three of them.
// They are read as two smooth samples: at.x between the first two, at.y the third; `share` is what each counts for.
void covered(float x, float ratio, out float2 at, out float2 share) {
    float a = x * ratio, b = a + ratio, first = floor(a);
    float one = min(b, first + 1.0) - a, two = saturate(b - first - 1.0), three = saturate(b - first - 2.0);
    share = float2(one + two, three) / ratio;
    at = float2(first + 0.5 + two / max(one + two, 0.0001), first + 2.5);
}

float4 ps_main(float4 pos : SV_Position) : SV_Target {
    int2 p = int2(pos.xy);
    if (from.x != width || from.y != height) {  // shrunk: each pixel the average of those it covers
        bool y_rows = p.y < height;
        int half_width = width / 2;
        bool second = !y_rows && p.x >= half_width;
        int2 q = y_rows ? p : int2(second ? p.x - half_width : p.x, p.y - height);
        float2 ratio = float2(from) / float2(width, height), size = y_rows ? float2(from) : float2(from / 2);
        float2 ax, ay, sx, sy;
        covered(q.x, ratio.x, ax, sx);
        covered(q.y, ratio.y, ay, sy);
        ax /= size.x;
        ay /= size.y;
        float sum = 0.0;
        for (int i = 0; i < 4; ++i) {
            float2 at = float2(i & 1 ? ax.y : ax.x, i & 2 ? ay.y : ay.x);
            float share = (i & 1 ? sx.y : sx.x) * (i & 2 ? sy.y : sy.x);
            float2 got = y_rows ? luma.SampleLevel(soft, at, 0).xx : chroma.SampleLevel(soft, at, 0);
            sum += share * (second ? got.y : got.x);
        }
        return float4(sum, 0.0, 0.0, 1.0);
    }
    if (p.y < height) return float4(luma.Load(int3(p, 0)), 0.0, 0.0, 1.0);
    int half_w = width / 2;
    int row = p.y - height;
    bool v = p.x >= half_w;
    float2 uv = chroma.Load(int3(v ? p.x - half_w : p.x, row, 0));
    return float4(v ? uv.y : uv.x, 0.0, 0.0, 1.0);
}
)HLSL";
