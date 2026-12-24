// The shaders for pictures drawn on a face (face_draw.h), for Direct3D 11 and OpenGL: the same sums, line for line.
// Change one, change the other. Baked into bytecode when the engine is built (tools/shader_bake.cpp).
//   k[0] list width, height, what is drawn (1 paint, 2 parts, 3 hide the person, 4 the room's own picture,
//        5 touch-ups), opacity
//   k[1] light, the face's own brightness, tint amount, the paint is premultiplied    k[2] tint, camera premultiplied
//   k[3] the camera's yuv numbers, planar    k[4] its plane's size, swizzle, the paint's swizzle
//   k[5] camera u, v -> the person mask's: scale.xy, shift.zw    k[6] a mask pixel
//   (touch-ups: k[1].zw to k[2].xy the part of the camera its leaf shows, k[4].w the face is reshaped)
//   (touch-ups: k[5] the distance between the eyes as camera u, v, across and down; k[6] smooth, eyes, under, glow)
#pragma once

static const char FACE_HLSL[] = R"HLSL(
cbuffer Draw : register(b0) { float4 k[7]; };
Texture2D paint : register(t0);
Texture2D camera : register(t1);
Texture2D<float> person_mask : register(t2);
Texture2D room : register(t3);  // colours x how sure, how sure, and smaller and smaller copies (mipmaps)
SamplerState clamp_s : register(s0);
static const float3 LUMA = float3(0.2126, 0.7152, 0.0722);

struct VIn { float2 at : POSITION; float2 uv : TEXCOORD0; float2 cam : TEXCOORD1; float2 edge : TEXCOORD2; };
struct VOut { float4 pos : SV_Position; float2 uv : TEXCOORD0; float2 cam : TEXCOORD1; float2 edge : TEXCOORD2; };

VOut vs_main(VIn i) {
    VOut o;
    o.uv = i.uv;
    o.cam = i.cam;
    o.edge = i.edge;
    o.pos = float4(i.at.x / k[0].x * 2.0 - 1.0, 1.0 - i.at.y / k[0].y * 2.0, 0.0, 1.0);
    return o;
}

float4 in_order(float4 c, float how) {
    if (how > 2.5) return float4(c.bgr, 1.0);
    if (how > 1.5) return float4(c.rgb, 1.0);
    if (how > 0.5) return c.bgra;
    return c;
}

float3 straight(float4 c, float premultiplied) { return premultiplied > 0.5 ? c.rgb / max(c.a, 1.0 / 255.0) : c.rgb; }

float3 seen(float2 st) {
    if (k[3].w < 0.5) return saturate(straight(in_order(camera.SampleLevel(clamp_s, st, 0), k[4].z), k[2].w));
    uint w, h;
    camera.GetDimensions(w, h);
    float2 ts = float2(w, h);
    float2 lp = k[4].xy;
    float2 cp = lp * 0.5;
    float2 p = clamp(st * lp, float2(0.5, 0.5), lp - 0.5);
    float2 q = clamp(st * cp, float2(0.5, 0.5), cp - 0.5);
    float y = camera.SampleLevel(clamp_s, p / ts, 0).r;
    float u = camera.SampleLevel(clamp_s, float2(q.x, lp.y + q.y) / ts, 0).r;
    float v = camera.SampleLevel(clamp_s, float2(cp.x + q.x, lp.y + q.y) / ts, 0).r;
    if (k[3].z > 0.5) {
        u -= 128.0 / 255.0;
        v -= 128.0 / 255.0;
    } else {
        y = (y * 255.0 - 16.0) / 219.0;
        u = (u * 255.0 - 128.0) / 224.0;
        v = (v * 255.0 - 128.0) / 224.0;
    }
    float kr = k[3].x, kb = k[3].y;
    float r = y + 2.0 * (1.0 - kr) * v;
    float b = y + 2.0 * (1.0 - kb) * u;
    float g = (y - kr * r - kb * b) / (1.0 - kr - kb);
    return saturate(float3(r, g, b));
}

// How much of the person is here or within `reach` mask pixels: the mask, spread so no rim of them is left.
float near_person(float2 st, float reach) {
    float2 at = st * k[5].xy + k[5].zw;
    float most = person_mask.SampleLevel(clamp_s, at, 0);
    for (int i = 0; i < 8; i++) {
        float a = i * 0.78539816;
        most = max(most, person_mask.SampleLevel(clamp_s, at + float2(cos(a), sin(a)) * reach * k[6].xy, 0));
    }
    return most;
}

float4 ps_main(VOut i) : SV_Target {
    int draws = (int)(k[0].z + 0.5);
    float2 across = ddx(i.uv) * 0.25, down = ddy(i.uv) * 0.25;  // the map is bigger than the face: four looks
    if (draws == 1) {
        float4 c = float4(0, 0, 0, 0);
        [unroll] for (int n = 0; n < 4; n++) {
            float2 at = i.uv + across * (n % 2 == 0 ? -1.0 : 1.0) + down * (n < 2 ? -1.0 : 1.0);
            float4 one = in_order(paint.SampleLevel(clamp_s, at, 0), k[4].w);
            if (k[1].w < 0.5) one.rgb *= one.a;
            c += one * 0.25;
        }
        float3 rgb = c.rgb / max(c.a, 1.0 / 255.0);
        if (k[1].x > 0.0 && k[1].y > 0.0)  // the face's own light and shadow, against its own average: any skin
            rgb *= pow(clamp(dot(seen(i.cam), LUMA) / k[1].y, 0.55, 1.35), k[1].x);
        return float4(saturate(rgb), c.a * k[0].w);
    }
    if (draws == 2) {
        float3 c = seen(i.cam);
        float shade = k[1].y > 0.0 ? pow(clamp(dot(c, LUMA) / k[1].y, 0.6, 1.3), 0.5) : 1.0;
        c = lerp(c, saturate(k[2].rgb * shade), k[1].z * (1.0 - i.edge.y));
        return float4(c, smoothstep(0.0, 1.0, i.edge.x) * k[0].w);
    }
    if (draws == 5) {  // the camera's own face, touched up (beauty_shape: i.uv skin, eyes; i.edge under, glow)
        float skin = smoothstep(0.0, 1.0, i.uv.x), eyes = smoothstep(0.82, 1.0, i.uv.y);
        float cheek = k[1].y > 0.0 ? k[1].y : 0.45;
        float3 c = seen(i.cam);
        float inside = (any(i.cam < k[1].zw) || any(i.cam > k[2].xy)) ? 0.0 : k[0].w;  // (its leaf's own part)
        if (k[4].w > 0.5 && !any(k[6] > 0.0)) return float4(c, inside);  // reshaped only
        float2 gx = k[5].xy, gy = k[5].zw;  // one distance between the eyes, across and down
        float3 fine = (seen(i.cam + gx * 0.01) + seen(i.cam - gx * 0.01) + seen(i.cam + gy * 0.01) +
                       seen(i.cam - gy * 0.01)) * 0.25;
        float3 middle = lerp(c, fine, 0.7), sum = middle, wide = middle;
        float most = 1.0;
        [unroll] for (int n = 0; n < 28; n++) {  // evenly over a disc; unlike the middle counts less
            float a = n * 2.39996323, r = sqrt((n + 0.5) / 28.0) * 0.15;
            float3 one = seen(i.cam + (gx * cos(a) + gy * sin(a)) * r);
            float3 unlike = (one - middle) * 10.0;
            float share = exp(-r * r * 98.0 - dot(unlike, unlike) * 0.5);
            sum += one * share;
            most += share;
            wide += one;
        }
        wide /= 29.0;
        // Only where the camera is about as bright as the cheeks: a beard stays a beard.
        skin *= saturate((dot(lerp(fine, wide, 0.5), LUMA) / cheek - 0.42) / 0.22);
        float3 done = lerp(c, sum / most + (c - fine) * 0.95, 0.75 * k[6].x);  // (the finest grain goes back)
        float grey = max(dot(wide, float3(0.3333, 0.3333, 0.3333)), 0.004);
        float under = i.edge.x * k[6].z, glow = i.edge.y * k[6].w;
        done += clamp(cheek - dot(wide, LUMA), 0.0, 0.133) * 0.6 * under * wide / grey;
        done *= 1.0 + 0.14 * glow;
        float3 clear_eyes = (c - dot(c, float3(0.3333, 0.3333, 0.3333)) * 0.12) * 1.34 + 0.02;
        // (an eyelid that slipped inside the rim is as bright and as coloured as the skin round it: left as it is)
        float colour = 1.0 - min(c.r, min(c.g, c.b)) / max(max(c.r, max(c.g, c.b)), 0.004);
        float round_it = 1.0 - min(wide.r, min(wide.g, wide.b)) / max(max(wide.r, max(wide.g, wide.b)), 0.004);
        eyes *= 1.0 - smoothstep(0.7, 0.95, colour / max(round_it, 0.004)) *
                          smoothstep(0.45, 0.75, dot(c, LUMA) / max(dot(wide, LUMA), 0.004));
        float on_skin = skin * saturate(k[6].x * 8.0 + (under + glow) * 4.0), on_eyes = eyes * k[6].y;
        float shown = max(on_skin, on_eyes);
        if (k[4].w > 0.5) {  // reshaped: the whole face is drawn
            done = lerp(c, done, on_skin);
            shown = 1.0;
        }
        return float4(saturate(lerp(done, clear_eyes, on_eyes)), shown * inside);
    }
    float person = near_person(i.cam, draws == 4 ? 6.0 : 2.5);
    // (all or nothing: a faint share would round its colour away and keep its alpha, dark specks)
    if (draws == 4) return float4(seen(i.cam), person < 0.1 ? 0.2 : 0.0);
    // The room as it was seen; what never was is filled in from round it, by smaller and smaller copies.
    float4 behind = room.SampleLevel(clamp_s, i.cam, 0);
    [unroll] for (int level = 1; level < 10; level++)
        behind += room.SampleLevel(clamp_s, i.cam, level) * (1.0 - behind.a);
    return float4(saturate(straight(behind, 1.0)), smoothstep(0.1, 0.45, person) * k[0].w * saturate(behind.a * 50.0));
}
)HLSL";

static const char FACE_GLSL_VERTEX[] = R"GLSL(#version 330
uniform vec4 k[7];
layout(location = 0) in vec4 in_a;
layout(location = 1) in vec4 in_b;
out vec2 v_uv;
out vec2 v_cam;
out vec2 v_edge;
void main() {
    v_uv = in_a.zw;
    v_cam = in_b.xy;
    v_edge = in_b.zw;
    gl_Position = vec4(in_a.x / k[0].x * 2.0 - 1.0, in_a.y / k[0].y * 2.0 - 1.0, 0.0, 1.0);
}
)GLSL";

static const char FACE_GLSL_FRAGMENT[] = R"GLSL(#version 330
uniform vec4 k[7];
uniform sampler2D paint;
uniform sampler2D camera;
uniform sampler2D person_mask;
uniform sampler2D room;
in vec2 v_uv;
in vec2 v_cam;
in vec2 v_edge;
out vec4 color;
const vec3 LUMA = vec3(0.2126, 0.7152, 0.0722);

vec3 straight(vec4 c, float premultiplied) { return premultiplied > 0.5 ? c.rgb / max(c.a, 1.0 / 255.0) : c.rgb; }

// (textures are read in the right order here: gl_compositor.cpp set_swizzle)
vec3 seen(vec2 st) {
    st = clamp(st, vec2(0.0), vec2(1.0));
    if (k[3].w < 0.5) return clamp(straight(textureLod(camera, st, 0.0), k[2].w), 0.0, 1.0);
    vec2 ts = vec2(textureSize(camera, 0));
    vec2 lp = k[4].xy;
    vec2 cp = lp * 0.5;
    vec2 p = clamp(st * lp, vec2(0.5), lp - 0.5);
    vec2 q = clamp(st * cp, vec2(0.5), cp - 0.5);
    float y = textureLod(camera, p / ts, 0.0).r;
    float u = textureLod(camera, vec2(q.x, lp.y + q.y) / ts, 0.0).r;
    float v = textureLod(camera, vec2(cp.x + q.x, lp.y + q.y) / ts, 0.0).r;
    if (k[3].z > 0.5) {
        u -= 128.0 / 255.0;
        v -= 128.0 / 255.0;
    } else {
        y = (y * 255.0 - 16.0) / 219.0;
        u = (u * 255.0 - 128.0) / 224.0;
        v = (v * 255.0 - 128.0) / 224.0;
    }
    float kr = k[3].x, kb = k[3].y;
    float r = y + 2.0 * (1.0 - kr) * v;
    float b = y + 2.0 * (1.0 - kb) * u;
    float g = (y - kr * r - kb * b) / (1.0 - kr - kb);
    return clamp(vec3(r, g, b), 0.0, 1.0);
}

float near_person(vec2 st, float reach) {
    vec2 at = st * k[5].xy + k[5].zw;
    float most = textureLod(person_mask, at, 0.0).r;
    for (int i = 0; i < 8; i++) {
        float a = float(i) * 0.78539816;
        most = max(most, textureLod(person_mask, at + vec2(cos(a), sin(a)) * reach * k[6].xy, 0.0).r);
    }
    return most;
}

void main() {
    int draws = int(k[0].z + 0.5);
    if (draws == 1) {
        vec2 across = dFdx(v_uv) * 0.25, down = dFdy(v_uv) * 0.25;
        vec4 c = vec4(0.0);
        for (int n = 0; n < 4; n++) {
            vec2 at = v_uv + across * (n % 2 == 0 ? -1.0 : 1.0) + down * (n < 2 ? -1.0 : 1.0);
            vec4 one = textureLod(paint, clamp(at, vec2(0.0), vec2(1.0)), 0.0);
            if (k[1].w < 0.5) one.rgb *= one.a;
            c += one * 0.25;
        }
        vec3 rgb = c.rgb / max(c.a, 1.0 / 255.0);
        if (k[1].x > 0.0 && k[1].y > 0.0)
            rgb *= pow(clamp(dot(seen(v_cam), LUMA) / k[1].y, 0.55, 1.35), k[1].x);
        color = vec4(clamp(rgb, 0.0, 1.0), c.a * k[0].w);
        return;
    }
    if (draws == 2) {
        vec3 c = seen(v_cam);
        float shade = k[1].y > 0.0 ? pow(clamp(dot(c, LUMA) / k[1].y, 0.6, 1.3), 0.5) : 1.0;
        c = mix(c, clamp(k[2].rgb * shade, 0.0, 1.0), k[1].z * (1.0 - v_edge.y));
        color = vec4(c, smoothstep(0.0, 1.0, v_edge.x) * k[0].w);
        return;
    }
    if (draws == 5) {  // the camera's own face, touched up (beauty_shape: v_uv skin, eyes; v_edge under, glow)
        float skin = smoothstep(0.0, 1.0, v_uv.x), eyes = smoothstep(0.82, 1.0, v_uv.y);
        float cheek = k[1].y > 0.0 ? k[1].y : 0.45;
        vec3 c = seen(v_cam);
        float inside = (any(lessThan(v_cam, k[1].zw)) || any(greaterThan(v_cam, k[2].xy))) ? 0.0 : k[0].w;
        if (k[4].w > 0.5 && !any(greaterThan(k[6], vec4(0.0)))) {  // reshaped only
            color = vec4(c, inside);
            return;
        }
        vec2 gx = k[5].xy, gy = k[5].zw;  // one distance between the eyes, across and down
        vec3 fine = (seen(v_cam + gx * 0.01) + seen(v_cam - gx * 0.01) + seen(v_cam + gy * 0.01) +
                       seen(v_cam - gy * 0.01)) * 0.25;
        vec3 middle = mix(c, fine, 0.7), sum = middle, wide = middle;
        float most = 1.0;
        for (int n = 0; n < 28; n++) {  // evenly over a disc; unlike the middle counts less
            float a = float(n) * 2.39996323, r = sqrt((float(n) + 0.5) / 28.0) * 0.15;
            vec3 one = seen(v_cam + (gx * cos(a) + gy * sin(a)) * r);
            vec3 unlike = (one - middle) * 10.0;
            float share = exp(-r * r * 98.0 - dot(unlike, unlike) * 0.5);
            sum += one * share;
            most += share;
            wide += one;
        }
        wide /= 29.0;
        // Only where the camera is about as bright as the cheeks: a beard stays a beard.
        skin *= clamp((dot(mix(fine, wide, 0.5), LUMA) / cheek - 0.42) / 0.22, 0.0, 1.0);
        vec3 done = mix(c, sum / most + (c - fine) * 0.95, 0.75 * k[6].x);  // (the finest grain goes back)
        float grey = max(dot(wide, vec3(0.3333)), 0.004);
        float under = v_edge.x * k[6].z, glow = v_edge.y * k[6].w;
        done += clamp(cheek - dot(wide, LUMA), 0.0, 0.133) * 0.6 * under * wide / grey;
        done *= 1.0 + 0.14 * glow;
        vec3 clear_eyes = (c - dot(c, vec3(0.3333)) * 0.12) * 1.34 + 0.02;
        // (an eyelid that slipped inside the rim is as bright and as coloured as the skin round it: left as it is)
        float colour = 1.0 - min(c.r, min(c.g, c.b)) / max(max(c.r, max(c.g, c.b)), 0.004);
        float round_it = 1.0 - min(wide.r, min(wide.g, wide.b)) / max(max(wide.r, max(wide.g, wide.b)), 0.004);
        eyes *= 1.0 - smoothstep(0.7, 0.95, colour / max(round_it, 0.004)) *
                          smoothstep(0.45, 0.75, dot(c, LUMA) / max(dot(wide, LUMA), 0.004));
        float on_skin = skin * clamp(k[6].x * 8.0 + (under + glow) * 4.0, 0.0, 1.0), on_eyes = eyes * k[6].y;
        float shown = max(on_skin, on_eyes);
        if (k[4].w > 0.5) {  // reshaped: the whole face is drawn
            done = mix(c, done, on_skin);
            shown = 1.0;
        }
        color = vec4(clamp(mix(done, clear_eyes, on_eyes), 0.0, 1.0), shown * inside);
        return;
    }
    float person = near_person(v_cam, draws == 4 ? 6.0 : 2.5);
    if (draws == 4) {
        color = vec4(seen(v_cam), person < 0.1 ? 0.2 : 0.0);
        return;
    }
    vec2 at = clamp(v_cam, vec2(0.0), vec2(1.0));
    vec4 behind = textureLod(room, at, 0.0);
    for (int level = 1; level < 10; level++)
        behind += textureLod(room, at, float(level)) * (1.0 - behind.a);
    color = vec4(clamp(straight(behind, 1.0), 0.0, 1.0),
                 smoothstep(0.1, 0.45, person) * k[0].w * clamp(behind.a * 50.0, 0.0, 1.0));
}
)GLSL";
