// PhoneFaces.h: the camera's picture to the graphics chip and back, round facefx::Fx.
#import "PhoneFaces.h"

#import <Foundation/Foundation.h>
#import <OpenGLES/EAGL.h>
#import <OpenGLES/ES3/gl.h>
#import <OpenGLES/ES3/glext.h>

#include <algorithm>
#include <cmath>
#include <memory>
#include <mutex>
#include <string>
#include <vector>

#include "facefx.h"

namespace {
void (*g_line)(const char *) = nullptr;
void say(const std::string &words) {
    if (g_line) g_line(words.c_str());
}

constexpr double RATE = 15;           // looks a second, as Android
constexpr int LOOK_SIDE = 480;        // the finder's copy, on its long side (the PC's faces_due)
constexpr float DEEP_BELOW = 0.5f;    // the PC's: deep skin takes the "@deep" paints
constexpr double SAY_EVERY_S = 3;

struct Picture {
    std::vector<uint8_t> rgba;
    int w = 0, h = 0;
};

struct Slot {
    Picture plain, deep;
    bool changed = false;
    GLuint tex = 0;
    bool shows_deep = false;

    bool any() const { return !plain.rgba.empty(); }

    // On the graphics chip: the one for this skin, sent again only when it's another.
    void put(float skin) {
        const bool d = !deep.rgba.empty() && skin < DEEP_BELOW;
        if (!any()) {
            gone();
            changed = false;
            return;
        }
        if (tex && !changed && d == shows_deep) return;
        const Picture &p = d ? deep : plain;
        if (!tex) glGenTextures(1, &tex);
        glBindTexture(GL_TEXTURE_2D, tex);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, p.w, p.h, 0, GL_RGBA, GL_UNSIGNED_BYTE, p.rgba.data());
        shows_deep = d;
        changed = false;
    }

    void gone() {
        if (tex) glDeleteTextures(1, &tex);
        tex = 0;
    }
};
}  // namespace

namespace sc {  // the engine's log lines (face_finder.cpp: a model it can't read)
void log_line(int, const std::string &message) { say(message); }
}  // namespace sc

struct sc_faces {
    std::mutex lock;  // everything below, and all the drawing
    facefx::Look look;
    Slot slots[2];
    bool resting = false, broken = false;

    EAGLContext *gl = nil;
    CVOpenGLESTextureCacheRef cache = nullptr;
    CVPixelBufferPoolRef pool = nullptr;
    int w = 0, h = 0, lw = 0, lh = 0;
    GLuint in_fbo = 0, out_fbo = 0, look_fbo = 0, look_tex = 0;
    std::vector<uint8_t> small;
    std::unique_ptr<facefx::Fx> fx;
    int said = -1;
    double said_at = -1e9;

    bool wanted() const {
        return look.smooth > 0 || look.eyes > 0 || look.under > 0 || look.glow > 0 || slots[0].any() || slots[1].any();
    }

    bool start() {
        if (gl) return [EAGLContext setCurrentContext:gl];
        gl = [[EAGLContext alloc] initWithAPI:kEAGLRenderingAPIOpenGLES3];
        if (!gl || ![EAGLContext setCurrentContext:gl] ||
            CVOpenGLESTextureCacheCreate(kCFAllocatorDefault, nullptr, gl, nullptr, &cache) != kCVReturnSuccess) {
            say("face: can't draw on this phone");
            stop();
            broken = true;
            return false;
        }
        glGenFramebuffers(1, &in_fbo);
        glGenFramebuffers(1, &out_fbo);
        glGenFramebuffers(1, &look_fbo);
        if (!fx) fx = std::make_unique<facefx::Fx>();
        return true;
    }

    // Lets go of everything on the graphics chip, and waits until it's done with it.
    void stop() {
        if (gl) {
            [EAGLContext setCurrentContext:gl];
            if (fx) fx->release_gl();
            for (Slot &s : slots) s.gone();
            if (look_tex) glDeleteTextures(1, &look_tex);
            const GLuint fbos[3] = {in_fbo, out_fbo, look_fbo};
            glDeleteFramebuffers(3, fbos);
            if (cache) CVOpenGLESTextureCacheFlush(cache, 0);
            glFinish();
            [EAGLContext setCurrentContext:nil];
        }
        if (cache) CFRelease(cache);
        if (pool) CVPixelBufferPoolRelease(pool);
        cache = nullptr;
        pool = nullptr;
        in_fbo = out_fbo = look_fbo = look_tex = 0;
        w = h = lw = lh = 0;
        gl = nil;
    }

    bool size(int width, int height) {
        if (width == w && height == h && pool) return true;
        if (pool) CVPixelBufferPoolRelease(pool);
        pool = nullptr;
        NSDictionary *want = @{
            (id)kCVPixelBufferPixelFormatTypeKey : @(kCVPixelFormatType_32BGRA),
            (id)kCVPixelBufferWidthKey : @(width),
            (id)kCVPixelBufferHeightKey : @(height),
            (id)kCVPixelBufferIOSurfacePropertiesKey : @{},
            (id)kCVPixelBufferOpenGLESCompatibilityKey : @YES,
            (id)kCVPixelBufferMetalCompatibilityKey : @YES,
        };
        if (CVPixelBufferPoolCreate(kCFAllocatorDefault, nullptr, (__bridge CFDictionaryRef)want, &pool) !=
            kCVReturnSuccess)
            return false;
        w = width, h = height;
        const double k = std::min(1.0, static_cast<double>(LOOK_SIDE) / std::max(w, h));
        lw = std::max(16, static_cast<int>(std::lround(w * k)));
        lh = std::max(16, static_cast<int>(std::lround(h * k)));
        small.resize(static_cast<size_t>(lw) * lh * 4);
        if (!look_tex) glGenTextures(1, &look_tex);
        glBindTexture(GL_TEXTURE_2D, look_tex);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, lw, lh, 0, GL_RGBA, GL_UNSIGNED_BYTE, nullptr);
        glBindFramebuffer(GL_FRAMEBUFFER, look_fbo);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, look_tex, 0);
        return glCheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE;
    }

    // A picture's own memory as a texture (no copy), and as what `fbo` reads or draws.
    CVOpenGLESTextureRef share(CVPixelBufferRef picture, GLuint fbo) {
        CVOpenGLESTextureRef made = nullptr;
        if (CVOpenGLESTextureCacheCreateTextureFromImage(kCFAllocatorDefault, cache, picture, nullptr, GL_TEXTURE_2D,
                                                         GL_RGBA, w, h, GL_BGRA, GL_UNSIGNED_BYTE, 0,
                                                         &made) != kCVReturnSuccess)
            return nullptr;
        glBindTexture(GL_TEXTURE_2D, CVOpenGLESTextureGetName(made));
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        glBindFramebuffer(GL_FRAMEBUFFER, fbo);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, CVOpenGLESTextureGetName(made), 0);
        if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE) {
            CFRelease(made);
            return nullptr;
        }
        return made;
    }

    void copy(GLuint to, int width, int height, GLenum how) {
        glBindFramebuffer(GL_READ_FRAMEBUFFER, in_fbo);
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER, to);
        glBlitFramebuffer(0, 0, w, h, 0, 0, width, height, GL_COLOR_BUFFER_BIT, how);
    }

    // Every picture's first row is its top here, in memory and on the chip alike, as facefx wants it.
    CVPixelBufferRef draw(CVPixelBufferRef camera) {
        CVPixelBufferRef out = nullptr;
        if (CVPixelBufferPoolCreatePixelBuffer(kCFAllocatorDefault, pool, &out) != kCVReturnSuccess) return nullptr;
        CVOpenGLESTextureRef from = share(camera, in_fbo), to = share(out, out_fbo);
        if (!from || !to) {
            if (from) CFRelease(from);
            if (to) CFRelease(to);
            CVPixelBufferRelease(out);
            return nullptr;
        }
        glDisable(GL_BLEND);
        glDisable(GL_SCISSOR_TEST);
        if (fx->due(facefx::Fx::now_seconds(), RATE)) {
            copy(look_fbo, lw, lh, GL_LINEAR);
            glBindFramebuffer(GL_FRAMEBUFFER, look_fbo);
            glReadPixels(0, 0, lw, lh, GL_RGBA, GL_UNSIGNED_BYTE, small.data());
            fx->offer(small.data(), lw, lh, lw * 4, facefx::Fx::now_seconds());
        }
        for (Slot &s : slots) s.put(fx->skin());
        copy(out_fbo, w, h, GL_NEAREST);
        glBindFramebuffer(GL_FRAMEBUFFER, out_fbo);
        glViewport(0, 0, w, h);
        look.makeup = slots[0].tex;
        look.paint = slots[1].tex;
        const double now = facefx::Fx::now_seconds();
        const int drawn = fx->draw(CVOpenGLESTextureGetName(from), w, h, look, now);
        glBindFramebuffer(GL_FRAMEBUFFER, 0);
        glBindTexture(GL_TEXTURE_2D, 0);
        glFlush();  // (enough for the picture's memory to be read next)
        CFRelease(from);
        CFRelease(to);
        CVOpenGLESTextureCacheFlush(cache, 0);
        CVBufferPropagateAttachments(camera, out);  // the same colours
        if (drawn != said && now - said_at > SAY_EVERY_S) {
            said = drawn;
            said_at = now;
            say(drawn ? "face: on the face (look took " + std::to_string(std::lround(fx->look_ms())) + " ms)"
                      : "face: no face seen");
        }
        return out;
    }
};

int sc_faces_can(void) {
    static const int can = [[EAGLContext alloc] initWithAPI:kEAGLRenderingAPIOpenGLES3] != nil;
    return can;
}

void sc_faces_log_to(void (*line)(const char *)) { g_line = line; }

sc_faces *sc_faces_new(void) { return new sc_faces(); }

void sc_faces_free(sc_faces *f) {
    if (!f) return;
    f->stop();
    delete f;
}

void sc_faces_touch(sc_faces *f, float smooth, float eyes, float under, float glow) {
    std::lock_guard<std::mutex> hold(f->lock);
    f->look.smooth = smooth, f->look.eyes = eyes, f->look.under = under, f->look.glow = glow;
}

void sc_faces_strength(sc_faces *f, float makeup, float paint, float light) {
    std::lock_guard<std::mutex> hold(f->lock);
    f->look.makeup_opacity = makeup, f->look.paint_opacity = paint, f->look.light = light;
}

void sc_faces_picture(sc_faces *f, int slot, int deep, const uint8_t *rgba, int width, int height) {
    if (slot < 0 || slot > 1) return;
    Picture made;
    if (rgba && width > 0 && height > 0)
        made.rgba.assign(rgba, rgba + static_cast<size_t>(width) * height * 4), made.w = width, made.h = height;
    std::lock_guard<std::mutex> hold(f->lock);
    Slot &s = f->slots[slot];
    std::swap(deep ? s.deep : s.plain, made);
    s.changed = true;
}

void sc_faces_rest(sc_faces *f, int on) {
    std::lock_guard<std::mutex> hold(f->lock);
    f->resting = on != 0;
    if (on) f->stop();
}

CVPixelBufferRef sc_faces_frame(sc_faces *f, CVPixelBufferRef camera) {
    std::lock_guard<std::mutex> hold(f->lock);
    if (f->resting || f->broken) return nullptr;
    if (!f->wanted()) {
        if (f->gl) f->stop();  // all off: its memory goes too
        return nullptr;
    }
    if (!camera || CVPixelBufferGetPixelFormatType(camera) != kCVPixelFormatType_32BGRA) return nullptr;
    @autoreleasepool {
        if (!f->start()) return nullptr;
        CVPixelBufferRef out = nullptr;
        if (f->size(static_cast<int>(CVPixelBufferGetWidth(camera)), static_cast<int>(CVPixelBufferGetHeight(camera))))
            out = f->draw(camera);
        [EAGLContext setCurrentContext:nil];
        if (!out) {
            say("face: a picture couldn't be drawn, so the camera's own is shown from now on");
            f->stop();
            f->broken = true;
        }
        return out;
    }
}
