// The compositor's arithmetic, shared by the Direct3D 11 compositor (compositor.cpp) and the OpenGL one
// (gl_compositor.cpp): where an item's corners go, its filters' defaults, eases and leans. Plain numbers only, so
// both draw a bloom from exactly the same quads (render/compositor.py and core/scene.py, line for line).
#pragma once

#include "redraw.h"
#include "sprigcore.h"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <set>
#include <unordered_set>
#include <utility>
#include <vector>

namespace sc {

inline constexpr double PI = 3.14159265358979323846;

// core/filters.py VideoEffects() defaults: the picture untouched.
inline sc_effects default_effects() {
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

inline const sc_effects &no_effects() {
    static const sc_effects fx = default_effects();
    return fx;
}

struct Corner {
    double x, y, u, v;
};

// core/scene.py align_share: how far across and down a box the pin point sits.
inline void align_share(int align, double &ax, double &ay) {
    if (align < 0 || align > 8) align = 4;
    ax = (align % 3) / 2.0;
    ay = (align / 3) / 2.0;
}

// core/scene.py SceneItem.quad, line for line: the corners (top-left, top-right, bottom-left, bottom-right) as
// canvas x, y and texture u, v. Empty when nothing of it shows.
inline bool item_quad(const sc_item &it, int sw_i, int sh_i, Corner out[4]) {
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

// The corners the whole picture would have, uncropped, from item_quad's of the part that shows: a sprig's faces are
// placed by its whole picture (sc::face::faces_place).
inline void whole_quad(const Corner (&q)[4], Corner (&out)[4]) {
    const double across = q[1].u - q[0].u, down = q[2].v - q[0].v;
    for (int i = 0; i < 4; ++i) {
        const double u = i & 1, v = i >> 1;
        const double a = across != 0 ? (u - q[0].u) / across : u, b = down != 0 ? (v - q[0].v) / down : v;
        out[i] = {q[0].x + a * (q[1].x - q[0].x) + b * (q[2].x - q[0].x),
                  q[0].y + a * (q[1].y - q[0].y) + b * (q[2].y - q[0].y), u, v};
    }
}

inline void set4(float *dst, double a, double b, double c, double d) {
    dst[0] = static_cast<float>(a);
    dst[1] = static_cast<float>(b);
    dst[2] = static_cast<float>(c);
    dst[3] = static_cast<float>(d);
}

// 0..1 -> 0..1 along core/filters.py MOVE_EASINGS (filters.ease is the same).
inline double ease(double t, int easing) {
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

inline double wrap01(double x) {  // Python's x % 1.0: always 0 <= result < 1
    double r = std::fmod(x, 1.0);
    return r < 0 ? r + 1.0 : r;
}

// core/filters.py leans and tilted: a flat picture's point leaned, turned and rolled about (cx, cy), in depth.
inline bool leans(const sc_effects &fx) {
    return fx.tilt[0] != 0.0f || fx.tilt[1] != 0.0f || fx.tilt[2] != 0.0f || fx.tilt_spin != 0.0f;
}

inline void tilt_point(const sc_effects &fx, double cx, double cy, double size, double seconds, float *corner, float &w) {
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

// A number 0 <= x < 1 out of some bits (the shaders' rand_instance_f and rand_activation_f).
inline float share_of(uint64_t bits) {
    bits ^= bits >> 33;
    bits *= 0xFF51AFD7ED558CCDull;
    bits ^= bits >> 33;
    return static_cast<float>(bits % 10007) / 10007.0f;
}

// render/compositor.py shape_reach: how big the leaf or bloom transition must grow to cover the canvas (its level
// at the furthest of 64 points on each edge, centred, height 1), plus 2%.
inline float shape_reach(int mode, int width, int height, float progress) {
    constexpr double LEAF_TURN = 0.785, LEAF_SPIN = 0.5, BLOOM_SPIN = 1.2;
    const double hx = static_cast<double>(width) / std::max(1, height) / 2.0, hy = 0.5;
    double best = 0;
    for (int side = 0; side < 4; ++side) {
        for (int i = 0; i < 64; ++i) {
            const double t = i / 64.0;
            double qx, qy;
            if (side == 0) { qx = hx * (2 * t - 1); qy = -hy; }
            else if (side == 1) { qx = hx * (2 * t - 1); qy = hy; }
            else if (side == 2) { qx = -hx; qy = hy * (2 * t - 1); }
            else { qx = hx; qy = hy * (2 * t - 1); }
            double level;
            if (mode == SC_TRANSITION_LEAF) {
                const double angle = LEAF_TURN + LEAF_SPIN * progress, c = std::cos(angle), s = std::sin(angle);
                const double u = c * qx + s * qy, v = -s * qx + c * qy;
                level = std::abs(v) + std::hypot(u, v);
            } else {
                const double a = std::atan2(qy, qx);
                level = std::hypot(qx, qy) / (0.72 + 0.28 * std::cos(5 * a + BLOOM_SPIN * progress));
            }
            best = std::max(best, level);
        }
    }
    return static_cast<float>(best * 1.02);
}

// Hidden under an opaque picture (next-level engine item 3, draw only what shows): the items below one that covers
// the whole target with no see-through pixel aren't drawn at all (a game or camera full screen over a background
// picture and its frames). Only a picture with no alpha of its own (a camera's, a capture card's or a video's YUV,
// RGB, BGRX) and only filters that change colours count; anything that cuts, keys, fades, moves, blurs at the edge
// or reshapes it, and the item is drawn over the others as before. SPRIGCAST_NO_HIDDEN_SKIP=1 draws everything.
// An off switch in the environment: set and not "0".
inline bool env_says_off(const char *name) {
#ifdef _MSC_VER  // getenv is a C4996 warning there (an error in our build)
    char *off = nullptr;
    size_t n = 0;
    const bool said = _dupenv_s(&off, &n, name) == 0 && off && *off && *off != '0';
    std::free(off);
    return said;
#else
    const char *off = std::getenv(name);
    return off && *off && *off != '0';
#endif
}

inline bool hidden_skip_on() {
    static const bool on = !env_says_off("SPRIGCAST_NO_HIDDEN_SKIP");
    return on;
}

// Whether a picture from memory has nothing in it: every byte 0. A plugin waiting for its turn sends one such dot,
// stretched over its box; drawing it changes no pixel, but the card still goes over every one of them. Only a small
// picture is looked through (this is the frame thread). SPRIGCAST_DRAW_EMPTY=1: none is.
constexpr int NOTHING_LOOK_PX = 256 * 1024;
inline bool nothing_in(const uint8_t *data, int w, int h, int stride, int format) {
    static const bool off = env_says_off("SPRIGCAST_DRAW_EMPTY");
    if (off || (format != SC_FMT_RGBA && format != SC_FMT_BGRA && format != SC_FMT_PBGRA)) return false;
    if (static_cast<int64_t>(w) * h > NOTHING_LOOK_PX) return false;
    const size_t row = static_cast<size_t>(w) * 4;
    for (int y = 0; y < h; ++y) {
        const uint8_t *at = data + static_cast<size_t>(y) * stride;
        if (at[0] != 0 || std::memcmp(at, at + 1, row - 1) != 0) return false;  // (each byte the same as the next)
    }
    return true;
}

inline bool shade_reuse_on() {
    static const bool on = !env_says_off("SPRIGCAST_NO_SHADE_REUSE");
    return on;
}

// A picture format with no see-through pixels (an I420 source, RGB, BGR, BGRX).
inline bool opaque_format(int format, int planar) {
    return planar == 1 || format == SC_FMT_RGB || format == SC_FMT_BGR || format == SC_FMT_BGRX;
}

// Filters that leave every pixel of an opaque picture opaque and in place: colour changes only (sharpen, gamma,
// contrast, brightness, saturation, hue, tint, a look).
inline bool keeps_opaque(const sc_effects &fx) {
    const sc_effects d = default_effects();
    return fx.scroll[0] == 0.0f && fx.scroll[1] == 0.0f && fx.key_mode == 0 && fx.luma[0] == d.luma[0] &&
           fx.luma[1] == d.luma[1] && fx.luma[2] == d.luma[2] && fx.opacity >= 1.0f && fx.shape == 0 &&
           fx.roundness == 0.0f && fx.feather == 0.0f && fx.border == 0.0f && fx.mask == 0 && fx.blur == 0.0f &&
           fx.pixelate == 0.0f && fx.blackout == 0.0f && fx.spin_turns == 0.0f && fx.halo_count == 0 &&
           fx.bg_mode == 0 && fx.move_seconds == 0.0f && fx.shader == 0 && fx.tilt[0] == 0.0f &&
           fx.tilt[1] == 0.0f && fx.tilt[2] == 0.0f && fx.tilt_spin == 0.0f &&
           fx.shake_seconds == 0.0f;
}

// A flash (look.flash) `t` seconds in, 0 (nothing) .. 1 (its white): it fades in, holds and fades out, and has ended
// by flash_seconds whatever Python is doing. core/filters.py flash_share is the same.
inline double flash_share(const sc_effects &fx, double t) {
    if (fx.flash_seconds <= 0.0f || t < 0.0 || t >= fx.flash_seconds) return 0.0;
    const double in = fx.flash_in > 0 ? t / fx.flash_in : 1.0;
    const double out = fx.flash_out > 0 ? (fx.flash_seconds - t) / fx.flash_out : 1.0;
    const double s = std::clamp(std::min(in, out), 0.0, 1.0);
    return s * s * (3.0 - 2.0 * s);
}

// What the shader lays over a picture last: `level` (0 black .. 1 white) covering `amount` of it. The flash first,
// then the blackout on top, so a flash never lights up what Hide It hides. core/filters.py veil is the same.
inline void veil(double flash, double flash_level, double blackout, double &level, double &amount) {
    amount = 1.0 - (1.0 - flash) * (1.0 - blackout);
    level = amount > 0.0 ? flash_level * flash * (1.0 - blackout) / amount : 0.0;
}

// A shake (look.shake) `t` seconds in: the quad jitters about its place, made as much bigger as it moves so its edges
// don't show what is behind, and ends exactly where it was. core/filters.py shaken is the same.
inline void shake_quad(const sc_effects &fx, double t, Corner (&q)[4]) {
    if (fx.shake_seconds <= 0.0f || t < 0.0 || t >= fx.shake_seconds) return;
    const double left = fx.shake_seconds - t;
    const double fade = std::clamp(std::min(t / 0.1, left / std::min(0.4, fx.shake_seconds * 0.5)), 0.0, 1.0);
    const double w = std::hypot(q[1].x - q[0].x, q[1].y - q[0].y), h = std::hypot(q[2].x - q[0].x, q[2].y - q[0].y);
    const double reach = fx.shake_size * std::min(w, h) * fade, k = 1.0 + 2.0 * fx.shake_size * fade;
    const double dx = reach * (0.6 * std::sin(2.0 * PI * 7.3 * t) + 0.4 * std::sin(2.0 * PI * 11.9 * t + 1.3));
    const double dy = reach * (0.6 * std::sin(2.0 * PI * 8.7 * t + 2.1) + 0.4 * std::sin(2.0 * PI * 13.1 * t));
    const double cx = (q[0].x + q[1].x + q[2].x + q[3].x) / 4, cy = (q[0].y + q[1].y + q[2].y + q[3].y) / 4;
    for (auto &corner : q) {
        corner.x = cx + dx + k * (corner.x - cx);
        corner.y = cy + dy + k * (corner.y - cy);
    }
}

// When a source's flash or shake with this run was first drawn. Only long ended ones are let go of: forgetting one
// that still plays would play it again.
template <typename Starts>
inline double began_at(Starts &starts, uint64_t source, int run, double time) {
    if (starts.size() > 64) {
        for (auto it = starts.begin(); it != starts.end();) it = time - it->second > 900.0 ? starts.erase(it) : std::next(it);
    }
    return starts.emplace(std::make_pair(source, run), time).first->second;
}

// The quad, straight and upright, over all of a width x height target (a pixel's slack for rounding).
inline bool covers_target(const Corner q[4], int width, int height) {
    // item_quad's order: top left, top right, bottom left, bottom right
    const double slack = 0.01;
    if (std::abs(q[0].y - q[1].y) > 1e-6 || std::abs(q[2].y - q[3].y) > 1e-6 ||
        std::abs(q[0].x - q[2].x) > 1e-6 || std::abs(q[1].x - q[3].x) > 1e-6)
        return false;  // turned
    const double left = std::min(q[0].x, q[1].x), right = std::max(q[0].x, q[1].x);
    const double top = std::min(q[0].y, q[2].y), bottom = std::max(q[0].y, q[2].y);
    return left <= slack && top <= slack && right >= width - slack && bottom >= height - slack;
}

// Next-level item 3: a picture drawn through a shader in engine frame `drawn` still stands in frame `now` when the
// shader reads no time or random numbers, its source has no new picture since (changed_at, filled by the engine
// from the frame's changes) and nothing changed for everyone (all_changed_at). Off: SPRIGCAST_NO_SHADE_REUSE=1.
template <typename Map>
bool shade_still(const Map &changed_at, uint64_t all_changed_at, uint64_t source, uint64_t drawn, uint64_t now,
                 bool live) {
    if (live || !drawn || !now || drawn > now || all_changed_at > drawn || !shade_reuse_on()) return false;
    auto found = changed_at.find(source);
    return found == changed_at.end() || found->second <= drawn;
}

// The engine's frame `frame` changed these sources (or everything): kept for shade_still.
template <typename Map, typename Set>
void note_changes(Map &changed_at, uint64_t &all_changed_at, uint64_t frame, const Set &changed, bool all) {
    if (all || changed_at.size() > 4096) {
        changed_at.clear();
        all_changed_at = frame;
    }
    for (uint64_t id : changed) changed_at[id] = frame;
}

// Whether nothing snapshot scene `scene_id` shows (its sprigs too) is in `changed` or moves by itself: its last
// picture still stands (sc::scene_still, both engines). `seen` holds the sprigs walked already (a sprig shown twice
// is looked at once); `why` is what made it change. Snap: the compositor's snapshot (scenes, items, effects, by_id).
template <typename Snap, typename Changed>
bool still_walk_if(const Snap &snap, uint64_t scene_id, const Changed &is_changed, std::set<uint64_t> &seen,
                   int depth, uint64_t &why) {
    if (depth > 16) return false;  // sprigs inside sprigs this deep: drawn, as always
    if (!seen.insert(scene_id).second) return true;
    auto found = snap.by_id.find(scene_id);
    if (found == snap.by_id.end()) return false;
    const sc_scene &scene = snap.scenes[found->second];
    for (int i = 0; i < scene.item_count; ++i) {
        const sc_item &it = snap.items[static_cast<size_t>(scene.first_item + i)];
        if (is_changed(it.source) || (it.part && is_changed(it.part))) {
            why = is_changed(it.source) ? it.source : it.part;
            return false;
        }
        if (it.effects >= 0 && static_cast<size_t>(it.effects) < snap.effects.size()) {
            const sc_effects &fx = snap.effects[static_cast<size_t>(it.effects)];
            // Filters that move on their own, frame by frame: Scroll, a barrel roll, the Background filter, a flash.
            if (fx.scroll[0] != 0.0f || fx.scroll[1] != 0.0f || fx.spin_turns != 0.0f || fx.move_seconds != 0.0f ||
                fx.bg_mode != 0 || (fx.shader && fx.shader_live) || fx.tilt_spin != 0.0f ||
                fx.flash_seconds != 0.0f || fx.shake_seconds != 0.0f) {
                why = it.source;
                return false;
            }
        }
        if (it.part && !still_walk_if(snap, it.part, is_changed, seen, depth + 1, why)) return false;
    }
    return true;
}

template <typename Snap>
bool still_walk(const Snap &snap, uint64_t scene_id, const std::unordered_set<uint64_t> &changed,
                std::set<uint64_t> &seen, int depth, uint64_t &why) {
    return still_walk_if(snap, scene_id, [&changed](uint64_t id) { return changed.count(id) != 0; }, seen, depth,
                         why);
}

inline bool part_reuse_on() {
    static const bool on = !env_says_off("SPRIGCAST_NO_PART_REUSE");
    return on;
}

// Next-level items 3 and 5: a sprig's picture drawn in engine frame `drawn` is used again in frame `now` (by the
// other canvas in the same frame, or later while nothing in it changed or moves by itself) instead of being drawn
// again for every canvas each frame. Off: SPRIGCAST_NO_PART_REUSE=1.
template <typename Snap, typename Map>
bool part_still(const Snap &snap, uint64_t part, const Map &changed_at, uint64_t all_changed_at, uint64_t drawn,
                uint64_t now) {
    if (!drawn || !now || drawn > now || !part_reuse_on()) return false;
    if (drawn == now) return true;
    if (all_changed_at > drawn) return false;
    std::set<uint64_t> seen;
    uint64_t why = 0;
    return still_walk_if(snap, part, [&](uint64_t id) {
        auto found = changed_at.find(id);
        return found != changed_at.end() && found->second > drawn;
    }, seen, 0, why);
}

// A sprig's picture is as big as its canvas (8 MB at 1080p) and used to stay for as long as the garden had the
// sprig: 24 of them held 198 MB on the tester's PC long after their bloom left (0.7 test build 4). One that nothing
// has shown for this long goes, and is drawn afresh the next time. SPRIGCAST_SPRIGS_KEPT_S=999999 keeps them.
// `said`: that variable's words, or null.
inline double parts_kept_s(const char *said) {
    return said && *said ? std::max(std::atof(said), 0.0) : 30.0;
}

template <class Comp>
void parts_rest(Comp &comp, double now, double kept) {
    for (auto it = comp.parts.begin(); it != comp.parts.end();) {
        auto used = comp.part_used.find(it->first);
        if (used != comp.part_used.end() && now - used->second < kept) {
            ++it;
            continue;
        }
        comp.part_frame.erase(it->first);
        if (used != comp.part_used.end()) comp.part_used.erase(used);
        it = comp.parts.erase(it);
    }
}

inline bool moving_regions_on() {
    static const bool on = !env_says_off("SPRIGCAST_NO_MOVING_REGIONS");
    return on;
}

// Whether a w x h picture placed as `q` is drawn bigger than it is (and squeezed neither way): the shaders then read
// it through a sharper curve, so it doesn't turn soft. At its own size or smaller it is read as always.
// SPRIGCAST_SOFT_SCALING=1: never. (render/compositor.py drawn_bigger)
inline bool drawn_bigger(const Corner (&q)[4], int w, int h) {
    static const bool off = env_says_off("SPRIGCAST_SOFT_SCALING");
    const double across = std::hypot(q[1].u - q[0].u, q[1].v - q[0].v) * w;
    const double down = std::hypot(q[2].u - q[0].u, q[2].v - q[0].v) * h;
    if (off || across < 1 || down < 1) return false;
    const double x = std::hypot(q[1].x - q[0].x, q[1].y - q[0].y) / across;
    const double y = std::hypot(q[2].x - q[0].x, q[2].y - q[0].y) / down;
    return std::max(x, y) > 1.01 && std::min(x, y) > 0.9;
}

constexpr int MOVED_BOXES_MAX = 32;   // more than this: no hint (writer.h writer_regions takes at most 32)
constexpr double MOVED_PAD_PX = 16;   // round each box out a little: edges, smoothing
constexpr double MOVED_HALO_PX = 64;  // and more for an item with a shadow or glow around it

// The box round a quad, `pad` pixels bigger each way, as shares of the canvas. False: that's one box too many.
inline bool moved_box(const Corner (&q)[4], double pad, int width, int height, std::vector<float> &out) {
    double x0 = q[0].x, y0 = q[0].y, x1 = q[0].x, y1 = q[0].y;
    for (int k = 1; k < 4; ++k) {
        x0 = std::min(x0, q[k].x);
        y0 = std::min(y0, q[k].y);
        x1 = std::max(x1, q[k].x);
        y1 = std::max(y1, q[k].y);
    }
    x0 = std::max(0.0, x0 - pad) / width;
    y0 = std::max(0.0, y0 - pad) / height;
    x1 = std::min(static_cast<double>(width), x1 + pad) / width;
    y1 = std::min(static_cast<double>(height), y1 + pad) / height;
    if (x1 <= x0 || y1 <= y0) return true;  // off the canvas
    if (out.size() / 4 >= static_cast<size_t>(MOVED_BOXES_MAX)) return false;
    out.insert(out.end(), {static_cast<float>(x0), static_cast<float>(y0), static_cast<float>(x1),
                           static_cast<float>(y1)});
    return true;
}

// The same for the box `cut` of a pic_w x pic_h picture placed on the canvas as `q` (item_quad's corners).
inline bool moved_in_quad(const Cut &cut, int pic_w, int pic_h, const Corner (&q)[4], int width, int height,
                          std::vector<float> &out) {
    const double du = q[1].u - q[0].u, dv = q[2].v - q[0].v;  // (item_quad: u goes along the top, v down the side)
    if (!(du > 0) || !(dv > 0)) return moved_box(q, MOVED_PAD_PX, width, height, out);
    const auto across = [&](int x) { return std::clamp((static_cast<double>(x) / pic_w - q[0].u) / du, 0.0, 1.0); };
    const auto down = [&](int y) { return std::clamp((static_cast<double>(y) / pic_h - q[0].v) / dv, 0.0, 1.0); };
    const double a0 = across(cut.x0), a1 = across(cut.x1), b0 = down(cut.y0), b1 = down(cut.y1);
    if (a1 <= a0 || b1 <= b0) return true;  // in what the item's crop leaves out
    const auto at = [&](double a, double b) {
        return Corner{q[0].x + a * (q[1].x - q[0].x) + b * (q[2].x - q[0].x),
                      q[0].y + a * (q[1].y - q[0].y) + b * (q[2].y - q[0].y), 0, 0};
    };
    const Corner part[4] = {at(a0, b0), at(a1, b0), at(a0, b1), at(a1, b1)};
    return moved_box(part, MOVED_PAD_PX, width, height, out);
}

// Whether a pic_w x pic_h picture placed as `q` lands dot for dot on the canvas: no dot is then mixed with the next.
inline bool dot_for_dot(int pic_w, int pic_h, const Corner (&q)[4]) {
    const auto whole = [](double v) { return std::abs(v - std::round(v)) < 1e-3; };
    return whole(q[0].x) && whole(q[0].y) && std::abs(q[1].y - q[0].y) < 1e-3 && std::abs(q[2].x - q[0].x) < 1e-3 &&
           std::abs(q[1].x - q[0].x - (q[1].u - q[0].u) * pic_w) < 1e-3 &&
           std::abs(q[2].y - q[0].y - (q[2].v - q[0].v) * pic_h) < 1e-3;
}

// moved_in_quad for each box a list changed in. A picture's texture repeats at its edges, so where its dots are mixed a
// change at one edge also shows, faintly, in the last dots of the opposite one.
inline bool moved_in_list(const std::vector<Cut> &cuts, int pic_w, int pic_h, const Corner (&q)[4], int width,
                          int height, std::vector<float> &out) {
    const bool mixed = !dot_for_dot(pic_w, pic_h, q);
    constexpr int EDGE = 2;
    for (const Cut &cut : cuts) {
        if (!moved_in_quad(cut, pic_w, pic_h, q, width, height, out)) return false;
        if (!mixed) continue;
        std::vector<Cut> across = {cut};
        if (cut.x0 < EDGE) across.push_back({pic_w - EDGE, cut.y0, pic_w, cut.y1});
        if (cut.x1 > pic_w - EDGE) across.push_back({0, cut.y0, EDGE, cut.y1});
        for (size_t i = 0, sides = across.size(); i < sides; ++i) {
            const Cut c = across[i];
            if (c.y0 < EDGE) across.push_back({c.x0, pic_h - EDGE, c.x1, pic_h});
            if (c.y1 > pic_h - EDGE) across.push_back({c.x0, 0, c.x1, EDGE});
        }
        for (size_t i = 1; i < across.size(); ++i) {
            if (!moved_in_quad(across[i], pic_w, pic_h, q, width, height, out)) return false;
        }
    }
    return true;
}

// Next-level item 7: where the canvas changed since engine frame `since`, as boxes (x0, y0, x1, y1, shares 0..1 of
// the canvas) added to `out`, for the encoder (sc::writer_regions): it spends its bits there and fewer on what stood
// still. Walks the canvas's own items (and sprigs laid straight over it): one whose source or sprig has a new
// picture after `since` (changed_at), or that moves by itself (Scroll, a live shader, the Background filter), adds
// the box around its picture. False = no hint: a change it can't place (a turn, a spin, a move, a tilt, a picture
// whose size isn't known yet) or too many boxes. The caller says no hint too when everything changed after `since`.
// A source drawn from a list adds boxes only round what changed in the list (list_moved).
// R: the compositor's Renderer (snap, laid_over, shown_by, piece_for, first_shown, list_moved); P: its Piece.
template <typename P, typename R, typename Map>
bool moved_boxes(R &r, const sc_item *items, int count, int width, int height, const Map &changed_at, uint64_t since,
                 std::vector<float> &out, int depth = 0) {
    if (depth > 16 || width < 1 || height < 1) return false;
    std::vector<Cut> in_list;
    auto after = [&](uint64_t id) {
        auto found = changed_at.find(id);
        return found != changed_at.end() && found->second > since;
    };
    for (int i = r.first_shown(items, count, width, height); i < count; ++i) {
        const sc_item &it = items[i];
        if (const sc_scene *inner = r.laid_over(it, width, height)) {
            if (after(it.part)) return false;
            if (!moved_boxes<P>(r, r.snap.items.data() + inner->first_item, inner->item_count, width, height,
                                changed_at, since, out, depth + 1))
                return false;
            continue;
        }
        const sc_effects *fx = (it.effects >= 0 && static_cast<size_t>(it.effects) < r.snap.effects.size())
                                   ? &r.snap.effects[static_cast<size_t>(it.effects)] : nullptr;
        if (fx && (fx->spin_turns != 0.0f || fx->move_seconds != 0.0f || fx->tilt_spin != 0.0f ||
                   fx->shake_seconds != 0.0f))
            return false;
        bool moved = after(it.source) || (fx && (fx->scroll[0] != 0.0f || fx->scroll[1] != 0.0f ||
                                                 fx->bg_mode != 0 || (fx->shader && fx->shader_live) ||
                                                 fx->flash_seconds != 0.0f));
        if (!moved && it.part) {
            std::set<uint64_t> seen;
            uint64_t why = 0;
            moved = after(it.part) || !still_walk_if(r.snap, it.part, after, seen, 0, why);
        }
        if (!moved) continue;
        if (fx && (fx->tilt[0] != 0.0f || fx->tilt[1] != 0.0f || fx->tilt[2] != 0.0f)) return false;
        P p;
        if (!r.piece_for(r.shown_by(it), p) || p.size_w < 1 || p.size_h < 1) return false;
        Corner q[4];
        if (!item_quad(it, p.size_w, p.size_h, q)) continue;  // nothing of it shows
        if (!fx && !it.part && r.list_moved(it.source, since, in_list)) {  // drawn from a list: only where that changed
            if (!moved_in_list(in_list, p.size_w, p.size_h, q, width, height, out)) return false;
            continue;
        }
        double pad = MOVED_PAD_PX + (fx && fx->halo_count > 0 ? MOVED_HALO_PX : 0.0);
        for (int k = 0; fx && k < std::min<int>(fx->halo_count, SC_MAX_HALOS); ++k) {  // a big one, also turned
            const sc_halo &halo = fx->halos[k];
            pad = std::max(pad, 1.5 * (halo.radius + 2.0) + std::hypot(halo.offset[0], halo.offset[1]) + 2.0);
        }
        if (!moved_box(q, pad, width, height, out)) return false;
    }
    return true;
}

inline bool cuts_on() {
    static const bool on = !env_says_off("SPRIGCAST_WHOLE_REDRAWS");
    return on;
}

inline bool list_cuts_on() {
    static const bool on = cuts_on() && !env_says_off("SPRIGCAST_WHOLE_LISTS");
    return on;
}

// A list about to be drawn (in_drawn set: its pictures are plain sources): what changed since its last drawing is
// noted in `last`, and with true only `cuts` need drawing again (none: its picture stands as it is). Pieces that are
// the same, with the same picture, in the same order leave the picture as it was; every other one, as it was and as it
// is now, is in a box. A piece counts as changed when its picture is new (changed_at: the engine notes every picture a
// list can use there). R and P as moved_boxes'.
template <typename P, typename R, typename Map>
bool list_cuts(R &r, const std::vector<sc_item> &items, bool faces, int width, int height, const Map &changed_at,
               uint64_t all_changed_at, uint64_t frame, double time, ListDrawn &last, std::vector<Cut> &cuts) {
    cuts.clear();
    if (!frame || !list_cuts_on()) {  // (a device used on its own counts no frames)
        last = ListDrawn();
        return false;
    }
    std::vector<ListDrawn::Was> now;
    now.reserve(items.size());
    for (const sc_item &it : items) {
        ListDrawn::Was w = {it, 0, 0, {}};
        P p;
        Corner q[4];
        if (r.piece_for(it, p)) {
            w.w = p.size_w;
            w.h = p.size_h;
            if (item_quad(it, p.size_w, p.size_h, q)) {
                double x0 = q[0].x, y0 = q[0].y, x1 = q[0].x, y1 = q[0].y;
                for (int k = 1; k < 4; ++k) {
                    x0 = std::min(x0, q[k].x);
                    y0 = std::min(y0, q[k].y);
                    x1 = std::max(x1, q[k].x);
                    y1 = std::max(y1, q[k].y);
                }
                const auto px = [](double v, int most) {  // (whole pixels and two more: its edges, and a canvas's
                    return static_cast<int>(std::clamp(v, 0.0, static_cast<double>(most)));  // look at its neighbours)
                };
                w.box = {px(std::floor(x0) - 2, width), px(std::floor(y0) - 2, height), px(std::ceil(x1) + 2, width),
                         px(std::ceil(y1) + 2, height)};
            }
        }
        now.push_back(w);
    }
    bool whole = !last.frame || last.width != width || last.height != height || faces || last.faces ||
                 all_changed_at > last.frame;
    if (!whole) {
        const auto box = [&cuts](const ListDrawn::Was &w) {
            if (w.box.x1 > w.box.x0 && w.box.y1 > w.box.y0) cuts.push_back(w.box);
        };
        const auto same = [&](const ListDrawn::Was &a, const ListDrawn::Was &b) {
            if (a.w != b.w || a.h != b.h || std::memcmp(&a.item, &b.item, sizeof(sc_item)) != 0) return false;
            auto found = changed_at.find(a.item.source);
            return found == changed_at.end() || found->second <= last.frame;
        };
        constexpr size_t LOOK_AHEAD = 64;
        size_t old = 0;
        for (const ListDrawn::Was &w : now) {
            size_t at = old;
            const size_t end = std::min(last.was.size(), old + LOOK_AHEAD);
            while (at < end && !same(last.was[at], w)) ++at;
            if (at >= end) {
                box(w);
                continue;
            }
            for (; old < at; ++old) box(last.was[old]);
            ++old;
        }
        for (; old < last.was.size(); ++old) box(last.was[old]);
        join_cuts(cuts);
        whole = !cuts_worth(cuts, width, height);
    }
    if (whole) cuts.clear();
    last.step({frame, whole, cuts});
    last.was = std::move(now);
    last.width = width;
    last.height = height;
    last.faces = faces;
    last.frame = frame;
    if (!whole && time >= last.whole_at && time - last.whole_at < WHOLE_EVERY_S) return true;
    last.whole_at = time;
    return false;
}

// Where everything on a canvas sits, as one number: the first item that shows and the size of each picture (an item's
// place follows from its numbers, which only change with the snapshot, and its picture's size). A picture that came,
// went or changed size since the canvas was drawn leaves something behind outside its new box: the number differs, and
// the canvas is drawn whole. R and P as moved_boxes'.
template <typename P, typename R>
uint64_t places_key(R &r, const sc_item *items, int count, int width, int height,
                    uint64_t key = 1469598103934665603ull, int depth = 0) {
    const auto mix = [&key](uint64_t value) { key = (key ^ value) * 1099511628211ull; };  // FNV-1a
    const int first = r.first_shown(items, count, width, height);
    mix(static_cast<uint64_t>(first) + 1);
    for (int i = first; i < count; ++i) {
        const sc_item &it = items[i];
        if (const sc_scene *inner = depth < 16 ? r.laid_over(it, width, height) : nullptr) {
            mix(it.part);
            key = places_key<P>(r, r.snap.items.data() + inner->first_item, inner->item_count, width, height, key,
                                depth + 1);
            continue;
        }
        P p;
        const bool there = r.piece_for(r.shown_by(it), p);
        mix(there ? static_cast<uint64_t>(p.size_w) + 1 : 0);
        mix(there ? static_cast<uint64_t>(p.size_h) + 1 : 0);
    }
    return key;
}

// The boxes a canvas needs drawing in, `last` being what its picture was drawn from; true: only those (`out`, none when
// nothing it shows changed), false: all of it. `last` is moved on to this frame either way, for the caller to clear when
// the drawing fails. Its sprigs' pictures must be drawn already. Snap/R/P as above.
template <typename P, typename R, typename Map>
bool cuts_since(R &r, uint64_t scene_id, const sc_scene &scene, int width, int height, const Map &changed_at,
                uint64_t all_changed_at, uint64_t frame, double time, CanvasDrawn &last, std::vector<Cut> &out) {
    out.clear();
    const CanvasDrawn was = last;
    last = CanvasDrawn();
    if (!frame || !cuts_on()) return false;
    const sc_item *items = r.snap.items.data() + scene.first_item;
    last = {scene_id, frame, places_key<P>(r, items, scene.item_count, width, height), time};
    if (!was.frame || was.frame >= frame || was.scene != scene_id || was.places != last.places ||
        all_changed_at > was.frame || time < was.whole || time - was.whole >= WHOLE_EVERY_S)
        return false;
    std::vector<float> boxes;
    if (!moved_boxes<P>(r, items, scene.item_count, width, height, changed_at, was.frame, boxes) ||
        !cuts_from(boxes, width, height, out)) {
        out.clear();
        return false;
    }
    last.whole = was.whole;
    return true;
}

}  // namespace sc
