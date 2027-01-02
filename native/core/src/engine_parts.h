// What the Direct3D engine (engine.cpp) and the OpenGL one (gl_engine.cpp) share, word for word, so a fix lands in
// both: what Python sends, and how frames are numbered and paced. Included once by each, inside its unnamed
// namespace and after its clock (qpc, qpf).
#pragma once

// The device is gone or broken: the frame stops here and the engine rebuilds.
struct Gone : std::runtime_error {
    using std::runtime_error::runtime_error;
};

struct Pic {
    std::vector<uint8_t> data;
    std::vector<uint32_t> packed;  // a still, packed (still_pack.h): what is kept in place of `data`
    sc_upload how{};
    bool keep = false;

    size_t held() const { return data.capacity() + packed.capacity() * 4; }
};

// A buffer to use again that doesn't hold the picture shown (`how` stays empty).
Pic only_bytes(std::vector<uint8_t> &&data) {
    Pic pic;
    pic.data = std::move(data);
    return pic;
}

// A kept still put on a new device.
int still_back(sc_device *dev, uint64_t id, const Pic &pic) {
    if (pic.packed.empty()) return sc_source_upload(dev, id, pic.data.data(), &pic.how);
    std::vector<uint8_t> whole;
    sc::still_unpack(pic.packed, whole);
    return sc_source_upload(dev, id, whole.data(), &pic.how);
}

struct DrawList {  // sc_engine_source_draws: count < 0 drops it
    int width = 0, height = 0, count = -1;
    std::vector<sc_item> items;
    std::vector<sc_face_draw> faces;  // sc_engine_source_draws_faces
    bool moving = false;      // sc_engine_source_marquee: the frame thread slides part of it (marquee.h)
    sc::Marquee marquee;
    double shift_drawn = std::nan("");  // how far it had slid when last drawn (not a number before that)
};

// A source off screen that comes back with the picture it had (sc_engine_source_rest).
struct Rest {
    int64_t until = 0;  // when its picture leaves the card
    bool gone = false;  // it has: `pic` is what comes back
    Pic pic;            // its last picture, when the engine kept no other copy of it
    DrawList list;      // or what it is drawn from (count < 0: a picture)
};

// A list as it is drawn at `clock` (Python's perf_counter() seconds): a marquee's moving part slid there.
int draw_list_now(sc_device *dev, uint64_t id, DrawList &d, double clock) {
    if (!d.moving || d.count < 0)
        return sc_source_draws_faces(dev, id, d.width, d.height, d.items.data(), d.count, d.faces.data(),
                                     static_cast<int>(d.faces.size()));
    const double shift = sc::marquee_shift(d.marquee, clock);
    std::vector<sc_item> drawn;
    sc::marquee_items(d.items, d.marquee, shift, drawn);
    d.shift_drawn = shift;
    return sc_source_draws(dev, id, d.width, d.height, drawn.data(), static_cast<int>(drawn.size()));
}

struct LookData {
    std::vector<float> table;
    int n = 0;
};

struct MaskData {
    std::vector<uint8_t> rgba;
    int width = 0, height = 0;
    bool luma = false;
};

struct SnapData {
    std::vector<sc_scene> scenes;
    std::vector<sc_item> items;
    std::vector<sc_effects> effects;
};

sc_snapshot view_of(const SnapData &s) {
    sc_snapshot v{};
    v.scenes = s.scenes.data();
    v.scene_count = static_cast<int>(s.scenes.size());
    v.items = s.items.data();
    v.item_count = static_cast<int>(s.items.size());
    v.effects = s.effects.data();
    v.effects_count = static_cast<int>(s.effects.size());
    return v;
}

struct CanvasCfg {
    int width = 0, height = 0;
    uint64_t scene = 0;
};

struct HoldWant {  // shared: a still copy of a source's or a sprig's picture, for one frozen item
    uint64_t source = 0, scene = 0;
    uint64_t serial = 0;
};

struct TransitionCfg {  // shared: the transition Python started last on a canvas
    uint64_t from = 0;
    sc_transition how{};
    std::shared_ptr<const sc::MovePlan> move;  // a Move's pieces (how.mode SC_TRANSITION_MOVE)
    uint64_t serial = 0;
};

struct RunningTransition {  // the frame thread's
    uint64_t from = 0;
    sc_transition how{};
    std::shared_ptr<const sc::MovePlan> move;
    double start = 0;
    uint64_t serial = 0;
    bool on = false;
};

struct Watch {  // shared: what Python asked for and the newest picture
    int width = 0, height = 0, max_fps = 0;
    std::vector<uint8_t> latest;
    int latest_w = 0, latest_h = 0;
    double drawn = 0;
    uint64_t seq = 0;
    uint64_t missed = 0;  // frames it was due a picture and got none: the card was still busy with the ones before
};

struct OutFrame {
    std::vector<uint8_t> data;
    double drawn = 0;
    std::vector<float> moved;  // where it changed since the output's last frame (sc::writer_regions; empty: no hint)
};

// A finished frame numbered as Python's recorder numbers its frames (output/recorder.py _assign_pts): a draw a
// little late still gets the next number, a spare draw (a 60 fps canvas, a 30 fps file) is skipped, a draw really
// late leaves a gap, and a gap up to `fill` seconds is filled with this picture. The frame numbers a draw at `drawn`
// fills (first .. pts), or false for a spare draw.
bool frame_numbers(double start, int fps_num, int fps_den, int64_t last, double fill, double drawn, int64_t &first,
                   int64_t &pts) {
    const double fps = static_cast<double>(fps_num) / fps_den;
    const double x = (drawn - start) * fps;
    const int64_t expected = last + 1;
    if (x < static_cast<double>(expected) - 0.4) return false;
    if (last < 0) {
        pts = std::max<int64_t>(0, static_cast<int64_t>(std::floor(x + 0.3)));
    } else {
        pts = x < static_cast<double>(expected) + 0.9 ? expected : std::llround(x);
    }
    first = pts;
    if (last >= 0 && pts - last > 1 && static_cast<double>(pts - last - 1) <= fill * fps) first = last + 1;
    return true;
}

// Whether a preview limited to max_fps pictures a second, last given one at `last`, takes one now. The one rule
// for read_back, show_preview and canvas_taken, so a canvas is drawn on exactly the frames its picture is taken.
bool picture_due(int max_fps, int64_t last, int64_t now) {
    return !(max_fps > 0 && last && (now - last) < qpf() * 9 / (10 * max_fps));
}

// Frame n's time from the start, in performance-counter ticks, without overflowing for months.
int64_t frame_due(int64_t start, int64_t n, int num, int den) {
    const int64_t f = qpf();
    return start + (n / num) * den * f + ((n % num) * den * f) / num;
}

int64_t frame_at(int64_t start, int64_t now, int num, int den) {
    const int64_t span = static_cast<int64_t>(den) * qpf(), elapsed = now - start;
    return (elapsed / span) * num + ((elapsed % span) * num) / span;
}
