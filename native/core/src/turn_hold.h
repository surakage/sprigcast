// A phone turned while streaming to the engine (or any video whose pictures turn from wide to tall): the first
// pictures of the new shape come in before SprigCast has refitted the leaf, and were drawn squeezed or letterboxed
// into the old box for up to a second (user, 0.6 build 5: "vertical for a second holds horizontal"). The engine now
// keeps showing the last picture of the old shape while every box showing the source is still the other way round,
// and lets the new pictures through as soon as one box has turned too (the refit arrived), or after TURN_HOLD_S.
// A box that follows the picture (no bounding box, no layout size) never holds anything back.
// Off switch: SPRIGCAST_NO_TURN_HOLD=1.
#pragma once

#include <cstdint>
#include <cstdlib>
#include <utility>
#include <vector>

#include "sprigcore.h"

namespace sc {

constexpr double TURN_HOLD_S = 1.0;

// 1 wide, -1 tall, 0 about square (within 5%): a square-ish picture turning isn't a turn worth holding.
inline int turn_shape(double w, double h) {
    if (!(w > 0) || !(h > 0)) return 0;
    if (w > h * 1.05) return 1;
    if (h > w * 1.05) return -1;
    return 0;
}

// The shape every item showing `source` has on screen: -2 none of them has a fixed box (they follow the picture),
// else the shape (turn_shape) of the first fixed one that isn't about square. layout: the source's laid-out size
// (sc_engine_source_media_size), 0 x 0 when unset: a picture is drawn squeezed into it until the leaf refits, so it
// counts first. A fit or fill_same box fits a turned picture whole and never turns itself (a phone's places are
// canvas-sized boxes, Collection.fit_places), so it holds nothing back: a USB phone turned to portrait on a wide
// canvas waited the full second every time (build 8). Only fill and stretch boxes, which crop or squeeze, count.
inline int turn_box_shape(const std::vector<sc_item> &items, uint64_t source, std::pair<int, int> layout) {
    for (const sc_item &it : items) {
        if (it.source != source || it.part) continue;
        int shape = 0;
        if (layout.first > 0 && layout.second > 0)
            shape = turn_shape(layout.first, layout.second);
        else if ((it.bounds == 2 || it.bounds == 3) && it.bounds_size[0] > 0 && it.bounds_size[1] > 0)
            shape = turn_shape(it.bounds_size[0], it.bounds_size[1]);
        else
            continue;
        if (shape) return shape;
    }
    return -2;
}

inline bool turn_hold_allowed() {
#ifdef _MSC_VER  // getenv is a C4996 warning there (an error in our build)
    char *off = nullptr;
    size_t n = 0;
    const bool on = !(_dupenv_s(&off, &n, "SPRIGCAST_NO_TURN_HOLD") == 0 && off && *off && *off != '0');
    std::free(off);
    return on;
#else
    const char *off = std::getenv("SPRIGCAST_NO_TURN_HOLD");
    return !(off && *off && *off != '0');
#endif
}

// One source's turn: feed() each new picture; true means keep the old picture this frame (and ask again next).
struct TurnHold {
    int shape = 0;        // the shape of the pictures shown (turn_shape), 0 before the first
    double until = -1.0;  // holding until this time (seconds), -1 when not holding

    // pw x ph: the new picture; box: turn_box_shape now; now: seconds (any steady clock).
    bool feed(int pw, int ph, int box, double now) {
        const int pic = turn_shape(pw, ph);
        if (!pic) return false;  // about square: shown as it comes, the shape kept
        if (!shape || pic == shape || box == -2 || box == 0 || box == pic) {
            shape = pic;  // the same way round, nothing fixed to turn, or the box has turned too: shown
            until = -1.0;
            return false;
        }
        if (until < 0) until = now + TURN_HOLD_S;  // turned, the box not yet: the old picture stays a moment
        if (now < until) return true;
        shape = pic;  // the box never turned (a leaf kept wide on purpose): shown in it after all
        until = -1.0;
        return false;
    }
};

}  // namespace sc
