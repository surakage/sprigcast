// The face finder: where faces are on a camera's picture (eyes, nose, mouth, ears, top of the head, chin, how the
// head is tilted and turned), for Acorn Toss's memes and the Face Filters plugin. Two of Google's MediaPipe models
// (Apache 2.0) run on the processor as the engine's own small programs (tools/make_facefinder.py), built into the
// engine: BlazeFace short range finds faces (about 31 million multiply-adds a look), and, only when a filter asks
// for detail, the face mesh (468 points, about 35 million) follows each face from one look to the next. No AI
// library, no graphics card compute, so it runs the same on Windows, Mac and Linux.
//
// Nothing runs unless asked: the engine offers a small copy of a camera's picture (faces_offer) only while
// sc_faces_want's time hasn't run out, at most `rate` times a second, and the finder's own thread looks at the
// newest one and drops the rest. Ten seconds with nothing offered and the thread ends and lets go of the models.
#pragma once

#include "base.h"

#include <array>
#include <cstdint>
#include <vector>

namespace sc::face {

struct Net;  // one model, ready to run

// One model from make_facefinder.py's bytes. Null (and the log says why) when they aren't a program this reads.
Net *load(const uint8_t *data, size_t size);
void release(Net *net);
int input_width(const Net *net);
int input_height(const Net *net);
// Runs the model on `input` (input_height x input_width x 3 floats, rows then columns then channels) and gives its
// output heads, each flat. The net keeps its own working memory, so one net runs on one thread at a time.
const std::vector<std::vector<float>> &run(Net *net, const float *input);

// What a look found, every place 0 to 1 of the picture it was given (x across, y down).
struct Found {
    float score = 0;
    float box[4] = {};           // x, y, w, h
    float eyes[4] = {};          // left on the picture x, y, then right
    float nose[2] = {}, mouth[2] = {}, ears[4] = {}, top[2] = {}, chin[2] = {};
    float roll = 0, yaw = 0, pitch = 0;  // degrees: tilt (clockwise on the picture), turn (to the picture's right), nod (down)
    float size = 0;              // the face's width, a share of the picture's width
    float mouth_open = 0, eye_open[2] = {};  // 0 to 1, with detail
    float skin = 0;  // the cheeks' brightness 0 to 1 (0 until the mesh has run)
    bool ears_seen = false, detail = false;
    std::vector<float> mesh;     // 468 x (x, y, z), with detail (z: toward the camera is less, a share of the width)
    uint32_t id = 0;             // the same face keeps its number from look to look
};

// How light the camera's room is, 0 to 1 (a lamp, deep skin and dark clothes left out of it): RGBA rows of `stride` bytes.
float room_light(const uint8_t *rgba, int width, int height, int stride);

// A face finder for one picture source: it remembers the faces it follows and smooths them.
class Finder {
public:
    Finder();
    ~Finder();
    Finder(const Finder &) = delete;
    Finder &operator=(const Finder &) = delete;
    // Looks at `rgba` (width x height, `stride` bytes a row). `time` in seconds (smoothing follows it); `detail`
    // runs the mesh too; up to `most` faces, best first. False if the models couldn't be made.
    bool look(const uint8_t *rgba, int width, int height, int stride, double time, bool detail, int most,
              std::vector<Found> &out);
    double last_ms() const { return ms_; }

private:
    struct Track;
    std::vector<Track *> tracks_;
    double ms_ = 0;
    double last_detect_ = -1e9;
    uint32_t next_id_ = 1;
};

// For the engine. A camera leaf showing `source` while live bloom `scene` is drawn (the same camera can show on
// two canvases, with different crops) is looked at as drawn: after its crop and flip, upright.
//
// faces_due: the picture size (its long side, pixels) the finder wants for that leaf now, or 0: nobody wants faces,
// `scene` isn't live, it isn't time for another look yet, or the last copy hasn't been looked at. Cheap: one lock.
int faces_due(uint64_t source, uint64_t scene);
// faces_offer: a copy of that picture, to look at on the finder's thread (returns at once; a copy not looked at yet
// is replaced). `parent`: the sprig or bloom whose picture the leaf is drawn into, and `corners` where the leaf's
// top left, top right, bottom left and bottom right land on it, 0 to 1. `time`: when the frame was drawn,
// steady-clock seconds.
void faces_offer(uint64_t source, uint64_t scene, uint64_t parent, const uint8_t *rgba, int width, int height,
                 int stride, const std::array<float, 8> &corners, double time);
// faces_active: anyone wants faces now (an atomic read, for the compositor's hot path).
bool faces_active();
// faces_place: while live bloom `scene` is drawn, sprig `part`'s picture lands in `parent`'s at `corners` (as
// faces_offer's), so a face found in a camera inside a sprig can be placed on the canvas (sc_faces_where).
void faces_place(uint64_t scene, uint64_t part, uint64_t parent, const std::array<float, 8> &corners);

// Steady-clock seconds (Python's time.monotonic() on the same machine): the clock wants and looks run on.
double now_seconds();

}  // namespace sc::face
