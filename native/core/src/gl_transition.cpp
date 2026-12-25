// The engine's OpenGL side (macOS and Linux), step 2b: transitions and the NV12 pictures for encoders, as
// transition.cpp and nv12.cpp do them with Direct3D 11. The shaders are render/compositor.py's own
// (TRANSITION_FRAGMENT, NV12_FRAGMENT, both drawn by NV12_VERTEX's one triangle), from shader_gl.h, so the
// picture is the Python engine's. Canvas row 0 is framebuffer row 0 here as in the Python engine: no flips.
#include "compose_math.h"
#include "gl_internal.h"
#include "shader_gl.h"

#include <algorithm>
#include <string>

using namespace sc;
using namespace sc::gl;

namespace {

int make_program(Program &p, const char *fragment, const char *what) {
    if (p.id) return SC_OK;
    std::string why;
    GLuint id = program(GLSL_NV12_VERTEX, fragment, why);
    if (!id) return fail(SC_ERR_SHADER, std::string(what) + ": " + why);
    p.id = id;
    glGenVertexArrays(1, &p.vao);  // the triangle comes from gl_VertexID; core OpenGL still wants a VAO bound
    return SC_OK;
}

bool has_scene(const sc_device &dev, uint64_t scene) {
    return dev.comp.snapshot && dev.comp.snapshot->by_id.count(scene);
}

int fit(Target &t, int width, int height, GLenum internal = GL_RGBA8, GLenum format = GL_RGBA) {
    if (t.fbo && t.width() == width && t.height() == height) return SC_OK;
    return make_target(width, height, internal, format, t);
}

void bind(int unit, GLuint texture) {
    glActiveTexture(GL_TEXTURE0 + unit);
    glBindTexture(GL_TEXTURE_2D, texture);
}

void wrap(GLint how) {
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, how);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, how);
}

void draw_triangle(Program &p, GLuint fbo, int width, int height) {
    glBindFramebuffer(GL_FRAMEBUFFER, fbo);
    glViewport(0, 0, width, height);
    glDisable(GL_BLEND);  // the pass replaces what is there
    glBindVertexArray(p.vao);
    glDrawArrays(GL_TRIANGLES, 0, 3);
    glBindVertexArray(0);
    for (int unit = 3; unit >= 0; --unit) bind(unit, 0);
    glBindFramebuffer(GL_FRAMEBUFFER, 0);
}

int render_transition(sc_canvas &canvas, uint64_t from, uint64_t to, double time, const sc_transition &how,
                      float progress) {
    sc_device &dev = *canvas.device;
    const int w = canvas.width, h = canvas.height;
    if (progress >= 1.0f || !has_scene(dev, from)) {
        return render_scene(dev, canvas.target.fbo, w, h, to, time, &canvas.drawn);
    }
    canvas.drawn = sc::CanvasDrawn();  // two blooms mixed: nothing the next frame can build on
    int ready = dev.prepare_outputs();
    if (ready != SC_OK) return ready;
    for (Target *t : {&canvas.outgoing, &canvas.incoming}) {
        int made = fit(*t, w, h);
        if (made != SC_OK) return made;
    }
    canvas.transition_used = time;
    int code = render_scene(dev, canvas.outgoing.fbo, w, h, from, time);
    if (code != SC_OK) return code;
    code = render_scene(dev, canvas.incoming.fbo, w, h, to, time);
    if (code != SC_OK) return code;

    GLuint map = 0, clip = 0;
    if (how.mode == SC_TRANSITION_WIPE && how.wipe_map) {
        auto found = dev.comp.masks.find(how.wipe_map);
        if (found != dev.comp.masks.end()) map = found->second.texture.id;
    }
    Program &p = dev.comp.transition;
    glUseProgram(p.id);
    const float shown = std::max(0.0f, progress);
    float dir[2] = {how.direction[0], how.direction[1]};
    if (dir[0] == 0 && dir[1] == 0) dir[0] = -1;  // left, as Python's default
    // render/compositor.py MODES: the same numbers, but the stinger is 7 there (7 is the Move here)
    glUniform1i(p.where("mode"), how.mode == SC_TRANSITION_STINGER ? 7 : how.mode);
    glUniform2f(p.where("out_size"), static_cast<float>(w), static_cast<float>(h));
    glUniform1f(p.where("progress"), shown);
    glUniform2f(p.where("dir"), dir[0], dir[1]);
    glUniform1f(p.where("softness"), std::clamp(how.softness, 0.0f, 1.0f));
    glUniform1i(p.where("use_map"), map ? 1 : 0);
    glUniform1f(p.where("level_max"), how.mode == SC_TRANSITION_LEAF || how.mode == SC_TRANSITION_BLOOM
                                          ? shape_reach(how.mode, w, h, shown) : 1.0f);
    float rect[4] = {0, 0, 1, 1}, matte[2] = {0, 0};
    int show_overlay = 0, cut = 0;
    if (how.mode == SC_TRANSITION_STINGER) {
        cut = static_cast<double>(shown) * how.seconds >= how.cut_seconds ? 1 : 0;
        auto found = how.overlay ? dev.comp.sources.find(how.overlay) : dev.comp.sources.end();
        if (found != dev.comp.sources.end() && found->second.texture.id && !found->second.planar) {
            const Source &src = found->second;
            clip = src.texture.id;  // its swizzle gives the shader RGBA whatever the order it came in
            // render/compositor.py: the clip (or its picture half, beside a matte) covers the canvas, centred
            const double tw = std::max(1, src.pic_w), th = std::max(1, src.pic_h);
            const double half_w = how.matte == SC_STINGER_MATTE_RIGHT ? tw / 2 : tw;
            const double half_h = how.matte == SC_STINGER_MATTE_BELOW ? th / 2 : th;
            const double pa = half_w / std::max(1e-6, half_h), ca = static_cast<double>(w) / std::max(1, h);
            double x = 0, y = 0, cw = 1, ch = 1;
            if (pa > ca) {
                cw = ca / pa;
                x = (1 - cw) / 2;
            } else {
                ch = pa / ca;
                y = (1 - ch) / 2;
            }
            const double sx = half_w / tw, sy = half_h / th;
            // the picture may sit in a wider texture (rows padded): uv in the texture, not the picture
            const double fx = static_cast<double>(src.pic_w) / std::max(1, src.data_w);
            const double fy = static_cast<double>(src.pic_h) / std::max(1, src.data_h);
            rect[0] = static_cast<float>(x * sx * fx);
            rect[1] = static_cast<float>(y * sy * fy);
            rect[2] = static_cast<float>(cw * sx * fx);
            rect[3] = static_cast<float>(ch * sy * fy);
            matte[0] = how.matte == SC_STINGER_MATTE_RIGHT ? static_cast<float>(0.5 * fx) : 0.0f;
            matte[1] = how.matte == SC_STINGER_MATTE_BELOW ? static_cast<float>(0.5 * fy) : 0.0f;
            show_overlay = (how.matte != SC_STINGER_MATTE_NONE && how.matte_only) ? 0 : 1;
        }
    }
    glUniform4f(p.where("overlay_rect"), rect[0], rect[1], rect[2], rect[3]);
    glUniform2f(p.where("matte_offset"), matte[0], matte[1]);
    glUniform1i(p.where("show_overlay"), show_overlay);
    glUniform1i(p.where("cut"), cut);
    const char *units[] = {"old_scene", "new_scene", "overlay", "wipe_map"};
    for (int unit = 0; unit < 4; ++unit) glUniform1i(p.where(units[unit]), unit);
    bind(0, canvas.outgoing.texture.id);
    bind(1, canvas.incoming.texture.id);
    bind(2, clip ? clip : canvas.outgoing.texture.id);
    bind(3, map ? map : canvas.outgoing.texture.id);
    if (map) wrap(GL_REPEAT);  // as the Python engine samples a wipe picture (masks on items clamp)
    draw_triangle(p, canvas.target.fbo, w, h);
    if (map) {
        bind(3, map);
        wrap(GL_CLAMP_TO_EDGE);
        bind(3, 0);
    }
    glUseProgram(0);
    return SC_OK;
}

int read_nv12(sc_canvas &canvas, uint8_t *out, int width, int height, int scale_mode) {
    int drawn = draw_nv12(canvas, canvas.y_plane, canvas.uv_plane, width, height, scale_mode);
    if (drawn != SC_OK) return drawn;
    glPixelStorei(GL_PACK_ALIGNMENT, 1);
    glPixelStorei(GL_PACK_ROW_LENGTH, 0);
    glBindFramebuffer(GL_READ_FRAMEBUFFER, canvas.y_plane.fbo);
    glReadPixels(0, 0, width, height, GL_RED, GL_UNSIGNED_BYTE, out);
    glBindFramebuffer(GL_READ_FRAMEBUFFER, canvas.uv_plane.fbo);
    glReadPixels(0, 0, width / 2, height / 2, GL_RG, GL_UNSIGNED_BYTE, out + static_cast<size_t>(width) * height);
    glBindFramebuffer(GL_READ_FRAMEBUFFER, 0);
    glPixelStorei(GL_PACK_ALIGNMENT, 4);
    const GLenum error = glGetError();
    if (error != GL_NO_ERROR) return fail(SC_ERR_DEVICE, "sc_canvas_read_nv12: OpenGL error " + std::to_string(error));
    return SC_OK;
}

}  // namespace

// The canvas as NV12 planes, drawn into y (R8, width x height) and uv (RG8, half each way), made or resized here.
int sc::gl::draw_nv12(sc_canvas &canvas, Target &y, Target &uv, int width, int height, int scale_mode) {
    sc_device &dev = *canvas.device;
    int ready = dev.prepare_outputs();
    if (ready != SC_OK) return ready;
    int made = fit(y, width, height, GL_R8, GL_RED);
    if (made == SC_OK) made = fit(uv, width / 2, height / 2, GL_RG8, GL_RG);
    if (made != SC_OK) return made;
    Program &p = dev.comp.nv12;
    glUseProgram(p.id);
    glUniform1i(p.where("canvas"), 0);
    glUniform2f(p.where("texel"), 1.0f / static_cast<float>(width), 1.0f / static_cast<float>(height));
    glUniform1i(p.where("scale_mode"), std::clamp(scale_mode, 0, 3));
    struct Plane {
        Target *target;
        int w, h, chroma;
    };
    const Plane planes[] = {{&y, width, height, 0}, {&uv, width / 2, height / 2, 1}};
    for (const Plane &plane : planes) {
        glUseProgram(p.id);
        glUniform2f(p.where("out_size"), static_cast<float>(plane.w), static_cast<float>(plane.h));
        glUniform1i(p.where("chroma"), plane.chroma);
        bind(0, canvas.target.texture.id);
        draw_triangle(p, plane.target->fbo, plane.w, plane.h);
    }
    glUseProgram(0);
    return SC_OK;
}

int sc_device::prepare_outputs() {
    int ready = prepare_compositor();
    if (ready != SC_OK) return ready;
    ready = make_program(comp.transition, GLSL_TRANSITION_FRAGMENT, "The transition's shaders");
    if (ready != SC_OK) return ready;
    return make_program(comp.nv12, GLSL_NV12_FRAGMENT, "The NV12 output's shaders");
}

extern "C" {

SC_API int sc_canvas_render_transition(sc_canvas *canvas, uint64_t from, uint64_t to, double time,
                                       const sc_transition *how, float progress) {
    return device_call(canvas ? canvas->device : nullptr, "sc_canvas_render_transition", [&]() -> int {
        if (!how) return fail(SC_ERR_ARGUMENT, "sc_canvas_render_transition: no transition");
        return render_transition(*canvas, from, to, time, *how, progress);
    });
}

SC_API int sc_canvas_read_nv12(sc_canvas *canvas, uint8_t *out, int width, int height, int scale_mode) {
    return device_call(canvas ? canvas->device : nullptr, "sc_canvas_read_nv12", [&]() -> int {
        if (!out) return fail(SC_ERR_ARGUMENT, "sc_canvas_read_nv12: no output");
        if (width < 2 || height < 2 || width % 2 || height % 2 || width > 16384 || height > 16384)
            return fail(SC_ERR_ARGUMENT, "sc_canvas_read_nv12: width and height must be even, 2 to 16384");
        return read_nv12(*canvas, out, width, height, scale_mode);
    });
}

}  // extern "C"

// Makes every program and draws each once into a tiny picture, the way frames use them. Drivers may finish a
// program only on its first draw (Apple's software renderer took over 2 s): the engine does this while it makes
// its device, so that cost is never inside a frame.
int sc_device::warm_up() {
    int ready = prepare_outputs();
    if (ready != SC_OK) return ready;
    Target t;
    ready = make_target(4, 4, t);
    if (ready != SC_OK) return ready;
    glBindFramebuffer(GL_FRAMEBUFFER, t.fbo);
    glViewport(0, 0, 4, 4);
    glEnable(GL_BLEND);
    glBlendEquation(GL_FUNC_ADD);
    glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
    glUseProgram(comp.program.id);
    glUniform1i(comp.program.where("tex"), 0);  // its samplers on their own units, as gl_compositor.cpp sets them
    glUniform1i(comp.program.where("lut"), 1);
    glUniform1i(comp.program.where("mask"), 2);
    glUniform1i(comp.program.where("person_mask"), 3);
    glUniform1i(comp.program.where("backdrop"), 4);
    glBindVertexArray(comp.program.vao);
    glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
    glBindVertexArray(0);
    glDisable(GL_BLEND);
    glBindFramebuffer(GL_FRAMEBUFFER, 0);
    for (Program *p : {&comp.transition, &comp.nv12}) {
        glUseProgram(p->id);
        draw_triangle(*p, t.fbo, 4, 4);
    }
    glUseProgram(0);
    glFinish();
    while (glGetError() != GL_NO_ERROR) {
    }  // a warm-up draw's complaint (none expected) must not land on the first frame's checks
    return SC_OK;
}
