// face_snap.h for OpenGL (Mac and Linux): a wanted camera leaf drawn small and upright as the live canvas is drawn,
// then read back through a pixel buffer with a fence, collected a frame or two later and never waited for.
#pragma once

#include "gl_internal.h"

#include <array>
#include <functional>

namespace sc::gl {

struct FaceSnaps;  // gl_face_snap.cpp

using FaceDraw = std::function<void(GLuint fbo, int width, int height)>;

// As sc::face_snap (face_snap.h). The context must be current; the framebuffer is left unbound.
void face_snap(sc_device &dev, uint64_t source, uint64_t scene, uint64_t parent, double quad_w, double quad_h,
               const std::array<float, 8> &corners, uint64_t changed, double came,
               const FaceDraw &draw);
// As sc::face_collect. The context must be current.
void face_collect(sc_device &dev);

}  // namespace sc::gl
