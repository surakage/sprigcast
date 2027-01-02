// PhoneFaces.h: the camera's picture to the graphics chip and back, round facefx::Fx.
#import "PhoneFaces.h"

#import <Foundation/Foundation.h>
#import <OpenGLES/EAGL.h>
#import <OpenGLES/ES3/gl.h>
#import <OpenGLES/ES3/glext.h>

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <deque>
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
constexpr float LIGHT_ABOVE = 0.57f;  // ...until it's well past it, or whiskers go black and white by turns
constexpr double SAY_EVERY_S = 3, LOST_S = 0.4;  // (a missed look or two isn't a lost face)
constexpr double BREAK_S = 0.3;       // a longer wait between two pictures: what was kept is too old to show
constexpr double FOLLOW_S = 1;        // how long another number of kept pictures must last before it's followed

struct Picture {
    std::vector<uint8_t> rgba;
    int w = 0, h = 0;

    Picture() = default;
    Picture(const uint8_t *from, int width, int height) {
        if (!from || width <= 0 || height <= 0) return;
        rgba.assign(from, from + static_cast<size_t>(width) * height * 4), w = width, h = height;
    }
    bool any() const { return !rgba.empty(); }
};

GLuint upload(GLuint tex, const Picture &p) {
    if (!tex) glGenTextures(1, &tex);
    glBindTexture(GL_TEXTURE_2D, tex);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, p.w, p.h, 0, GL_RGBA, GL_UNSIGNED_BYTE, p.rgba.data());
    return tex;
}

// A fruit: its layout for facefx, its pictures here until they're on the graphics chip (kept, for after a rest).
struct Fruit {
    facefx::Fruit about;
    std::vector<Picture> pictures;

    // Its textures, to be deleted: it has none after this.
    void drop(std::vector<GLuint> &dead) {
        for (auto &p : about.pictures) {
            if (p.texture) dead.push_back(p.texture);
            p.texture = 0;
        }
    }
    void put() {
        for (size_t i = 0; i < pictures.size(); ++i)
            if (!about.pictures[i].texture) about.pictures[i].texture = upload(0, pictures[i]);
    }
};

// A critter's ears and mane, kept the same way.
struct Critter {
    facefx::Critter about;
    std::vector<Picture> ears;
    Picture mane;

    bool any() const { return !ears.empty() || mane.any(); }
    void drop(std::vector<GLuint> &dead) {
        for (auto &e : about.ears) {
            if (e.texture) dead.push_back(e.texture);
            e.texture = 0;
        }
        if (about.mane) dead.push_back(about.mane);
        about.mane = 0;
    }
    void put() {
        for (size_t i = 0; i < ears.size(); ++i)
            if (!about.ears[i].texture) about.ears[i].texture = upload(0, ears[i]);
        if (mane.any() && !about.mane) about.mane = upload(0, mane);
    }
};

// A camera picture kept until its face is known: a copy of our own (the camera stops when too many of its are held).
struct Kept {
    CVPixelBufferRef picture;
    double at;  // the camera's own time for it, never compared with any other clock
};

struct Slot {
    Picture plain, deep;
    bool changed = false;
    GLuint tex = 0;
    bool shows_deep = false;

    bool any() const { return plain.any(); }

    // On the graphics chip: the one for this skin, sent again only when it's another.
    void put(float skin) {
        const bool d = deep.any() && skin < (shows_deep ? LIGHT_ABOVE : DEEP_BELOW);
        if (!any()) {
            gone();
            changed = false;
            return;
        }
        if (tex && !changed && d == shows_deep) return;
        tex = upload(tex, d ? deep : plain);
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
    std::unique_ptr<Fruit> making;       // sc_faces_fruit until sc_faces_fruit_use
    std::unique_ptr<Fruit> fruit;        // the one worn
    std::unique_ptr<Critter> growing, critter;  // the same for a critter's ears and mane
    std::vector<GLuint> dead;  // what was taken off: its textures go at the next picture, on the drawing's thread
    void (*on_seen)(void *, int) = nullptr;
    void *seen_with = nullptr;
    int seen = -1;
    double lost_since = -1;
    bool resting = false, broken = false;

    EAGLContext *gl = nil;
    CVOpenGLESTextureCacheRef cache = nullptr;
    CVPixelBufferPoolRef pool = nullptr;
    int w = 0, h = 0, lw = 0, lh = 0;
    GLuint in_fbo = 0, out_fbo = 0, look_fbo = 0, look_tex = 0;
    GLuint owned[2] = {0, 0};  // [by_hand] only: the camera's picture, the finished one
    bool by_hand = false;
    std::vector<uint8_t> small;
    std::unique_ptr<facefx::Fx> fx;
    int said = -1;
    double said_at = -1e9;
    double since = -1;  // the looks went on, or the face was lost (this phone's clock, as said_at)
    std::deque<Kept> kept;  // oldest first
    double gap = 1.0 / 30;  // the camera's usual seconds between pictures
    double shown_at = -1e300;  // the last finished picture's time: only later ones are handed back
    bool again = false;        // another view from the next picture on: what was known of the face is forgotten
    int back = 0, back_new = 0;  // how many pictures back is shown, and another number that's waiting to be followed
    double back_since = 0;

    bool wanted() const {
        return look.smooth > 0 || look.eyes > 0 || look.under > 0 || look.glow > 0 || slots[0].any() || slots[1].any() ||
               fruit || critter;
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

    // None of the kept pictures is shown any more.
    void drop() {
        for (const Kept &k : kept) CVPixelBufferRelease(k.picture);
        kept.clear();
    }

    // Lets go of everything on the graphics chip, and waits until it's done with it.
    void stop(const char *why = nullptr) {
        if (why && gl) say(why);
        drop();
        back = 0;
        since = -1;
        said = -1;
        said_at = -1e9;
        if (gl) {
            [EAGLContext setCurrentContext:gl];
            if (fx) fx->release_gl();
            for (Slot &s : slots) s.gone();
            if (fruit) fruit->drop(dead);
            if (critter) critter->drop(dead);
            bury();
            if (look_tex) glDeleteTextures(1, &look_tex);
            for (GLuint &t : owned) {
                if (t) glDeleteTextures(1, &t);
                t = 0;
            }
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
        seen = -1;
        lost_since = -1;
        in_fbo = out_fbo = look_fbo = look_tex = 0;
        w = h = lw = lh = 0;
        gl = nil;
    }

    void bury() {
        if (!dead.empty()) glDeleteTextures(static_cast<GLsizei>(dead.size()), dead.data());
        dead.clear();
    }

    bool size(int width, int height) {
        if (width == w && height == h && pool) return true;
        drop();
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
            kCVReturnSuccess) {
            say("face: no room for the pictures");
            return false;
        }
        w = width, h = height;
        const double k = std::min(1.0, static_cast<double>(LOOK_SIDE) / std::max(w, h));
        lw = std::max(16, static_cast<int>(std::lround(w * k)));
        lh = std::max(16, static_cast<int>(std::lround(h * k)));
        small.resize(static_cast<size_t>(lw) * lh * 4);
        if (!look_tex) glGenTextures(1, &look_tex);
        glBindTexture(GL_TEXTURE_2D, look_tex);
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, lw, lh, 0, GL_RGBA, GL_UNSIGNED_BYTE, nullptr);
        return bind(look_tex, look_fbo);
    }

    // A texture `fbo` reads or draws: smooth, its edges held.
    bool bind(GLuint tex, GLuint fbo) {
        glBindTexture(GL_TEXTURE_2D, tex);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        glBindFramebuffer(GL_FRAMEBUFFER, fbo);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, tex, 0);
        const GLenum is = glCheckFramebufferStatus(GL_FRAMEBUFFER);
        if (is != GL_FRAMEBUFFER_COMPLETE) say("face: framebuffer " + std::to_string(is));
        return is == GL_FRAMEBUFFER_COMPLETE;
    }

    // A picture's own memory as a texture (no copy).
    CVOpenGLESTextureRef share(CVPixelBufferRef picture, GLuint fbo) {
        CVOpenGLESTextureRef made = nullptr;
        const CVReturn got = CVOpenGLESTextureCacheCreateTextureFromImage(
            kCFAllocatorDefault, cache, picture, nullptr, GL_TEXTURE_2D, GL_RGBA, w, h, GL_BGRA, GL_UNSIGNED_BYTE, 0,
            &made);
        if (got != kCVReturnSuccess) {
            say("face: picture not shared with the graphics chip (" + std::to_string(got) + ")");
            return nullptr;
        }
        if (!bind(CVOpenGLESTextureGetName(made), fbo)) {
            CFRelease(made);
            return nullptr;
        }
        return made;
    }

    // Where a picture's memory can't be shared (the simulator): a texture of its own, filled from it or left empty.
    bool own(int which, CVPixelBufferRef picture, GLuint fbo) {
        if (!owned[which]) glGenTextures(1, &owned[which]);
        glBindTexture(GL_TEXTURE_2D, owned[which]);
        if (picture) {
            CVPixelBufferLockBaseAddress(picture, kCVPixelBufferLock_ReadOnly);
            glPixelStorei(GL_UNPACK_ROW_LENGTH, static_cast<GLint>(CVPixelBufferGetBytesPerRow(picture) / 4));
        }
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, w, h, 0, GL_BGRA, GL_UNSIGNED_BYTE,
                     picture ? CVPixelBufferGetBaseAddress(picture) : nullptr);
        if (picture) {
            glPixelStorei(GL_UNPACK_ROW_LENGTH, 0);
            CVPixelBufferUnlockBaseAddress(picture, kCVPixelBufferLock_ReadOnly);
        }
        return bind(owned[which], fbo);
    }

    void read_back(CVPixelBufferRef out) {
        CVPixelBufferLockBaseAddress(out, 0);
        glBindFramebuffer(GL_FRAMEBUFFER, out_fbo);
        glPixelStorei(GL_PACK_ROW_LENGTH, static_cast<GLint>(CVPixelBufferGetBytesPerRow(out) / 4));
        glReadPixels(0, 0, w, h, GL_BGRA, GL_UNSIGNED_BYTE, CVPixelBufferGetBaseAddress(out));
        glPixelStorei(GL_PACK_ROW_LENGTH, 0);
        CVPixelBufferUnlockBaseAddress(out, 0);
    }

    // The log's word on the face: the first one drawn at once, with how long it really took; one that comes and goes, at
    // most every SAY_EVERY_S (as Android's FaceFx.say).
    void say_face(bool on, double now) {
        if (said == (on ? 1 : 0)) return;
        if (!on && (now - lost_since < LOST_S || now - said_at < SAY_EVERY_S)) return;
        if (on) {
            say("face: on the face after " + std::to_string(std::lround((now - since) * 1000)) + " ms (look took " +
                std::to_string(std::lround(fx->look_ms())) + " ms)");
        } else {
            since = lost_since;
            say("face: no face seen");
        }
        said = on ? 1 : 0;
        said_at = now;
    }

    // How many pictures back to show, from the camera's own pace (facefx::Fx::held); a change has to last a second.
    void how_far_back(double time) {
        const int want = fx->held(gap);
        if (want == back) {
            back_new = 0;
            return;
        }
        if (back && want != back_new) {
            back_new = want;
            back_since = time;
            return;
        }
        if (back && time - back_since < FOLLOW_S) return;
        back = want;
        back_new = 0;
        char words[160];
        std::snprintf(words, sizeof words, "face: shown %d pictures back (%.0f ms; a picture each %.0f ms, look took %.0f ms)",
                      back, back * gap * 1000, gap * 1000, fx->look_ms());
        say(words);
    }

    void tell(bool found, double now) {
        if (found) lost_since = -1;
        else if (lost_since < 0) lost_since = now;
        const int is = found ? 1 : 0;
        if (is == seen || (!found && now - lost_since < LOST_S)) return;
        seen = is;
        if (on_seen) on_seen(seen_with, is);
    }

    void copy(GLuint to, int width, int height, GLenum how) {
        glBindFramebuffer(GL_READ_FRAMEBUFFER, in_fbo);
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER, to);
        glBlitFramebuffer(0, 0, w, h, 0, 0, width, height, GL_COLOR_BUFFER_BIT, how);
    }

    // The camera's picture, copied to keep, and a small copy of it to the finder now and then.
    bool keep(CVPixelBufferRef camera, double time) {
        CVPixelBufferRef mine = nullptr;
        if (CVPixelBufferPoolCreatePixelBuffer(kCFAllocatorDefault, pool, &mine) != kCVReturnSuccess) return false;
        CVOpenGLESTextureRef from = nullptr, to = nullptr;
        glDisable(GL_BLEND);
        glDisable(GL_SCISSOR_TEST);
        if (!by_hand) {
            from = share(camera, in_fbo);
            to = from ? share(mine, out_fbo) : nullptr;
            by_hand = !from || !to;
            if (by_hand) say("face: the pictures are copied instead");
            else copy(out_fbo, w, h, GL_NEAREST);
        }
        if (by_hand) {
            CVPixelBufferLockBaseAddress(camera, kCVPixelBufferLock_ReadOnly);
            CVPixelBufferLockBaseAddress(mine, 0);
            const auto *a = static_cast<const uint8_t *>(CVPixelBufferGetBaseAddress(camera));
            auto *b = static_cast<uint8_t *>(CVPixelBufferGetBaseAddress(mine));
            const size_t row_a = CVPixelBufferGetBytesPerRow(camera), row_b = CVPixelBufferGetBytesPerRow(mine);
            for (int y = 0; y < h; ++y) std::memcpy(b + y * row_b, a + y * row_a, static_cast<size_t>(w) * 4);
            CVPixelBufferUnlockBaseAddress(mine, 0);
            CVPixelBufferUnlockBaseAddress(camera, kCVPixelBufferLock_ReadOnly);
        }
        CVBufferPropagateAttachments(camera, mine);  // the same colours
        kept.push_back({mine, time});
        bool ok = true;
        if (fx->due(time, RATE)) {
            ok = !by_hand || own(0, mine, in_fbo);
            if (ok) {
                copy(look_fbo, lw, lh, GL_LINEAR);
                glBindFramebuffer(GL_FRAMEBUFFER, look_fbo);
                glReadPixels(0, 0, lw, lh, GL_RGBA, GL_UNSIGNED_BYTE, small.data());
                fx->offer(small.data(), lw, lh, lw * 4, time);
            }
        }
        if (from) CFRelease(from);
        if (to) CFRelease(to);
        return ok;
    }

    // A kept picture with the face drawn on it where it is in that very picture. Every picture's first row is its top
    // here, in memory and on the chip alike, as facefx wants it.
    CVPixelBufferRef draw(const Kept &of, int &drawn) {
        CVPixelBufferRef out = nullptr;
        if (CVPixelBufferPoolCreatePixelBuffer(kCFAllocatorDefault, pool, &out) != kCVReturnSuccess) return nullptr;
        CVOpenGLESTextureRef from = by_hand ? nullptr : share(of.picture, in_fbo);
        CVOpenGLESTextureRef to = from ? share(out, out_fbo) : nullptr;
        if (by_hand ? !(own(0, of.picture, in_fbo) && own(1, nullptr, out_fbo)) : !to) {
            if (from) CFRelease(from);
            CVPixelBufferRelease(out);
            return nullptr;
        }
        const GLuint from_name = by_hand ? owned[0] : CVOpenGLESTextureGetName(from);
        for (Slot &s : slots) s.put(fx->skin());
        if (fruit) fruit->put();
        if (critter) critter->put();
        look.fruit = fruit ? &fruit->about : nullptr;
        look.critter = critter ? &critter->about : nullptr;
        glDisable(GL_BLEND);
        glDisable(GL_SCISSOR_TEST);
        copy(out_fbo, w, h, GL_NEAREST);
        glBindFramebuffer(GL_FRAMEBUFFER, out_fbo);
        glViewport(0, 0, w, h);
        look.makeup = slots[0].tex;
        look.paint = slots[1].tex;
        drawn = fx->draw(from_name, w, h, look, of.at);
        if (by_hand) read_back(out);
        if (from) CFRelease(from);
        if (to) CFRelease(to);
        CVBufferPropagateAttachments(of.picture, out);
        return out;
    }

    // One camera picture in, the one from a moment before it out (facefx::Fx::held: its face has been looked at by then).
    int frame(CVPixelBufferRef camera, double time, CVPixelBufferRef *out, double *at) {
        const double now = facefx::Fx::now_seconds();
        if (since < 0) since = now;
        if (!size(static_cast<int>(CVPixelBufferGetWidth(camera)), static_cast<int>(CVPixelBufferGetHeight(camera))))
            return -1;
        if (!kept.empty()) {
            const double waited = time - kept.back().at;
            if (waited <= 0 || waited > BREAK_S) drop();
            else gap += (waited - gap) * 0.05;
        }
        if (again) fx->start_again(time);
        again = false;
        how_far_back(time);
        bury();
        if (!keep(camera, time)) return -1;
        while (static_cast<int>(kept.size()) > back + 1) {
            CVPixelBufferRelease(kept.front().picture);
            kept.pop_front();
        }
        const Kept &oldest = kept.front();
        if (oldest.at <= shown_at) return SC_FACES_WAIT;  // (still filling up: this one was shown already)
        int drawn = 0;
        CVPixelBufferRef done = fx->seen(oldest.at) ? draw(oldest, drawn) : CVPixelBufferRetain(oldest.picture);
        if (!done) return -1;
        tell(drawn > 0, now);
        say_face(drawn > 0, now);
        shown_at = oldest.at;
        *out = done;
        *at = oldest.at;
        return SC_FACES_DONE;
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
    Picture made(rgba, width, height);
    std::lock_guard<std::mutex> hold(f->lock);
    Slot &s = f->slots[slot];
    std::swap(deep ? s.deep : s.plain, made);
    s.changed = true;
}

void sc_faces_fruit(sc_faces *f, const float a[11]) {
    auto made = std::make_unique<Fruit>();
    facefx::Fruit &r = made->about;
    r.box_w = std::max(1.0f, a[0]), r.box_h = std::max(1.0f, a[1]), r.fit = a[2], r.tall = a[3];
    r.face_x = a[4], r.face_y = a[5], r.body = a[6];
    for (int i = 0; i < 3; ++i) r.skin[i] = a[7 + i];
    r.turn_most = static_cast<int>(a[10]);
    std::lock_guard<std::mutex> hold(f->lock);
    f->making = std::move(made);
}

void sc_faces_fruit_picture(sc_faces *f, const uint8_t *rgba, int width, int height, int yaw, int nod, float left,
                            float right) {
    Picture made(rgba, width, height);
    if (!made.any()) return;
    facefx::Fruit::Picture about;
    about.yaw = yaw, about.nod = nod, about.left = left, about.right = right;
    std::lock_guard<std::mutex> hold(f->lock);
    if (!f->making) return;
    f->making->pictures.push_back(std::move(made));
    f->making->about.pictures.push_back(about);
}

void sc_faces_fruit_use(sc_faces *f, int use) {
    std::lock_guard<std::mutex> hold(f->lock);
    if (f->fruit) f->fruit->drop(f->dead);
    f->fruit.reset();
    if (use && f->making && !f->making->pictures.empty()) f->fruit = std::move(f->making);
    f->making.reset();
}

void sc_faces_critter(sc_faces *f, float bounce, int flick) {
    auto made = std::make_unique<Critter>();
    made->about.bounce = bounce, made->about.flick = flick != 0;
    std::lock_guard<std::mutex> hold(f->lock);
    f->growing = std::move(made);
}

void sc_faces_critter_ear(sc_faces *f, const uint8_t *rgba, int width, int height, const float a[9]) {
    Picture made(rgba, width, height);
    if (!made.any()) return;
    facefx::Critter::Ear e;
    e.w = a[0], e.h = a[1], e.pivot_x = a[2], e.pivot_y = a[3], e.box_h = a[4];
    e.side = a[5], e.size = a[6], e.spread = a[7], e.lift = a[8];
    std::lock_guard<std::mutex> hold(f->lock);
    if (!f->growing) return;
    f->growing->ears.push_back(std::move(made));
    f->growing->about.ears.push_back(e);
}

void sc_faces_critter_mane(sc_faces *f, const uint8_t *rgba, int width, int height, const float a[6]) {
    Picture made(rgba, width, height);
    if (!made.any()) return;
    std::lock_guard<std::mutex> hold(f->lock);
    if (!f->growing) return;
    f->growing->mane = std::move(made);
    facefx::Critter &c = f->growing->about;
    c.mane_w = a[0], c.mane_h = a[1], c.mane_eye_x = a[2], c.mane_eye_y = a[3], c.mane_gap = a[4];
    c.mane_snug = a[5] > 0 ? a[5] : 1;
}

void sc_faces_critter_use(sc_faces *f, int use) {
    std::lock_guard<std::mutex> hold(f->lock);
    if (f->critter) f->critter->drop(f->dead);
    f->critter.reset();
    if (use && f->growing && f->growing->any()) f->critter = std::move(f->growing);
    f->growing.reset();
}

void sc_faces_on_seen(sc_faces *f, void (*seen)(void *, int), void *with) {
    std::lock_guard<std::mutex> hold(f->lock);
    f->on_seen = seen, f->seen_with = with;
}

void sc_faces_rest(sc_faces *f, int on) {
    std::lock_guard<std::mutex> hold(f->lock);
    f->resting = on != 0;
    if (on) f->stop("face: off the screen, its pictures let go");
}

void sc_faces_fresh(sc_faces *f) {
    std::lock_guard<std::mutex> hold(f->lock);
    f->drop();
    f->again = true;
}

void sc_faces_forget(sc_faces *f) {
    std::lock_guard<std::mutex> hold(f->lock);
    f->drop();
}

int sc_faces_frame(sc_faces *f, CVPixelBufferRef camera, double time, CVPixelBufferRef *out, double *at) {
    std::lock_guard<std::mutex> hold(f->lock);
    if (f->resting || f->broken) return SC_FACES_NONE;
    if (!f->wanted()) {
        if (f->gl) f->stop("face: off, its pictures let go");
        return SC_FACES_NONE;
    }
    if (!camera || !out || !at || CVPixelBufferGetPixelFormatType(camera) != kCVPixelFormatType_32BGRA)
        return SC_FACES_NONE;
    @autoreleasepool {
        if (!f->start()) return SC_FACES_NONE;
        const int is = f->frame(camera, time, out, at);
        glBindFramebuffer(GL_FRAMEBUFFER, 0);
        glBindTexture(GL_TEXTURE_2D, 0);
        glFlush();  // (enough for the picture's memory to be read next)
        CVOpenGLESTextureCacheFlush(f->cache, 0);
        [EAGLContext setCurrentContext:nil];
        if (is < 0) {
            say("face: a picture couldn't be drawn, so the camera's own is shown from now on");
            f->stop();
            f->broken = true;
            return SC_FACES_NONE;
        }
        return is;
    }
}
