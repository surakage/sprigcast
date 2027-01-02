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

// A critter's ears and a mane (the PC's Critter Faces _ears and _prop): pictures on the head, drawn before its paint.
struct Critter {
    struct Ear {
        unsigned texture = 0;  // RGBA, premultiplied, first row the top
        float w = 1, h = 1;    // the picture's size
        float pivot_x = 0, pivot_y = 0;  // where it grows from (its pixels)
        float box_h = 1;       // faces.json "box"[3]
        float side = 1, size = 1, spread = 0.5f, lift = 0;
    };
    std::vector<Ear> ears;
    float bounce = 3;          // degrees the ears swing (EAR_BOUNCE)
    bool flick = false;        // the fox's quick flick
    // what's worn round the face at the eyes (the lion's mane), or texture 0
    unsigned mane = 0;
    float mane_w = 1, mane_h = 1, mane_eye_x = 0, mane_eye_y = 0, mane_gap = 1, mane_snug = 1;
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
    const Critter *critter = nullptr;  // ears and mane, under the paint
};

class Fx {
public:
    Fx();
    ~Fx();
    Fx(const Fx &) = delete;
    Fx &operator=(const Fx &) = delete;

    // Whether a small copy of the picture taken at `now` is wanted (at most `rate` a second, fewer while the head is
    // still, and the last one already looked at).
    bool due(double now, double rate = 15) const;
    // How many pictures to hold back before drawing on them, for a camera with `gap` seconds between pictures. Draw on
    // the picture this many before the newest: its face has been looked at by then, so the filter is on the face as it
    // is in that very picture, however fast it moves. Show and send it with its own time and the sound stays in step.
    int held(double gap) const;
    static constexpr double HELD_S = 0.06;
    static constexpr int HELD_MOST = 3;
    // The newest small picture: rgba, its first row the picture's top. Any thread; returns at once (looked at on the
    // finder's own thread, the copy before it dropped). `time`: when the camera took it, steady seconds.
    void offer(const uint8_t *rgba, int width, int height, int stride, double time);
    // Another camera, or turned another way, from the picture taken at `time` on: looks at the view before it don't
    // count, one still on its way included (the GL thread).
    void start_again(double time);
    // Whether there may be a face in the picture the camera took at `time` (the GL thread): with none, draw() would draw
    // nothing, and the picture can be shown as it is, with no copy made.
    bool seen(double time) const;
    // On the GL thread, with the target bound and its viewport set (width x height pixels, its first row the
    // picture's top, as the camera texture's): the face drawn over the picture already there. `camera`: the same
    // picture as an RGBA texture; `time`: when the camera took that picture (as offer's). How many faces were drawn (0:
    // none seen in it).
    int draw(unsigned camera, int width, int height, const Look &look, double time);
    // The face's own brightness (cheeks, 0..1; 0.6 until a face is seen): deep skin takes the "@deep" paints.
    float skin() const;
    float dim() const;  // how bright a filter is drawn for the room, 0.58 to 1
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
