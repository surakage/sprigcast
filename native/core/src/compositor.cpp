// The compositor: sources' pictures, colour looks, shape pictures and a frozen snapshot of the blooms, drawn the
// way render/compositor.py draws them (same shader, same order, same maths). See docs/native-engine.md.
#include "internal.h"
#include "move.h"
#include "segmenter.h"
#include "shader_compositor.h"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstring>
#include <set>
#include <unordered_set>

using namespace sc;

namespace {

constexpr double PI = 3.14159265358979323846;

// The shader's constant buffer, float4 for float4 (shader_compositor.h).
struct DrawConstants {
    float corners[4][4];
    float canvas_quad[4];
    float p0[4];
    float yuv4[4];
    float plane_scroll[4];
    float p1[4];
    float key4[4];
    float p2[4];
    float luma4[4];
    float p3[4];
    float tint4[4];
    float p4[4];
    float border4[4];
    float p5[4];
    float p6[4];
    float sil_map[4];
    float uv_rect[4];
    float sil_radius4[4];
    float sil_color[4];
    float p7[4];
    float seg_map[4];
    float back_map[4];
    float p8[4];
    float corner_w[4];
    float blur_more[4];
    float blur_area[4];
};
static_assert(sizeof(DrawConstants) % 16 == 0, "constant buffers come in 16-byte steps");

// core/filters.py VideoEffects() defaults: the picture untouched.
sc_effects default_effects() {
    sc_effects fx = {};
    fx.key_color[1] = 1.0f;
    fx.similarity = 0.4f;
    fx.smoothness = 0.08f;
    fx.spill = 0.1f;
    fx.luma[1] = 1.0f;
    fx.gamma = 1.0f;
    fx.contrast = 1.0f;
    fx.saturation = 1.0f;
    fx.opacity = 1.0f;
    fx.tint[0] = fx.tint[1] = fx.tint[2] = 1.0f;
    fx.lut_amount = 1.0f;
    fx.border_color[0] = 0.24f;
    fx.border_color[1] = 0.81f;
    fx.border_color[2] = 0.5f;
    return fx;
}

const sc_effects &no_effects() {
    static const sc_effects fx = default_effects();
    return fx;
}

struct Corner {
    double x, y, u, v;
};

// core/scene.py align_share: how far across and down a box the pin point sits.
void align_share(int align, double &ax, double &ay) {
    if (align < 0 || align > 8) align = 4;
    ax = (align % 3) / 2.0;
    ay = (align / 3) / 2.0;
}

// core/scene.py SceneItem.quad, line for line: the corners (top-left, top-right, bottom-left, bottom-right) as
// canvas x, y and texture u, v. Empty when nothing of it shows.
bool item_quad(const sc_item &it, int sw_i, int sh_i, Corner out[4]) {
    const double sw = sw_i, sh = sh_i;
    const double left = it.crop[0], top = it.crop[1], right = it.crop[2], bottom = it.crop[3];
    const double cw = std::max(0.0, sw - left - right), ch = std::max(0.0, sh - top - bottom);
    if (sw == 0 || sh == 0 || cw == 0 || ch == 0) return false;
    const double scale = it.scale, scale_y = it.scale_y < 0 ? it.scale : it.scale_y;
    const bool bounded = it.bounds >= 1 && it.bounds <= 4 && it.bounds_size[0] > 0 && it.bounds_size[1] > 0;
    double bw = cw * scale, bh = ch * scale_y;  // drawn_size
    double sx = scale, sy = scale_y;             // picture_scale
    if (bounded) {
        bw = it.bounds_size[0];
        bh = it.bounds_size[1];
        if (it.bounds == 3) {
            sx = bw / cw;
            sy = bh / ch;
        } else {
            const bool fill = it.bounds == 2 || (it.bounds == 4 && (cw >= ch) == (bw >= bh));
            double k = fill ? std::max(bw / cw, bh / ch) : std::min(bw / cw, bh / ch);
            sx = sy = k;
        }
    }
    const double pw = cw * sx, ph = ch * sy;  // picture_rect
    double px = 0, py = 0;
    if (bounded) {
        double bx, by;
        align_share(it.bounds_align, bx, by);
        px = (bw - pw) * bx;
        py = (bh - ph) * by;
    }
    const double x0 = std::max(0.0, px), y0 = std::max(0.0, py);
    const double x1 = std::min(bw, px + pw), y1 = std::min(bh, py + ph);
    if (x1 <= x0 || y1 <= y0) return false;
    const double u0 = (left + (x0 - px) / sx) / sw, v0 = (top + (y0 - py) / sy) / sh;
    const double u1 = (left + (x1 - px) / sx) / sw, v1 = (top + (y1 - py) / sy) / sh;
    double ax, ay;
    align_share(it.align, ax, ay);
    const double cx = it.x + bw * ax, cy = it.y + bh * ay;
    const double rad = it.rotation * PI / 180.0;
    const double cos_r = std::cos(rad), sin_r = std::sin(rad);
    const double ox = -bw * ax, oy = -bh * ay;
    const Corner local[4] = {{ox + x0, oy + y0, u0, v0}, {ox + x1, oy + y0, u1, v0},
                             {ox + x0, oy + y1, u0, v1}, {ox + x1, oy + y1, u1, v1}};
    for (int i = 0; i < 4; ++i) {
        const Corner &c = local[i];
        out[i] = {cx + c.x * cos_r - c.y * sin_r, cy + c.x * sin_r + c.y * cos_r, c.u, c.v};
    }
    return true;
}

void set4(float *dst, double a, double b, double c, double d) {
    dst[0] = static_cast<float>(a);
    dst[1] = static_cast<float>(b);
    dst[2] = static_cast<float>(c);
    dst[3] = static_cast<float>(d);
}

// 0..1 -> 0..1 along core/filters.py MOVE_EASINGS (filters.ease is the same).
double ease(double t, int easing) {
    t = std::clamp(t, 0.0, 1.0);
    switch (easing) {
    case 1: return t;
    case 2: return t * t * t;
    case 3: return 1.0 - (1.0 - t) * (1.0 - t) * (1.0 - t);
    case 4: {  // bounce, as it lands
        const double n = 7.5625, d = 2.75;
        if (t < 1.0 / d) return n * t * t;
        if (t < 2.0 / d) { t -= 1.5 / d; return n * t * t + 0.75; }
        if (t < 2.5 / d) { t -= 2.25 / d; return n * t * t + 0.9375; }
        t -= 2.625 / d;
        return n * t * t + 0.984375;
    }
    case 5:  // elastic: overshoots and settles
        if (t <= 0.0 || t >= 1.0) return t;
        return std::pow(2.0, -10.0 * t) * std::sin((t * 10.0 - 0.75) * (2.0 * PI / 3.0)) + 1.0;
    case 6: {  // back: a little past, then home
        const double c = 1.70158;
        return 1.0 + (c + 1.0) * std::pow(t - 1.0, 3) + c * std::pow(t - 1.0, 2);
    }
    default: return t * t * (3.0 - 2.0 * t);
    }
}

double wrap01(double x) {  // Python's x % 1.0: always 0 <= result < 1
    double r = std::fmod(x, 1.0);
    return r < 0 ? r + 1.0 : r;
}

// core/filters.py leans and tilted: a flat picture's point leaned, turned and rolled about (cx, cy), in depth.
bool leans(const sc_effects &fx) {
    return fx.tilt[0] != 0.0f || fx.tilt[1] != 0.0f || fx.tilt[2] != 0.0f || fx.tilt_spin != 0.0f;
}

void tilt_point(const sc_effects &fx, double cx, double cy, double size, double seconds, float *corner, float &w) {
    const double ax = fx.tilt[0] * PI / 180, ay = fx.tilt[1] * PI / 180 + 2.0 * PI * fx.tilt_spin * seconds,
                 az = fx.tilt[2] * PI / 180;
    const double away = fx.tilt_depth > 0.01 ? std::max(1.0, size) * 100.0 / fx.tilt_depth : 0.0;
    double x = corner[0] - cx, y = corner[1] - cy;
    double z = y * std::sin(ax);
    y = y * std::cos(ax);
    const double tx = x * std::cos(ay) + z * std::sin(ay);
    z = z * std::cos(ay) - x * std::sin(ay);
    x = tx * std::cos(az) - y * std::sin(az);
    y = tx * std::sin(az) + y * std::cos(az);
    const double depth = away > 0 ? std::max(0.1, 1.0 + z / away) : 1.0;
    corner[0] = static_cast<float>(cx + x / depth);
    corner[1] = static_cast<float>(cy + y / depth);
    w = static_cast<float>(depth);
}

struct Piece {
    ID3D11ShaderResourceView *view = nullptr;
    int tex_w = 0, tex_h = 0;     // what is sampled
    int pic_w = 0, pic_h = 0;     // planar: the picture's size
    int planar = 0;
    int swizzle = 0;
    bool premul = false;
    float yuv[3] = {0, 0, 0};
    double detail = 0;            // picture pixels per layout pixel, 0 = none
    int size_w = 0, size_h = 0;   // the size the item is laid out with
};

void set_compositor_state(sc_device &dev);  // below: what every piece is drawn with

// A number 0 <= x < 1 out of some bits (the shaders' rand_instance_f and rand_activation_f).
float share_of(uint64_t bits) {
    bits ^= bits >> 33;
    bits *= 0xFF51AFD7ED558CCDull;
    bits ^= bits >> 33;
    return static_cast<float>(bits % 10007) / 10007.0f;
}

constexpr int SHADER_FIRST_OWN = 5;  // core/shader_files.py FIRST_USER: the slots before it are the engine's
constexpr size_t SHADER_BYTES = (SHADER_FIRST_OWN + SC_SHADER_SLOTS) * 16;
constexpr int SHADER_ROOM_MAX = 4096;  // the most a stretched picture is drawn at for its look

struct Renderer {
    sc_device &dev;
    const Snapshot &snap;
    double time;
    ID3D11DeviceContext *c;
    bool in_drawn = false;  // drawing a list: its pictures are plain sources, never another list
    // The target being drawn into, set again after the Background filter draws a picture small for its model.
    ID3D11RenderTargetView *target = nullptr;
    int target_w = 0, target_h = 0;
    std::vector<uint64_t> through;  // the sprigs being drawn straight onto the target right now (see laid_over)
    bool shading = false;  // inside shade(): the picture going in is drawn plain
    // The piece being drawn leans in depth (the Tilt plugin): its corners, and its halos', go through tilt_point.
    const sc_effects *lean = nullptr;
    double lean_x = 0, lean_y = 0, lean_size = 0;

    // The sprig this item shows, when it only lays that sprig over the whole target as it is: the same size, at
    // 0, 0, nothing cut, turned, faded or filtered. Its items are then drawn straight onto the target, which
    // gives the same picture as drawing them to the sprig's own picture and that over the target (both are
    // "over" on premultiplied colour), without a clear and a whole-canvas draw per sprig per frame. A garden
    // brought in from OBS is full of these (nested scenes): 16-23 layers a bloom kept the PC's card at 71%
    // (2026-11-19).
    const sc_scene *laid_over(const sc_item &it, int width, int height) const {
        if (!it.part || in_drawn || it.effects >= 0 || it.fade < 1.0f || it.rotation != 0.0f) return nullptr;
        auto found = snap.by_id.find(it.part);
        if (found == snap.by_id.end()) return nullptr;
        const sc_scene &part = snap.scenes[found->second];
        if (part.width != width || part.height != height || width < 1 || height < 1) return nullptr;
        if (through.size() >= 16 || std::find(through.begin(), through.end(), it.part) != through.end())
            return nullptr;  // a loop: left to the sprig's own picture, which stops it
        return fills(it, part.width, part.height, width, height) ? &part : nullptr;
    }

    // True when the item puts the whole of its picture (pic_w x pic_h) exactly over a width x height target.
    static bool fills(const sc_item &it, int pic_w, int pic_h, int width, int height) {
        if (pic_w != width || pic_h != height) return false;
        Corner q[4];
        if (!item_quad(it, pic_w, pic_h, q)) return false;
        const double want[4][4] = {{0, 0, 0, 0}, {double(width), 0, 1, 0}, {0, double(height), 0, 1},
                                   {double(width), double(height), 1, 1}};
        for (int i = 0; i < 4; ++i) {
            if (std::abs(q[i].x - want[i][0]) > 1e-3 || std::abs(q[i].y - want[i][1]) > 1e-3 ||
                std::abs(q[i].u - want[i][2]) > 1e-6 || std::abs(q[i].v - want[i][3]) > 1e-6)
                return false;
        }
        return true;
    }

    // The item whose picture a sprig's placement really shows: a sprig holding one thing that fills it untouched
    // (a source of the sprig's size, or another such sprig) looks exactly like that thing, so the placement is
    // drawn from it with its own place, cut, turn and filters, and the sprig needs no picture of its own. OBS
    // gardens wrap each browser page in a nested scene like this: ~27 whole-canvas pictures a canvas a frame on
    // the PC (2026-11-19). `it` itself when its sprig is more than that (or it shows a source).
    const sc_item &shown_by(const sc_item &it) {
        const sc_item *at = &it;
        for (int depth = 0; depth < 16 && at->part && !in_drawn; ++depth) {
            auto found = snap.by_id.find(at->part);
            if (found == snap.by_id.end()) break;
            const sc_scene &part = snap.scenes[found->second];
            if (part.item_count != 1) break;
            const sc_item &only = snap.items[static_cast<size_t>(part.first_item)];
            if (only.effects >= 0 || only.fade < 1.0f || only.rotation != 0.0f || only.part == at->part) break;
            int pic_w, pic_h;
            if (only.part) {
                auto inner = snap.by_id.find(only.part);
                if (inner == snap.by_id.end()) break;
                pic_w = snap.scenes[inner->second].width;
                pic_h = snap.scenes[inner->second].height;
            } else {
                Piece p;
                if (!piece_for(only, p) || !p.view) break;  // no picture yet: its size isn't known
                pic_w = p.size_w;
                pic_h = p.size_h;
            }
            if (!fills(only, pic_w, pic_h, part.width, part.height)) break;
            at = &only;
        }
        return *at;
    }

    bool piece_for(const sc_item &it, Piece &p) {
        auto &comp = dev.comp;
        if (!in_drawn && !it.part) {
            auto drawn = comp.drawn.find(it.source);
            if (drawn != comp.drawn.end()) {
                const Target &t = drawn->second.target;
                if (!t.view) return false;
                p.view = t.view.Get();
                p.tex_w = p.size_w = t.width;
                p.tex_h = p.size_h = t.height;
                p.premul = true;
                return true;
            }
        }
        if (it.part) {
            auto found = comp.parts.find(it.part);
            if (found == comp.parts.end()) return false;
            const Target &t = found->second;
            p.view = t.view.Get();
            p.tex_w = p.size_w = t.width;
            p.tex_h = p.size_h = t.height;
            p.premul = true;
            return true;
        }
        auto found = comp.sources.find(it.source);
        if (found == comp.sources.end()) return false;
        const Source &s = found->second;
        p.view = s.view.Get();
        p.tex_w = s.data_w;
        p.tex_h = s.data_h;
        p.pic_w = s.pic_w;
        p.pic_h = s.pic_h;
        p.planar = s.planar;
        std::memcpy(p.yuv, s.yuv, sizeof p.yuv);
        p.premul = s.format == SC_FMT_PBGRA || s.premultiplied;
        switch (s.format) {
            case SC_FMT_BGRA: case SC_FMT_PBGRA: p.swizzle = 1; break;
            case SC_FMT_RGB: p.swizzle = 2; break;
            case SC_FMT_BGR: case SC_FMT_BGRX: p.swizzle = 3; break;
            default: p.swizzle = 0;
        }
        p.size_w = s.layout_w;
        p.size_h = s.layout_h;
        if (s.layout_w > 0 && std::abs(static_cast<double>(s.pic_w) / s.layout_w - 1.0) > 1e-3)
            p.detail = static_cast<double>(s.pic_w) / s.layout_w;
        return true;
    }

    void draw(const DrawConstants &flat) {
        DrawConstants k = flat;
        for (int i = 0; i < 4; ++i) {
            k.corner_w[i] = 1.0f;
            if (lean) tilt_point(*lean, lean_x, lean_y, lean_size, time, k.corners[i], k.corner_w[i]);
        }
        D3D11_MAPPED_SUBRESOURCE mapped;
        if (FAILED(c->Map(dev.comp.constants.Get(), 0, D3D11_MAP_WRITE_DISCARD, 0, &mapped))) return;
        std::memcpy(mapped.pData, &k, sizeof k);
        c->Unmap(dev.comp.constants.Get(), 0);
        c->Draw(4, 0);
    }

    void draw_item(const sc_item &it, int canvas_w, int canvas_h) {
        if (const sc_scene *inner = laid_over(it, canvas_w, canvas_h)) {
            through.push_back(it.part);
            for (int i = 0; i < inner->item_count; ++i)
                draw_item(snap.items[static_cast<size_t>(inner->first_item + i)], canvas_w, canvas_h);
            through.pop_back();
            return;
        }
        Piece p;
        if (!piece_for(shown_by(it), p) || !p.view) return;
        Corner q[4];
        if (!item_quad(it, p.size_w, p.size_h, q)) return;
        const sc_effects &fx = (it.effects >= 0 && static_cast<size_t>(it.effects) < snap.effects.size())
                                   ? snap.effects[static_cast<size_t>(it.effects)] : no_effects();
        draw_piece(it.source, it.fade, p, q, fx, canvas_w, canvas_h);
    }

    // The person in this picture (the Background filter), the model run again when a mask is due: the picture is
    // drawn small, untouched, into the finder's own target, then this renderer's target is set again.
    bool find_person(uint64_t source, const Piece &p, bool room, float blur, float steady, SegmentViews &out) {
        int pic_w = p.detail > 0 ? p.size_w : (p.planar ? p.pic_w : p.tex_w);
        int pic_h = p.detail > 0 ? p.size_h : (p.planar ? p.pic_h : p.tex_h);
        ID3D11RenderTargetView *was = target;
        const int was_w = target_w, was_h = target_h;
        // The room blurred by this much: a picture of the same source with another blur (the Filters window's After
        // while its blur is being tried, PC 2026-11-22) keeps a room of its own, not one the two fight over.
        uint32_t blur_bits = 0;
        std::memcpy(&blur_bits, &blur, sizeof blur_bits);
        const uint64_t key = source ^ (room ? 0x9E3779B97F4A7C15ull ^ (uint64_t{blur_bits} << 21) : 0);
        bool ok = segment(dev, key, pic_w, pic_h, room, blur, steady,
                          [&](ID3D11RenderTargetView *prep, int w, int h, const float (&map)[4]) {
                              bind_target(prep, w, h);
                              Corner q[4] = {{map[2] * w, map[3] * h, 0, 0},
                                             {(map[2] + map[0]) * w, map[3] * h, 1, 0},
                                             {map[2] * w, (map[3] + map[1]) * h, 0, 1},
                                             {(map[2] + map[0]) * w, (map[3] + map[1]) * h, 1, 1}};
                              draw_piece(0, 1.0, p, q, no_effects(), w, h);
                              ID3D11ShaderResourceView *none[5] = {nullptr, nullptr, nullptr, nullptr, nullptr};
                              c->PSSetShaderResources(0, 5, none);
                          }, out);
        if (was) bind_target(was, was_w, was_h);
        else target = nullptr;
        return ok;
    }

    // What an item's own shader needs besides the shader: made the first time one is drawn.
    bool shading_ready() {
        auto &comp = dev.comp;
        if (comp.border) return true;
        D3D11_BUFFER_DESC cb = {};
        cb.ByteWidth = static_cast<UINT>(SHADER_BYTES);
        cb.Usage = D3D11_USAGE_DYNAMIC;
        cb.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
        cb.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
        ComPtr<ID3D11Buffer> numbers;
        if (FAILED(dev.device->CreateBuffer(&cb, nullptr, &numbers))) return false;
        D3D11_SAMPLER_DESC sd = {};
        sd.Filter = D3D11_FILTER_MIN_MAG_MIP_LINEAR;
        sd.AddressU = sd.AddressV = sd.AddressW = D3D11_TEXTURE_ADDRESS_BORDER;
        sd.MaxLOD = D3D11_FLOAT32_MAX;
        ComPtr<ID3D11SamplerState> border;
        if (FAILED(dev.device->CreateSamplerState(&sd, &border))) return false;
        comp.shade_constants = numbers;
        comp.border = border;  // last: it says the rest is ready
        return true;
    }

    // The item's picture after its own shader (sc_shader_set, the Prism plugin), as a piece to draw in its place:
    // the picture is drawn plain (premultiplied RGBA at its own size) when it isn't that already, then through the
    // shader into a picture of the same size, and this renderer's target and drawing state are set again. False
    // (the picture is drawn as it is) when the shader isn't there or the card refuses a texture.
    // render/compositor.py _shaded does the same.
    bool shade(uint64_t source, const Piece &p, const sc_effects &fx, Piece &out) {
        auto &comp = dev.comp;
        if (shading || !p.view) return false;
        auto shader = comp.shaders.find(fx.shader);
        if (shader == comp.shaders.end() || !dev.vs || !shading_ready()) return false;
        int w = p.planar ? p.pic_w : p.tex_w, h = p.planar ? p.pic_h : p.tex_h;
        if (w < 1 || h < 1) return false;
        // A picture smaller than its laid-out size is stretched (a color is 2 x 2, a gradient 256 wide): the look
        // runs at the laid-out size, so its pixel-sized steps are screen pixels, not whole stretched pictures
        // (Pocket Pixels drew nothing, Color Split lost red and blue: test rows 101, 102).
        // render/compositor.py _shaded does the same.
        const bool stretched = !p.planar && p.size_w > w && p.size_h > h;
        if (stretched) {
            w = std::min(p.size_w, SHADER_ROOM_MAX);
            h = std::min(p.size_h, SHADER_ROOM_MAX);
        }
        if (comp.shaded.size() > 256) comp.shaded.clear();
        Shaded &s = comp.shaded[std::make_pair(source, fx.shader)];
        if (s.started < 0) s.started = time;
        s.used = steady_s();

        uint64_t stamp = 1469598103934665603ull;  // FNV-1a over what the picture is made from
        const auto mix = [&stamp](const void *data, size_t size) {
            const auto *bytes = static_cast<const uint8_t *>(data);
            for (size_t i = 0; i < size; ++i) stamp = (stamp ^ bytes[i]) * 1099511628211ull;
        };
        mix(fx.shader_numbers, sizeof fx.shader_numbers);
        mix(&time, sizeof time);
        mix(&p.view, sizeof p.view);

        out = Piece{};
        out.tex_w = w;
        out.tex_h = h;
        out.premul = true;
        out.detail = stretched ? 0 : p.detail;  // stretched: drawn at its laid-out size already
        out.size_w = p.size_w;
        out.size_h = p.size_h;
        if (comp.frame && s.frame == comp.frame && s.stamp == stamp && s.out.view && s.out.width == w &&
            s.out.height == h) {
            out.view = s.out.view.Get();  // drawn already this frame (the same item on another canvas)
            return true;
        }

        const bool plain = !stretched && !p.planar && p.swizzle == 0 && p.premul;
        if (!plain && (s.flat.width != w || s.flat.height != h) &&
            make_target(dev.device.Get(), w, h, s.flat) != SC_OK)
            return false;
        if ((s.out.width != w || s.out.height != h) && make_target(dev.device.Get(), w, h, s.out) != SC_OK)
            return false;

        ID3D11RenderTargetView *was = target;
        const int was_w = target_w, was_h = target_h;
        ID3D11ShaderResourceView *none[5] = {nullptr, nullptr, nullptr, nullptr, nullptr};
        c->PSSetShaderResources(0, 5, none);  // `out` may be what the last piece was drawn from
        ID3D11ShaderResourceView *picture = p.view;
        if (!plain) {
            const float clear[4] = {0, 0, 0, 0};
            c->ClearRenderTargetView(s.flat.target.Get(), clear);
            bind_target(s.flat.target.Get(), w, h);
            Corner q[4] = {{0, 0, 0, 0}, {double(w), 0, 1, 0}, {0, double(h), 0, 1}, {double(w), double(h), 1, 1}};
            Piece whole = p;
            whole.detail = 0;
            shading = true;
            draw_piece(0, 1.0, whole, q, no_effects(), w, h);
            shading = false;
            c->PSSetShaderResources(0, 5, none);
            picture = s.flat.view.Get();
        }

        // The numbers: the engine's own in the first slots (core/shader_files.py SLOTS), then the file's.
        uint8_t numbers[SHADER_BYTES] = {};
        const float since = static_cast<float>(time - s.started);
        SYSTEMTIME clock;
        GetLocalTime(&clock);
        uint64_t start_bits = 0;
        std::memcpy(&start_bits, &s.started, sizeof start_bits);
        const uint64_t who = source * 0x9E3779B97F4A7C15ull ^ fx.shader;
        const float engine_own[SHADER_FIRST_OWN][4] = {
            {static_cast<float>(time), share_of(stamp), share_of(who),
             share_of(who ^ start_bits)},
            {static_cast<float>(w), static_cast<float>(h), 1.0f / w, 1.0f / h},
            {0, 0, 1, 1},
            {clock.wHour * 3600.0f + clock.wMinute * 60.0f + clock.wSecond, 0 /* loops: the int 0 */, since, since},
            {since, since, 0, 0},
        };
        std::memcpy(numbers, engine_own, sizeof engine_own);
        std::memcpy(numbers + sizeof engine_own, fx.shader_numbers, sizeof fx.shader_numbers);
        const float whole_target[8] = {-1, 1, 2, -2, 1, 0, 0, 0};  // the plain drawing's rect (shader_draw.h)

        bool drawn = false;
        D3D11_MAPPED_SUBRESOURCE mapped;
        if (SUCCEEDED(c->Map(comp.shade_constants.Get(), 0, D3D11_MAP_WRITE_DISCARD, 0, &mapped))) {
            std::memcpy(mapped.pData, numbers, sizeof numbers);
            c->Unmap(comp.shade_constants.Get(), 0);
            if (SUCCEEDED(c->Map(dev.constants.Get(), 0, D3D11_MAP_WRITE_DISCARD, 0, &mapped))) {
                std::memcpy(mapped.pData, whole_target, sizeof whole_target);
                c->Unmap(dev.constants.Get(), 0);
                bind_target(s.out.target.Get(), w, h);
                c->OMSetBlendState(nullptr, nullptr, 0xFFFFFFFF);
                ID3D11Buffer *corners[] = {dev.constants.Get()};
                ID3D11Buffer *own[] = {comp.shade_constants.Get()};
                ID3D11SamplerState *samplers[] = {comp.border.Get()};
                c->VSSetShader(dev.vs.Get(), nullptr, 0);
                c->VSSetConstantBuffers(0, 1, corners);
                c->PSSetShader(shader->second.Get(), nullptr, 0);
                c->PSSetConstantBuffers(0, 1, own);
                c->PSSetSamplers(0, 1, samplers);
                c->PSSetShaderResources(0, 1, &picture);
                c->Draw(4, 0);
                c->PSSetShaderResources(0, 5, none);
                drawn = true;
            }
        }
        set_compositor_state(dev);
        if (was) {
            bind_target(was, was_w, was_h);
        } else {
            c->OMSetRenderTargets(0, nullptr, nullptr);
            target = nullptr;
        }
        if (!drawn) return false;
        s.frame = comp.frame;
        s.stamp = stamp;
        out.view = s.out.view.Get();
        return true;
    }

    // A picture drawn into the quad `q` (canvas pixels and its u, v) with its filters: a scene's item, or a piece of
    // a Move.
    void draw_piece(uint64_t source, double fade, const Piece &given, Corner (&q)[4], const sc_effects &fx,
                    int canvas_w, int canvas_h) {
        auto &comp = dev.comp;
        Piece made;
        const Piece &p = (fx.shader && shade(source, given, fx, made)) ? made : given;

        if (fx.spin_turns != 0.0f) {  // a barrel roll: eases in and out and lands where it began
            if (comp.spins.size() > 64) comp.spins.clear();
            double start = comp.spins.emplace(std::make_pair(source, fx.spin_run), time).first->second;
            double t = fx.spin_seconds > 0 ? std::clamp((time - start) / fx.spin_seconds, 0.0, 1.0) : 1.0;
            double eased = t * t * (3.0 - 2.0 * t);
            double a = 2.0 * PI * fx.spin_turns * eased;
            double cx = (q[0].x + q[1].x + q[2].x + q[3].x) / 4, cy = (q[0].y + q[1].y + q[2].y + q[3].y) / 4;
            double ca = std::cos(a), sa = std::sin(a);
            for (auto &corner : q) {
                double dx = corner.x - cx, dy = corner.y - cy;
                corner.x = cx + dx * ca - dy * sa;
                corner.y = cy + dx * sa + dy * ca;
            }
        }

        if (fx.move_seconds > 0.0f) {  // a move: from where it was (move_from) to where it is now
            if (comp.moves.size() > 64) comp.moves.clear();
            double start = comp.moves.emplace(std::make_pair(source, fx.move_run), time).first->second;
            double e = ease(std::clamp((time - start) / fx.move_seconds, 0.0, 1.0), fx.move_easing);
            double k = fx.move_from[2] + (1.0 - fx.move_from[2]) * e;
            double a = fx.move_from[3] * (1.0 - e);
            double ox = fx.move_from[0] * (1.0 - e), oy = fx.move_from[1] * (1.0 - e);
            double cx = (q[0].x + q[1].x + q[2].x + q[3].x) / 4, cy = (q[0].y + q[1].y + q[2].y + q[3].y) / 4;
            double ca = std::cos(a), sa = std::sin(a);
            for (auto &corner : q) {
                double dx = corner.x - cx, dy = corner.y - cy;
                corner.x = cx + ox + k * (dx * ca - dy * sa);
                corner.y = cy + oy + k * (dx * sa + dy * ca);
            }
        }

        double blur = fx.blur, pixelate = fx.pixelate;
        int pic_w, pic_h;
        if (p.detail > 0) {
            blur *= p.detail;
            pixelate *= p.detail;
            pic_w = p.size_w;
            pic_h = p.size_h;
        } else if (p.planar) {
            pic_w = p.pic_w;
            pic_h = p.pic_h;
        } else {
            pic_w = p.tex_w;
            pic_h = p.tex_h;
        }

        DrawConstants k = {};
        for (int i = 0; i < 4; ++i) set4(k.corners[i], q[i].x, q[i].y, q[i].u, q[i].v);
        double quad_w = std::hypot(q[1].x - q[0].x, q[1].y - q[0].y);
        double quad_h = std::hypot(q[2].x - q[0].x, q[2].y - q[0].y);
        set4(k.canvas_quad, canvas_w, canvas_h, quad_w, quad_h);
        set4(k.p0, fade, p.premul ? 1 : 0, p.planar, p.swizzle);
        set4(k.yuv4, p.yuv[0], p.yuv[1], p.yuv[2], 0);
        const bool moving = fx.scroll[0] != 0.0f || fx.scroll[1] != 0.0f;
        const double w = std::max(1, pic_w), h = std::max(1, pic_h);
        set4(k.plane_scroll, p.planar ? p.pic_w : 0, p.planar ? p.pic_h : 0,
             wrap01(fx.scroll[0] * time / w), wrap01(fx.scroll[1] * time / h));
        set4(k.p1, moving ? 1 : 0, fx.sharpen, fx.key_mode, fx.similarity);
        set4(k.key4, fx.key_color[0], fx.key_color[1], fx.key_color[2], fx.smoothness);
        set4(k.p2, fx.spill, fx.gamma, fx.contrast, fx.brightness);
        set4(k.luma4, fx.luma[0], fx.luma[1], fx.luma[2], fx.saturation);

        ID3D11ShaderResourceView *look = nullptr;
        int look_size = 0;
        if (fx.lut) {
            auto found = comp.looks.find(fx.lut);
            if (found != comp.looks.end()) {
                look = found->second.view.Get();
                look_size = found->second.size;
            }
        }
        set4(k.p3, fx.hue, fx.opacity, look ? 1 : 0, fx.lut_amount);
        set4(k.tint4, fx.tint[0], fx.tint[1], fx.tint[2], look_size);
        int shape = fx.shape;
        ID3D11ShaderResourceView *mask = nullptr;
        bool mask_luma = false;
        if (shape == 7) {
            auto found = fx.mask ? comp.masks.find(fx.mask) : comp.masks.end();
            if (found == comp.masks.end()) {
                shape = 0;
            } else {
                mask = found->second.view.Get();
                mask_luma = found->second.luma;
            }
        }
        set4(k.p4, shape, fx.roundness, fx.stretch ? 1 : 0, fx.feather);
        set4(k.border4, fx.border_color[0], fx.border_color[1], fx.border_color[2], fx.border);
        set4(k.p5, mask_luma ? 1 : 0, blur, pixelate, fx.blackout);
        set4(k.blur_more, fx.blur_kind, fx.blur_angle * 3.14159265358979323846 / 180.0, fx.blur_area[0], fx.blur_area[5]);
        set4(k.blur_area, fx.blur_area[1], fx.blur_area[2], fx.blur_area[3], fx.blur_area[4]);

        // The Background filter: the person found on the card (segmenter.h), the room blurred or a picture.
        ID3D11ShaderResourceView *person = nullptr, *behind = nullptr;
        set4(k.seg_map, 1, 1, 0, 0);
        set4(k.back_map, 1, 1, 0, 0);
        if (fx.bg_mode >= SC_BACKGROUND_REMOVE && fx.bg_mode <= SC_BACKGROUND_PICTURE) {
            const Mask *picture = nullptr;
            if (fx.bg_mode == SC_BACKGROUND_PICTURE && fx.bg_picture) {
                auto found = comp.masks.find(fx.bg_picture);
                if (found != comp.masks.end()) picture = &found->second;
            }
            SegmentViews seg;
            if (find_person(source, p, fx.bg_mode == SC_BACKGROUND_BLUR, fx.bg_blur,
                            std::clamp(fx.bg_steady, 0.0f, 1.0f), seg)) {
                person = seg.mask;
                behind = fx.bg_mode == SC_BACKGROUND_BLUR ? seg.room : (picture ? picture->view.Get() : nullptr);
                set4(k.seg_map, seg.map[0], seg.map[1], seg.map[2], seg.map[3]);
                if (picture && picture->width > 0 && picture->height > 0) {  // the picture fills the quad, cut to fit
                    const double qa = std::max(1e-3, quad_w) / std::max(1e-3, quad_h);
                    const double pa = double(picture->width) / picture->height;
                    const double sx = qa < pa ? qa / pa : 1.0, sy = qa < pa ? 1.0 : pa / qa;
                    set4(k.back_map, sx, sy, (1.0 - sx) / 2, (1.0 - sy) / 2);
                }
                // Tone's gamma slider: positive brightens (an exponent under 1).
                const float g = std::clamp(fx.bg_gamma, -3.0f, 3.0f);
                set4(k.p7, fx.bg_mode, std::clamp(fx.bg_edge, 0.0f, 1.0f), behind ? 1 : 0,
                     std::clamp(fx.bg_room_light, -1.0f, 1.0f));
                set4(k.p8, 0.5f - 0.4f * std::clamp(fx.bg_edge_size, -1.0f, 1.0f), g >= 0 ? 1.0f / (1.0f + g) : 1.0f - g,
                     std::clamp(fx.bg_light, -1.0f, 1.0f), 0);
            }
        }

        ID3D11ShaderResourceView *views[5] = {p.view, look, mask, person, behind};
        c->PSSetShaderResources(0, 5, views);
        if (leans(fx)) {  // about the quad's middle; set only now: the passes above draw pieces of their own
            lean = &fx;
            lean_x = (q[0].x + q[1].x + q[2].x + q[3].x) / 4;
            lean_y = (q[0].y + q[1].y + q[2].y + q[3].y) / 4;
            lean_size = std::max(quad_w, quad_h);
        }

        // Shadow, glow and stroke: one quad each behind the source, grown by their size, in its shape.
        const int halos = std::clamp(fx.halo_count, 0, SC_MAX_HALOS);
        if (halos) {
            const double x0 = q[0].x, y0 = q[0].y, x1 = q[1].x, y1 = q[1].y, x2 = q[2].x, y2 = q[2].y;
            const double hw = std::max(1e-3, quad_w), hh = std::max(1e-3, quad_h);
            const double ex[2] = {(x1 - x0) / hw, (y1 - y0) / hw}, ey[2] = {(x2 - x0) / hh, (y2 - y0) / hh};
            DrawConstants hk = k;
            set4(hk.uv_rect, q[0].u, q[0].v, q[3].u, q[3].v);
            for (int i = 0; i < halos; ++i) {
                const sc_halo &halo = fx.halos[i];
                const double pad = halo.radius + 2.0, ox = halo.offset[0], oy = halo.offset[1];
                const int signs[4][2] = {{-1, -1}, {1, -1}, {-1, 1}, {1, 1}};
                for (int n = 0; n < 4; ++n) {
                    const int sx = signs[n][0], sy = signs[n][1];
                    double bx = x0 + (sx > 0 ? ex[0] * hw : 0) + (sy > 0 ? ey[0] * hh : 0);
                    double by = y0 + (sx > 0 ? ex[1] * hw : 0) + (sy > 0 ? ey[1] * hh : 0);
                    set4(hk.corners[n], bx + sx * pad * ex[0] + sy * pad * ey[0] + ox,
                         by + sx * pad * ex[1] + sy * pad * ey[1] + oy, 0, 0);
                }
                const double off_x = ox * ex[0] + oy * ex[1], off_y = ox * ey[0] + oy * ey[1];
                set4(hk.sil_map, (hw + 2 * pad) / hw, (hh + 2 * pad) / hh, (-pad - off_x) / hw, (-pad - off_y) / hh);
                set4(hk.sil_radius4, halo.radius / hw, halo.radius / hh, 0, 0);
                set4(hk.sil_color, halo.color[0], halo.color[1], halo.color[2], halo.alpha);
                set4(hk.p6, halo.mode, halo.boost, halo.radius, 0);
                draw(hk);
            }
        }
        draw(k);
        lean = nullptr;
    }

    void bind_target(ID3D11RenderTargetView *to, int width, int height) {
        target = to;
        target_w = width;
        target_h = height;
        ID3D11RenderTargetView *targets[] = {to};
        c->OMSetRenderTargets(1, targets, nullptr);
        D3D11_VIEWPORT vp = {0, 0, static_cast<float>(width), static_cast<float>(height), 0, 1};
        c->RSSetViewports(1, &vp);
    }

    void unbind() {
        c->OMSetRenderTargets(0, nullptr, nullptr);  // the target may be sampled next (a sprig)
        ID3D11ShaderResourceView *none[5] = {nullptr, nullptr, nullptr, nullptr, nullptr};
        c->PSSetShaderResources(0, 5, none);
        target = nullptr;
    }

    void draw_items(const sc_item *items, int count, ID3D11RenderTargetView *to, int width, int height) {
        const float clear[4] = {0, 0, 0, 0};
        c->ClearRenderTargetView(to, clear);
        bind_target(to, width, height);
        for (int i = 0; i < count; ++i) draw_item(items[i], width, height);
        unbind();
    }

    void draw_scene(const sc_scene &scene, ID3D11RenderTargetView *to, int width, int height) {
        draw_items(snap.items.data() + scene.first_item, scene.item_count, to, width, height);
    }

    // Sources drawn from a list whose list changed: drawn again, once, before any canvas uses them.
    int draw_lists() {
        for (auto &[id, d] : dev.comp.drawn) {
            if (!d.dirty) continue;
            Target &t = d.target;
            if (t.width != d.width || t.height != d.height) {
                const int code = make_target(dev.device.Get(), d.width, d.height, t);
                if (code != SC_OK) return code;
            }
            in_drawn = true;
            draw_items(d.items.data(), static_cast<int>(d.items.size()), t.target.Get(), t.width, t.height);
            in_drawn = false;
            d.dirty = false;
            (void)id;
        }
        return SC_OK;
    }

    // Draws every sprig `scene` shows on a target of this size, inner ones first, each once. A sprig only laid
    // over the whole target (laid_over) gets no picture of its own: the sprigs it shows do.
    int draw_parts(const sc_scene &scene, int width, int height, std::set<uint64_t> &done, std::set<uint64_t> &open,
                   int depth) {
        if (depth > 16) return SC_OK;  // sprigs inside sprigs this deep: a loop, stop
        for (int i = 0; i < scene.item_count; ++i) {
            const sc_item &it = snap.items[static_cast<size_t>(scene.first_item + i)];
            int code;
            if (const sc_scene *inner = laid_over(it, width, height)) {
                through.push_back(it.part);
                code = draw_parts(*inner, width, height, done, open, depth + 1);
                through.pop_back();
            } else {
                code = draw_part(shown_by(it).part, done, open, depth);  // 0 (nothing to draw) for a source
            }
            if (code != SC_OK) return code;
        }
        return SC_OK;
    }

    // Draws sprig `id` (a snapshot scene) to its own picture, the sprigs it shows first, once.
    int draw_part(uint64_t id, std::set<uint64_t> &done, std::set<uint64_t> &open, int depth) {
        if (!id || done.count(id) || open.count(id)) return SC_OK;
        auto found = snap.by_id.find(id);
        if (found == snap.by_id.end()) return SC_OK;
        const sc_scene &part = snap.scenes[found->second];
        if (part.width < 1 || part.height < 1) return SC_OK;
        open.insert(id);
        int code = draw_parts(part, part.width, part.height, done, open, depth + 1);
        open.erase(id);
        if (code != SC_OK) return code;
        Target &t = dev.comp.parts[id];
        if (t.width != part.width || t.height != part.height) {
            code = make_target(dev.device.Get(), part.width, part.height, t);
            if (code != SC_OK) return code;
        }
        draw_scene(part, t.target.Get(), t.width, t.height);
        done.insert(id);
        return SC_OK;
    }

    // One frame of a Move: its pieces straight onto the target, bottom first (render/compositor.py _draw_move).
    void draw_move(const MovePlan &plan, const std::vector<MoveDraw> &draws, ID3D11RenderTargetView *to,
                   int width, int height) {
        const float clear[4] = {0, 0, 0, 0};
        c->ClearRenderTargetView(to, clear);
        bind_target(to, width, height);
        for (const MoveDraw &d : draws) {
            sc_item it = {};
            it.source = d.source;
            it.part = d.part;
            Piece p;
            if (!piece_for(it, p) || !p.view) continue;
            Corner q[4];
            for (int i = 0; i < 4; ++i) q[i] = {d.quad[i].x, d.quad[i].y, d.quad[i].u, d.quad[i].v};
            const sc_effects &fx = (d.effects >= 0 && static_cast<size_t>(d.effects) < plan.effects.size())
                                       ? plan.effects[static_cast<size_t>(d.effects)] : no_effects();
            draw_piece(d.source, d.opacity, p, q, fx, width, height);
        }
        unbind();
    }
};

}  // namespace

namespace sc {

int make_target(ID3D11Device *device, int width, int height, Target &out, DXGI_FORMAT format) {
    out = Target();
    D3D11_TEXTURE2D_DESC td = {};
    td.Width = static_cast<UINT>(width);
    td.Height = static_cast<UINT>(height);
    td.MipLevels = 1;
    td.ArraySize = 1;
    td.Format = format;
    td.SampleDesc.Count = 1;
    td.Usage = D3D11_USAGE_DEFAULT;
    td.BindFlags = D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE;
    HRESULT hr = device->CreateTexture2D(&td, nullptr, &out.texture);
    if (FAILED(hr)) return fail_hr(SC_ERR_DEVICE, "Creating a sprig's texture", hr);
    hr = device->CreateRenderTargetView(out.texture.Get(), nullptr, &out.target);
    if (FAILED(hr)) return fail_hr(SC_ERR_DEVICE, "CreateRenderTargetView (sprig)", hr);
    hr = device->CreateShaderResourceView(out.texture.Get(), nullptr, &out.view);
    if (FAILED(hr)) return fail_hr(SC_ERR_DEVICE, "CreateShaderResourceView (sprig)", hr);
    out.width = width;
    out.height = height;
    return SC_OK;
}

}  // namespace sc

// A picture from memory onto a source's texture through the next of its staging textures the card isn't still
// reading (Map without waiting, then a copy on the card). UpdateSubresource straight into a texture the card was
// drawing from waited for it: 2.1 s a picture, 110 times in a stream on a tester's Radeon R2 (2026-11-22).
// False when all three are busy: this picture is let go and the one showing stays.
bool sc::upload_through_staging(sc_device &dev, Source &s, const uint8_t *data, int stride, int w, int h,
                                DXGI_FORMAT format, int row_bytes) {
    D3D11_MAPPED_SUBRESOURCE m = {};
    HRESULT hr = DXGI_ERROR_WAS_STILL_DRAWING;
    ComPtr<ID3D11Texture2D> staging;
    for (int tries = 0; tries < 3 && hr == DXGI_ERROR_WAS_STILL_DRAWING; ++tries) {
        ComPtr<ID3D11Texture2D> &slot = s.up_staging[s.up_next];
        s.up_next = (s.up_next + 1) % 3;
        D3D11_TEXTURE2D_DESC have = {};
        if (slot) slot->GetDesc(&have);
        if (!slot || static_cast<int>(have.Width) != w || static_cast<int>(have.Height) != h || have.Format != format) {
            D3D11_TEXTURE2D_DESC td = {};
            td.Width = static_cast<UINT>(w);
            td.Height = static_cast<UINT>(h);
            td.MipLevels = 1;
            td.ArraySize = 1;
            td.Format = format;
            td.SampleDesc.Count = 1;
            td.Usage = D3D11_USAGE_STAGING;
            td.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
            slot.Reset();
            if (FAILED(dev.device->CreateTexture2D(&td, nullptr, &slot))) {  // as before, straight in
                dev.context->UpdateSubresource(s.texture.Get(), 0, nullptr, data, static_cast<UINT>(stride), 0);
                return true;
            }
        }
        staging = slot;
        hr = dev.context->Map(staging.Get(), 0, D3D11_MAP_WRITE, D3D11_MAP_FLAG_DO_NOT_WAIT, &m);
    }
    if (hr == DXGI_ERROR_WAS_STILL_DRAWING) return false;
    if (FAILED(hr)) {
        dev.context->UpdateSubresource(s.texture.Get(), 0, nullptr, data, static_cast<UINT>(stride), 0);
        return true;
    }
    auto *out = static_cast<uint8_t *>(m.pData);
    for (int row = 0; row < h; ++row)
        std::memcpy(out + static_cast<size_t>(row) * m.RowPitch, data + static_cast<size_t>(row) * stride,
                    static_cast<size_t>(row_bytes));
    dev.context->Unmap(staging.Get(), 0);
    dev.context->CopyResource(s.texture.Get(), staging.Get());
    s.staged_at = sc::steady_s();
    return true;
}

double sc::steady_s() {
    return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

void sc::trim_staging(sc_device &dev, double now, double idle_s) {
    std::lock_guard<std::mutex> lock(dev.lock);
    for (auto &[id, s] : dev.comp.sources) {
        if (now - s.staged_at < idle_s) continue;
        for (auto &t : s.up_staging) t.Reset();
        for (auto &t : s.nv12_staging) t.Reset();
        s.up_next = s.nv12_next = 0;
    }
    // Pictures drawn through a shader that no item has shown for a while: two whole pictures each.
    for (auto it = dev.comp.shaded.begin(); it != dev.comp.shaded.end();)
        it = now - it->second.used >= idle_s ? dev.comp.shaded.erase(it) : std::next(it);
}

int sc::upload_bytes(const sc_upload &how, size_t &bytes) {
    const int fmt = how.format, w = how.width, h = how.height, stride = how.stride;
    if (fmt < SC_FMT_RGBA || fmt > SC_FMT_NV12) return fail(SC_ERR_ARGUMENT, "Upload: unknown format");
    const bool planar = fmt == SC_FMT_I420 || fmt == SC_FMT_I420A || fmt == SC_FMT_NV12;
    const bool three = fmt == SC_FMT_RGB || fmt == SC_FMT_BGR;
    const int bpp = planar ? 1 : (three ? 3 : 4);
    if (w < 1 || h < 1 || w > 16384 || h > 16384 || stride < w * bpp || stride > 16384 * 4)
        return fail(SC_ERR_ARGUMENT, "Upload: bad size or stride");
    if (planar && (w % 2 || h < 3)) return fail(SC_ERR_ARGUMENT, "Upload: bad planar size");
    if (fmt == SC_FMT_NV12 && (h % 3 || (h / 3) % 2)) return fail(SC_ERR_ARGUMENT, "Upload: bad NV12 size");
    bytes = static_cast<size_t>(h - 1) * stride + static_cast<size_t>(w) * bpp;
    return SC_OK;
}

int sc::compile_shader(const char *hlsl, size_t size, ComPtr<ID3DBlob> &out) {
    static std::mutex cache_lock;
    static std::map<std::string, ComPtr<ID3DBlob>> cache;
    const std::string text(hlsl, size);
    {
        std::lock_guard<std::mutex> lock(cache_lock);
        auto found = cache.find(text);
        if (found != cache.end()) {
            out = found->second;
            return SC_OK;
        }
    }
    ComPtr<ID3DBlob> code, errors;
    const HRESULT hr = D3DCompile(text.data(), text.size(), "shader", nullptr, nullptr, "sc_main", "ps_4_0",
                                  D3DCOMPILE_OPTIMIZATION_LEVEL1, 0, code.GetAddressOf(), errors.GetAddressOf());
    if (FAILED(hr) || !code) {
        std::string said = errors ? std::string(static_cast<const char *>(errors->GetBufferPointer()),
                                                errors->GetBufferSize()) : std::string("no message");
        size_t from = said.find("error");
        if (from == std::string::npos) from = 0;
        said = said.substr(from, said.find_first_of("\r\n", from) - from).substr(0, 200);
        while (!said.empty() && said.back() == '\0') said.pop_back();
        return fail(SC_ERR_SHADER, "shader: " + said);
    }
    std::lock_guard<std::mutex> lock(cache_lock);
    if (cache.size() >= 64) cache.clear();  // someone trying file after file: the newest are what's shown
    cache[text] = code;
    out = code;
    return SC_OK;
}

int sc::shader_set_code(sc_device &dev, uint64_t id, const void *code, size_t size) {
    std::lock_guard<std::mutex> lock(dev.lock);
    ComPtr<ID3D11PixelShader> made;
    const HRESULT hr = dev.device->CreatePixelShader(code, size, nullptr, &made);
    if (FAILED(hr)) return fail_hr(SC_ERR_DEVICE, "CreatePixelShader (an item's shader)", hr);
    dev.comp.shaders[id] = made;
    return SC_OK;
}

void sc::warm_compositor_shaders() {
    ComPtr<ID3DBlob> code;
    compile(COMPOSITOR_HLSL, sizeof COMPOSITOR_HLSL - 1, "vs_main", "vs_4_0", code);
    compile(COMPOSITOR_HLSL, sizeof COMPOSITOR_HLSL - 1, "ps_main", "ps_4_0", code);
}

int sc_device::prepare_compositor() {
    if (comp.vs) return SC_OK;
    int ready = prepare_drawing();  // the blend and rasterizer states
    if (ready != SC_OK) return ready;
    ComPtr<ID3DBlob> vs_code, ps_code;
    HRESULT hr = compile(COMPOSITOR_HLSL, sizeof COMPOSITOR_HLSL - 1, "vs_main", "vs_4_0", vs_code);
    if (FAILED(hr)) return fail_hr(SC_ERR_SHADER, "Compiling the compositor's vertex shader", hr);
    hr = compile(COMPOSITOR_HLSL, sizeof COMPOSITOR_HLSL - 1, "ps_main", "ps_4_0", ps_code);
    if (FAILED(hr)) return fail_hr(SC_ERR_SHADER, "Compiling the compositor's pixel shader", hr);
    ComPtr<ID3D11VertexShader> new_vs;
    ComPtr<ID3D11PixelShader> new_ps;
    hr = device->CreateVertexShader(vs_code->GetBufferPointer(), vs_code->GetBufferSize(), nullptr, &new_vs);
    if (FAILED(hr)) return fail_hr(SC_ERR_DEVICE, "CreateVertexShader (compositor)", hr);
    hr = device->CreatePixelShader(ps_code->GetBufferPointer(), ps_code->GetBufferSize(), nullptr, &new_ps);
    if (FAILED(hr)) return fail_hr(SC_ERR_DEVICE, "CreatePixelShader (compositor)", hr);
    D3D11_BUFFER_DESC cb = {};
    cb.ByteWidth = sizeof(DrawConstants);
    cb.Usage = D3D11_USAGE_DYNAMIC;
    cb.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
    cb.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
    hr = device->CreateBuffer(&cb, nullptr, &comp.constants);
    if (FAILED(hr)) return fail_hr(SC_ERR_DEVICE, "CreateBuffer (compositor)", hr);
    D3D11_SAMPLER_DESC sd = {};
    sd.Filter = D3D11_FILTER_MIN_MAG_MIP_LINEAR;
    sd.AddressU = sd.AddressV = sd.AddressW = D3D11_TEXTURE_ADDRESS_WRAP;
    sd.MaxLOD = D3D11_FLOAT32_MAX;
    hr = device->CreateSamplerState(&sd, &comp.wrap);
    if (FAILED(hr)) return fail_hr(SC_ERR_DEVICE, "CreateSamplerState (wrap)", hr);
    sd.AddressU = sd.AddressV = sd.AddressW = D3D11_TEXTURE_ADDRESS_CLAMP;
    hr = device->CreateSamplerState(&sd, &comp.clamp);
    if (FAILED(hr)) return fail_hr(SC_ERR_DEVICE, "CreateSamplerState (clamp)", hr);
    comp.ps = new_ps;
    comp.vs = new_vs;  // last: it says the rest is ready
    return SC_OK;
}

namespace {

void set_compositor_state(sc_device &dev) {
    ID3D11DeviceContext *c = dev.context.Get();
    c->OMSetBlendState(dev.over.Get(), nullptr, 0xFFFFFFFF);
    c->RSSetState(dev.raster.Get());
    c->IASetInputLayout(nullptr);
    c->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLESTRIP);
    c->VSSetShader(dev.comp.vs.Get(), nullptr, 0);
    c->PSSetShader(dev.comp.ps.Get(), nullptr, 0);
    ID3D11Buffer *buffers[] = {dev.comp.constants.Get()};
    c->VSSetConstantBuffers(0, 1, buffers);
    c->PSSetConstantBuffers(0, 1, buffers);
    ID3D11SamplerState *samplers[] = {dev.comp.wrap.Get(), dev.comp.clamp.Get()};
    c->PSSetSamplers(0, 2, samplers);
}

}  // namespace

int sc::render_move(sc_canvas &canvas, const MovePlan &plan, double time, float progress) {
    sc_device &dev = *canvas.device;
    int ready = dev.prepare_compositor();
    if (ready != SC_OK) return ready;
    static const Snapshot empty;
    std::shared_ptr<const Snapshot> snap = dev.comp.snapshot;
    set_compositor_state(dev);
    Renderer r{dev, snap ? *snap : empty, time, dev.context.Get()};
    int code = r.draw_lists();
    if (code != SC_OK) return code;
    std::set<uint64_t> done, open;
    for (const auto *list : {&plan.old_pieces, &plan.new_pieces}) {
        for (const sc_move_piece &piece : *list) {  // sprigs drawn whole: their pictures first
            code = r.draw_part(piece.part, done, open, 0);
            if (code != SC_OK) return code;
        }
    }
    std::vector<MoveDraw> &draws = canvas.move_draws;  // kept: no allocation each frame
    move_frame(plan, progress, canvas.width, canvas.height, draws);
    r.draw_move(plan, draws, canvas.target.Get(), canvas.width, canvas.height);
    return SC_OK;
}

int sc::render_scene(sc_device &dev, ID3D11RenderTargetView *target, int width, int height, uint64_t scene_id,
                     double time) {
    int ready = dev.prepare_compositor();
    if (ready != SC_OK) return ready;
    segment_rest(dev);
    std::shared_ptr<const Snapshot> snap = dev.comp.snapshot;
    ID3D11DeviceContext *c = dev.context.Get();
    if (!snap || !snap->by_id.count(scene_id)) {
        const float clear[4] = {0, 0, 0, 0};
        c->ClearRenderTargetView(target, clear);
        return SC_OK;
    }
    set_compositor_state(dev);
    Renderer r{dev, *snap, time, c};
    const sc_scene &scene = snap->scenes[snap->by_id.at(scene_id)];
    std::set<uint64_t> done, open{scene_id};
    int code = r.draw_lists();
    if (code != SC_OK) return code;
    code = r.draw_parts(scene, width, height, done, open, 0);
    if (code != SC_OK) return code;
    r.draw_scene(scene, target, width, height);
    return SC_OK;
}

bool sc::has_scene(sc_device &dev, uint64_t scene) {
    std::shared_ptr<const Snapshot> snap = dev.comp.snapshot;
    return snap && snap->by_id.count(scene);
}

namespace {

// See sc::scene_still. `seen` holds the sprigs walked already (a sprig shown twice is looked at once).
bool still_walk(const Snapshot &snap, uint64_t scene_id, const std::unordered_set<uint64_t> &changed,
                std::set<uint64_t> &seen, int depth, uint64_t &why) {
    if (depth > 16) return false;  // sprigs inside sprigs this deep: drawn, as always
    if (!seen.insert(scene_id).second) return true;
    auto found = snap.by_id.find(scene_id);
    if (found == snap.by_id.end()) return false;
    const sc_scene &scene = snap.scenes[found->second];
    for (int i = 0; i < scene.item_count; ++i) {
        const sc_item &it = snap.items[static_cast<size_t>(scene.first_item + i)];
        if (changed.count(it.source) || (it.part && changed.count(it.part))) {
            why = changed.count(it.source) ? it.source : it.part;
            return false;
        }
        if (it.effects >= 0 && static_cast<size_t>(it.effects) < snap.effects.size()) {
            const sc_effects &fx = snap.effects[static_cast<size_t>(it.effects)];
            // Filters that move on their own, frame by frame: Scroll, a barrel roll, the Background filter.
            if (fx.scroll[0] != 0.0f || fx.scroll[1] != 0.0f || fx.spin_turns != 0.0f || fx.move_seconds != 0.0f ||
                fx.bg_mode != 0 || (fx.shader && fx.shader_live) || fx.tilt_spin != 0.0f) {
                why = it.source;
                return false;
            }
        }
        if (it.part && !still_walk(snap, it.part, changed, seen, depth + 1, why)) return false;
    }
    return true;
}

}  // namespace

bool sc::scene_still(sc_device &dev, uint64_t scene, const std::unordered_set<uint64_t> &changed, uint64_t *why) {
    std::shared_ptr<const Snapshot> snap;
    {
        std::lock_guard<std::mutex> lock(dev.lock);
        snap = dev.comp.snapshot;
    }
    if (!snap) return false;
    std::set<uint64_t> seen;
    uint64_t found = 0;
    const bool still = still_walk(*snap, scene, changed, seen, 0, found);
    if (why) *why = found;
    return still;
}

extern "C" {

SC_API int sc_source_upload(sc_device *device, uint64_t id, const uint8_t *data, const sc_upload *how) {
    return device_call(device, "sc_source_upload", [&]() -> int {
        if (!data || !how || !id) return fail(SC_ERR_ARGUMENT, "sc_source_upload: no id, data or description");
        size_t bytes = 0;
        int ok = upload_bytes(*how, bytes);
        if (ok != SC_OK) return ok;
        std::vector<uint8_t> repacked;
        sc_upload as_i420 = *how;
        if (how->format == SC_FMT_NV12) {  // on the card when it can; else repacked here into I420 rows
            bool done = false;
            ok = upload_nv12(*device, id, data, *how, repacked, done);
            if (ok != SC_OK || done) return ok;
            as_i420.format = SC_FMT_I420;
            as_i420.stride = as_i420.width;
            data = repacked.data();
            how = &as_i420;
        }
        const int fmt = how->format, w = how->width, h = how->height, stride = how->stride;
        const bool planar = fmt == SC_FMT_I420 || fmt == SC_FMT_I420A;
        const bool three = fmt == SC_FMT_RGB || fmt == SC_FMT_BGR;

        std::lock_guard<std::mutex> lock(device->lock);
        device->comp.drawn.erase(id);  // a picture again: no longer drawn from a list
        Source &s = device->comp.sources[id];
        const DXGI_FORMAT dxgi = planar ? DXGI_FORMAT_R8_UNORM : DXGI_FORMAT_R8G8B8A8_UNORM;
        if (!s.texture || s.data_w != w || s.data_h != h || (s.planar != 0) != planar) {
            s = Source();
            D3D11_TEXTURE2D_DESC td = {};
            td.Width = static_cast<UINT>(w);
            td.Height = static_cast<UINT>(h);
            td.MipLevels = 1;
            td.ArraySize = 1;
            td.Format = dxgi;
            td.SampleDesc.Count = 1;
            td.Usage = D3D11_USAGE_DEFAULT;
            td.BindFlags = D3D11_BIND_SHADER_RESOURCE;
            HRESULT hr = device->device->CreateTexture2D(&td, nullptr, &s.texture);
            if (FAILED(hr)) {
                device->comp.sources.erase(id);
                return fail_hr(SC_ERR_DEVICE, "Creating a source's texture", hr);
            }
            hr = device->device->CreateShaderResourceView(s.texture.Get(), nullptr, &s.view);
            if (FAILED(hr)) {
                device->comp.sources.erase(id);
                return fail_hr(SC_ERR_DEVICE, "CreateShaderResourceView (source)", hr);
            }
            s.data_w = w;
            s.data_h = h;
        }
        if (three) {  // no 3-byte format on graphics cards: add the opaque alpha here, off Python's lock
            std::vector<uint8_t> rgba(static_cast<size_t>(w) * h * 4);
            for (int y = 0; y < h; ++y) {
                const uint8_t *row = data + static_cast<size_t>(y) * stride;
                uint8_t *dst = rgba.data() + static_cast<size_t>(y) * w * 4;
                for (int x = 0; x < w; ++x) {
                    dst[x * 4] = row[x * 3];
                    dst[x * 4 + 1] = row[x * 3 + 1];
                    dst[x * 4 + 2] = row[x * 3 + 2];
                    dst[x * 4 + 3] = 255;
                }
            }
            if (!sc::upload_through_staging(*device, s, rgba.data(), w * 4, w, h, dxgi, w * 4)) return SC_OK;
        } else {
            if (!sc::upload_through_staging(*device, s, data, stride, w, h, dxgi, planar ? w : w * 4))
                return SC_OK;
        }
        s.format = fmt;
        s.premultiplied = false;
        s.planar = fmt == SC_FMT_I420 ? 1 : (fmt == SC_FMT_I420A ? 2 : 0);
        s.pic_w = w;
        s.pic_h = s.planar == 2 ? h * 2 / 5 : (s.planar == 1 ? h * 2 / 3 : h);
        std::memcpy(s.yuv, how->yuv, sizeof s.yuv);
        const bool layout = how->layout_width > 0 && how->layout_height > 0;
        s.layout_w = layout ? how->layout_width : s.pic_w;
        s.layout_h = layout ? how->layout_height : s.pic_h;
        return SC_OK;
    });
}

SC_API int sc_source_forget(sc_device *device, uint64_t id) {
    return device_call(device, "sc_source_forget", [&]() -> int {
        std::lock_guard<std::mutex> lock(device->lock);
        device->comp.sources.erase(id);
        device->comp.drawn.erase(id);
        return SC_OK;
    });
}

SC_API int sc_source_hold(sc_device *device, uint64_t id, uint64_t source, uint64_t scene, double time) {
    return device_call(device, "sc_source_hold", [&]() -> int {
        if (!id || (source != 0) == (scene != 0) || id == source)
            return fail(SC_ERR_ARGUMENT, "sc_source_hold: no id, or not exactly one of a source and a scene");
        std::lock_guard<std::mutex> lock(device->lock);
        auto &comp = device->comp;
        Source held;
        if (scene) {  // a sprig: drawn once more, into a picture of its own
            std::shared_ptr<const Snapshot> snap = comp.snapshot;
            if (!snap || !snap->by_id.count(scene)) return SC_NOT_YET;
            const sc_scene &laid = snap->scenes[snap->by_id.at(scene)];
            if (laid.width <= 0 || laid.height <= 0) return SC_NOT_YET;
            Target t;
            int code = make_target(device->device.Get(), laid.width, laid.height, t);
            if (code != SC_OK) return code;
            code = render_scene(*device, t.target.Get(), laid.width, laid.height, scene, time);
            if (code != SC_OK) return code;
            held.texture = t.texture;
            held.view = t.view;
            held.data_w = held.pic_w = held.layout_w = laid.width;
            held.data_h = held.pic_h = held.layout_h = laid.height;
            held.format = SC_FMT_RGBA;
            held.premultiplied = true;
        } else {
            ID3D11Texture2D *from = nullptr;
            auto drawn = comp.drawn.find(source);
            if (drawn != comp.drawn.end()) {  // a source drawn from a list: its picture as last drawn
                const Target &t = drawn->second.target;
                if (!t.texture) return SC_NOT_YET;
                from = t.texture.Get();
                held.data_w = held.pic_w = held.layout_w = t.width;
                held.data_h = held.pic_h = held.layout_h = t.height;
                held.format = SC_FMT_RGBA;
                held.premultiplied = true;
            } else {
                auto found = comp.sources.find(source);
                if (found == comp.sources.end() || !found->second.texture) return SC_NOT_YET;
                const Source &live = found->second;
                from = live.texture.Get();
                held.data_w = live.data_w;
                held.data_h = live.data_h;
                held.pic_w = live.pic_w;
                held.pic_h = live.pic_h;
                held.layout_w = live.layout_w;
                held.layout_h = live.layout_h;
                held.format = live.format;
                held.planar = live.planar;
                std::memcpy(held.yuv, live.yuv, sizeof held.yuv);
                held.premultiplied = live.premultiplied;
            }
            D3D11_TEXTURE2D_DESC td = {};
            from->GetDesc(&td);
            td.Usage = D3D11_USAGE_DEFAULT;
            td.BindFlags = D3D11_BIND_SHADER_RESOURCE;
            td.CPUAccessFlags = 0;
            td.MiscFlags = 0;
            HRESULT hr = device->device->CreateTexture2D(&td, nullptr, &held.texture);
            if (SUCCEEDED(hr)) hr = device->device->CreateShaderResourceView(held.texture.Get(), nullptr, &held.view);
            if (FAILED(hr)) return fail_hr(SC_ERR_DEVICE, "Creating an item's held picture", hr);
            device->context->CopyResource(held.texture.Get(), from);
        }
        comp.drawn.erase(id);
        comp.sources[id] = std::move(held);
        return SC_OK;
    });
}

SC_API int sc_source_draws(sc_device *device, uint64_t id, int width, int height, const sc_item *items, int count) {
    return device_call(device, "sc_source_draws", [&]() -> int {
        if (!id) return fail(SC_ERR_ARGUMENT, "sc_source_draws: no id");
        std::lock_guard<std::mutex> lock(device->lock);
        if (count < 0 || width <= 0 || height <= 0) {
            device->comp.drawn.erase(id);
            return SC_OK;
        }
        if (width > 8192 || height > 8192 || count > 4096 || (count > 0 && !items))
            return fail(SC_ERR_ARGUMENT, "sc_source_draws: too big, or no items");
        Drawn &d = device->comp.drawn[id];
        d.width = width;
        d.height = height;
        d.items.assign(items, items + count);
        for (sc_item &it : d.items) {
            it.part = 0;        // pictures only: no sprigs...
            it.effects = -1;    // ...and no snapshot effects (they belong to the snapshot)
        }
        d.dirty = true;
        return SC_OK;
    });
}

SC_API int sc_look_set(sc_device *device, uint64_t id, const float *table, int n) {
    return device_call(device, "sc_look_set", [&]() -> int {
        if (!table || !id || n < 2 || n > 256) return fail(SC_ERR_ARGUMENT, "sc_look_set: bad look");
        const size_t count = static_cast<size_t>(n) * n * n;
        std::vector<float> rgba(count * 4);
        for (size_t i = 0; i < count; ++i) {
            rgba[i * 4] = table[i * 3];
            rgba[i * 4 + 1] = table[i * 3 + 1];
            rgba[i * 4 + 2] = table[i * 3 + 2];
            rgba[i * 4 + 3] = 1.0f;
        }
        D3D11_TEXTURE3D_DESC td = {};
        td.Width = td.Height = td.Depth = static_cast<UINT>(n);
        td.MipLevels = 1;
        td.Format = DXGI_FORMAT_R32G32B32A32_FLOAT;
        td.Usage = D3D11_USAGE_IMMUTABLE;
        td.BindFlags = D3D11_BIND_SHADER_RESOURCE;
        D3D11_SUBRESOURCE_DATA init = {rgba.data(), static_cast<UINT>(n * 16), static_cast<UINT>(n * n * 16)};
        std::lock_guard<std::mutex> lock(device->lock);
        ComPtr<ID3D11Texture3D> texture;
        HRESULT hr = device->device->CreateTexture3D(&td, &init, &texture);
        if (FAILED(hr)) return fail_hr(SC_ERR_DEVICE, "Creating a look", hr);
        Look look;
        hr = device->device->CreateShaderResourceView(texture.Get(), nullptr, &look.view);
        if (FAILED(hr)) return fail_hr(SC_ERR_DEVICE, "CreateShaderResourceView (look)", hr);
        look.size = n;
        device->comp.looks[id] = look;
        return SC_OK;
    });
}

SC_API int sc_mask_set(sc_device *device, uint64_t id, const uint8_t *rgba, int width, int height, int luma) {
    return device_call(device, "sc_mask_set", [&]() -> int {
        if (!rgba || !id || width < 1 || height < 1 || width > 4096 || height > 4096)
            return fail(SC_ERR_ARGUMENT, "sc_mask_set: bad picture");
        D3D11_TEXTURE2D_DESC td = {};
        td.Width = static_cast<UINT>(width);
        td.Height = static_cast<UINT>(height);
        td.MipLevels = 1;
        td.ArraySize = 1;
        td.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
        td.SampleDesc.Count = 1;
        td.Usage = D3D11_USAGE_IMMUTABLE;
        td.BindFlags = D3D11_BIND_SHADER_RESOURCE;
        D3D11_SUBRESOURCE_DATA init = {rgba, static_cast<UINT>(width * 4), 0};
        std::lock_guard<std::mutex> lock(device->lock);
        ComPtr<ID3D11Texture2D> texture;
        HRESULT hr = device->device->CreateTexture2D(&td, &init, &texture);
        if (FAILED(hr)) return fail_hr(SC_ERR_DEVICE, "Creating a shape picture", hr);
        Mask mask;
        hr = device->device->CreateShaderResourceView(texture.Get(), nullptr, &mask.view);
        if (FAILED(hr)) return fail_hr(SC_ERR_DEVICE, "CreateShaderResourceView (shape)", hr);
        mask.luma = luma != 0;
        mask.width = width;
        mask.height = height;
        device->comp.masks[id] = mask;
        return SC_OK;
    });
}

SC_API int sc_shader_set(sc_device *device, uint64_t id, const char *hlsl, int size) {
    return device_call(device, "sc_shader_set", [&]() -> int {
        if (!id || size > (1 << 20) || (size > 0 && !hlsl)) return fail(SC_ERR_ARGUMENT, "sc_shader_set: bad shader");
        if (size <= 0) {
            std::lock_guard<std::mutex> lock(device->lock);
            device->comp.shaders.erase(id);
            return SC_OK;
        }
        ComPtr<ID3DBlob> code;
        const int compiled = compile_shader(hlsl, static_cast<size_t>(size), code);
        if (compiled != SC_OK) return compiled;
        return shader_set_code(*device, id, code->GetBufferPointer(), code->GetBufferSize());
    });
}

SC_API int sc_snapshot_set(sc_device *device, const sc_snapshot *snapshot) {
    return device_call(device, "sc_snapshot_set", [&]() -> int {
        if (!snapshot || snapshot->scene_count < 0 || snapshot->item_count < 0 || snapshot->effects_count < 0 ||
            (snapshot->scene_count && !snapshot->scenes) || (snapshot->item_count && !snapshot->items) ||
            (snapshot->effects_count && !snapshot->effects))
            return fail(SC_ERR_ARGUMENT, "sc_snapshot_set: bad snapshot");
        auto snap = std::make_shared<Snapshot>();
        snap->scenes.assign(snapshot->scenes, snapshot->scenes + snapshot->scene_count);
        snap->items.assign(snapshot->items, snapshot->items + snapshot->item_count);
        snap->effects.assign(snapshot->effects, snapshot->effects + snapshot->effects_count);
        for (size_t i = 0; i < snap->scenes.size(); ++i) {
            const sc_scene &scene = snap->scenes[i];
            if (scene.first_item < 0 || scene.item_count < 0 ||
                static_cast<int64_t>(scene.first_item) + scene.item_count > snapshot->item_count)
                return fail(SC_ERR_ARGUMENT, "sc_snapshot_set: a scene's items are outside the item list");
            snap->by_id[scene.id] = i;
        }
        for (auto &fx : snap->effects) fx.halo_count = std::clamp(fx.halo_count, 0, SC_MAX_HALOS);
        std::lock_guard<std::mutex> lock(device->lock);
        device->comp.snapshot = std::move(snap);
        // Sprigs no scene uses any more let go of their textures.
        for (auto it = device->comp.parts.begin(); it != device->comp.parts.end();) {
            if (device->comp.snapshot->by_id.count(it->first)) ++it;
            else it = device->comp.parts.erase(it);
        }
        return SC_OK;
    });
}

SC_API int sc_canvas_render(sc_canvas *canvas, uint64_t scene_id, double time) {
    return device_call(canvas ? canvas->device : nullptr, "sc_canvas_render", [&]() -> int {
        if (!canvas) return fail(SC_ERR_ARGUMENT, "sc_canvas_render: no canvas");
        std::lock_guard<std::mutex> lock(canvas->device->lock);
        if (canvas->outgoing.texture && time - canvas->transition_used > 30.0) {
            canvas->outgoing = Target();  // no transition for a while: let go of its two pictures
            canvas->incoming = Target();
        }
        return render_scene(*canvas->device, canvas->target.Get(), canvas->width, canvas->height, scene_id, time);
    });
}

SC_API int sc_canvas_render_move(sc_canvas *canvas, const sc_move *move, double time, float progress) {
    return device_call(canvas ? canvas->device : nullptr, "sc_canvas_render_move", [&]() -> int {
        if (!canvas || !move) return fail(SC_ERR_ARGUMENT, "sc_canvas_render_move: no canvas or move");
        MovePlan plan;
        const char *why = nullptr;
        if (!move_plan(*move, plan, why)) return fail(SC_ERR_ARGUMENT, std::string("sc_canvas_render_move: ") + why);
        std::lock_guard<std::mutex> lock(canvas->device->lock);
        return render_move(*canvas, plan, time, progress);
    });
}

SC_API int sc_move_frame(const sc_move *move, float progress, int width, int height, sc_move_piece *out,
                         int capacity) {
    return guarded("sc_move_frame", [&]() -> int {
        if (!move || (capacity > 0 && !out) || capacity < 0)
            return fail(SC_ERR_ARGUMENT, "sc_move_frame: no move, or nowhere to put its pieces");
        MovePlan plan;
        const char *why = nullptr;
        if (!move_plan(*move, plan, why)) return fail(SC_ERR_ARGUMENT, std::string("sc_move_frame: ") + why);
        std::vector<MoveDraw> draws;
        move_frame(plan, progress, width, height, draws);
        if (draws.size() > static_cast<size_t>(capacity))
            return fail(SC_ERR_ARGUMENT, "sc_move_frame: too little room");
        for (size_t i = 0; i < draws.size(); ++i) {
            const MoveDraw &d = draws[i];
            sc_move_piece &p = out[i];
            p = sc_move_piece{};
            p.source = d.source;
            p.part = d.part;
            for (int k = 0; k < 4; ++k) {
                p.quad[k][0] = static_cast<float>(d.quad[k].x);
                p.quad[k][1] = static_cast<float>(d.quad[k].y);
                p.quad[k][2] = static_cast<float>(d.quad[k].u);
                p.quad[k][3] = static_cast<float>(d.quad[k].v);
            }
            p.opacity = static_cast<float>(d.opacity);
            p.effects = d.effects;
            p.paired = -1;
        }
        return static_cast<int>(draws.size());
    });
}

SC_API int sc_canvas_render_transition(sc_canvas *canvas, uint64_t from, uint64_t to, double time,
                                       const sc_transition *how, float progress) {
    return device_call(canvas ? canvas->device : nullptr, "sc_canvas_render_transition", [&]() -> int {
        if (!canvas || !how || how->mode < SC_TRANSITION_FADE ||
            (how->mode > SC_TRANSITION_BLOOM && how->mode != SC_TRANSITION_STINGER))
            return fail(SC_ERR_ARGUMENT, "sc_canvas_render_transition: no canvas, or an unknown kind");
        std::lock_guard<std::mutex> lock(canvas->device->lock);
        return render_transition(*canvas, from, to, time, *how, progress);
    });
}

}  // extern "C"
