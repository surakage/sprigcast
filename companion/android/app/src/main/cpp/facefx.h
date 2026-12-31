// Go Live's Face tab on the phone (user 2026-12-29: "beauty filters, and other face filters"): the PC's own face finder
// (native/core/src/face_finder.cpp, Google's MediaPipe models run as SprigCast's own small programs) and the PC's own
// face drawing (face_draw.h + shader_face.h), around the phone's camera picture. LiveGl draws the camera upright into a
// texture, hands a small copy of it here a few times a second, and asks for the face to be drawn over the picture.
// Nothing here runs unless a beauty look or a filter is on. No Android in this file: tools/facefx_shots.cpp draws the
// same on a computer.
#pragma once

#include <cstdint>
#include <memory>

namespace facefx {

// What is drawn on the face now. All 0..1 except light (0..2).
struct Look {
    float smooth = 0, eyes = 0, under = 0, glow = 0;  // the touch-up (the PC's Critter Faces TOUCH)
    unsigned makeup = 0;   // a beauty look's makeup on the face map (0: none), under the filter's paint
    float makeup_opacity = 1;
    unsigned paint = 0;    // the filter's texture on the face map (0: none); both: first row the map's top
    bool premultiplied = true;
    float paint_opacity = 1;
    float light = 0.4f;    // how strongly the paint takes the face's own light and shadow
};

class Fx {
public:
    Fx();
    ~Fx();
    Fx(const Fx &) = delete;
    Fx &operator=(const Fx &) = delete;

    // Whether a new small picture is wanted now (at most `rate` a second, and the last one already looked at).
    bool due(double now, double rate = 15) const;
    // The newest small picture: rgba, its first row the picture's top. Any thread; returns at once (looked at on the
    // finder's own thread, the copy before it dropped). `time`: when the camera took it, steady seconds.
    void offer(const uint8_t *rgba, int width, int height, int stride, double time);
    // On the GL thread, with the target bound and its viewport set (width x height pixels, its first row the
    // picture's top, as the camera texture's): the face drawn over the picture already there. `camera`: the same
    // picture as an RGBA texture. How many faces were drawn (0: none seen just now).
    int draw(unsigned camera, int width, int height, const Look &look, double now);
    // The face's own brightness (cheeks, 0..1; 0.6 until a face is seen): deep skin takes the "@deep" paints.
    float skin() const;
    // The finder's last look, in ms (for the log).
    double look_ms() const;
    // GL objects go (the context must be current). The finder's thread ends on its own when nothing comes.
    void release_gl();
    // Steady-clock seconds, the clock `time` and `now` go by.
    static double now_seconds();

private:
    struct State;
    std::unique_ptr<State> s_;
};

}  // namespace facefx
