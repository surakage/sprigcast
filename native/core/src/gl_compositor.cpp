// The compositor in OpenGL, for macOS and Linux (docs/native-engine.md "Mac and Linux", step 2): sources'
// pictures, colour looks, shape pictures and a frozen snapshot of the blooms, drawn with the shaders in
// shader_gl.h and the same layout arithmetic as the Direct3D 11 compositor (compose_math.h). The scene walk below is compositor.cpp's, step for
// step: change one, change the other (tests/test_native_compositor.py draws the same pictures with both).
//
// An item's own shader (the Prism plugin) is drawn here as in compositor.cpp, from the GLSL core/shader_files.py
// glsl_engine writes. The Background filter's person is found on the processor (gl_person.h), not in compute shaders.
#include "compose_math.h"
#include "memory_cap.h"
#include "face_finder.h"
#include "gl_face_draw.h"
#include "gl_face_snap.h"
#include "gl_internal.h"
#include "gl_person.h"
#include "shader_gl.h"

#include <algorithm>
#include <array>
#include <chrono>
#include <ctime>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <set>

using namespace sc;
using namespace sc::gl;

namespace {

constexpr int SHADER_FIRST_OWN = 5;  // core/shader_files.py FIRST_USER: the slots before it are the engine's
constexpr int SHADER_SLOTS_ALL = SHADER_FIRST_OWN + SC_SHADER_SLOTS;
constexpr int SHADER_ROOM_MAX = 4096;  // the most a stretched picture is drawn at for its look (compositor.cpp)

// core/shader_files.py GLSL_VERTEX: the whole picture, sc_uv (0, 0) at its top left.
const char ITEM_SHADER_VERTEX[] = R"GLSL(
#version 330
out vec2 sc_uv;
void main() {
    vec2 corner = vec2(float(gl_VertexID & 1), float(gl_VertexID >> 1));
    sc_uv = corner;
    gl_Position = vec4(corner * 2.0 - 1.0, 0.0, 1.0);
}
)GLSL";

constexpr double SHADED_KEPT_S = 30.0;  // a picture through an item's shader (two whole ones) no item shows stays this long

double seconds_steady() {
    return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

}  // namespace

namespace {

// What one quad is drawn with: the Direct3D compositor's constant buffer, float4 for float4, so draw_piece below
// fills it exactly as compositor.cpp does; push() hands it to the GLSL program's uniforms.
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

struct Piece {
    GLuint texture = 0;
    int tex_w = 0, tex_h = 0;     // what is sampled
    int pic_w = 0, pic_h = 0;     // planar: the picture's size
    int planar = 0;
    bool premul = false;
    float yuv[3] = {0, 0, 0};
    double detail = 0;            // picture pixels per layout pixel, 0 = none
    int size_w = 0, size_h = 0;   // the size the item is laid out with
    bool opaque = false;          // a source with no see-through pixels (sc::opaque_format)
    uint64_t from = 0;            // the source it is (0: a sprig's or a list's picture)
    bool nothing = false;         // no pixel of it shows (sc::nothing_in)
};

// A source's bytes as they came, read in the right order when sampled.
void set_swizzle(int format) {
    GLint rgba[4] = {GL_RED, GL_GREEN, GL_BLUE, GL_ALPHA};
    switch (format) {
        case SC_FMT_BGRA: case SC_FMT_PBGRA: rgba[0] = GL_BLUE; rgba[2] = GL_RED; break;
        case SC_FMT_RGB: rgba[3] = GL_ONE; break;
        case SC_FMT_BGR: case SC_FMT_BGRX: rgba[0] = GL_BLUE; rgba[2] = GL_RED; rgba[3] = GL_ONE; break;
        default: break;
    }
    glTexParameteriv(GL_TEXTURE_2D, GL_TEXTURE_SWIZZLE_RGBA, rgba);
}

void sampling(GLenum target, GLint wrap) {
    glTexParameteri(target, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(target, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(target, GL_TEXTURE_WRAP_S, wrap);
    glTexParameteri(target, GL_TEXTURE_WRAP_T, wrap);
    if (target == GL_TEXTURE_3D) glTexParameteri(target, GL_TEXTURE_WRAP_R, wrap);
    glTexParameteri(target, GL_TEXTURE_MAX_LEVEL, 0);
}

void sampler_units(Program &p) {
    glUniform1i(p.where("tex"), 0);
    glUniform1i(p.where("lut"), 1);
    glUniform1i(p.where("mask"), 2);
    glUniform1i(p.where("person_mask"), 3);
    glUniform1i(p.where("backdrop"), 4);
}

// The program for a plain picture where the CPU draws, or null for the whole one. Up to Mesa 23 (Ubuntu 22.04's)
// llvmpipe works out both sides of every "if" for every pixel, so a plain 1080p picture paid for the blur, the keys and
// each shape too: 300 ms, a second and more for a bloom. Here those are fixed at off, and the compiler drops them. A
// graphics card skips them by itself. SPRIGCAST_ONE_SHADER=1: the whole program for everything.
Program *quick_program(sc_device &dev, const DrawConstants &k) {
    static const bool off = sc::env_says_off("SPRIGCAST_ONE_SHADER");
    if (off || !dev.context || !dev.context->software) return nullptr;
    // sharpen, key_mode, hue, use_lut, shape, blur, pixelate, sil, bg_mode
    if (k.p1[1] != 0 || k.p1[2] != 0 || k.p3[0] != 0 || k.p3[2] != 0 || k.p4[0] != 0 || k.p5[1] != 0 || k.p5[2] != 0 ||
        k.p6[0] != 0 || k.p7[0] != 0)
        return nullptr;
    const int planar = static_cast<int>(k.p0[2]);
    const bool fine = k.yuv4[3] > 0.5f;
    Program &p = dev.comp.quick[planar * 2 + (fine ? 1 : 0)];
    if (p.id) return &p;
    if (p.failed) return nullptr;
    std::string text = GLSL_FRAGMENT_SHADER;
    const auto fix = [&](const std::string &type, const std::string &name, const std::string &value) {
        const std::string was = "uniform " + type + " " + name + ";";
        const size_t at = text.find(was);
        if (at != std::string::npos) text.replace(at, was.size(), "const " + type + " " + name + " = " + value + ";");
    };
    for (const char *name : {"key_mode", "shape", "sil", "bg_mode", "blur_kind"}) fix("int", name, "0");
    for (const char *name : {"sharpen", "hue", "blur", "pixelate"}) fix("float", name, "0.0");
    fix("bool", "use_lut", "false");
    fix("int", "planar", std::to_string(planar));
    fix("bool", "fine", fine ? "true" : "false");
    std::string why;
    p.id = sc::gl::program(GLSL_VERTEX_SHADER, text.c_str(), why);
    p.failed = !p.id;
    if (p.failed) {
        sc::log_line(SC_LOG_WARNING, "engine: the quick drawing for plain pictures wasn't made (" + why + ")");
        return nullptr;
    }
    glUseProgram(p.id);
    sampler_units(p);
    return &p;
}

// Blending: "over", the canvas keeping premultiplied colour.
void set_compositor_state(sc_device &dev) {
    glEnable(GL_BLEND);
    glBlendEquation(GL_FUNC_ADD);
    glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
    glDisable(GL_DEPTH_TEST);
    glDisable(GL_CULL_FACE);
    glDisable(GL_SCISSOR_TEST);
    Program &p = dev.comp.program;
    glUseProgram(p.id);
    glBindVertexArray(p.vao);
    glBindBuffer(GL_ARRAY_BUFFER, p.vbo);
    sampler_units(p);
}

// Apple's own OpenGL (an Apple chip, or its software renderer) doesn't draw a cut picture as it draws a whole one: the
// Apple chip runner had pixels wrong by up to 255 (2026-12-25), so canvases are drawn whole there. Macs with Intel, AMD
// or NVIDIA graphics name those. SPRIGCAST_WHOLE_REDRAWS=0 cuts on Apple's too, to measure it.
bool cuts_right_here(const sc_device &dev) {
    if (!dev.context || dev.context->renderer.rfind("Apple", 0) != 0) return true;
    const char *said = std::getenv("SPRIGCAST_WHOLE_REDRAWS");
    return said && *said == '0';
}

struct Renderer {
    sc_device &dev;
    const Snapshot &snap;
    double time;
    bool in_drawn = false;  // drawing a list: its pictures are plain sources, never another list
    bool shading = false;   // drawing a picture plain for its shader (no shader on that one)
    int target_w = 0, target_h = 0;
    std::vector<uint64_t> through;  // the sprigs being drawn straight onto the target right now (see laid_over)
    // The piece being drawn leans in depth (the Tilt plugin): its corners, and its halos', go through tilt_point.
    const sc_effects *lean = nullptr;
    double lean_x = 0, lean_y = 0, lean_size = 0;
    // The face finder (gl_face_snap.h): the live bloom being drawn, and the sprig or bloom drawn into now.
    uint64_t face_scene = 0, face_parent = 0;
    // Drawing only where the canvas changed (redraw.h): the boxes, and the canvas they are for (never what is drawn
    // on the way there: a sprig's picture, a look's, the person finder's).
    const std::vector<sc::Cut> *cuts = nullptr;
    GLuint cut_fbo = 0, target_fbo = 0;

    Renderer(sc_device &d, const Snapshot &s, double t) : dev(d), snap(s), time(t) {}

    // compositor.cpp Renderer::laid_over: a sprig only laid over the whole target as it is has its items drawn
    // straight onto the target.
    const sc_scene *laid_over(const sc_item &it, int width, int height) const {
        if (!it.part || in_drawn || it.effects >= 0 || it.fade < 1.0f || it.rotation != 0.0f) return nullptr;
        auto found = snap.by_id.find(it.part);
        if (found == snap.by_id.end()) return nullptr;
        const sc_scene &part = snap.scenes[found->second];
        if (part.width != width || part.height != height || width < 1 || height < 1) return nullptr;
        if (through.size() >= 16 || std::find(through.begin(), through.end(), it.part) != through.end())
            return nullptr;
        return fills(it, part.width, part.height, width, height) ? &part : nullptr;
    }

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

    // compositor.cpp Renderer::shown_by: the item whose picture a sprig's placement really shows.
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
                if (!piece_for(only, p) || !p.texture) break;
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
                if (!t.texture.id) return false;
                p.texture = t.texture.id;
                p.tex_w = p.size_w = t.width();
                p.tex_h = p.size_h = t.height();
                p.premul = true;
                return true;
            }
        }
        if (it.part) {
            auto found = comp.parts.find(it.part);
            if (found == comp.parts.end()) return false;
            const Target &t = found->second;
            p.texture = t.texture.id;
            p.tex_w = p.size_w = t.width();
            p.tex_h = p.size_h = t.height();
            p.premul = true;
            return true;
        }
        auto found = comp.sources.find(it.source);
        if (found == comp.sources.end()) return false;
        const Source &s = found->second;
        p.texture = s.texture.id;
        p.tex_w = s.data_w;
        p.tex_h = s.data_h;
        p.pic_w = s.pic_w;
        p.pic_h = s.pic_h;
        p.planar = s.planar;
        p.opaque = sc::opaque_format(s.format, s.planar);
        p.from = it.source;
        p.nothing = s.nothing;
        std::memcpy(p.yuv, s.yuv, sizeof p.yuv);
        p.premul = s.format == SC_FMT_PBGRA || s.premultiplied;
        p.size_w = s.layout_w;
        p.size_h = s.layout_h;
        if (s.layout_w > 0 && std::abs(static_cast<double>(s.pic_w) / s.layout_w - 1.0) > 1e-3)
            p.detail = static_cast<double>(s.pic_w) / s.layout_w;
        return true;
    }

    // The quad's numbers to the program, and the quad drawn.
    void draw(const DrawConstants &flat) {
        DrawConstants k = flat;
        for (int i = 0; i < 4; ++i) {
            k.corner_w[i] = 1.0f;
            if (lean) tilt_point(*lean, lean_x, lean_y, lean_size, time, k.corners[i], k.corner_w[i]);
        }
        Program *quick = quick_program(dev, k);
        Program &p = quick ? *quick : dev.comp.program;
        if (!dev.comp.quick.empty()) glUseProgram(p.id);  // (else it's the one in use already)
        glBufferSubData(GL_ARRAY_BUFFER, 0, sizeof k.corners, k.corners);
        glUniform2f(p.where("canvas_size"), k.canvas_quad[0], k.canvas_quad[1]);
        glUniform2f(p.where("quad_size"), k.canvas_quad[2], k.canvas_quad[3]);
        glUniform4fv(p.where("corner_w"), 1, k.corner_w);
        glUniform1f(p.where("opacity"), k.p0[0]);
        glUniform1i(p.where("premul"), k.p0[1] > 0.5f);
        glUniform1i(p.where("planar"), static_cast<int>(k.p0[2]));
        glUniform3f(p.where("yuv"), k.yuv4[0], k.yuv4[1], k.yuv4[2]);
        glUniform2f(p.where("plane_size"), k.plane_scroll[0], k.plane_scroll[1]);
        glUniform2f(p.where("scroll"), k.plane_scroll[2], k.plane_scroll[3]);
        glUniform1i(p.where("wrap"), k.p1[0] > 0.5f);
        glUniform1i(p.where("fine"), k.yuv4[3] > 0.5f);
        glUniform1f(p.where("sharpen"), k.p1[1]);
        glUniform1i(p.where("key_mode"), static_cast<int>(k.p1[2]));
        glUniform1f(p.where("similarity"), k.p1[3]);
        glUniform3f(p.where("key_color"), k.key4[0], k.key4[1], k.key4[2]);
        glUniform1f(p.where("smoothness"), k.key4[3]);
        glUniform1f(p.where("spill"), k.p2[0]);
        glUniform1f(p.where("gamma"), k.p2[1]);
        glUniform1f(p.where("contrast"), k.p2[2]);
        glUniform1f(p.where("brightness"), k.p2[3]);
        glUniform3f(p.where("luma_key"), k.luma4[0], k.luma4[1], k.luma4[2]);
        glUniform1f(p.where("saturation"), k.luma4[3]);
        glUniform1f(p.where("hue"), k.p3[0]);
        glUniform1f(p.where("fx_opacity"), k.p3[1]);
        glUniform1i(p.where("use_lut"), k.p3[2] > 0.5f);
        glUniform1f(p.where("lut_amount"), k.p3[3]);
        glUniform3f(p.where("tint"), k.tint4[0], k.tint4[1], k.tint4[2]);
        glUniform1f(p.where("lut_size"), k.tint4[3]);
        glUniform1i(p.where("shape"), static_cast<int>(k.p4[0]));
        glUniform1f(p.where("roundness"), k.p4[1]);
        glUniform1i(p.where("stretch"), k.p4[2] > 0.5f);
        glUniform1f(p.where("feather"), k.p4[3]);
        glUniform3f(p.where("border_color"), k.border4[0], k.border4[1], k.border4[2]);
        glUniform1f(p.where("border"), k.border4[3]);
        glUniform1i(p.where("mask_luma"), k.p5[0] > 0.5f);
        glUniform1f(p.where("blur"), k.p5[1]);
        glUniform1f(p.where("pixelate"), k.p5[2]);
        glUniform1f(p.where("blackout"), k.p5[3]);
        glUniform1f(p.where("veil_level"), k.p8[3]);
        glUniform1i(p.where("sil"), static_cast<int>(k.p6[0]));
        glUniform1f(p.where("sil_boost"), k.p6[1]);
        glUniform1f(p.where("sil_px"), k.p6[2]);
        glUniform1i(p.where("bg_mode"), static_cast<int>(k.p7[0]));
        if (k.p7[0] > 0.5f) {
            glUniform1f(p.where("bg_edge"), k.p7[1]);
            glUniform1i(p.where("has_backdrop"), k.p7[2] > 0.5f);
            glUniform1f(p.where("bg_room_light"), k.p7[3]);
            glUniform1f(p.where("bg_cut"), k.p8[0]);
            glUniform1f(p.where("bg_gamma"), k.p8[1]);
            glUniform1f(p.where("bg_light"), k.p8[2]);
            glUniform4fv(p.where("seg_map"), 1, k.seg_map);
            glUniform4fv(p.where("back_map"), 1, k.back_map);
        }
        glUniform4fv(p.where("sil_map"), 1, k.sil_map);
        glUniform4fv(p.where("uv_rect"), 1, k.uv_rect);
        glUniform2f(p.where("sil_radius"), k.sil_radius4[0], k.sil_radius4[1]);
        glUniform4fv(p.where("sil_color"), 1, k.sil_color);
        glUniform1i(p.where("blur_kind"), static_cast<int>(k.blur_more[0]));
        glUniform1f(p.where("blur_angle"), k.blur_more[1]);
        glUniform2f(p.where("blur_edge"), k.blur_more[2], k.blur_more[3]);
        glUniform4fv(p.where("blur_area"), 1, k.blur_area);
        if (!cuts || target_fbo != cut_fbo) {
            glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
            return;
        }
        glEnable(GL_SCISSOR_TEST);
        for (const sc::Cut &cut : *cuts) {
            if (!lean && !sc::cut_meets(cut, k.corners)) continue;
            glScissor(cut.x0, cut.y0, cut.x1 - cut.x0, cut.y1 - cut.y0);  // (a canvas's top row is OpenGL's bottom one)
            glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
        }
        glDisable(GL_SCISSOR_TEST);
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
        if (!piece_for(shown_by(it), p) || !p.texture) return;
        Corner q[4];
        if (!item_quad(it, p.size_w, p.size_h, q)) return;
        const sc_effects &fx = (it.effects >= 0 && static_cast<size_t>(it.effects) < snap.effects.size())
                                   ? snap.effects[static_cast<size_t>(it.effects)] : no_effects();
        if (face_scene && !in_drawn && face::faces_active()) {  // the face finder: a camera, or where a sprig lands
            const sc_item &shown = shown_by(it);
            if (shown.part) {
                Corner whole[4];
                sc::whole_quad(q, whole);
                face::faces_place(face_scene, shown.part, face_parent, face_corners(whole, canvas_w, canvas_h));
            } else if (shown.source) {
                if (dev.comp.face_leaf.size() > 64) dev.comp.face_leaf.clear();
                sc::face::LeafSpot &leaf = dev.comp.face_leaf[{shown.source, face_scene}];
                for (int n = 0; n < 3; ++n) {
                    leaf.u[n] = static_cast<float>(q[n].u);
                    leaf.v[n] = static_cast<float>(q[n].v);
                }
                find_faces(shown.source, p, q, canvas_w, canvas_h);
            }
        }
        if (p.nothing && it.effects < 0) {  // (a border or a glow would still show)
            if (!dev.comp.nothing_said) {
                dev.comp.nothing_said = true;
                sc::log_line(SC_LOG_INFO, "engine: a leaf with nothing in its picture isn't drawn "
                                          "(SPRIGCAST_DRAW_EMPTY=1 draws it)");
            }
            return;
        }
        draw_piece(it.source, it.fade, p, q, fx, canvas_w, canvas_h);
    }

    // A quad's corners as 0 to 1 of the target it's drawn on (top left, top right, bottom left, bottom right).
    static std::array<float, 8> face_corners(const Corner (&q)[4], int canvas_w, int canvas_h) {
        std::array<float, 8> c{};
        for (int i = 0; i < 4; ++i) {
            c[size_t(2 * i)] = static_cast<float>(q[i].x / std::max(1, canvas_w));
            c[size_t(2 * i + 1)] = static_cast<float>(q[i].y / std::max(1, canvas_h));
        }
        return c;
    }

    // compositor.cpp Renderer::find_faces: this camera leaf drawn small and upright for the face finder when a look
    // is due, then the framebuffer drawn into before is bound again.
    void find_faces(uint64_t source, const Piece &p, const Corner (&q)[4], int canvas_w, int canvas_h) {
        const double quad_w = std::hypot(q[1].x - q[0].x, q[1].y - q[0].y);
        const double quad_h = std::hypot(q[2].x - q[0].x, q[2].y - q[0].y);
        const auto corners = face_corners(q, canvas_w, canvas_h);
        auto changed = dev.comp.changed_at.find(source);
        uint64_t frame = changed == dev.comp.changed_at.end() ? 0 : changed->second;
        Piece newest = p;  // the finder looks at the newest picture, also while the one shown waits (face_behind.h)
        double came = 0;
        if (auto from = dev.comp.face_newest.find(source); from != dev.comp.face_newest.end()) {
            frame = from->second.serial;
            came = from->second.came;
            sc_item waiting{};
            waiting.source = from->second.source;
            if (Piece other; waiting.source && piece_for(waiting, other)) newest = other;
        }
        GLint was = 0;
        glGetIntegerv(GL_FRAMEBUFFER_BINDING, &was);
        const int was_w = target_w, was_h = target_h;
        face_snap(dev, source, face_scene, face_parent, quad_w, quad_h, corners, frame, came,
                  [&](GLuint fbo, int w, int h) {
                      bind_target(fbo, w, h);
                      Corner upright[4] = {{0, 0, q[0].u, q[0].v},
                                           {double(w), 0, q[1].u, q[1].v},
                                           {0, double(h), q[2].u, q[2].v},
                                           {double(w), double(h), q[3].u, q[3].v}};
                      draw_piece(0, 1.0, newest, upright, no_effects(), w, h);
                  });
        // Always: making the small target (or its pixel buffers) binds others, also when it then fails (Oak).
        bind_target(static_cast<GLuint>(was), was_w, was_h);
    }

    // compositor.cpp Renderer::shade: the item's picture after its own shader (sc_shader_set, the Prism plugin), as
    // a piece to draw in its place. The picture is drawn plain first (premultiplied RGBA at its own size) when it
    // isn't that already, then through the shader into a picture of the same size; the target drawn into before is
    // bound again. False (the picture is drawn as it is) when the shader isn't there or a texture can't be made.
    // Reads the shader's last timing when the card has it (never waits) and says whether to time this draw. A look
    // averaging over SHADER_TOO_SLOW_MS (most of a 60 fps frame) over SHADER_TIMED draws, and SHADER_OVER_PLAIN
    // times what drawing its item plainly costs on the same device, is turned off: the stream stays smooth, the item
    // drawn as it is, and the log says so. (On a software renderer every draw takes milliseconds; a quick look there
    // costs about what the plain draw does and stays on.)
    static constexpr double SHADER_TOO_SLOW_MS = 10.0;
    static constexpr double SHADER_OVER_PLAIN = 4.0;
    static constexpr int SHADER_TIMED = 30;
    // The first few timings of a look are left out: they include the driver finishing the shader on its first use
    // (hundreds of ms on Apple's software renderer), and one of those in the eased average kept even a quick look
    // above SHADER_TOO_SLOW_MS for all of SHADER_TIMED draws, so it was turned off (macOS CI, 2026-12-10).
    static constexpr int SHADER_WARMING = 3;
    static bool query_ms(GLuint query, double &ms) {
        GLint ready = 0;
        glGetQueryObjectiv(query, GL_QUERY_RESULT_AVAILABLE, &ready);
        if (!ready) return false;
        GLuint64 ns = 0;
        glGetQueryObjectui64v(query, GL_QUERY_RESULT, &ns);
        ms = static_cast<double>(ns) / 1e6;
        return true;
    }
    ItemShader *plain_to_time = nullptr;  // set by shade() when its look was timed: draw_piece times the plain draw
    bool time_shader(ItemShader &prog, uint64_t id) {
        if (!prog.timer) glGenQueries(1, &prog.timer);
        if (!prog.plain_timer) glGenQueries(1, &prog.plain_timer);
        if (!prog.timer || !prog.plain_timer) return false;
        if (prog.timing || prog.plain_timing) {
            double ms = 0, plain = 0;
            if (prog.timing && !query_ms(prog.timer, ms)) return false;
            if (prog.plain_timing && !query_ms(prog.plain_timer, plain)) return false;
            const bool had_plain = prog.plain_timing;
            prog.timing = prog.plain_timing = false;
            if (prog.warming < SHADER_WARMING) {
                ++prog.warming;
                return true;
            }
            prog.gpu_ms = prog.timed ? prog.gpu_ms + (ms - prog.gpu_ms) * 0.1 : ms;
            if (had_plain) prog.plain_ms = prog.timed ? prog.plain_ms + (plain - prog.plain_ms) * 0.1 : plain;
            if (++prog.timed >= SHADER_TIMED && prog.gpu_ms > SHADER_TOO_SLOW_MS &&
                prog.gpu_ms > SHADER_OVER_PLAIN * prog.plain_ms) {
                prog.too_slow = true;
                char text[200];
                std::snprintf(text, sizeof text,
                              "engine: a look (shader %llu) takes %.1f ms of the graphics card a frame; it's turned "
                              "off so the stream stays smooth (its item is drawn without it)",
                              static_cast<unsigned long long>(id), prog.gpu_ms);
                log_line(SC_LOG_WARNING, text);
                return false;
            }
        }
        return true;
    }

    bool shade(uint64_t source, const Piece &p, const sc_effects &fx, Piece &out) {
        auto &comp = dev.comp;
        if (shading || !p.texture) return false;
        auto shader = comp.shaders.find(fx.shader);
        if (shader == comp.shaders.end() || !shader->second.id || shader->second.too_slow) return false;
        int w = p.planar ? p.pic_w : p.tex_w, h = p.planar ? p.pic_h : p.tex_h;
        if (w < 1 || h < 1) return false;
        const bool stretched = !p.planar && p.size_w > w && p.size_h > h;  // compositor.cpp's rows 101, 102
        if (stretched) {
            w = std::min(p.size_w, SHADER_ROOM_MAX);
            h = std::min(p.size_h, SHADER_ROOM_MAX);
        }
        if (comp.shaded.size() > (sc::small_memory() ? 16u : 256u)) comp.shaded.clear();  // memory_cap.h
        Shaded &s = comp.shaded[std::make_pair(source, fx.shader)];
        if (s.started < 0) s.started = time;
        s.used = seconds_steady();
        uint64_t key = 1469598103934665603ull;  // FNV-1a over what the shaded picture is made from
        const auto key_in = [&key](const void *data, size_t size) {
            const auto *bytes = static_cast<const uint8_t *>(data);
            for (size_t i = 0; i < size; ++i) key = (key ^ bytes[i]) * 1099511628211ull;
        };
        key_in(fx.shader_numbers, sizeof fx.shader_numbers);
        if (fx.shader_live) key_in(&time, sizeof time);  // one that reads no time draws the same picture each frame
        key_in(&p.texture, sizeof p.texture);
        const auto shaded_piece = [&] {
            out = Piece{};
            out.texture = s.out.texture.id;
            out.tex_w = w;
            out.tex_h = h;
            out.premul = true;
            out.detail = stretched ? 0 : p.detail;  // stretched: drawn at its laid-out size already
            out.size_w = p.size_w;
            out.size_h = p.size_h;
        };
        if (comp.frame && s.stamp == key && s.out.texture.id && s.out.width() == w && s.out.height() == h &&
            (s.frame == comp.frame ||
             (p.from && sc::shade_still(comp.changed_at, comp.all_changed_at, p.from, s.frame, comp.frame,
                                        fx.shader_live)))) {
            // drawn already this frame (the same item on another canvas), or its picture and look still stand
            shaded_piece();
            return true;
        }
        GLint was = 0;  // before make_target, which binds the framebuffer it makes
        glGetIntegerv(GL_FRAMEBUFFER_BINDING, &was);
        const bool plain = !stretched && !p.planar && p.premul;
        if (!plain && (s.flat.width() != w || s.flat.height() != h) && make_target(w, h, s.flat) != SC_OK) {
            glBindFramebuffer(GL_FRAMEBUFFER, static_cast<GLuint>(was));
            return false;
        }
        if ((s.out.width() != w || s.out.height() != h) && make_target(w, h, s.out) != SC_OK) {
            glBindFramebuffer(GL_FRAMEBUFFER, static_cast<GLuint>(was));
            return false;
        }
        const int was_w = target_w, was_h = target_h;
        GLuint picture = p.texture;
        if (!plain) {
            bind_target(s.flat.fbo, w, h);
            glClearColor(0, 0, 0, 0);
            glClear(GL_COLOR_BUFFER_BIT);
            Corner q[4] = {{0, 0, 0, 0}, {double(w), 0, 1, 0}, {0, double(h), 0, 1}, {double(w), double(h), 1, 1}};
            Piece whole = p;
            whole.detail = 0;
            shading = true;
            draw_piece(0, 1.0, whole, q, no_effects(), w, h);
            shading = false;
            picture = s.flat.texture.id;
        }

        // The numbers: the engine's own in the first slots (core/shader_files.py SLOTS), then the file's, as the
        // Direct3D engine's cbuffer (the GLSL reads floats by their bits).
        uint32_t numbers[SHADER_SLOTS_ALL][4] = {};
        uint64_t stamp = 1469598103934665603ull;  // FNV-1a: rand_f changes with what the picture is made from
        const auto mix = [&stamp](const void *data, size_t size) {
            const auto *bytes = static_cast<const uint8_t *>(data);
            for (size_t i = 0; i < size; ++i) stamp = (stamp ^ bytes[i]) * 1099511628211ull;
        };
        mix(fx.shader_numbers, sizeof fx.shader_numbers);
        mix(&time, sizeof time);
        mix(&picture, sizeof picture);
        const float since = static_cast<float>(time - s.started);
        const std::time_t now = std::time(nullptr);
        std::tm clock{};
        localtime_r(&now, &clock);
        uint64_t start_bits = 0;
        std::memcpy(&start_bits, &s.started, sizeof start_bits);
        const uint64_t who = source * 0x9E3779B97F4A7C15ull ^ fx.shader;
        const float engine_own[SHADER_FIRST_OWN][4] = {
            {static_cast<float>(time), share_of(stamp), share_of(who), share_of(who ^ start_bits)},
            {static_cast<float>(w), static_cast<float>(h), 1.0f / w, 1.0f / h},
            {0, 0, 1, 1},
            {clock.tm_hour * 3600.0f + clock.tm_min * 60.0f + clock.tm_sec, 0 /* loops: the int 0 */, since, since},
            {since, since, 0, 0},
        };
        std::memcpy(numbers, engine_own, sizeof engine_own);
        std::memcpy(numbers[SHADER_FIRST_OWN], fx.shader_numbers, sizeof fx.shader_numbers);

        if (!comp.shade_sampler) {
            const float clear[4] = {0, 0, 0, 0};
            glGenSamplers(1, &comp.shade_sampler);
            glSamplerParameteri(comp.shade_sampler, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
            glSamplerParameteri(comp.shade_sampler, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
            glSamplerParameteri(comp.shade_sampler, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_BORDER);
            glSamplerParameteri(comp.shade_sampler, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_BORDER);
            glSamplerParameterfv(comp.shade_sampler, GL_TEXTURE_BORDER_COLOR, clear);
        }
        ItemShader &prog = shader->second;
        bind_target(s.out.fbo, w, h);
        glDisable(GL_BLEND);
        glUseProgram(prog.id);
        if (prog.slots >= 0) glUniform4uiv(prog.slots, SHADER_SLOTS_ALL, &numbers[0][0]);
        if (prog.image >= 0) glUniform1i(prog.image, 0);
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, picture);
        glBindSampler(0, comp.shade_sampler);
        const bool time_it = time_shader(prog, fx.shader);
        if (time_it) glBeginQuery(GL_TIME_ELAPSED, prog.timer);
        glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
        if (time_it) {
            glEndQuery(GL_TIME_ELAPSED);
            prog.timing = true;
            plain_to_time = &prog;
        }
        glBindSampler(0, 0);
        set_compositor_state(dev);
        bind_target(static_cast<GLuint>(was), was_w, was_h);

        s.frame = comp.frame;
        s.stamp = key;
        shaded_piece();
        return true;
    }

    // compositor.cpp Renderer::find_person: the person in this picture (the Background filter), a new mask asked for
    // when one is due. This renderer's target and program are set again after.
    bool find_person(uint64_t source, const Piece &p, bool room, float blur, float steady, PersonViews &out) {
        const int pic_w = p.detail > 0 ? p.size_w : (p.planar ? p.pic_w : p.tex_w);
        const int pic_h = p.detail > 0 ? p.size_h : (p.planar ? p.pic_h : p.tex_h);
        uint32_t blur_bits = 0;  // the same source with another blur keeps a room of its own
        std::memcpy(&blur_bits, &blur, sizeof blur_bits);
        const uint64_t key = source ^ (room ? 0x9E3779B97F4A7C15ull ^ (uint64_t{blur_bits} << 21) : 0);
        GLint was = 0;
        glGetIntegerv(GL_FRAMEBUFFER_BINDING, &was);
        const int was_w = target_w, was_h = target_h;
        const bool ok = person_find(dev, key, pic_w, pic_h, room, blur, steady,
                                    [&](GLuint fbo, int w, int h, const float (&map)[4]) {
                                        set_compositor_state(dev);
                                        bind_target(fbo, w, h);
                                        Corner q[4] = {{map[2] * w, map[3] * h, 0, 0},
                                                       {(map[2] + map[0]) * w, map[3] * h, 1, 0},
                                                       {map[2] * w, (map[3] + map[1]) * h, 0, 1},
                                                       {(map[2] + map[0]) * w, (map[3] + map[1]) * h, 1, 1}};
                                        draw_piece(0, 1.0, p, q, no_effects(), w, h);
                                    }, out);
        set_compositor_state(dev);
        bind_target(static_cast<GLuint>(was), was_w, was_h);
        return ok;
    }

    // compositor.cpp Renderer::draw_piece.
    void draw_piece(uint64_t source, double fade, const Piece &given, Corner (&q)[4], const sc_effects &fx,
                    int canvas_w, int canvas_h) {
        auto &comp = dev.comp;
        Piece made;
        plain_to_time = nullptr;
        const Piece &p = (fx.shader && shade(source, given, fx, made)) ? made : given;
        ItemShader *const timing_plain = plain_to_time;
        plain_to_time = nullptr;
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

        if (fx.shake_seconds > 0.0f) shake_quad(fx, time - began_at(comp.shakes, source, fx.shake_run, time), q);
        double veil_level = 0.0, veil_amount = fx.blackout;
        if (fx.flash_seconds > 0.0f)
            veil(flash_share(fx, time - began_at(comp.flashes, source, fx.flash_run, time)), fx.flash_level, fx.blackout,
                 veil_level, veil_amount);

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
        set4(k.p0, fade, p.premul ? 1 : 0, p.planar, 0);
        set4(k.yuv4, p.yuv[0], p.yuv[1], p.yuv[2],
             drawn_bigger(q, p.planar ? p.pic_w : p.tex_w, p.planar ? p.pic_h : p.tex_h) ? 1 : 0);
        const bool moving = fx.scroll[0] != 0.0f || fx.scroll[1] != 0.0f;
        const double w = std::max(1, pic_w), h = std::max(1, pic_h);
        set4(k.plane_scroll, p.planar ? p.pic_w : 0, p.planar ? p.pic_h : 0,
             wrap01(fx.scroll[0] * time / w), wrap01(fx.scroll[1] * time / h));
        set4(k.p1, moving ? 1 : 0, fx.sharpen, fx.key_mode, fx.similarity);
        set4(k.key4, fx.key_color[0], fx.key_color[1], fx.key_color[2], fx.smoothness);
        set4(k.p2, fx.spill, fx.gamma, fx.contrast, fx.brightness);
        set4(k.luma4, fx.luma[0], fx.luma[1], fx.luma[2], fx.saturation);

        GLuint look = 0;
        int look_size = 0;
        if (fx.lut) {
            auto found = comp.looks.find(fx.lut);
            if (found != comp.looks.end()) {
                look = found->second.texture.id;
                look_size = found->second.size;
            }
        }
        set4(k.p3, fx.hue, fx.opacity, look ? 1 : 0, fx.lut_amount);
        set4(k.tint4, fx.tint[0], fx.tint[1], fx.tint[2], look_size);
        int shape = fx.shape;
        GLuint mask = 0;
        bool mask_luma = false;
        if (shape == 7) {
            auto found = fx.mask ? comp.masks.find(fx.mask) : comp.masks.end();
            if (found == comp.masks.end()) {
                shape = 0;
            } else {
                mask = found->second.texture.id;
                mask_luma = found->second.luma;
            }
        }
        set4(k.p4, shape, fx.roundness, fx.stretch ? 1 : 0, fx.feather);
        set4(k.border4, fx.border_color[0], fx.border_color[1], fx.border_color[2], fx.border);
        set4(k.p5, mask_luma ? 1 : 0, blur, pixelate, veil_amount);
        set4(k.blur_more, fx.blur_kind, fx.blur_angle * PI / 180.0, fx.blur_area[0], fx.blur_area[5]);
        set4(k.blur_area, fx.blur_area[1], fx.blur_area[2], fx.blur_area[3], fx.blur_area[4]);

        // The Background filter: the person found (gl_person.h), the room blurred or a picture.
        PersonViews seg;
        GLuint behind = 0;
        if (fx.bg_mode >= SC_BACKGROUND_REMOVE && fx.bg_mode <= SC_BACKGROUND_PICTURE &&
            find_person(source, p, fx.bg_mode == SC_BACKGROUND_BLUR, fx.bg_blur,
                        std::clamp(fx.bg_steady, 0.0f, 1.0f), seg)) {
            behind = seg.room;
            set4(k.back_map, 1, 1, 0, 0);
            if (fx.bg_mode == SC_BACKGROUND_PICTURE && fx.bg_picture) {
                auto found = comp.masks.find(fx.bg_picture);
                if (found != comp.masks.end() && found->second.texture.width > 0 && found->second.texture.height > 0) {
                    behind = found->second.texture.id;  // the picture fills the quad, cut to fit
                    const double qa = std::max(1e-3, quad_w) / std::max(1e-3, quad_h);
                    const double pa = double(found->second.texture.width) / found->second.texture.height;
                    const double sx = qa < pa ? qa / pa : 1.0, sy = qa < pa ? 1.0 : pa / qa;
                    set4(k.back_map, sx, sy, (1.0 - sx) / 2, (1.0 - sy) / 2);
                }
            }
            set4(k.seg_map, seg.map[0], seg.map[1], seg.map[2], seg.map[3]);
            const float g = std::clamp(fx.bg_gamma, -3.0f, 3.0f);  // positive brightens (an exponent under 1)
            set4(k.p7, fx.bg_mode, std::clamp(fx.bg_edge, 0.0f, 1.0f), behind ? 1 : 0,
                 std::clamp(fx.bg_room_light, -1.0f, 1.0f));
            set4(k.p8, 0.5f - 0.4f * std::clamp(fx.bg_edge_size, -1.0f, 1.0f), g >= 0 ? 1.0f / (1.0f + g) : 1.0f - g,
                 std::clamp(fx.bg_light, -1.0f, 1.0f), 0);
            glActiveTexture(GL_TEXTURE4);
            glBindTexture(GL_TEXTURE_2D, behind);
            glActiveTexture(GL_TEXTURE3);
            glBindTexture(GL_TEXTURE_2D, seg.mask);
        }
        k.p8[3] = static_cast<float>(veil_level);  // (after the Background filter, which sets the rest of p8)

        glActiveTexture(GL_TEXTURE1);
        glBindTexture(GL_TEXTURE_3D, look);
        glActiveTexture(GL_TEXTURE2);
        glBindTexture(GL_TEXTURE_2D, mask);
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, p.texture);
        if (leans(fx)) {  // about the quad's middle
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
        if (timing_plain) glBeginQuery(GL_TIME_ELAPSED, timing_plain->plain_timer);
        draw(k);
        if (timing_plain) {
            glEndQuery(GL_TIME_ELAPSED);
            timing_plain->plain_timing = true;
        }
        lean = nullptr;
    }

    void bind_target(GLuint fbo, int width, int height) {
        target_w = width;
        target_h = height;
        target_fbo = fbo;
        glBindFramebuffer(GL_FRAMEBUFFER, fbo);
        glViewport(0, 0, width, height);
    }

    // The item covers the whole width x height target with no see-through pixel, so nothing under it shows
    // (sc::covers_target, compose_math.h).
    bool covers_all(const sc_item &it, int width, int height) {
        if (it.fade < 1.0f || lean || laid_over(it, width, height)) return false;
        const sc_item &shown = shown_by(it);
        if (shown.part) return false;
        Piece p;
        if (!piece_for(shown, p) || !p.texture || !p.opaque) return false;
        const sc_effects &fx = (it.effects >= 0 && static_cast<size_t>(it.effects) < snap.effects.size())
                                   ? snap.effects[static_cast<size_t>(it.effects)] : no_effects();
        if (!sc::keeps_opaque(fx)) return false;
        Corner q[4];
        return item_quad(it, p.size_w, p.size_h, q) && sc::covers_target(q, width, height);
    }

    // The first item that shows: the top one that covers everything (covers_all), or the bottom one.
    int first_shown(const sc_item *items, int count, int width, int height) {
        if (!sc::hidden_skip_on()) return 0;
        for (int i = count - 1; i > 0; --i) {
            if (covers_all(items[i], width, height)) {
                if (!dev.comp.hidden_said) {
                    dev.comp.hidden_said = true;
                    sc::log_line(SC_LOG_INFO, "engine: a picture covers the whole canvas, so what's under it isn't "
                                              "drawn (SPRIGCAST_NO_HIDDEN_SKIP=1 draws it all)");
                }
                return i;
            }
        }
        return 0;
    }

    // What a list draws on faces before its item `before` (sc_source_draws_faces, face_draw.h).
    void draw_faces(const std::vector<sc_face_draw> &faces, int before, int width, int height) {
        for (const sc_face_draw &f : faces) {
            if (f.before == before) draw_face(f, width, height);
        }
    }

    // A camera's picture as it comes (none of its leaf's filters), also one the engine draws turned (a phone).
    bool camera_piece(uint64_t camera, Piece &p) {
        sc_item it = {};
        it.source = camera;
        const bool was = in_drawn;
        in_drawn = false;
        const bool ok = camera && piece_for(it, p) && p.texture;
        in_drawn = was;
        return ok;
    }

    void draw_face(const sc_face_draw &f, int width, int height) {
        auto &comp = dev.comp;
        const auto leaf = comp.face_leaf.find({f.camera, f.scene});
        Piece camera;
        const bool seen = leaf != comp.face_leaf.end() && camera_piece(f.camera, camera);
        if (!seen && f.kind != SC_FACE_PAINT) return;
        if (!face_art_ready(dev)) return;
        FaceArt &art = *comp.face_art;
        sc::face::Shape &shape = art.shape;
        sc::face::Numbers n = sc::face::numbers_for(f, f.kind, static_cast<float>(width), static_cast<float>(height));
        if (seen) {
            n.k[2][3] = camera.premul ? 1.0f : 0.0f;
            set4(n.k[3], camera.yuv[0], camera.yuv[1], camera.yuv[2], camera.planar);
            set4(n.k[4], camera.pic_w, camera.pic_h, 0, 0);
        }
        GLuint textures[4] = {};
        if (f.kind == SC_FACE_PAINT) {
            const auto art_found = comp.sources.find(f.picture);
            if (art_found == comp.sources.end() || !art_found->second.texture.id || art_found->second.planar) return;
            Piece paint;
            sc_item it = {};
            it.source = f.picture;
            if (!piece_for(it, paint)) return;
            sc::face::ToCamera to;
            if (seen) to = sc::face::to_camera(f, leaf->second);
            if (!to.ok) n.k[1][0] = 0;  // no light without the camera
            sc::face::paint_shape(f, to, shape);
            n.k[1][3] = paint.premul ? 1.0f : 0.0f;
            textures[0] = paint.texture;
            textures[1] = to.ok ? camera.texture : paint.texture;
        } else if (f.kind == SC_FACE_PARTS) {
            sc::face::parts_shape(f, sc::face::to_camera(f, leaf->second), shape);
            textures[1] = camera.texture;
        } else if (f.kind == SC_FACE_BEAUTY || f.kind == SC_FACE_WARP) {
            const sc::face::ToCamera to = sc::face::to_camera(f, leaf->second);
            textures[1] = camera.texture;
            if (f.kind == SC_FACE_WARP) {  // the picture round the face, stretched to join up
                sc::face::Numbers round = n;
                round.k[0][2] = sc::face::DRAW_PARTS;
                round.k[1][2] = 0;  // no tint
                sc::face::round_shape(f, to, leaf->second, shape);
                face_art_draw(dev, shape, round, textures);
            }
            sc::face::beauty_shape(f, to, leaf->second, shape, n);
        } else if (f.kind == SC_FACE_HIDE) {
            PersonViews person;
            const bool found = find_person(f.camera, camera, false, 0, sc::face::ROOM_STEADY, person);
            if (!found || !person.mask || !person.found) return;
            set4(n.k[5], person.map[0], person.map[1], person.map[2], person.map[3]);
            set4(n.k[6], 1.0 / 256, 1.0 / 144, 0, 0);
            textures[1] = camera.texture;
            textures[2] = person.mask;
            FaceArt::Room &room = art.rooms[f.camera];
            room.used = seconds_steady();
            const int pic_w = camera.planar ? camera.pic_w : camera.tex_w;
            const int pic_h = camera.planar ? camera.pic_h : camera.tex_h;
            const double k = std::min(1.0, double(sc::face::ROOM_SIDE) / std::max(1, std::max(pic_w, pic_h)));
            const int w = std::max(2, static_cast<int>(pic_w * k)), h = std::max(2, static_cast<int>(pic_h * k));
            if (!comp.frame || room.frame != comp.frame) {  // once a frame, also with two canvases
                room.frame = comp.frame;
                GLint was = 0;
                glGetIntegerv(GL_FRAMEBUFFER_BINDING, &was);
                bool ok = true;
                if (room.target.width() != w || room.target.height() != h) ok = new_room(room.target, w, h);
                if (ok) {
                    bind_target(room.target.fbo, w, h);
                    sc::face::Numbers add = n;
                    set4(add.k[0], w, h, sc::face::DRAW_ROOM, 1);
                    sc::face::whole_shape(static_cast<float>(w), static_cast<float>(h), shape);
                    face_art_draw(dev, shape, add, textures);
                    glBindTexture(GL_TEXTURE_2D, room.target.texture.id);
                    glGenerateMipmap(GL_TEXTURE_2D);
                }
                bind_target(static_cast<GLuint>(was), width, height);
                if (!ok) {
                    art.rooms.erase(f.camera);
                    set_compositor_state(dev);
                    return;
                }
            }
            textures[3] = room.target.texture.id;
            sc::face::leaf_shape(f, leaf->second, shape);
        } else {
            return;
        }
        face_art_draw(dev, shape, n, textures);
        set_compositor_state(dev);
    }

    // A room's own picture, see-through, with its smaller copies.
    bool new_room(Target &out, int width, int height) {
        if (make_target(width, height, out) != SC_OK) return false;
        glBindTexture(GL_TEXTURE_2D, out.texture.id);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAX_LEVEL, 1000);  // all of them (sampling() keeps to the first)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        glGenerateMipmap(GL_TEXTURE_2D);
        return true;
    }

    void draw_items(const sc_item *items, int count, GLuint fbo, int width, int height,
                    const std::vector<sc_face_draw> *faces = nullptr) {
        bind_target(fbo, width, height);
        glClearColor(0, 0, 0, 0);
        if (cuts && fbo == cut_fbo) {
            glEnable(GL_SCISSOR_TEST);
            for (const sc::Cut &cut : *cuts) {
                glScissor(cut.x0, cut.y0, cut.x1 - cut.x0, cut.y1 - cut.y0);
                glClear(GL_COLOR_BUFFER_BIT);
            }
            glDisable(GL_SCISSOR_TEST);
        } else {
            glClear(GL_COLOR_BUFFER_BIT);
        }
        int i = first_shown(items, count, width, height);
        for (; i < count; ++i) {
            if (faces) draw_faces(*faces, i, width, height);
            draw_item(items[i], width, height);
        }
        if (faces) draw_faces(*faces, count, width, height);
    }

    void draw_scene(const sc_scene &scene, GLuint fbo, int width, int height) {
        draw_items(snap.items.data() + scene.first_item, scene.item_count, fbo, width, height);
    }

    // Where the list source `id` is drawn from changed after frame `since` (compose_math.h moved_boxes). False: all of
    // its picture counts, or it isn't drawn from a list.
    bool list_moved(uint64_t id, uint64_t since, std::vector<sc::Cut> &out) const {
        auto found = dev.comp.drawn.find(id);
        return found != dev.comp.drawn.end() && !found->second.dirty && found->second.last.moved(since, out);
    }

    // Sources drawn from a list whose list changed: drawn again, once, before any canvas uses them.
    int draw_lists() {
        for (auto &[id, d] : dev.comp.drawn) {
            if (!d.dirty) continue;
            Target &t = d.target;
            if (t.width() != d.width || t.height() != d.height) {
                const int code = make_target(d.width, d.height, t);
                if (code != SC_OK) return code;
            }
            in_drawn = true;
            std::vector<sc::Cut> changed;  // (no canvas is being cut yet)
            const auto &comp = dev.comp;
            if (sc::list_cuts<Piece>(*this, d.items, !d.faces.empty(), d.width, d.height, comp.changed_at,
                                     comp.all_changed_at, comp.frame, time, d.last, changed) && cuts_right_here(dev)) {
                cuts = &changed;
                cut_fbo = t.fbo;
            }
            draw_items(d.items.data(), static_cast<int>(d.items.size()), t.fbo, t.width(), t.height(), &d.faces);
            cuts = nullptr;
            cut_fbo = 0;
            in_drawn = false;
            d.dirty = false;
            (void)id;
        }
        return SC_OK;
    }

    // compositor.cpp Renderer::draw_parts: every sprig `scene` shows, inner ones first, each once.
    int draw_parts(const sc_scene &scene, int width, int height, std::set<uint64_t> &done, std::set<uint64_t> &open,
                   int depth) {
        if (depth > 16) return SC_OK;
        for (int i = 0; i < scene.item_count; ++i) {
            const sc_item &it = snap.items[static_cast<size_t>(scene.first_item + i)];
            int code;
            if (const sc_scene *inner = laid_over(it, width, height)) {
                through.push_back(it.part);
                code = draw_parts(*inner, width, height, done, open, depth + 1);
                through.pop_back();
            } else {
                code = draw_part(shown_by(it).part, done, open, depth);
            }
            if (code != SC_OK) return code;
        }
        return SC_OK;
    }

    int draw_part(uint64_t id, std::set<uint64_t> &done, std::set<uint64_t> &open, int depth) {
        if (!id || done.count(id) || open.count(id)) return SC_OK;
        auto found = snap.by_id.find(id);
        if (found == snap.by_id.end()) return SC_OK;
        const sc_scene &part = snap.scenes[found->second];
        if (part.width < 1 || part.height < 1) return SC_OK;
        auto &comp = dev.comp;
        {  // drawn already this frame for the other canvas, or nothing in it changed since: its picture stands
            auto kept = comp.parts.find(id);
            auto when = comp.part_frame.find(id);
            if (kept != comp.parts.end() && when != comp.part_frame.end() && kept->second.width() == part.width &&
                kept->second.height() == part.height &&
                sc::part_still(snap, id, comp.changed_at, comp.all_changed_at, when->second, comp.frame)) {
                comp.part_used[id] = seconds_steady();
                done.insert(id);
                return SC_OK;
            }
        }
        open.insert(id);
        int code = draw_parts(part, part.width, part.height, done, open, depth + 1);
        open.erase(id);
        if (code != SC_OK) return code;
        Target &t = dev.comp.parts[id];
        if (t.width() != part.width || t.height() != part.height) {
            code = make_target(part.width, part.height, t);
            if (code != SC_OK) return code;
        }
        const uint64_t face_was = face_parent;
        face_parent = id;
        draw_scene(part, t.fbo, t.width(), t.height());
        face_parent = face_was;
        if (comp.frame) comp.part_frame[id] = comp.frame;
        comp.part_used[id] = seconds_steady();
        done.insert(id);
        return SC_OK;
    }

    // compositor.cpp Renderer::draw_move: one frame of a Move, its pieces straight onto the target, bottom first.
    void draw_move(const sc::MovePlan &plan, const std::vector<sc::MoveDraw> &draws, GLuint fbo, int width,
                   int height) {
        bind_target(fbo, width, height);
        glClearColor(0, 0, 0, 0);
        glClear(GL_COLOR_BUFFER_BIT);
        for (const sc::MoveDraw &d : draws) {
            sc_item it = {};
            it.source = d.source;
            it.part = d.part;
            Piece p;
            if (!piece_for(it, p) || !p.texture) continue;
            Corner q[4];
            for (int i = 0; i < 4; ++i) q[i] = {d.quad[i].x, d.quad[i].y, d.quad[i].u, d.quad[i].v};
            const sc_effects &fx = (d.effects >= 0 && static_cast<size_t>(d.effects) < plan.effects.size())
                                       ? plan.effects[static_cast<size_t>(d.effects)] : no_effects();
            draw_piece(d.source, d.opacity, p, q, fx, width, height);
        }
    }
};

// A texture from memory (glTexImage2D the first time and at a new size, glTexSubImage2D after), rows `stride` bytes.
void upload_texture(Texture &t, GLenum internal, GLenum format, int w, int h, int stride, int bytes_per_pixel,
                    const uint8_t *data) {
    glBindTexture(GL_TEXTURE_2D, t.id);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
    glPixelStorei(GL_UNPACK_ROW_LENGTH, stride / bytes_per_pixel);
    if (t.width != w || t.height != h) {
        glTexImage2D(GL_TEXTURE_2D, 0, static_cast<GLint>(internal), w, h, 0, format, GL_UNSIGNED_BYTE, data);
        t.width = w;
        t.height = h;
    } else {
        glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, w, h, format, GL_UNSIGNED_BYTE, data);
    }
    glPixelStorei(GL_UNPACK_ROW_LENGTH, 0);
}

int check_upload(const sc_upload &how) {
    const int fmt = how.format, w = how.width, h = how.height, stride = how.stride;
    if (fmt < SC_FMT_RGBA || fmt > SC_FMT_NV12) return fail(SC_ERR_ARGUMENT, "Upload: unknown format");
    const bool planar = fmt == SC_FMT_I420 || fmt == SC_FMT_I420A || fmt == SC_FMT_NV12;
    const bool three = fmt == SC_FMT_RGB || fmt == SC_FMT_BGR;
    const int bpp = planar ? 1 : (three ? 3 : 4);
    if (w < 1 || h < 1 || w > 16384 || h > 16384 || stride < w * bpp || stride > 16384 * 4 || stride % bpp)
        return fail(SC_ERR_ARGUMENT, "Upload: bad size or stride");
    if (planar && (w % 2 || h < 3)) return fail(SC_ERR_ARGUMENT, "Upload: bad planar size");
    if (fmt == SC_FMT_NV12 && (h % 3 || (h / 3) % 2)) return fail(SC_ERR_ARGUMENT, "Upload: bad NV12 size");
    return SC_OK;
}

// NV12 rows (Y, then U and V side by side in pairs) as I420 rows (Y, then U | V), as compositor.cpp does it when
// the card can't take NV12 itself.
void nv12_to_i420(const uint8_t *data, int w, int h, int stride, std::vector<uint8_t> &out) {
    const int pic_h = h * 2 / 3, half_w = w / 2;
    out.resize(static_cast<size_t>(w) * h);
    for (int y = 0; y < pic_h; ++y)
        std::memcpy(out.data() + static_cast<size_t>(y) * w, data + static_cast<size_t>(y) * stride, w);
    for (int y = 0; y < pic_h / 2; ++y) {
        const uint8_t *uv = data + static_cast<size_t>(pic_h + y) * stride;
        uint8_t *row = out.data() + static_cast<size_t>(pic_h + y) * w;
        for (int x = 0; x < half_w; ++x) {
            row[x] = uv[x * 2];
            row[half_w + x] = uv[x * 2 + 1];
        }
    }
}

// Copies one texture's whole picture into another of the same size and kind, on the card.
bool copy_texture(sc_device &dev, GLuint from, GLuint to, int w, int h) {
    auto &comp = dev.comp;
    if (!comp.read_fbo) glGenFramebuffers(1, &comp.read_fbo);
    if (!comp.draw_fbo) glGenFramebuffers(1, &comp.draw_fbo);
    glBindFramebuffer(GL_READ_FRAMEBUFFER, comp.read_fbo);
    glFramebufferTexture2D(GL_READ_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, from, 0);
    glBindFramebuffer(GL_DRAW_FRAMEBUFFER, comp.draw_fbo);
    glFramebufferTexture2D(GL_DRAW_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, to, 0);
    const bool ok = glCheckFramebufferStatus(GL_READ_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE &&
                    glCheckFramebufferStatus(GL_DRAW_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE;
    if (ok) glBlitFramebuffer(0, 0, w, h, 0, 0, w, h, GL_COLOR_BUFFER_BIT, GL_NEAREST);
    glFramebufferTexture2D(GL_READ_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, 0, 0);
    glFramebufferTexture2D(GL_DRAW_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, 0, 0);
    glBindFramebuffer(GL_FRAMEBUFFER, 0);
    return ok;
}

}  // namespace

int sc::gl::make_target(int width, int height, Target &out) {
    return make_target(width, height, GL_RGBA8, GL_RGBA, out);
}

int sc::gl::make_target(int width, int height, GLenum internal, GLenum format, Target &out) {
    out.reset();
    glGenTextures(1, &out.texture.id);
    glBindTexture(GL_TEXTURE_2D, out.texture.id);
    glTexImage2D(GL_TEXTURE_2D, 0, static_cast<GLint>(internal), width, height, 0, format, GL_UNSIGNED_BYTE, nullptr);
    sampling(GL_TEXTURE_2D, GL_REPEAT);
    out.texture.width = width;
    out.texture.height = height;
    glGenFramebuffers(1, &out.fbo);
    glBindFramebuffer(GL_FRAMEBUFFER, out.fbo);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, out.texture.id, 0);
    const GLenum status = glCheckFramebufferStatus(GL_FRAMEBUFFER);
    glClearColor(0, 0, 0, 0);
    glClear(GL_COLOR_BUFFER_BIT);
    glBindFramebuffer(GL_FRAMEBUFFER, 0);
    if (status != GL_FRAMEBUFFER_COMPLETE) {
        out.reset();
        return fail(SC_ERR_DEVICE, "A picture to draw into wasn't made (framebuffer " + std::to_string(status) + ")");
    }
    return SC_OK;
}

int sc_device::prepare_compositor() {
    sc::gl::Program &p = comp.program;
    if (p.id) return SC_OK;
    std::string why;
    GLuint id = sc::gl::program(GLSL_VERTEX_SHADER, GLSL_FRAGMENT_SHADER, why);
    if (!id) return fail(SC_ERR_SHADER, "The compositor's shaders: " + why);
    p.id = id;
    glGenVertexArrays(1, &p.vao);
    glBindVertexArray(p.vao);
    glGenBuffers(1, &p.vbo);
    glBindBuffer(GL_ARRAY_BUFFER, p.vbo);
    glBufferData(GL_ARRAY_BUFFER, 4 * 4 * sizeof(float), nullptr, GL_DYNAMIC_DRAW);
    glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 4 * sizeof(float), nullptr);
    glEnableVertexAttribArray(0);
    glVertexAttribPointer(1, 2, GL_FLOAT, GL_FALSE, 4 * sizeof(float), reinterpret_cast<void *>(2 * sizeof(float)));
    glEnableVertexAttribArray(1);
    return SC_OK;
}

sc_device::~sc_device() {
    if (!context) return;
    sc::gl::Current current(*context);
    if (current.ok()) {  // everything on the card goes with its context; the context then goes too
        comp = sc::gl::Compositor();
    }
}

void sc::gl::let_go_unused(sc_device &dev) {
    const double now = seconds_steady();
    if (now - dev.comp.unused_checked < 1.0) return;
    dev.comp.unused_checked = now;
    for (auto it = dev.comp.shaded.begin(); it != dev.comp.shaded.end();)
        it = now - it->second.used >= SHADED_KEPT_S ? dev.comp.shaded.erase(it) : std::next(it);
    sc::parts_rest(dev.comp, now, sc::parts_kept_s(std::getenv("SPRIGCAST_SPRIGS_KEPT_S")));
}

int sc::gl::render_scene(sc_device &dev, GLuint fbo, int width, int height, uint64_t scene_id, double time,
                         sc::CanvasDrawn *last) {
    const sc::CanvasDrawn was = last ? *last : sc::CanvasDrawn();
    if (last) *last = sc::CanvasDrawn();  // nothing to build on until this drawing is done
    int ready = dev.prepare_compositor();
    if (ready != SC_OK) return ready;
    std::shared_ptr<const Snapshot> snap = dev.comp.snapshot;
    if (!snap || !snap->by_id.count(scene_id)) {
        glBindFramebuffer(GL_FRAMEBUFFER, fbo);
        glViewport(0, 0, width, height);
        glClearColor(0, 0, 0, 0);
        glClear(GL_COLOR_BUFFER_BIT);
        return SC_OK;
    }
    person_rest(dev);   // the Background filter's person finder, once no picture has used it for a while
    face_art_rest(dev, seconds_steady());
    face_collect(dev);  // the face finder's copies the card has finished, before drawing new ones
    set_compositor_state(dev);
    Renderer r(dev, *snap, time);
    r.face_scene = r.face_parent = scene_id;
    const sc_scene &scene = snap->scenes[snap->by_id.at(scene_id)];
    std::set<uint64_t> done, open{scene_id};
    int code = r.draw_lists();
    if (code != SC_OK) return code;
    code = r.draw_parts(scene, width, height, done, open, 0);
    if (code != SC_OK) return code;
    sc::CanvasDrawn now = was;
    std::vector<sc::Cut> cuts;
    if (last && cuts_right_here(dev) &&
        sc::cuts_since<Piece>(r, scene_id, scene, width, height, dev.comp.changed_at, dev.comp.all_changed_at,
                              dev.comp.frame, time, now, cuts)) {
        r.cuts = &cuts;
        r.cut_fbo = fbo;
        ++dev.comp.cut_draws;
        if (!dev.comp.cuts_said) {
            dev.comp.cuts_said = true;
            sc::log_line(SC_LOG_INFO, "engine: a canvas is drawn again only where something on it moves "
                                      "(SPRIGCAST_WHOLE_REDRAWS=1 draws all of it)");
        }
    }
    r.draw_scene(scene, fbo, width, height);
    glBindFramebuffer(GL_FRAMEBUFFER, 0);
    if (last) *last = now;
    return SC_OK;
}

bool sc::gl::canvas_moved(sc_device &dev, uint64_t scene, int width, int height, uint64_t since,
                          std::vector<float> &out, uint64_t &now) {
    out.clear();
    auto &comp = dev.comp;  // (the frame thread's: no lock on a GL device)
    now = comp.frame;
    std::shared_ptr<const Snapshot> snap = comp.snapshot;
    if (!since || since >= now || !moving_regions_on() || !snap || comp.all_changed_at > since) return false;
    auto found = snap->by_id.find(scene);
    if (found == snap->by_id.end()) return false;
    const sc_scene &s = snap->scenes[found->second];
    Renderer r(dev, *snap, 0.0);
    if (sc::moved_boxes<Piece>(r, snap->items.data() + s.first_item, s.item_count, width, height, comp.changed_at,
                               since, out))
        return true;
    out.clear();
    return false;
}

int sc::gl::render_move(sc_canvas &canvas, const sc::MovePlan &plan, double time, float progress) {
    sc_device &dev = *canvas.device;
    int ready = dev.prepare_compositor();
    if (ready != SC_OK) return ready;
    static const Snapshot empty;
    std::shared_ptr<const Snapshot> snap = dev.comp.snapshot;
    set_compositor_state(dev);
    canvas.drawn = sc::CanvasDrawn();
    Renderer r(dev, snap ? *snap : empty, time);
    int code = r.draw_lists();
    if (code != SC_OK) return code;
    std::set<uint64_t> done, open;
    for (const auto *list : {&plan.old_pieces, &plan.new_pieces}) {
        for (const sc_move_piece &piece : *list) {  // sprigs drawn whole: their pictures first
            code = r.draw_part(piece.part, done, open, 0);
            if (code != SC_OK) return code;
        }
    }
    std::vector<sc::MoveDraw> &draws = canvas.move_draws;  // kept: no allocation each frame
    sc::move_frame(plan, progress, canvas.width, canvas.height, draws);
    r.draw_move(plan, draws, canvas.target.fbo, canvas.width, canvas.height);
    glBindFramebuffer(GL_FRAMEBUFFER, 0);
    return SC_OK;
}

namespace {

// sc::gl::Program's destructor isn't there: its objects go in Compositor's reset (below) with the context current.
void drop_program(Program &p) {
    if (p.vbo) glDeleteBuffers(1, &p.vbo);
    if (p.vao) glDeleteVertexArrays(1, &p.vao);
    if (p.id) glDeleteProgram(p.id);
    p = Program();
}

}  // namespace

extern "C" {

SC_API int sc_adapter_count(void) { return 1; }

SC_API int sc_adapter_info_get(int index, sc_adapter_info *out) {
    return guarded("sc_adapter_info_get", [&]() -> int {
        if (index != 0 || !out) return fail(SC_ERR_ARGUMENT, "sc_adapter_info_get: no such graphics card");
        *out = sc_adapter_info{};
        std::swprintf(out->name, 128, L"OpenGL");
        return SC_OK;
    });
}

SC_API int sc_device_create(int index, int flags, sc_device **out) {
    (void)index;
    (void)flags;  // (SC_DEVICE_WARP: the software renderer is whatever the system gives when there's no card)
    return guarded("sc_device_create", [&]() -> int {
        if (!out) return fail(SC_ERR_ARGUMENT, "sc_device_create: no output");
        *out = nullptr;
        std::string why;
        auto dev = std::make_unique<sc_device>();
        dev->context = Context::make(why);
        if (!dev->context) return fail(SC_ERR_DEVICE, "OpenGL: " + why);
        log_line(SC_LOG_INFO, "device: OpenGL " + dev->context->version + " on " + dev->context->renderer);
        *out = dev.release();
        return SC_OK;
    });
}

SC_API void sc_device_destroy(sc_device *device) {
    if (!device) return;
    if (device->context) {
        Current current(*device->context);
        if (current.ok()) {
            person_release(*device);
            face_art_release(*device);
            drop_program(device->comp.program);
            for (auto &[kind, quick] : device->comp.quick) drop_program(quick);
            drop_program(device->comp.transition);
            drop_program(device->comp.nv12);
            for (auto &[id, shader] : device->comp.shaders) {
                if (shader.id) glDeleteProgram(shader.id);
                if (shader.timer) glDeleteQueries(1, &shader.timer);
                if (shader.plain_timer) glDeleteQueries(1, &shader.plain_timer);
            }
            if (device->comp.shade_sampler) glDeleteSamplers(1, &device->comp.shade_sampler);
            if (device->comp.read_fbo) glDeleteFramebuffers(1, &device->comp.read_fbo);
            if (device->comp.draw_fbo) glDeleteFramebuffers(1, &device->comp.draw_fbo);
            device->comp = Compositor();
        }
    }
    delete device;
}

SC_API int sc_device_info(sc_device *device, sc_adapter_info *out, int *feature_level) {
    return device_call(device, "sc_device_info", [&]() -> int {
        if (!out) return fail(SC_ERR_ARGUMENT, "sc_device_info: no output");
        *out = sc_adapter_info{};
        const std::string &name = device->context->renderer;
        for (size_t i = 0; i < name.size() && i < 127; ++i) out->name[i] = static_cast<unsigned char>(name[i]);
        out->software = device->context->software ? 1 : 0;
        GLint major = 0, minor = 0;
        glGetIntegerv(GL_MAJOR_VERSION, &major);
        glGetIntegerv(GL_MINOR_VERSION, &minor);
        if (feature_level) *feature_level = (major << 12) | (minor << 8);  // read as "major.minor", like D3D's levels
        return SC_OK;
    });
}

SC_API int sc_canvas_create(sc_device *device, int width, int height, sc_canvas **out) {
    return device_call(device, "sc_canvas_create", [&]() -> int {
        if (!out) return fail(SC_ERR_ARGUMENT, "sc_canvas_create: no output");
        *out = nullptr;
        if (width < 1 || height < 1 || width > 16384 || height > 16384)
            return fail(SC_ERR_ARGUMENT, "sc_canvas_create: size must be 1 to 16384 each way");
        auto canvas = std::make_unique<sc_canvas>();
        canvas->device = device;
        canvas->width = width;
        canvas->height = height;
        const int code = make_target(width, height, canvas->target);
        if (code != SC_OK) return code;
        *out = canvas.release();
        return SC_OK;
    });
}

SC_API void sc_canvas_destroy(sc_canvas *canvas) {
    if (!canvas) return;
    if (canvas->device && canvas->device->context) {
        Current current(*canvas->device->context);
        if (current.ok()) {
            for (Target *t : {&canvas->target, &canvas->outgoing, &canvas->incoming, &canvas->y_plane,
                              &canvas->uv_plane})
                t->reset();
        }
    }
    delete canvas;
}

SC_API int sc_canvas_clear(sc_canvas *canvas, float r, float g, float b, float a) {
    return device_call(canvas ? canvas->device : nullptr, "sc_canvas_clear", [&]() -> int {
        canvas->drawn = sc::CanvasDrawn();
        glBindFramebuffer(GL_FRAMEBUFFER, canvas->target.fbo);
        glViewport(0, 0, canvas->width, canvas->height);
        glClearColor(r, g, b, a);
        glClear(GL_COLOR_BUFFER_BIT);
        glBindFramebuffer(GL_FRAMEBUFFER, 0);
        return SC_OK;
    });
}

SC_API int sc_canvas_draw_bgra(sc_canvas *canvas, const uint8_t *pixels, int width, int height, int stride,
                               float x, float y, float w, float h, float opacity) {
    return device_call(canvas ? canvas->device : nullptr, "sc_canvas_draw_bgra", [&]() -> int {
        if (!pixels) return fail(SC_ERR_ARGUMENT, "sc_canvas_draw_bgra: no pixels");
        if (width < 1 || height < 1 || width > 16384 || height > 16384 || stride < width * 4 || stride % 4)
            return fail(SC_ERR_ARGUMENT, "sc_canvas_draw_bgra: bad picture size or stride");
        if (w <= 0 || h <= 0 || opacity <= 0) return SC_OK;  // nothing to see
        sc_device &dev = *canvas->device;
        int ready = dev.prepare_compositor();
        if (ready != SC_OK) return ready;
        Texture picture;
        glGenTextures(1, &picture.id);
        upload_texture(picture, GL_RGBA8, GL_RGBA, width, height, stride, 4, pixels);
        sampling(GL_TEXTURE_2D, GL_CLAMP_TO_EDGE);
        set_swizzle(SC_FMT_BGRA);
        static const Snapshot empty;
        set_compositor_state(dev);
        Renderer r(dev, empty, 0.0);
        canvas->drawn = sc::CanvasDrawn();
        r.bind_target(canvas->target.fbo, canvas->width, canvas->height);
        Piece p;
        p.texture = picture.id;
        p.tex_w = p.size_w = width;
        p.tex_h = p.size_h = height;
        Corner q[4] = {{x, y, 0, 0}, {x + w, y, 1, 0}, {x, y + h, 0, 1}, {x + w, y + h, 1, 1}};
        r.draw_piece(0, opacity, p, q, no_effects(), canvas->width, canvas->height);
        glBindFramebuffer(GL_FRAMEBUFFER, 0);
        return SC_OK;
    });
}

SC_API int sc_canvas_read_bgra(sc_canvas *canvas, uint8_t *out, int stride) {
    return device_call(canvas ? canvas->device : nullptr, "sc_canvas_read_bgra", [&]() -> int {
        if (!out || stride < canvas->width * 4 || stride % 4)
            return fail(SC_ERR_ARGUMENT, "sc_canvas_read_bgra: no output, or a bad stride");
        glBindFramebuffer(GL_READ_FRAMEBUFFER, canvas->target.fbo);
        glPixelStorei(GL_PACK_ALIGNMENT, 1);
        glPixelStorei(GL_PACK_ROW_LENGTH, stride / 4);
        // Canvas row 0 is the framebuffer's row 0 (see VERTEX_SHADER): rows come top first, as they are.
        glReadPixels(0, 0, canvas->width, canvas->height, GL_BGRA, GL_UNSIGNED_BYTE, out);
        glPixelStorei(GL_PACK_ROW_LENGTH, 0);
        glBindFramebuffer(GL_READ_FRAMEBUFFER, 0);
        const GLenum error = glGetError();
        if (error != GL_NO_ERROR) return fail(SC_ERR_DEVICE, "Reading the canvas back (" + std::to_string(error) + ")");
        return SC_OK;
    });
}

SC_API int sc_source_upload(sc_device *device, uint64_t id, const uint8_t *data, const sc_upload *how) {
    return device_call(device, "sc_source_upload", [&]() -> int {
        if (!data || !how || !id) return fail(SC_ERR_ARGUMENT, "sc_source_upload: no id, data or description");
        int ok = check_upload(*how);
        if (ok != SC_OK) return ok;
        std::vector<uint8_t> repacked;
        sc_upload as_i420 = *how;
        if (how->format == SC_FMT_NV12) {
            nv12_to_i420(data, how->width, how->height, how->stride, repacked);
            as_i420.format = SC_FMT_I420;
            as_i420.stride = as_i420.width;
            data = repacked.data();
            how = &as_i420;
        }
        const int fmt = how->format, w = how->width, h = how->height, stride = how->stride;
        const bool planar = fmt == SC_FMT_I420 || fmt == SC_FMT_I420A;
        const bool three = fmt == SC_FMT_RGB || fmt == SC_FMT_BGR;

        device->comp.drawn.erase(id);  // a picture again: no longer drawn from a list
        Source &s = device->comp.sources[id];
        const bool fresh = !s.texture.id || s.data_w != w || s.data_h != h || (s.planar != 0) != planar ||
                           (s.format == SC_FMT_RGB || s.format == SC_FMT_BGR) != three;
        if (fresh) {
            s = Source();
            glGenTextures(1, &s.texture.id);
        }
        if (planar) {
            upload_texture(s.texture, GL_R8, GL_RED, w, h, stride, 1, data);
        } else if (three) {
            upload_texture(s.texture, GL_RGB8, GL_RGB, w, h, stride, 3, data);
        } else {
            upload_texture(s.texture, GL_RGBA8, GL_RGBA, w, h, stride, 4, data);
        }
        if (fresh) sampling(GL_TEXTURE_2D, GL_REPEAT);  // pictures repeat at their edges
        if (fresh || s.format != fmt) set_swizzle(fmt);
        s.data_w = w;
        s.data_h = h;
        s.format = fmt;
        s.premultiplied = false;
        s.nothing = sc::nothing_in(data, w, h, stride, fmt);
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
        device->comp.sources.erase(id);
        device->comp.drawn.erase(id);
        return SC_OK;
    });
}

SC_API int sc_source_hold(sc_device *device, uint64_t id, uint64_t source, uint64_t scene, double time) {
    return device_call(device, "sc_source_hold", [&]() -> int {
        if (!id || (source != 0) == (scene != 0) || id == source)
            return fail(SC_ERR_ARGUMENT, "sc_source_hold: no id, or not exactly one of a source and a scene");
        auto &comp = device->comp;
        Source held;
        if (scene) {  // a sprig: drawn once more, into a picture of its own
            std::shared_ptr<const Snapshot> snap = comp.snapshot;
            if (!snap || !snap->by_id.count(scene)) return 1;
            const sc_scene &laid = snap->scenes[snap->by_id.at(scene)];
            if (laid.width <= 0 || laid.height <= 0) return 1;
            Target t;
            int code = make_target(laid.width, laid.height, t);
            if (code != SC_OK) return code;
            code = render_scene(*device, t.fbo, laid.width, laid.height, scene, time);
            if (code != SC_OK) return code;
            held.texture = std::move(t.texture);
            held.data_w = held.pic_w = held.layout_w = laid.width;
            held.data_h = held.pic_h = held.layout_h = laid.height;
            held.format = SC_FMT_RGBA;
            held.premultiplied = true;
            held.nothing = false;
        } else {
            GLuint from = 0;
            GLenum internal = GL_RGBA8, format = GL_RGBA;
            auto drawn = comp.drawn.find(source);
            if (drawn != comp.drawn.end()) {  // a source drawn from a list: its picture as last drawn
                const Target &t = drawn->second.target;
                if (!t.texture.id) return 1;
                from = t.texture.id;
                held.data_w = held.pic_w = held.layout_w = t.width();
                held.data_h = held.pic_h = held.layout_h = t.height();
                held.format = SC_FMT_RGBA;
                held.premultiplied = true;
                held.nothing = false;
            } else {
                auto found = comp.sources.find(source);
                if (found == comp.sources.end() || !found->second.texture.id) return 1;
                const Source &live = found->second;
                from = live.texture.id;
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
                held.nothing = false;
                if (live.planar) {
                    internal = GL_R8;
                    format = GL_RED;
                } else if (live.format == SC_FMT_RGB || live.format == SC_FMT_BGR) {
                    internal = GL_RGB8;
                    format = GL_RGB;
                }
            }
            glGenTextures(1, &held.texture.id);
            glBindTexture(GL_TEXTURE_2D, held.texture.id);
            glTexImage2D(GL_TEXTURE_2D, 0, static_cast<GLint>(internal), held.data_w, held.data_h, 0, format,
                         GL_UNSIGNED_BYTE, nullptr);
            held.texture.width = held.data_w;
            held.texture.height = held.data_h;
            sampling(GL_TEXTURE_2D, GL_REPEAT);
            set_swizzle(held.premultiplied && !held.planar ? SC_FMT_RGBA : held.format);
            if (!copy_texture(*device, from, held.texture.id, held.data_w, held.data_h))
                return fail(SC_ERR_DEVICE, "Copying an item's held picture");
        }
        comp.drawn.erase(id);
        comp.sources[id] = std::move(held);
        return SC_OK;
    });
}

SC_API int sc_source_draws(sc_device *device, uint64_t id, int width, int height, const sc_item *items, int count) {
    return sc_source_draws_faces(device, id, width, height, items, count, nullptr, 0);
}

SC_API int sc_source_draws_faces(sc_device *device, uint64_t id, int width, int height, const sc_item *items, int count,
                                 const sc_face_draw *faces, int face_count) {
    return device_call(device, "sc_source_draws", [&]() -> int {
        if (!id) return fail(SC_ERR_ARGUMENT, "sc_source_draws: no id");
        if (count < 0 || width <= 0 || height <= 0) {
            device->comp.drawn.erase(id);
            return SC_OK;
        }
        if (width > 8192 || height > 8192 || count > 4096 || (count > 0 && !items))
            return fail(SC_ERR_ARGUMENT, "sc_source_draws: too big, or no items");
        if (face_count < 0 || face_count > 64 || (face_count > 0 && !faces))
            return fail(SC_ERR_ARGUMENT, "sc_source_draws: too many faces, or none");
        Drawn &d = device->comp.drawn[id];
        d.width = width;
        d.height = height;
        d.items.assign(items, items + count);
        d.faces.assign(faces, faces + face_count);
        for (sc_item &it : d.items) {
            it.part = 0;
            it.effects = -1;
        }
        d.dirty = true;
        return SC_OK;
    });
}

SC_API int sc_look_set(sc_device *device, uint64_t id, const float *table, int n) {
    return device_call(device, "sc_look_set", [&]() -> int {
        if (!table || !id || n < 2 || n > 256) return fail(SC_ERR_ARGUMENT, "sc_look_set: bad look");
        Look look;
        glGenTextures(1, &look.texture.id);
        glBindTexture(GL_TEXTURE_3D, look.texture.id);
        glPixelStorei(GL_UNPACK_ALIGNMENT, 4);
        glTexImage3D(GL_TEXTURE_3D, 0, GL_RGB32F, n, n, n, 0, GL_RGB, GL_FLOAT, table);
        sampling(GL_TEXTURE_3D, GL_CLAMP_TO_EDGE);
        glBindTexture(GL_TEXTURE_3D, 0);
        look.texture.width = look.texture.height = n;
        look.size = n;
        device->comp.looks[id] = std::move(look);
        return SC_OK;
    });
}

SC_API int sc_mask_set(sc_device *device, uint64_t id, const uint8_t *rgba, int width, int height, int luma) {
    return device_call(device, "sc_mask_set", [&]() -> int {
        if (!rgba || !id || width < 1 || height < 1 || width > 4096 || height > 4096)
            return fail(SC_ERR_ARGUMENT, "sc_mask_set: bad picture");
        Mask mask;
        glGenTextures(1, &mask.texture.id);
        upload_texture(mask.texture, GL_RGBA8, GL_RGBA, width, height, width * 4, 4, rgba);
        sampling(GL_TEXTURE_2D, GL_CLAMP_TO_EDGE);
        mask.luma = luma != 0;
        device->comp.masks[id] = std::move(mask);
        return SC_OK;
    });
}

SC_API int sc_shader_set(sc_device *device, uint64_t id, const char *text, int size) {
    return device_call(device, "sc_shader_set", [&]() -> int {
        if (!id || size > (1 << 20) || (size > 0 && !text)) return fail(SC_ERR_ARGUMENT, "sc_shader_set: bad shader");
        auto &shaders = device->comp.shaders;
        auto known = shaders.find(id);
        if (known != shaders.end()) {
            if (known->second.id) glDeleteProgram(known->second.id);
            if (known->second.timer) glDeleteQueries(1, &known->second.timer);
            if (known->second.plain_timer) glDeleteQueries(1, &known->second.plain_timer);
            shaders.erase(known);
        }
        for (auto it = device->comp.shaded.begin(); it != device->comp.shaded.end();)
            it = it->first.second == id ? device->comp.shaded.erase(it) : std::next(it);
        if (size <= 0) return SC_OK;  // no text: forget it
        // GLSL from core/shader_files.py glsl_engine. The driver's compiler has the last word: its first line of
        // complaint comes back, and the picture is drawn as it is.
        std::string why;
        const std::string fragment(text, static_cast<size_t>(size));
        GLuint made = program(ITEM_SHADER_VERTEX, fragment.c_str(), why);
        if (!made) return fail(SC_ERR_SHADER, "shader: " + why);
        ItemShader s;
        s.id = made;
        s.slots = glGetUniformLocation(made, "sc_slots");
        s.image = glGetUniformLocation(made, "image");
        shaders[id] = s;
        return SC_OK;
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
        device->comp.snapshot = std::move(snap);
        for (auto it = device->comp.parts.begin(); it != device->comp.parts.end();) {
            if (device->comp.snapshot->by_id.count(it->first)) ++it;
            else it = device->comp.parts.erase(it);
        }
        return SC_OK;
    });
}

SC_API int sc_canvas_render(sc_canvas *canvas, uint64_t scene_id, double time) {
    return device_call(canvas ? canvas->device : nullptr, "sc_canvas_render", [&]() -> int {
        if (canvas->outgoing.fbo && time - canvas->transition_used > 30.0) {
            canvas->outgoing.reset();  // no transition for a while: let go of its two pictures (as compositor.cpp)
            canvas->incoming.reset();
        }
        return render_scene(*canvas->device, canvas->target.fbo, canvas->width, canvas->height, scene_id, time,
                            &canvas->drawn);
    });
}

SC_API int sc_canvas_render_move(sc_canvas *canvas, const sc_move *move, double time, float progress) {
    return device_call(canvas ? canvas->device : nullptr, "sc_canvas_render_move", [&]() -> int {
        if (!move) return fail(SC_ERR_ARGUMENT, "sc_canvas_render_move: no move");
        sc::MovePlan plan;
        const char *why = nullptr;
        if (!sc::move_plan(*move, plan, why))
            return fail(SC_ERR_ARGUMENT, std::string("sc_canvas_render_move: ") + why);
        return render_move(*canvas, plan, time, progress);
    });
}

SC_API int sc_debug_frame(sc_device *device, const uint64_t *changed, int count, int all, uint64_t *cut_draws) {
    return device_call(device, "sc_debug_frame", [&]() -> int {
        if (count < 0 || (count > 0 && !changed)) return fail(SC_ERR_ARGUMENT, "sc_debug_frame: no ids");
        auto &comp = device->comp;
        ++comp.frame;
        const std::vector<uint64_t> ids(changed, changed + count);
        sc::note_changes(comp.changed_at, comp.all_changed_at, comp.frame, ids, all != 0);
        if (cut_draws) *cut_draws = comp.cut_draws;
        return SC_OK;
    });
}

SC_API int sc_debug_fault(sc_device *device, int kind) {
    return device_call(device, "sc_debug_fault", [&]() -> int {
        if (kind == 1 || kind == 2) throw std::runtime_error("a deliberate fault (crash gate check)");
        return SC_OK;
    });
}

}  // extern "C"
