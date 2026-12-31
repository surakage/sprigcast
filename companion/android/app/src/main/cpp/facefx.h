// Go Live's Face tab on the phone (user 2026-12-29: "beauty filters, and other face filters"): the PC's own face finder
// (native/core/src/face_finder.cpp, Google's MediaPipe models run as SprigCast's own small programs) and the PC's own
// face drawing (face_draw.h + shader_face.h), around the phone's camera picture. LiveGl draws the camera upright into a
// texture, hands a small copy of it here a few times a second, and asks for the face to be drawn over the picture.
// Nothing here runs unless a beauty look or a filter is on. No Android in this file: tools/facefx_shots.cpp draws the
// same on a computer.
#pragma once

#include <cstdint>
#include <memory>
#include <vector>

namespace facefx {

// A fruit to become (the PC's Critter Faces _fruit): a plain colour covers the camera, the fruit floats where the head
// was, turned and nodded as the head is (one picture at a time), with the camera's own eyes, brows and lips on it.
struct Fruit {
    struct Picture {
        unsigned texture = 0;  // RGBA, premultiplied, its first row the picture's top
        int yaw = 0;           // the turn it was drawn at (degrees)
        int nod = 0;           // its row in the PC's faces.json "nods" (0: the "turns" row)
        float left = -1, right = -1;  // the fruit's own edges at the face's height ("rows"), -1: not known
    };
    std::vector<Picture> pictures;
    float box_w = 1, box_h = 1, fit = 0.6f, tall = 2, face_x = 0, face_y = 0, body = 100;
    float skin[3] = {1, 1, 1};     // the skin round the eyes and lips turns this colour (0..1)
    float background[3] = {0, 0, 0};
    int turn_most = 90;            // degrees it turns at most (a thin fruit has no room for a face further round)
};

// What is drawn on the face now. All 0..1 except light (0..2).
struct Look {
    float smooth = 0, eyes = 0, under = 0, glow = 0;  // the touch-up (the PC's Critter Faces TOUCH)
    unsigned makeup = 0;   // a beauty look's makeup on the face map (0: none), under the filter's paint
    float makeup_opacity = 1;
    unsigned paint = 0;    // the filter's texture on the face map (0: none); both: first row the map's top
    bool premultiplied = true;
    float paint_opacity = 1;
    float light = 0.4f;    // how strongly the paint takes the face's own light and shadow
    const Fruit *fruit = nullptr;  // in place of everything above while there is one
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
