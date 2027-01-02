// The engine's OpenGL side on macOS and Linux (docs/native-engine.md "Mac and Linux", step 2): its device and
// canvases, as internal.h has them for Direct3D 11 on Windows. Built only off Windows.
#pragma once

#include "face_behind.h"
#include "base.h"
#include "face_draw.h"
#include "gl.h"
#include "move.h"
#include "redraw.h"

#include <atomic>
#include <map>
#include <memory>
#include <mutex>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

namespace sc::gl {

// A texture, let go of with it. Made, used and dropped only with the device's context current.
struct Texture {
    GLuint id = 0;
    int width = 0, height = 0;
    Texture() = default;
    Texture(const Texture &) = delete;
    Texture &operator=(const Texture &) = delete;
    Texture(Texture &&o) noexcept : id(o.id), width(o.width), height(o.height) { o.id = 0; }
    Texture &operator=(Texture &&o) noexcept {
        if (this != &o) {
            reset();
            id = o.id;
            width = o.width;
            height = o.height;
            o.id = 0;
        }
        return *this;
    }
    ~Texture() { reset(); }
    void reset() {
        if (id) glDeleteTextures(1, &id);
        id = 0;
        width = height = 0;
    }
};

// A picture drawn into: its texture and the framebuffer that draws into it (RGBA8).
struct Target {
    Texture texture;
    GLuint fbo = 0;
    Target() = default;
    Target(const Target &) = delete;
    Target &operator=(const Target &) = delete;
    Target(Target &&o) noexcept : texture(std::move(o.texture)), fbo(o.fbo) { o.fbo = 0; }
    Target &operator=(Target &&o) noexcept {
        if (this != &o) {
            reset();
            texture = std::move(o.texture);
            fbo = o.fbo;
            o.fbo = 0;
        }
        return *this;
    }
    ~Target() { reset(); }
    void reset() {
        if (fbo) glDeleteFramebuffers(1, &fbo);
        fbo = 0;
        texture.reset();
    }
    int width() const { return texture.width; }
    int height() const { return texture.height; }
};

// Makes `out` a width x height RGBA8 picture to draw into (see-through), sampled repeating at its edges.
// SC_ERR_DEVICE when the driver refuses.
int make_target(int width, int height, Target &out);
// The same with another texture format (an NV12 output's R8 Y plane, its RG8 CbCr plane).
int make_target(int width, int height, GLenum internal, GLenum format, Target &out);

struct Source {
    Texture texture;
    int data_w = 0, data_h = 0;   // the texture
    int pic_w = 0, pic_h = 0;     // the picture (planar: the Y plane)
    int layout_w = 0, layout_h = 0;
    int format = SC_FMT_RGBA;
    int planar = 0;               // 0, 1 (I420) or 2 (I420A)
    float yuv[3] = {0, 0, 0};
    bool premultiplied = false;
    bool nothing = false;         // no pixel of it shows (sc::nothing_in)
};

struct Look {
    Texture texture;  // 3D
    int size = 0;
};

struct Mask {
    Texture texture;
    bool luma = false;
};

// A source drawn from a list of other sources' pictures (sc_source_draws).
struct Drawn {
    int width = 0, height = 0;
    std::vector<sc_item> items;
    std::vector<sc_face_draw> faces;  // drawn among them (sc_source_draws_faces)
    bool dirty = true;
    Target target;
    sc::ListDrawn last;  // what `target` was drawn from
};

struct Snapshot {
    std::vector<sc_scene> scenes;
    std::vector<sc_item> items;
    std::vector<sc_effects> effects;
    std::unordered_map<uint64_t, size_t> by_id;
};

// The compositor's program (GLSL_VERTEX_SHADER and GLSL_FRAGMENT_SHADER, shader_gl.h), its
// uniforms' places and the quad it draws.
struct Program {
    GLuint id = 0, vao = 0, vbo = 0;
    bool failed = false;  // it wasn't made: not tried again
    std::unordered_map<std::string, GLint> at;
    GLint where(const char *name) {
        auto found = at.find(name);
        if (found != at.end()) return found->second;
        return at[name] = glGetUniformLocation(id, name);
    }
};

// An item's own shader (sc_shader_set, the Prism plugin): a file's pixel shader in the GLSL core/shader_files.py
// glsl_engine writes, linked with the engine's own vertex shader.
struct ItemShader {
    GLuint id = 0;
    GLint slots = -1, image = -1;
    // How long it takes the card (a timer query, read back a frame or more later, never waited for): a look that
    // takes most of a frame is turned off, the picture drawn as it is, rather than slowing the whole stream.
    GLuint timer = 0;
    bool timing = false;
    double gpu_ms = 0;  // eased average
    // The same item drawn plainly onto the canvas, timed on the same frames: a look is only too slow when it costs
    // far more than that (a software renderer takes milliseconds for any draw, so a quick look stays on there).
    GLuint plain_timer = 0;
    bool plain_timing = false;
    double plain_ms = 0;  // eased average
    int timed = 0;
    int warming = 0;  // timings left out of the averages so far (gl_compositor.cpp SHADER_WARMING)
    bool too_slow = false;
};

// What an item's picture through its shader needs between frames: the plain picture it reads (when the picture
// isn't one already), the shaded picture, and when the shader first drew it (elapsed_time_start and the like).
struct Shaded {
    Target flat, out;
    double started = -1;
    double used = 0;
    uint64_t frame = 0;    // the engine frame `out` was drawn in, and with what (compositor.cpp's the same)
    uint64_t stamp = 0;
};

struct FaceArt;

struct Compositor {
    Program program;
    // Without a graphics card (Mesa's llvmpipe): the same program with what a plain picture doesn't use left out, one
    // for each way of reading it (gl_compositor.cpp quick_program).
    std::map<int, Program> quick;
    std::unordered_map<uint64_t, ItemShader> shaders;   // sc_shader_set, by id
    std::map<std::pair<uint64_t, uint64_t>, Shaded> shaded;  // (source, shader)
    bool cuts_said = false;    // and that only what moves is drawn again
    uint64_t cut_draws = 0;    // canvases drawn only where they changed (sc_debug_frame)
    bool hidden_said = false;  // the log told once that items under a full-screen picture aren't drawn
    bool nothing_said = false;  // and that a picture with nothing in it isn't
    // As the Direct3D compositor's (internal.h): the engine's frame count, the frame each source last changed in,
    // and the last frame everything changed. 0 frames (a device used on its own): pictures are shaded every time.
    uint64_t frame = 0;
    std::unordered_map<uint64_t, uint64_t> changed_at;
    std::unordered_map<uint64_t, sc::face::Newest> face_newest;  // cameras while faces are wanted (face_behind.h)
    uint64_t all_changed_at = 0;
    std::unordered_map<uint64_t, uint64_t> part_frame;  // the engine frame each sprig's picture was drawn in
    std::unordered_map<uint64_t, double> part_used;     // when each was last shown (steady clock; parts_rest)
    double unused_checked = 0;                          // when let_go_unused last looked
    std::map<std::pair<uint64_t, uint64_t>, sc::face::LeafSpot> face_leaf;  // (camera, live bloom) -> its leaf
    std::shared_ptr<FaceArt> face_art;                   // gl_face_draw.h, once something is drawn on a face
    GLuint shade_sampler = 0;                            // past a picture's edge is see-through (shaders read it)
    Program transition, nv12;                            // NV12_VERTEX with TRANSITION_FRAGMENT / NV12_FRAGMENT
    std::unordered_map<uint64_t, Source> sources;
    std::unordered_map<uint64_t, Look> looks;
    std::unordered_map<uint64_t, Mask> masks;
    std::unordered_map<uint64_t, Target> parts;          // a sprig's drawing, by snapshot scene id
    std::unordered_map<uint64_t, Drawn> drawn;           // sources drawn from a list (store plugins' animations)
    std::map<std::pair<uint64_t, int>, double> spins;    // (source, run) -> when its barrel roll started
    std::map<std::pair<uint64_t, int>, double> flashes, shakes;  // the same for look.flash and look.shake
    std::map<std::pair<uint64_t, int>, double> moves;    // (source, run) -> when its move started (Move plugin)
    std::shared_ptr<const Snapshot> snapshot;
    GLuint read_fbo = 0, draw_fbo = 0;                   // for copies (held pictures)
};

}  // namespace sc::gl

namespace sc::gl {
struct FaceSnaps;
struct PersonFinder;
}

struct sc_device {
    std::unique_ptr<sc::gl::Context> context;
    std::atomic<bool> faulted{false};
    sc::gl::Compositor comp;
    std::shared_ptr<sc::gl::FaceSnaps> face_snaps;  // the face finder's small copies (gl_face_snap.h), while wanted
    std::shared_ptr<sc::gl::PersonFinder> person_finder;  // the Backdrop filter's (gl_person.h), while one is on
    int prepare_compositor();
    int prepare_outputs();  // the transition and NV12 programs (gl_transition.cpp)
    int warm_up();          // every program made and drawn once (gl_transition.cpp), so no frame waits on it
    ~sc_device();
};

struct sc_canvas {
    sc_device *device = nullptr;
    int width = 0, height = 0;
    sc::gl::Target target;
    sc::gl::Target outgoing, incoming;  // a transition's two blooms, made on its first frame, let go after a while
    double transition_used = 0;
    sc::gl::Target y_plane, uv_plane;   // sc_canvas_read_nv12's planes, at the last size asked for
    sc::CanvasDrawn drawn;                 // what its picture was last drawn from (redraw.h)
    std::vector<sc::MoveDraw> move_draws;  // a Move's pieces this frame (kept: no allocation each frame)
};

namespace sc::gl {

// The canvas as an encoder's NV12 planes: y (R8, width x height) and uv (RG8, half each way), made or resized here,
// scaled the way scale_mode says (SC_SCALE_*). The context must be current. (gl_transition.cpp)
int draw_nv12(sc_canvas &canvas, Target &y, Target &uv, int width, int height, int scale_mode);

// Pictures through a shader and sprigs' pictures that nothing has shown for a while go (compositor.cpp trim_staging).
// Looks once a second, also while no canvas is drawn; the frame thread, with the context current.
void let_go_unused(sc_device &dev);

// Draws snapshot scene `scene` (sprigs first) into a framebuffer. The context must be current. `last`: internal.h.
int render_scene(sc_device &dev, GLuint fbo, int width, int height, uint64_t scene, double time,
                 sc::CanvasDrawn *last = nullptr);

// compositor.cpp sc::canvas_moved: where scene `scene` changed since engine frame `since`, for the encoder. On the
// frame thread; makes no GL calls.
bool canvas_moved(sc_device &dev, uint64_t scene, int width, int height, uint64_t since, std::vector<float> &out,
                  uint64_t &now);

// One frame of a Move (move.h) onto the canvas, `progress` 0 .. 1 of the way through, its sprigs drawn first. The
// context must be current.
int render_move(sc_canvas &canvas, const sc::MovePlan &plan, double time, float progress);

// The crash gate for calls on a device (internal.h's device_call, for OpenGL): a faulted device refuses work, a
// fault inside marks it faulted, and the device's context is current for the call (one thread at a time).
template <typename F>
int device_call(sc_device *device, const char *name, F &&body) {
    if (!device) return fail(SC_ERR_ARGUMENT, std::string(name) + ": no device");
    if (device->faulted.load()) return fail(SC_ERR_FAULTED, std::string(name) + ": this device faulted earlier");
    int code = guarded(name, [&]() -> int {
        Current current(*device->context);
        if (!current.ok()) return fail(SC_ERR_DEVICE, std::string(name) + ": the OpenGL context couldn't be used");
        return body();
    });
    if (code == SC_ERR_INTERNAL && !device->faulted.exchange(true)) {
        log_line(SC_LOG_ERROR, std::string(name) + ": the device is shut off after a fault");
    }
    return code;
}

}  // namespace sc::gl
