// The OpenGL shaders (macOS, Linux): a bloom's items, transitions and NV12. shader_compositor.h, shader_transition.h and
// nv12.cpp have the same ones in HLSL for Windows: change one, change the other (tests/test_native_compositor.py
// compares both with tests/native_golden).
#pragma once

static const char GLSL_VERTEX_SHADER[] = R"GLSL(
#version 330
uniform vec2 canvas_size;
uniform vec4 corner_w = vec4(1.0);  // how far each corner sits (the Tilt plugin): 1 = flat on the canvas
in vec2 in_pos;      // canvas pixels, origin top-left
in vec2 in_uv;
out vec2 uv;
out vec2 local;      // 0..1 across the drawn quad (the corners come top-left, top-right, bottom-left, bottom-right)
void main() {
    local = vec2(float(gl_VertexID & 1), float(gl_VertexID >> 1));
    // Map canvas pixels to clip space so that canvas row 0 lands in framebuffer row 0.
    // A plain fbo.read() then returns rows top to bottom, with no flip needed.
    vec2 ndc = in_pos / canvas_size * 2.0 - 1.0;
    float w = corner_w[gl_VertexID];  // the card then keeps the picture straight across a lean
    gl_Position = vec4(ndc * w, 0.0, w);
    uv = in_uv;
}
)GLSL";

static const char GLSL_FRAGMENT_SHADER[] = R"GLSL(
#version 330
uniform sampler2D tex;
uniform int planar;         // 0: RGBA texture; 1: I420 planes packed in one 1-channel texture; 2: I420 + alpha
uniform vec2 plane_size;    // planar: the picture's size (the Y plane), in pixels
uniform vec3 yuv;           // planar: Kr, Kb of the colour matrix, 1.0 for full range
uniform float opacity;
uniform bool premul;        // a part's texture: colors are multiplied by alpha already
uniform vec2 scroll;        // uv offset (already multiplied by time)
uniform bool wrap;
uniform bool fine;          // drawn bigger than its picture: read through a sharper curve (fine_at)
uniform float sharpen;
uniform int key_mode;       // 0 none, 1 chroma, 2 luma
uniform vec3 key_color;
uniform float similarity;
uniform float smoothness;
uniform float spill;
uniform vec3 luma_key;      // min, max, smoothness
uniform float gamma;
uniform float contrast;
uniform float brightness;
uniform float saturation;
uniform float hue;
uniform float fx_opacity;
uniform vec3 tint;
uniform sampler3D lut;      // colour look, x = red
uniform bool use_lut;
uniform float lut_amount;
uniform float lut_size;
uniform int shape;          // 0 none, 1 rounded, 2 circle, 3 hexagon, 4 leaf, 5 heart, 6 star, 7 image
uniform vec2 quad_size;     // the quad's size on the canvas, in pixels
uniform float roundness;
uniform bool stretch;
uniform float feather;
uniform float border;
uniform vec3 border_color;
uniform sampler2D mask;
uniform bool mask_luma;     // the shape picture has no transparency: white keeps, black cuts
uniform float blur;         // source pixels; 0 = off
uniform float pixelate;     // source pixels per block; 0 = off
uniform int blur_kind;      // 0 an even blur, 1 a smear along blur_angle, 2 frosted glass
uniform float blur_angle;   // radians, counterclockwise from pointing right
uniform vec4 blur_area;     // where blur or pixelate works: center xy, half size zw (shares of the picture)
uniform vec2 blur_edge;     // x: 0 everywhere, 1 a box, 2 round, negative = everywhere but there; y: soft edge
uniform int sil;            // drawing a halo behind the source: 0 no, 1 soft (shadow, glow), 2 hard (stroke)
uniform vec4 sil_map;       // halo quad local -> the source's own local: xy scale, zw offset
uniform vec4 uv_rect;       // the source's uv at its top-left (xy) and bottom-right (zw) corners
uniform vec2 sil_radius;    // in the source's local units
uniform vec4 sil_color;     // rgb, alpha
uniform float sil_boost;
uniform float sil_px;       // the halo's size in canvas pixels
uniform float blackout;     // 0 .. 1 toward black, keeping the outline
uniform float veil_level;   // what blackout covers it with: 0 black (Hide It) .. 1 white (a flash)
// The Backdrop filter, set by gl_compositor.cpp.
uniform int bg_mode;             // 0 off, 1 the room taken out, 2 blurred, 3 a picture
uniform sampler2D person_mask;   // 1 = the person
uniform sampler2D backdrop;      // the blurred room, or the picture
uniform bool has_backdrop;
uniform vec4 seg_map;            // the picture's uv into person_mask's (and the blurred room's): scale xy, offset zw
uniform vec4 back_map;           // the quad's local into the picture's uv
uniform float bg_edge;           // 0 sharp .. 1 soft
uniform float bg_cut;            // where the mask is cut
uniform float bg_gamma;          // the person's own light
uniform float bg_light;
uniform float bg_room_light;     // what shows behind them
in vec2 uv;
in vec2 local;
out vec4 color;

const vec3 LUMA = vec3(0.2126, 0.7152, 0.0722);

vec2 cbcr(vec3 rgb) {
    return vec2(dot(rgb, vec3(-0.1146, -0.3854, 0.5)), dot(rgb, vec3(0.5, -0.4542, -0.0458)));
}

vec3 rotate_hue(vec3 c, float a) {
    // Rodrigues rotation around the grey axis.
    vec3 k = vec3(0.57735);
    float cs = cos(a);
    return c * cs + cross(k, c) * sin(a) + k * dot(k, c) * (1.0 - cs);
}

float dot2(vec2 v) { return dot(v, v); }

// Signed distances (negative inside), after Inigo Quilez. y points down here, so some shapes flip it.
float sd_box(vec2 p, vec2 b, float r) {
    vec2 q = abs(p) - b + r;
    return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
}

float sd_hexagon(vec2 p, float r) {
    const vec3 k = vec3(-0.866025404, 0.5, 0.577350269);
    p = abs(p.yx);
    p -= 2.0 * min(dot(k.xy, p), 0.0) * k.xy;
    p -= vec2(clamp(p.x, -k.z * r, k.z * r), r);
    return length(p) * sign(p.y);
}

float sd_vesica(vec2 p, float r, float d) {
    p = abs(p);
    float b = sqrt(r * r - d * d);
    return ((p.y - b) * d > p.x * b) ? length(p - vec2(0.0, b)) : length(p - vec2(-d, 0.0)) - r;
}

float sd_heart(vec2 p) {
    p.x = abs(p.x);
    if (p.y + p.x > 1.0) return sqrt(dot2(p - vec2(0.25, 0.75))) - sqrt(2.0) / 4.0;
    return sqrt(min(dot2(p - vec2(0.0, 1.0)), dot2(p - 0.5 * max(p.x + p.y, 0.0)))) * sign(p.x - p.y);
}

float sd_star(vec2 p, float r, float rf) {
    const vec2 k1 = vec2(0.809016994375, -0.587785252292);
    const vec2 k2 = vec2(-k1.x, k1.y);
    p.x = abs(p.x);
    p -= 2.0 * max(dot(k1, p), 0.0) * k1;
    p -= 2.0 * max(dot(k2, p), 0.0) * k2;
    p.x = abs(p.x);
    p.y -= r;
    vec2 ba = rf * vec2(-k1.y, k1.x) - vec2(0.0, 1.0);
    float h = clamp(dot(p, ba) / dot(ba, ba), 0.0, r);
    return length(p - ba * h) * sign(p.y * ba.x - p.x * ba.y);
}

float sd_octagon(vec2 p, float r) {
    const vec3 k = vec3(-0.9238795325, 0.3826834323, 0.4142135623);
    p = abs(p);
    p -= 2.0 * min(dot(vec2(k.x, k.y), p), 0.0) * vec2(k.x, k.y);
    p -= 2.0 * min(dot(vec2(-k.x, k.y), p), 0.0) * vec2(-k.x, k.y);
    p -= vec2(clamp(p.x, -k.z * r, k.z * r), r);
    return length(p) * sign(p.y);
}

float sd_pentagon(vec2 p, float r) {
    const vec3 k = vec3(0.809016994, 0.587785252, 0.726542528);
    p.x = abs(p.x);
    p -= 2.0 * min(dot(vec2(-k.x, k.y), p), 0.0) * vec2(-k.x, k.y);
    p -= 2.0 * min(dot(vec2(k.x, k.y), p), 0.0) * vec2(k.x, k.y);
    p -= vec2(clamp(p.x, -r * k.z, r * k.z), r);
    return length(p) * sign(p.y);
}

float sd_triangle(vec2 p, float r) {
    const float k = 1.7320508;
    p.x = abs(p.x) - r;
    p.y = p.y + r / k;
    if (p.x + k * p.y > 0.0) p = vec2(p.x - k * p.y, -k * p.x - p.y) / 2.0;
    p.x -= clamp(p.x, -2.0 * r, 0.0);
    return -length(p) * sign(p.y);
}


// Distance in canvas pixels from the shape's edge.
float shape_distance(vec2 local) {
    vec2 size = max(quad_size, vec2(1.0));
    float side = min(size.x, size.y);
    if (shape == 1) {
        return sd_box((local - 0.5) * size, size * 0.5, roundness * side);
    }
    // The other shapes sit in the middle at the short side's size, or stretch to fill.
    vec2 p = stretch ? (local - 0.5) * side : (local - 0.5) * size;
    float r = side * 0.5;
    float d;
    if (shape == 2) {
        d = length(p) - r;
    } else if (shape == 3) {
        d = sd_hexagon(p, r * 0.866);
    } else if (shape == 4) {
        vec2 q = vec2(p.x + p.y, p.y - p.x) * 0.70710678;   // turned 45 degrees, tip to the top right
        d = sd_vesica(q, r * 1.65, r * 1.0);
    } else if (shape == 5) {
        float s = r * 1.62;
        d = sd_heart(vec2(p.x, -p.y) / s + vec2(0.0, 0.53)) * s;
    } else if (shape == 6) {
        d = sd_star(vec2(p.x, -p.y + r * 0.1), r, 0.45);
    } else if (shape == 8) {   // diamond
        d = (abs(p.x) + abs(p.y) - r) * 0.70710678;
    } else if (shape == 9) {   // octagon
        d = sd_octagon(p, r * 0.92);
    } else if (shape == 10) {  // pentagon, a point at the top
        d = sd_pentagon(vec2(p.x, p.y - r * 0.1), r * 0.8);
    } else if (shape == 11) {  // triangle, a point at the top
        d = sd_triangle(vec2(p.x, -p.y + r * 0.245), r * 0.85);
    } else if (shape == 12) {  // arch: a round top on a straight-sided bottom
        vec2 q = vec2(p.x, -p.y);
        float top = length(q - vec2(0.0, r * 0.15)) - r * 0.75;
        vec2 b = abs(q - vec2(0.0, -r * 0.3)) - vec2(r * 0.75, r * 0.45);
        d = min(top, length(max(b, 0.0)) + min(max(b.x, b.y), 0.0));
    } else if (shape == 13) {  // flower: five round petals, one at the top
        float a = atan(p.y, p.x);
        d = (length(p) - r * (0.8 + 0.17 * cos(5.0 * a + 7.853982))) * 0.75;
    } else {                   // squircle
        vec2 q = abs(p) / r;
        d = (pow(pow(q.x, 4.0) + pow(q.y, 4.0), 0.25) - 0.98) * r;
    }
    if (stretch) {
        d *= min(size.x, size.y) / side;   // a rough pixel scale, enough for edges and borders
    }
    return d;
}

// The texture at a spot (in its own pixels) through a Catmull-Rom curve: a picture made bigger keeps its edges, where
// the plain smooth reading softens them. Five smooth samples stand for the sixteen pixels around (its corners count
// for next to nothing). `most`: the picture's own size, which no sample leaves.
vec4 fine_at(vec2 at, vec2 most) {
    vec2 ts = vec2(textureSize(tex, 0));
    vec2 mid = floor(at - 0.5) + 0.5;
    vec2 f = at - mid;
    vec2 w0 = f * (-0.5 + f * (1.0 - 0.5 * f));
    vec2 w1 = 1.0 + f * f * (-2.5 + 1.5 * f);
    vec2 w2 = f * (0.5 + f * (2.0 - 1.5 * f));
    vec2 w3 = f * f * (-0.5 + 0.5 * f);
    vec2 w12 = w1 + w2;
    vec2 a = clamp(mid - 1.0, vec2(0.5), most - 0.5) / ts;
    vec2 b = clamp(mid + w2 / w12, vec2(0.5), most - 0.5) / ts;
    vec2 d = clamp(mid + 2.0, vec2(0.5), most - 0.5) / ts;
    vec4 c = textureLod(tex, b, 0.0) * (w12.x * w12.y)
           + textureLod(tex, vec2(b.x, a.y), 0.0) * (w12.x * w0.y)
           + textureLod(tex, vec2(b.x, d.y), 0.0) * (w12.x * w3.y)
           + textureLod(tex, vec2(a.x, b.y), 0.0) * (w0.x * w12.y)
           + textureLod(tex, vec2(d.x, b.y), 0.0) * (w3.x * w12.y);
    return c / (w12.x * w12.y + w12.x * (w0.y + w3.y) + w12.y * (w0.x + w3.x));
}

// A source's colour at st. Video files keep their decoded YUV planes (40% of the RGBA size, no CPU
// conversion) packed in one texture: Y rows, then rows of U | V side by side, then the alpha rows.
vec4 pick(vec2 st, bool sharp) {
    if (planar == 0) {
        if (!sharp) return texture(tex, st);
        vec4 c = clamp(fine_at(st * vec2(textureSize(tex, 0)), vec2(textureSize(tex, 0))), 0.0, 1.0);
        return premul ? vec4(min(c.rgb, c.a), c.a) : c;
    }
    vec2 ts = vec2(textureSize(tex, 0));
    vec2 lp = plane_size;
    vec2 cp = lp * 0.5;
    vec2 p = clamp(st * lp, vec2(0.5), lp - 0.5);   // texel centres stay inside their own plane
    vec2 q = clamp(st * cp, vec2(0.5), cp - 0.5);
    float y = sharp ? clamp(fine_at(p, lp).r, 0.0, 1.0) : texture(tex, p / ts).r;
    float u = texture(tex, vec2(q.x, lp.y + q.y) / ts).r;
    float v = texture(tex, vec2(cp.x + q.x, lp.y + q.y) / ts).r;
    float a = planar == 2 ? texture(tex, vec2(p.x, lp.y + cp.y + p.y) / ts).r : 1.0;
    if (yuv.z > 0.5) {
        u -= 128.0 / 255.0;
        v -= 128.0 / 255.0;
    } else {
        y = (y * 255.0 - 16.0) / 219.0;
        u = (u * 255.0 - 128.0) / 224.0;
        v = (v * 255.0 - 128.0) / 224.0;
    }
    float kr = yuv.x, kb = yuv.y;
    float r = y + 2.0 * (1.0 - kr) * v;
    float b = y + 2.0 * (1.0 - kb) * u;
    float g = (y - kr * r - kb * b) / (1.0 - kr - kb);
    return vec4(clamp(vec3(r, g, b), 0.0, 1.0), a);
}

vec4 src(vec2 st) { return pick(st, false); }

const float TAU = 6.28318531;

// The source's colour averaged over a disc (centre + two rings of 12), in src()'s own convention.
vec4 blurred(vec2 st, vec2 r) {
    vec4 acc = vec4(0.0);
    float total = 0.0;
    if (blur_kind == 1) {  // motion: the same 25 looks, in a line
        vec2 along = vec2(cos(blur_angle), -sin(blur_angle)) * r;
        for (int i = 0; i < 25; i++) {
            vec4 c = src(clamp(st + along * (float(i) / 12.0 - 1.0), vec2(0.0), vec2(1.0)));
            acc += premul ? c : vec4(c.rgb * c.a, c.a);
        }
        acc /= 25.0;
        return premul ? acc : vec4(acc.rgb / max(acc.a, 0.0001), acc.a);
    }
    for (int ring = 0; ring <= 2; ring++) {
        int n = ring == 0 ? 1 : 12;
        float w = ring == 0 ? 1.0 : (ring == 1 ? 0.8 : 0.45);
        for (int i = 0; i < n; i++) {
            float a = (float(i) + 0.5 * float(ring)) * TAU / 12.0;
            vec4 c = src(clamp(st + vec2(cos(a), sin(a)) * r * (float(ring) / 2.0), vec2(0.0), vec2(1.0)));
            acc += (premul ? c : vec4(c.rgb * c.a, c.a)) * w;
            total += w;
        }
    }
    acc /= total;
    return premul ? acc : vec4(acc.rgb / max(acc.a, 0.0001), acc.a);
}

// How much of the picture at `st` is the person (the Backdrop filter), the mask's edge softened to taste.
float person(vec2 st) {
    float m = textureLod(person_mask, st * seg_map.xy + seg_map.zw, 0.0).r;
    float e = mix(0.04, 0.4, bg_edge);
    return smoothstep(bg_cut - e, bg_cut + e, m);
}

// How much a key leaves of a colour (1 = keep).
float key_keep(vec3 rgb) {
    if (key_mode == 1) {
        return pow(clamp((distance(cbcr(rgb), cbcr(key_color)) - similarity) / smoothness, 0.0, 1.0), 1.5);
    } else if (key_mode == 2) {
        float l = dot(rgb, LUMA);
        float s = max(luma_key.z, 0.0001);
        return smoothstep(luma_key.x - s, luma_key.x, l) * (1.0 - smoothstep(luma_key.y, luma_key.y + s, l));
    } else if (key_mode == 3) {
        return clamp((distance(rgb, key_color) - similarity) / smoothness, 0.0, 1.0);
    }
    return 1.0;
}

// The source's coverage at its own local point: its transparency, key and shape.
float body(vec2 l) {
    if (l.x < 0.0 || l.y < 0.0 || l.x > 1.0 || l.y > 1.0) {
        return 0.0;
    }
    vec2 at = mix(uv_rect.xy, uv_rect.zw, l);
    vec4 c = src(at);
    float a = c.a;
    if (bg_mode == 1) {
        a *= person(at);
    }
    if (key_mode > 0) {
        a *= key_keep(premul && c.a > 0.0 ? c.rgb / c.a : c.rgb);
    }
    if (shape == 7) {
        vec4 m = texture(mask, l);
        a *= mask_luma ? dot(m.rgb, LUMA) : m.a;
    } else if (shape > 0) {
        a *= 1.0 - smoothstep(-feather - 0.75, 0.75, shape_distance(l));
    }
    return a;
}

float hash(vec2 p) {
    return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453);
}

// A whole number from a canvas pixel, the same on every graphics card (frosted glass's grain).
uint grain(vec2 p) {
    uint h = uint(p.x) * 1664525u + uint(p.y) * 1013904223u + 374761393u;
    h ^= h >> 15; h *= 2246822519u;
    h ^= h >> 13; h *= 3266489917u;
    return h ^ (h >> 16);
}

// How much of blur or pixelate this spot of the picture gets (1 = all of it).
float blur_share(vec2 st) {
    if (blur_edge.x == 0.0) {
        return 1.0;
    }
    vec2 d = abs(st - blur_area.xy) / max(blur_area.zw, vec2(0.0001));
    float out_by = abs(blur_edge.x) > 1.5 ? length(d) : max(d.x, d.y);
    float inside = 1.0 - smoothstep(1.0 - max(blur_edge.y, 0.0001), 1.0, out_by);
    return blur_edge.x < 0.0 ? 1.0 - inside : inside;
}

vec4 halo() {
    vec2 l = local * sil_map.xy + sil_map.zw;
    float a;
    if (shape >= 1 && shape != 7) {   // drawn shapes (7 is a picture)
        // A drawn shape: exact and smooth from its distance, at any size, for the cost of one sample.
        float d = shape_distance(l);
        float r = max(sil_px, 0.75);
        a = sil == 1 ? clamp((1.0 - smoothstep(-r, r, d)) * sil_boost, 0.0, 1.0)
                     : 1.0 - smoothstep(r - 0.75, r + 0.75, d);
    } else if (sil == 1) {
        // Transparent pictures: average the outline around, turned a little per pixel so no rings show.
        float turn = hash(gl_FragCoord.xy) * TAU;
        a = body(l);
        float total = 1.0;
        for (int ring = 1; ring <= 3; ring++) {
            float w = 1.0 - 0.25 * float(ring);
            for (int i = 0; i < 12; i++) {
                float t = turn + (float(i) + 0.33 * float(ring)) * TAU / 12.0;
                a += body(l + vec2(cos(t), sin(t)) * sil_radius * (float(ring) / 3.0)) * w;
                total += w;
            }
        }
        a = min(1.0, a / total * sil_boost);
    } else {
        a = body(l);
        for (int ring = 1; ring <= 2; ring++) {
            for (int i = 0; i < 16; i++) {
                float t = (float(i) + 0.5 * float(ring)) * TAU / 16.0;
                a = max(a, body(l + vec2(cos(t), sin(t)) * sil_radius * (float(ring) / 2.0)));
            }
        }
    }
    return vec4(sil_color.rgb, a * sil_color.a * fx_opacity * opacity);
}

void main() {
    if (sil > 0) {
        color = halo();
        return;
    }
    vec2 st = wrap ? fract(uv + scroll) : uv;
    vec2 tpx = 1.0 / (planar > 0 ? plane_size : vec2(textureSize(tex, 0)));
    vec2 plain_st = st;
    float share = blur > 0.0 || pixelate > 0.0 ? blur_share(st) : 0.0;
    if (pixelate > 0.0 && share > 0.0) {
        vec2 cell = tpx * pixelate;
        st = clamp((floor(st / cell) + 0.5) * cell, tpx * 0.5, 1.0 - tpx * 0.5);   // never wraps round the edge
    }
    vec4 c;
    if (blur > 0.0 && share > 0.0) {
        vec2 r = tpx * blur;
        if (blur_kind == 2) {  // frosted glass: each canvas pixel looks a little way off, its own way
            uint h = grain(gl_FragCoord.xy);
            float turn = float(h & 0xFFFFu) / 65535.0 * TAU;
            vec2 off = vec2(cos(turn), sin(turn)) * sqrt(float(h >> 16) / 65535.0);
            c = blurred(clamp(st + off * r, vec2(0.0), vec2(1.0)), r * 0.35);
        } else {
            c = blurred(st, r);
        }
    } else {
        c = pick(st, fine && !wrap);
    }
    if (share > 0.0 && share < 1.0) {  // the area's soft edge: part plain, part blurred
        vec4 plain = src(plain_st);
        if (premul) {
            c = mix(plain, c, share);
        } else {
            float a = mix(plain.a, c.a, share);
            c = vec4(mix(plain.rgb * plain.a, c.rgb * c.a, share) / max(a, 0.0001), a);
        }
    }
    if (premul && c.a > 0.0) {
        c.rgb /= c.a;
    }
    if (bg_mode > 0) {  // the Backdrop filter: the person stays, the room goes, blurs or becomes a picture
        float m = person(st);
        c.rgb = clamp(pow(max(c.rgb, 0.0), vec3(bg_gamma)) + bg_light, 0.0, 1.0);
        if (bg_mode == 1 || !has_backdrop) {
            c.a *= m;
        } else {
            vec2 bt = bg_mode == 2 ? st * seg_map.xy + seg_map.zw : local * back_map.xy + back_map.zw;
            vec4 b = textureLod(backdrop, bt, 0.0);
            b.rgb = clamp(b.rgb + bg_room_light, 0.0, 1.0);
            c = mix(b, c, m);
        }
    }
    if (sharpen > 0.0) {
        vec2 px = tpx;
        vec3 around = src(st + vec2(px.x, 0.0)).rgb + src(st - vec2(px.x, 0.0)).rgb
                    + src(st + vec2(0.0, px.y)).rgb + src(st - vec2(0.0, px.y)).rgb;
        c.rgb = clamp(c.rgb + (4.0 * c.rgb - around) * sharpen, 0.0, 1.0);
    }
    if (key_mode == 1) {
        float base = distance(cbcr(c.rgb), cbcr(key_color)) - similarity;
        c.a *= key_keep(c.rgb);
        float keep = pow(clamp(base / spill, 0.0, 1.0), 1.5);
        c.rgb = mix(vec3(dot(c.rgb, LUMA)), c.rgb, keep);
    } else if (key_mode > 1) {
        c.a *= key_keep(c.rgb);
    }
    c.rgb = pow(max(c.rgb, 0.0), vec3(gamma));
    c.rgb = (c.rgb - 0.5) * contrast + 0.5 + brightness;
    c.rgb = mix(vec3(dot(c.rgb, LUMA)), c.rgb, saturation);
    if (hue != 0.0) {
        c.rgb = rotate_hue(c.rgb, hue);
    }
    c.rgb = clamp(c.rgb * tint, 0.0, 1.0);
    if (use_lut) {
        vec3 at = c.rgb * ((lut_size - 1.0) / lut_size) + 0.5 / lut_size;   // sample texel centres
        c.rgb = mix(c.rgb, texture(lut, at).rgb, lut_amount);
    }
    if (shape == 7) {
        vec4 m = texture(mask, local);
        c.a *= mask_luma ? dot(m.rgb, LUMA) : m.a;
    } else if (shape > 0) {
        float d = shape_distance(local);
        const float aa = 0.75;
        if (border > 0.0) {
            float ring = smoothstep(-border - aa, -border + aa, d);   // 1 within `border` pixels of the edge
            c.rgb = mix(c.rgb, border_color, ring);
            c.a = mix(c.a, 1.0, ring);
        }
        c.a *= 1.0 - smoothstep(-feather - aa, aa, d);
    }
    c.rgb = mix(c.rgb, vec3(veil_level), blackout);
    color = c * vec4(1.0, 1.0, 1.0, opacity * fx_opacity);
}
)GLSL";

static const char GLSL_NV12_VERTEX[] = R"GLSL(
#version 330
void main() {
    // One triangle that covers the whole target.
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
)GLSL";

static const char GLSL_NV12_FRAGMENT[] = R"GLSL(
#version 330
uniform sampler2D canvas;
uniform vec2 out_size;      // size of the plane being drawn, in pixels
uniform bool chroma;        // false: Y plane, true: interleaved CbCr at half size
uniform vec2 texel;         // one output pixel of the full-size picture, in canvas uv
uniform int scale_mode;     // scaling down: 0 bilinear, 1 area, 2 bicubic, 3 lanczos (Settings → Video)
out vec4 color;

vec3 rgb_at(vec2 uv) {
    return texture(canvas, uv).rgb;  // already composited over black (alpha is dropped)
}

float cubic(float x) {  // Catmull-Rom: sharp, no ringing to speak of
    x = abs(x);
    if (x < 1.0) return 1.5 * x * x * x - 2.5 * x * x + 1.0;
    if (x < 2.0) return -0.5 * x * x * x + 2.5 * x * x - 4.0 * x + 2.0;
    return 0.0;
}

float lanczos(float x) {  // a = 3
    x = abs(x);
    if (x < 1e-5) return 1.0;
    if (x >= 3.0) return 0.0;
    float px = 3.14159265 * x;
    return 3.0 * sin(px) * sin(px / 3.0) / (px * px);
}

// The full-size picture at uv, scaled down with the chosen filter.
vec3 scaled_at(vec2 uv) {
    vec2 src = vec2(textureSize(canvas, 0));
    if (scale_mode == 0 || all(lessThan(abs(src * texel - vec2(1.0)), vec2(0.001)))) {
        return rgb_at(uv);  // bilinear, or no scaling at all
    }
    if (scale_mode == 1) {  // area: average the footprint of the output pixel
        vec2 q = texel * 0.25;
        return 0.25 * (rgb_at(uv + vec2(-q.x, -q.y)) + rgb_at(uv + vec2(q.x, -q.y))
                     + rgb_at(uv + vec2(-q.x, q.y)) + rgb_at(uv + vec2(q.x, q.y)));
    }
    vec2 p = uv * src - 0.5;
    vec2 base = floor(p);
    vec2 f = p - base;
    int r = scale_mode == 2 ? 2 : 3;
    vec3 sum = vec3(0.0);
    float total = 0.0;
    for (int j = -r + 1; j <= r; j++) {
        for (int i = -r + 1; i <= r; i++) {
            vec2 d = vec2(float(i), float(j)) - f;
            float w = scale_mode == 2 ? cubic(d.x) * cubic(d.y) : lanczos(d.x) * lanczos(d.y);
            sum += w * texelFetch(canvas, ivec2(clamp(base + vec2(i, j), vec2(0.0), src - 1.0)), 0).rgb;
            total += w;
        }
    }
    return clamp(sum / total, 0.0, 1.0);
}

void main() {
    vec2 uv = gl_FragCoord.xy / out_size;  // row 0 of the target = top of the canvas
    if (!chroma) {
        vec3 c = scaled_at(uv);
        color = vec4((16.0 + 219.0 * dot(c, vec3(0.2126, 0.7152, 0.0722))) / 255.0, 0.0, 0.0, 1.0);
    } else {
        // Average the 2x2 block of full-size pixels this chroma sample covers.
        vec3 c = 0.25 * (rgb_at(uv + texel * vec2(-0.5, -0.5)) + rgb_at(uv + texel * vec2(0.5, -0.5))
                       + rgb_at(uv + texel * vec2(-0.5, 0.5)) + rgb_at(uv + texel * vec2(0.5, 0.5)));
        float cb = 128.0 + 224.0 * dot(c, vec3(-0.1146, -0.3854, 0.5));
        float cr = 128.0 + 224.0 * dot(c, vec3(0.5, -0.4542, -0.0458));
        color = vec4(cb / 255.0, cr / 255.0, 0.0, 1.0);
    }
}
)GLSL";

static const char GLSL_SCALE_FRAGMENT[] = R"GLSL(
#version 330
uniform sampler2D canvas;
uniform vec2 out_size;
out vec4 color;

void main() {
    // Four bilinear taps around each output pixel: a clean downscale up to about 4x, alpha included.
    vec2 uv = gl_FragCoord.xy / out_size;
    vec2 q = 0.25 / out_size;
    color = 0.25 * (texture(canvas, uv + vec2(-q.x, -q.y)) + texture(canvas, uv + vec2(q.x, -q.y))
                  + texture(canvas, uv + vec2(-q.x, q.y)) + texture(canvas, uv + vec2(q.x, q.y)));
}
)GLSL";

static const char GLSL_TRANSITION_FRAGMENT[] = R"GLSL(
#version 330
uniform sampler2D old_scene;
uniform sampler2D new_scene;
uniform sampler2D overlay;     // stinger frame (straight alpha)
uniform sampler2D wipe_map;    // wipe: black and white image, dark changes first
uniform vec2 out_size;
uniform int mode;              // 1 fade, 2 slide, 3 swipe, 4 wipe, 5 leaf, 6 bloom, 7 stinger
uniform float progress;        // 0 .. 1
uniform vec2 dir;              // where slide/swipe/wipe move to
uniform float softness;
uniform bool use_map;
uniform vec4 overlay_rect;     // stinger: texture uv = xy + canvas uv * zw (fills the canvas)
uniform vec2 matte_offset;     // stinger: where the matte half starts, in texture uv; (0, 0) = no matte
uniform bool show_overlay;
uniform bool cut;              // stinger: past the cut point
uniform float level_max;       // leaf and bloom: their level at the furthest edge point (see shape_reach)
out vec4 color;

const vec3 LUMA = vec3(0.2126, 0.7152, 0.0722);
const float LEAF_TURN = 0.785;
const float LEAF_SPIN = 0.5;
const float BLOOM_SPIN = 1.2;

vec4 at(sampler2D t, vec2 uv) {
    if (uv.x < 0.0 || uv.y < 0.0 || uv.x > 1.0 || uv.y > 1.0) return vec4(0.0);
    return texture(t, uv);
}

bool inside(vec2 uv) {
    return uv.x >= 0.0 && uv.y >= 0.0 && uv.x <= 1.0 && uv.y <= 1.0;
}

float ease(float p) {
    return p;  // already eased by the engine with the transition's own Easing (engine.EASED_KINDS)
}

// Leaf: (u along the midrib, v across) is inside a leaf of size r when r > |v| + length(u, v).
float leaf_level(vec2 q, float angle) {
    float c = cos(angle), s = sin(angle);
    vec2 r = vec2(c * q.x + s * q.y, -s * q.x + c * q.y);
    return abs(r.y) + length(r);
}

// Bloom: five petals; a point opens when the flower's size passes radius / petal reach.
float bloom_level(vec2 q, float spin) {
    float a = atan(q.y, q.x);
    return length(q) / (0.72 + 0.28 * cos(5.0 * a + spin));
}

// The old scene over the new one at (1 - amount): where the old scene is see-through, the new one
// already shows, so a half-empty scene never fades the other one through black.
vec4 blend(vec4 a, vec4 b, float amount) {
    vec4 old = a * (1.0 - amount);
    return old + b * (1.0 - old.a);
}

float reveal(float level, float p) {
    float s = max(softness, 0.001);
    float edge = p * (1.0 + s);
    return 1.0 - smoothstep(edge - s, edge, level);
}

void main() {
    vec2 uv = gl_FragCoord.xy / out_size;
    vec4 a = texture(old_scene, uv);
    vec4 b = texture(new_scene, uv);
    float p = clamp(progress, 0.0, 1.0);
    vec2 q = (uv - 0.5) * vec2(out_size.x / out_size.y, 1.0);
    if (mode == 2) {
        float e = ease(p);
        vec2 in_uv = uv + dir * (1.0 - e);
        color = inside(in_uv) ? texture(new_scene, in_uv) : at(old_scene, uv - dir * e);
    } else if (mode == 3) {
        vec2 in_uv = uv + dir * (1.0 - ease(p));
        color = inside(in_uv) ? texture(new_scene, in_uv) : a;
    } else if (mode == 4) {
        float level = use_map ? dot(texture(wipe_map, uv).rgb, LUMA)
                              : dot(uv, dir) + max(0.0, -(dir.x + dir.y));
        color = blend(a, b, reveal(level, p));
    } else if (mode == 5) {
        color = blend(a, b, reveal(leaf_level(q, LEAF_TURN + LEAF_SPIN * p) / level_max, p));
    } else if (mode == 6) {
        color = blend(a, b, reveal(bloom_level(q, BLOOM_SPIN * p) / level_max, p));
    } else if (mode == 7) {
        vec2 st = overlay_rect.xy + uv * overlay_rect.zw;
        vec4 base;
        if (matte_offset != vec2(0.0)) {
            base = blend(a, b, dot(texture(overlay, st + matte_offset).rgb, LUMA));
        } else {
            base = cut ? b : a;
        }
        if (show_overlay) {
            vec4 s = texture(overlay, st);
            base = vec4(s.rgb * s.a, s.a) + base * (1.0 - s.a);
        }
        color = base;
    } else {
        color = blend(a, b, p);
    }
}
)GLSL";
