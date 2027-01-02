// A camera leaf's small copies for the face finder, on OpenGL (gl_face_snap.h).
#include "gl_face_snap.h"

#include "face_finder.h"

#include <algorithm>
#include <cmath>
#include <map>
#include <vector>

namespace sc::gl {

struct FaceSnaps {
    struct Copy {
        GLuint buffer = 0;
        GLsync fence = nullptr;
        bool busy = false;
        int width = 0, height = 0;
        uint64_t scene = 0, source = 0, parent = 0;
        std::array<float, 8> corners{};
        double time = 0;
    };
    struct Leaf {
        Target target;
        Copy copies[2];
        int next = 0;
        uint64_t changed = 0;
        double used = 0;
    };
    std::map<std::pair<uint64_t, uint64_t>, Leaf> leaves;  // source, scene
    double used = 0;

    static void drop(Copy &c) {  // the context is current
        if (c.fence) glDeleteSync(c.fence);
        if (c.buffer) glDeleteBuffers(1, &c.buffer);
        c = Copy();
    }
    static void drop(Leaf &leaf) {
        for (auto &c : leaf.copies) drop(c);
        leaf.target.reset();
    }
    // Lets go of the GL objects while the context is current (face_collect); a device going away takes its
    // context's objects with it, so then nothing is deleted.
    void release() {
        for (auto &[key, leaf] : leaves) drop(leaf);
        leaves.clear();
    }
    ~FaceSnaps() {
        for (auto &[key, leaf] : leaves) {
            for (auto &c : leaf.copies) c.buffer = 0, c.fence = nullptr;
            leaf.target.fbo = 0;
            leaf.target.texture.id = 0;
        }
    }
};

namespace {

bool reached(GLsync fence) {
    const GLenum r = glClientWaitSync(fence, 0, 0);
    return r == GL_ALREADY_SIGNALED || r == GL_CONDITION_SATISFIED || r == GL_WAIT_FAILED;
}

void hand_over(FaceSnaps::Copy &c) {
    if (c.fence && !reached(c.fence)) return;  // next frame
    if (c.fence) glDeleteSync(c.fence);
    c.fence = nullptr;
    c.busy = false;
    const size_t bytes = static_cast<size_t>(c.width) * c.height * 4;
    glBindBuffer(GL_PIXEL_PACK_BUFFER, c.buffer);
    const void *mapped = glMapBufferRange(GL_PIXEL_PACK_BUFFER, 0, static_cast<GLsizeiptr>(bytes), GL_MAP_READ_BIT);
    if (mapped) {  // canvas row 0 is the buffer's row 0 (as the preview read-back)
        face::faces_offer(c.source, c.scene, c.parent, static_cast<const uint8_t *>(mapped), c.width, c.height,
                          c.width * 4, c.corners, c.time);
        glUnmapBuffer(GL_PIXEL_PACK_BUFFER);
    }
    glBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
}

}  // namespace

void face_collect(sc_device &dev) {
    if (!dev.face_snaps) return;
    FaceSnaps &f = *dev.face_snaps;
    const double now = face::now_seconds();
    for (auto &[key, leaf] : f.leaves) {
        for (auto &c : leaf.copies) {
            if (c.busy) hand_over(c);
        }
    }
    for (auto it = f.leaves.begin(); it != f.leaves.end();) {
        if (now - it->second.used > 10.0) {
            FaceSnaps::drop(it->second);
            it = f.leaves.erase(it);
        } else {
            ++it;
        }
    }
    if (f.leaves.empty() && now - f.used > 10.0) {
        f.release();
        dev.face_snaps.reset();
    }
}

void face_snap(sc_device &dev, uint64_t source, uint64_t scene, uint64_t parent, double quad_w, double quad_h,
               const std::array<float, 8> &corners, uint64_t changed, double came,
               const FaceDraw &draw) {
    const int side = face::faces_due(source, scene);
    if (side <= 0 || quad_w < 16 || quad_h < 16) return;
    if (!dev.face_snaps) dev.face_snaps = std::make_shared<FaceSnaps>();
    FaceSnaps &f = *dev.face_snaps;
    FaceSnaps::Leaf &leaf = f.leaves[{source, scene}];
    const double now = face::now_seconds();
    leaf.used = f.used = now;
    if (changed && changed == leaf.changed) return;  // the camera has no new picture
    FaceSnaps::Copy &c = leaf.copies[leaf.next];
    if (c.busy) return;  // the card hasn't finished the copy before it: skip this look
    const double scale = std::min(1.0, side / std::max(quad_w, quad_h));
    const int width = std::max(16, static_cast<int>(std::lround(quad_w * scale)));
    const int height = std::max(16, static_cast<int>(std::lround(quad_h * scale)));
    if (leaf.target.width() != width || leaf.target.height() != height) {
        FaceSnaps::drop(leaf);
        if (make_target(width, height, leaf.target) != SC_OK || !leaf.target.fbo) return;
    }
    glBindFramebuffer(GL_FRAMEBUFFER, leaf.target.fbo);
    glViewport(0, 0, width, height);
    glClearColor(0, 0, 0, 1);
    glClear(GL_COLOR_BUFFER_BIT);
    draw(leaf.target.fbo, width, height);
    glBindFramebuffer(GL_READ_FRAMEBUFFER, leaf.target.fbo);
    if (!c.buffer) glGenBuffers(1, &c.buffer);
    glBindBuffer(GL_PIXEL_PACK_BUFFER, c.buffer);
    const size_t bytes = static_cast<size_t>(width) * height * 4;
    if (c.width != width || c.height != height) {
        glBufferData(GL_PIXEL_PACK_BUFFER, static_cast<GLsizeiptr>(bytes), nullptr, GL_STREAM_READ);
    }
    glPixelStorei(GL_PACK_ALIGNMENT, 1);
    glPixelStorei(GL_PACK_ROW_LENGTH, 0);
    glReadPixels(0, 0, width, height, GL_RGBA, GL_UNSIGNED_BYTE, nullptr);
    glBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
    glBindFramebuffer(GL_READ_FRAMEBUFFER, 0);
    glBindFramebuffer(GL_FRAMEBUFFER, 0);
    if (c.fence) glDeleteSync(c.fence);
    c.fence = glFenceSync(GL_SYNC_GPU_COMMANDS_COMPLETE, 0);
    c.busy = true;
    c.width = width;
    c.height = height;
    c.source = source;
    c.scene = scene;
    c.parent = parent;
    c.corners = corners;
    c.time = came > 0 ? came : now;
    leaf.changed = changed;
    leaf.next ^= 1;
}

}  // namespace sc::gl
