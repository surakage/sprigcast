// segmenter.h for OpenGL (Mac and Linux): the person behind the Backdrop filter. The picture is drawn small on the
// card and read back through a pixel buffer with a fence, the processor finds the person in it (person_finder.h),
// and the mask goes back up as a texture for the compositor. Nothing is waited for: a mask is a frame or two behind
// the picture it was made from, and until the first one all of the picture counts as room (it never flashes).
#pragma once

#include "gl_internal.h"

#include <functional>

namespace sc::gl {

struct PersonViews {
    GLuint mask = 0;                // R8, 1 = the person; the model's size
    bool found = false;             // a mask has come back (before that `mask` is empty: nobody)
    GLuint room = 0;                // the room blurred without the person (asked for), else 0
    float map[4] = {1, 1, 0, 0};    // the picture's u, v into the mask's: uv * map.xy + map.zw
};

// Draws the picture into `fbo` (width x height, cleared to see-through), its u, v 0..1 landing on map.zw .. map.zw +
// map.xy of it: letterboxed, so the model sees it unstretched.
using PersonDraw = std::function<void(GLuint fbo, int width, int height, const float (&map)[4])>;

// As sc::segment (segmenter.h), for picture `key` (pic_w x pic_h). The context must be current; the framebuffer, the
// program, blending and texture units 0 and 1 are left changed (the caller sets its own again).
bool person_find(sc_device &dev, uint64_t key, int pic_w, int pic_h, bool room, float blur, float steady,
                 const PersonDraw &draw, PersonViews &out);
// As sc::segment_rest: called as a scene is drawn, lets go of everything 10 seconds after a picture last asked.
void person_rest(sc_device &dev);
// Lets go of everything now, before the device's context goes. The context must be current.
void person_release(sc_device &dev);

}  // namespace sc::gl
