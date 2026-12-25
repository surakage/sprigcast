// Draw only what moves (both engines): a canvas keeps its last picture, and a frame where only some of what it shows
// changed clears and draws the canvas again inside those boxes alone. Every item is drawn as always, cut to the boxes,
// so the canvas comes out pixel for pixel as a whole drawing would. Off: SPRIGCAST_WHOLE_REDRAWS=1.
#pragma once

#include "sprigcore.h"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <utility>
#include <vector>

namespace sc {

// What a canvas's picture was last drawn from. `frame` 0: nothing to build on, the next drawing is a whole one.
struct CanvasDrawn {
    uint64_t scene = 0;
    uint64_t frame = 0;    // the device's frame it was drawn in (Compositor::frame)
    uint64_t places = 0;   // where everything on it sat (compose_math.h places_key)
    double whole = 0;      // when it was last drawn whole
};

constexpr double WHOLE_EVERY_S = 1.0;   // drawn whole this often all the same, so nothing missed could stay wrong
constexpr size_t CUTS_MAX = 6;          // more boxes than this are joined: each is a draw call an item
constexpr double CUTS_WORTH = 0.7;      // boxes over more of the canvas than this: drawn whole

struct Cut {
    int x0 = 0, y0 = 0, x1 = 0, y1 = 0;
    double area() const { return static_cast<double>(x1 - x0) * (y1 - y0); }
    bool meets(const Cut &o) const { return x0 < o.x1 && o.x0 < x1 && y0 < o.y1 && o.y0 < y1; }
    Cut with(const Cut &o) const {
        return {std::min(x0, o.x0), std::min(y0, o.y0), std::max(x1, o.x1), std::max(y1, o.y1)};
    }
};

// Boxes joined until none lies over another (a see-through item drawn twice on a pixel would show twice as strong) and
// there are few enough of them.
inline void join_cuts(std::vector<Cut> &out) {
    for (;;) {
        size_t a = 0, b = 0;
        double least = 0;
        for (size_t i = 0; i < out.size() && !b; ++i) {
            for (size_t j = i + 1; j < out.size(); ++j) {
                if (out[i].meets(out[j])) {
                    a = i;
                    b = j;
                    break;
                }
            }
        }
        if (!b && out.size() > CUTS_MAX) {  // the two whose joining adds least
            for (size_t i = 0; i < out.size(); ++i) {
                for (size_t j = i + 1; j < out.size(); ++j) {
                    const double more = out[i].with(out[j]).area() - out[i].area() - out[j].area();
                    if (!b || more < least) {
                        a = i;
                        b = j;
                        least = more;
                    }
                }
            }
        }
        if (!b) break;
        out[a] = out[a].with(out[b]);
        out.erase(out.begin() + static_cast<std::ptrdiff_t>(b));
    }
}

inline bool cuts_worth(const std::vector<Cut> &cuts, int width, int height) {
    double covered = 0;
    for (const Cut &c : cuts) covered += c.area();
    return covered <= CUTS_WORTH * width * height;
}

// `boxes` (x0, y0, x1, y1 as shares of the canvas, moved_boxes) as whole pixels, joined. False: so much of the canvas
// that a whole drawing is as good.
inline bool cuts_from(const std::vector<float> &boxes, int width, int height, std::vector<Cut> &out) {
    out.clear();
    for (size_t i = 0; i + 3 < boxes.size(); i += 4) {
        // (the shares are floats: a pixel more each way than they say)
        Cut c = {std::max(0, static_cast<int>(std::floor(static_cast<double>(boxes[i]) * width)) - 1),
                 std::max(0, static_cast<int>(std::floor(static_cast<double>(boxes[i + 1]) * height)) - 1),
                 std::min(width, static_cast<int>(std::ceil(static_cast<double>(boxes[i + 2]) * width)) + 1),
                 std::min(height, static_cast<int>(std::ceil(static_cast<double>(boxes[i + 3]) * height)) + 1)};
        if (c.x1 > c.x0 && c.y1 > c.y0) out.push_back(c);
    }
    join_cuts(out);
    return cuts_worth(out, width, height);
}

// Whether a quad with these corners reaches into the cut (its edges' smoothing too).
inline bool cut_meets(const Cut &c, const float (&corners)[4][4]) {
    float x0 = corners[0][0], y0 = corners[0][1], x1 = x0, y1 = y0;
    for (int i = 1; i < 4; ++i) {
        x0 = std::min(x0, corners[i][0]);
        y0 = std::min(y0, corners[i][1]);
        x1 = std::max(x1, corners[i][0]);
        y1 = std::max(y1, corners[i][1]);
    }
    return x0 - 1 < static_cast<float>(c.x1) && x1 + 1 > static_cast<float>(c.x0) &&
           y0 - 1 < static_cast<float>(c.y1) && y1 + 1 > static_cast<float>(c.y0);
}

// What a source's list (sc_source_draws) was last drawn from, and where its picture changed at each of its last few
// drawings: a plugin with a picture as big as the canvas (Chat Walkers) then only counts as moved where its pieces
// moved. Off: SPRIGCAST_WHOLE_LISTS=1 (and with SPRIGCAST_WHOLE_REDRAWS=1).
struct ListDrawn {
    struct Was {
        sc_item item;
        int w, h;  // its picture's size (0: it had none)
        Cut box;   // where it sat in the list's picture, a little round it too (empty: nowhere)
    };
    struct Step {
        uint64_t frame;
        bool whole;
        std::vector<Cut> cuts;
    };
    static constexpr size_t STEPS = 8;
    std::vector<Was> was;
    int width = 0, height = 0;
    bool faces = false;
    uint64_t frame = 0;    // the device's frame it was last drawn in
    double whole_at = 0;   // when it was last drawn whole
    uint64_t gone = 0;     // the newest frame whose step isn't kept any more
    std::vector<Step> steps;

    void step(Step &&s) {
        if (steps.size() >= STEPS) {
            gone = steps.front().frame;
            steps.erase(steps.begin());
        }
        steps.push_back(std::move(s));
    }

    // Where the picture changed after frame `since`. False: all of it, or it isn't known.
    bool moved(uint64_t since, std::vector<Cut> &out) const {
        out.clear();
        if (steps.empty() || since < gone) return false;
        for (const Step &s : steps) {
            if (s.frame <= since) continue;
            if (s.whole) return false;
            out.insert(out.end(), s.cuts.begin(), s.cuts.end());
        }
        join_cuts(out);
        return true;
    }
};

}  // namespace sc
