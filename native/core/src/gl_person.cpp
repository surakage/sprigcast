// The Backdrop filter's person finder on OpenGL (gl_person.h).
#include "gl_person.h"

#include "person_finder.h"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstring>
#include <string>
#include <unordered_map>
#include <vector>

namespace sc::gl {

namespace {

constexpr int MASK_W = person::WIDTH, MASK_H = person::HEIGHT;
constexpr double REST_S = 10.0;

// shader_segmenter.h cs_blur_across and cs_blur_down as two passes: the room blurred, leaving the person out (their
// colors don't bleed into it). Across writes (color x room weight, room weight); down divides it back.
const char VERTEX[] = R"GLSL(
#version 330
void main() {
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
)GLSL";
const char BLUR[] = R"GLSL(
#version 330
uniform sampler2D picture;  // down: what across wrote
uniform sampler2D person;
uniform bool down;
uniform float radius;
uniform float sigma;
out vec4 color;
void main() {
    ivec2 size = textureSize(picture, 0), at = ivec2(gl_FragCoord.xy);
    int r = int(radius);
    vec4 acc = vec4(0.0);
    float total = 0.0;
    for (int t = -r; t <= r; t++) {
        float g = exp(-0.5 * float(t * t) / (sigma * sigma));
        if (down) {
            acc += texelFetch(picture, ivec2(at.x, clamp(at.y + t, 0, size.y - 1)), 0) * g;
        } else {
            int x = clamp(at.x + t, 0, size.x - 1);
            float room = 1.0 - textureLod(person, (vec2(x, at.y) + 0.5) / vec2(size), 0.0).r + 0.002;
            vec4 p = texelFetch(picture, ivec2(x, at.y), 0);
            vec3 rgb = p.a > 0.0 ? clamp(p.rgb / p.a, 0.0, 1.0) : vec3(0.0);
            acc += vec4(rgb * room, room) * g;
        }
        total += g;
    }
    color = down ? vec4(acc.rgb / max(acc.a, 0.00001), 1.0) : acc / total;
}
)GLSL";

double now_seconds() {
    return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

std::atomic<double> g_last_used{-1e9};

struct Picture {
    int pic_w = 0, pic_h = 0;
    float map[4] = {1, 1, 0, 0};
    uint64_t finder_key = 0;    // person_finder.h's: this picture at this size
    Target small, big, across, room;
    Texture mask;
    GLuint buffer = 0;          // the small picture on its way back
    GLsync fence = nullptr;
    double drawn = -1e9;         // when it was drawn
    uint64_t have = 0;          // the mask in `mask`
    float room_blur = -1;       // the blur `room` was made with, < 0 not made
    double used = 0;
};

void drop(Picture &p) {
    if (p.fence) glDeleteSync(p.fence);
    if (p.buffer) glDeleteBuffers(1, &p.buffer);
    p = Picture();
}

void clamp_edges(GLuint texture) {
    glBindTexture(GL_TEXTURE_2D, texture);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
}

bool reached(GLsync fence) {
    const GLenum r = glClientWaitSync(fence, 0, 0);
    return r == GL_ALREADY_SIGNALED || r == GL_CONDITION_SATISFIED || r == GL_WAIT_FAILED;
}

}  // namespace

struct PersonFinder {
    std::unordered_map<uint64_t, Picture> pictures;
    Program blur;
    bool blur_failed = false;
    std::vector<uint8_t> mask;

    void release() {
        for (auto &[key, p] : pictures) drop(p);
        pictures.clear();
        if (blur.vao) glDeleteVertexArrays(1, &blur.vao);
        if (blur.id) glDeleteProgram(blur.id);
        blur = Program();
    }

    bool start(Picture &p, uint64_t key, int pic_w, int pic_h) {
        drop(p);
        p.pic_w = pic_w;
        p.pic_h = pic_h;
        p.finder_key = key ^ (uint64_t(pic_w) << 40) ^ (uint64_t(pic_h) << 20);
        const double model = double(MASK_W) / MASK_H, pic = double(pic_w) / pic_h;
        p.map[0] = pic >= model ? 1.0f : static_cast<float>(pic / model);  // wider than the model: bars above, below
        p.map[1] = pic >= model ? static_cast<float>(model / pic) : 1.0f;
        p.map[2] = (1.0f - p.map[0]) * 0.5f;
        p.map[3] = (1.0f - p.map[1]) * 0.5f;
        if (make_target(MASK_W, MASK_H, p.small) != SC_OK) return false;
        const std::vector<uint8_t> none(size_t{MASK_W} * MASK_H, 0);
        glActiveTexture(GL_TEXTURE0);
        glGenTextures(1, &p.mask.id);
        p.mask.width = MASK_W;
        p.mask.height = MASK_H;
        clamp_edges(p.mask.id);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
        glPixelStorei(GL_UNPACK_ROW_LENGTH, 0);
        glTexImage2D(GL_TEXTURE_2D, 0, GL_R8, MASK_W, MASK_H, 0, GL_RED, GL_UNSIGNED_BYTE, none.data());
        glGenBuffers(1, &p.buffer);
        glBindBuffer(GL_PIXEL_PACK_BUFFER, p.buffer);
        glBufferData(GL_PIXEL_PACK_BUFFER, GLsizeiptr{MASK_W} * MASK_H * 4, nullptr, GL_STREAM_READ);
        glBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
        return true;
    }

    void clear(const Target &t) {
        glBindFramebuffer(GL_FRAMEBUFFER, t.fbo);
        glViewport(0, 0, t.width(), t.height());
        glClearColor(0, 0, 0, 0);
        glClear(GL_COLOR_BUFFER_BIT);
    }

    // The small picture drawn and asked back.
    void look(Picture &p, const PersonDraw &draw) {
        clear(p.small);
        draw(p.small.fbo, MASK_W, MASK_H, p.map);
        glBindFramebuffer(GL_READ_FRAMEBUFFER, p.small.fbo);
        glBindBuffer(GL_PIXEL_PACK_BUFFER, p.buffer);
        glPixelStorei(GL_PACK_ALIGNMENT, 1);
        glPixelStorei(GL_PACK_ROW_LENGTH, 0);
        glReadPixels(0, 0, MASK_W, MASK_H, GL_RGBA, GL_UNSIGNED_BYTE, nullptr);
        glBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
        p.fence = glFenceSync(GL_SYNC_GPU_COMMANDS_COMPLETE, 0);
        p.drawn = now_seconds();
    }

    // The small picture back from the card (if it is) and on to the processor.
    void hand_over(Picture &p, float steady) {
        if (!p.fence || !reached(p.fence)) return;
        glDeleteSync(p.fence);
        p.fence = nullptr;
        glBindBuffer(GL_PIXEL_PACK_BUFFER, p.buffer);
        const void *mapped = glMapBufferRange(GL_PIXEL_PACK_BUFFER, 0, GLsizeiptr{MASK_W} * MASK_H * 4, GL_MAP_READ_BIT);
        if (mapped) {
            person::offer(p.finder_key, static_cast<const uint8_t *>(mapped), steady, p.drawn);
            glUnmapBuffer(GL_PIXEL_PACK_BUFFER);
        }
        glBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
    }

    bool blur_ready() {
        if (blur.id || blur_failed) return blur.id != 0;
        std::string why;
        blur.id = program(VERTEX, BLUR, why);
        if (!blur.id) {
            blur_failed = true;
            log_line(SC_LOG_ERROR, "background: the room's blur: " + why);
            return false;
        }
        glGenVertexArrays(1, &blur.vao);
        return true;
    }

    // The room as it is now, blurred without the person in the newest mask.
    bool make_room(Picture &p, float amount, const PersonDraw &draw) {
        if (!blur_ready()) return false;
        if (!p.room.fbo) {
            if (make_target(MASK_W * 2, MASK_H * 2, p.big) != SC_OK ||
                make_target(MASK_W * 2, MASK_H * 2, GL_RGBA16F, GL_RGBA, p.across) != SC_OK ||
                make_target(MASK_W * 2, MASK_H * 2, p.room) != SC_OK) {
                p.room.reset();
                return false;
            }
            glActiveTexture(GL_TEXTURE0);
            clamp_edges(p.room.texture.id);
        }
        clear(p.big);
        draw(p.big.fbo, p.big.width(), p.big.height(), p.map);
        const float radius = std::round(2.0f + 30.0f * std::clamp(amount, 0.0f, 1.0f));
        glUseProgram(blur.id);
        glBindVertexArray(blur.vao);
        glDisable(GL_BLEND);
        glUniform1i(blur.where("picture"), 0);
        glUniform1i(blur.where("person"), 1);
        glUniform1f(blur.where("radius"), radius);
        glUniform1f(blur.where("sigma"), std::max(1.0f, radius / 2.5f));
        glActiveTexture(GL_TEXTURE1);
        glBindTexture(GL_TEXTURE_2D, p.mask.id);
        glActiveTexture(GL_TEXTURE0);
        for (const bool down : {false, true}) {
            const Target &to = down ? p.room : p.across;
            glBindFramebuffer(GL_FRAMEBUFFER, to.fbo);
            glViewport(0, 0, to.width(), to.height());
            glBindTexture(GL_TEXTURE_2D, down ? p.across.texture.id : p.big.texture.id);
            glUniform1i(blur.where("down"), down);
            glDrawArrays(GL_TRIANGLES, 0, 3);
        }
        glBindTexture(GL_TEXTURE_2D, 0);
        glActiveTexture(GL_TEXTURE1);
        glBindTexture(GL_TEXTURE_2D, 0);
        glActiveTexture(GL_TEXTURE0);
        p.room_blur = amount;
        return true;
    }
};

bool person_find(sc_device &dev, uint64_t key, int pic_w, int pic_h, bool room, float blur, float steady,
                 const PersonDraw &draw, PersonViews &out) {
    const double now = now_seconds();
    g_last_used.store(now);
    if (pic_w < 1 || pic_h < 1) return false;
    if (!dev.person_finder) dev.person_finder = std::make_shared<PersonFinder>();
    PersonFinder &f = *dev.person_finder;
    for (auto it = f.pictures.begin(); it != f.pictures.end();) {  // not drawn with the filter for a while
        if (it->first != key && now - it->second.used > REST_S) {
            drop(it->second);
            it = f.pictures.erase(it);
        } else {
            ++it;
        }
    }
    Picture &p = f.pictures[key];
    if ((p.pic_w != pic_w || p.pic_h != pic_h) && !f.start(p, key, pic_w, pic_h)) {
        drop(p);
        return false;
    }
    p.used = now;
    const person::Status status = person::wanted();
    if (status.broken || status.too_slow) return false;
    f.hand_over(p, steady);
    bool fresh = false;
    if (person::take(p.finder_key, p.have, f.mask)) {
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, p.mask.id);
        glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
        glPixelStorei(GL_UNPACK_ROW_LENGTH, 0);
        glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, MASK_W, MASK_H, GL_RED, GL_UNSIGNED_BYTE, f.mask.data());
        glBindTexture(GL_TEXTURE_2D, 0);
        fresh = true;
    }
    if (!p.fence && now - p.drawn >= status.interval * 0.9) f.look(p, draw);
    if (room && (fresh || p.room_blur != blur) && !f.make_room(p, blur, draw)) return false;
    out.mask = p.mask.id;
    out.found = p.have != 0;
    out.room = room ? p.room.texture.id : 0;
    std::memcpy(out.map, p.map, sizeof out.map);
    return true;
}

void person_rest(sc_device &dev) {
    if (!dev.person_finder || now_seconds() - g_last_used.load() < REST_S) return;
    person_release(dev);
    glFlush();  // the card frees what was let go now, not with some later frame
}

void person_release(sc_device &dev) {
    if (!dev.person_finder) return;
    dev.person_finder->release();
    dev.person_finder.reset();
}

}  // namespace sc::gl

extern "C" SC_API int sc_background_info(sc_background_status *out) {
    return sc::guarded("sc_background_info", [&]() -> int {
        if (!out) return sc::fail(SC_ERR_ARGUMENT, "sc_background_info: nowhere to put it");
        const bool recent = sc::gl::now_seconds() - sc::gl::g_last_used.load() < 3.0;
        const sc::person::Status s = sc::person::status();
        out->state = !recent ? SC_BACKGROUND_IDLE : s.too_slow ? SC_BACKGROUND_TOO_SLOW
                     : s.broken ? SC_BACKGROUND_NO_CARD : SC_BACKGROUND_RUNNING;
        out->gpu_ms = s.ms;  // (the processor's time here)
        out->masks_per_second = recent ? s.masks_per_second : 0.0f;
        return SC_OK;
    });
}
