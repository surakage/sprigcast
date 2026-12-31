// A draw list whose moving part the engine slides itself (sc_engine_source_marquee): Ticker's words, later Chat
// Walkers' lanes and Emote Wall's drift. Python sent a whole new list up to 60 times a second only to move the
// words a pixel or two; now it sends the list once (when the words, look or size change) and the frame thread
// works out where each picture is on every frame that draws the source.
//
// items[0 .. moving_from) stay where they are (the bar, its label). items[moving_from ..) slide left at px_per_s
// from t0 (Python's time.perf_counter() seconds), as a group that repeats every `period` pixels: each one is drawn
// at x - shift + k * period for every k that puts some of it inside [clip_x0, clip_x1), and what falls outside is
// cropped off. A moving item's box width is widths[i] (its drawn width); moving items are drawn unturned.
#pragma once

#include <algorithm>
#include <cmath>
#include <vector>

#include "sprigcore.h"

namespace sc {

struct Marquee {
    int moving_from = 0;
    float px_per_s = 0.0f;
    float clip_x0 = 0.0f, clip_x1 = 0.0f;
    float period = 0.0f;
    double t0 = 0.0;
    std::vector<float> widths;  // per item (only the moving ones are read)
};

constexpr int MARQUEE_MAX_ITEMS = 4096;
constexpr double MARQUEE_STEP_PX = 0.5;  // a slide shorter than this since the last drawing isn't drawn again

// How far the moving group has slid left at `clock` (perf_counter seconds), wrapped into [0, period) when it repeats.
inline double marquee_shift(const Marquee &m, double clock) {
    if (!(m.period > 0.0f)) return static_cast<double>(m.px_per_s) * (clock - m.t0);
    double s = std::fmod(static_cast<double>(m.px_per_s) * (clock - m.t0), static_cast<double>(m.period));
    if (s < 0.0) s += m.period;
    return s;
}

// The clock marquees slide by: each frame's own place in the row of frames, not the moment its drawing began. The stream
// shows frames evenly, so words placed by the moment moved 3, 5, 4 pixels for a frame begun early or late, and after a
// frame that was missed they jumped two steps at once ("it sticks": the 24/7 Mac's news, 2026-12-31). A missed frame's
// time is made up over the next ones instead, an eighth of a step each. SPRIGCAST_TICKER_ON_CLOCK=1: as before.
class SlideClock {
  public:
    static constexpr double JUMP_S = 0.5;    // further off than this (a pause, a hang): there at once
    static constexpr double CATCH_UP = 0.125;  // of a frame's time, the most a frame makes up

    // `due`: when this frame was meant to be drawn, in seconds; `every`: a frame's time.
    double step(double due, double every) {
        const double next = at_ + every, off = due - next;
        at_ = at_ == 0.0 || !(every > 0.0) || std::fabs(off) > JUMP_S
                  ? due
                  : next + std::clamp(off, -every * CATCH_UP, every * CATCH_UP);
        return at_;
    }

  private:
    double at_ = 0.0;
};

// The list as drawn after sliding `shift` pixels: the still items as they are, then every copy of each moving
// item that shows inside the clip, cropped at its edges.
inline void marquee_items(const std::vector<sc_item> &in, const Marquee &m, double shift, std::vector<sc_item> &out) {
    out.clear();
    const int count = static_cast<int>(in.size());
    const int still = std::clamp(m.moving_from, 0, count);
    out.insert(out.end(), in.begin(), in.begin() + still);
    const double x0 = m.clip_x0, x1 = m.clip_x1, period = m.period;
    if (!(x1 > x0)) return;
    for (int i = still; i < count; ++i) {
        const sc_item &it = in[i];
        const double w = i < static_cast<int>(m.widths.size()) ? m.widths[i] : 0.0;
        if (!(w > 0.0) || !(it.scale > 0.0f)) continue;
        const double base = it.x - shift;
        long long k0 = 0, k1 = 0;
        if (period > 0.0) {  // copies whose box [x, x + w) reaches into [x0, x1)
            k0 = static_cast<long long>(std::floor((x0 - w - base) / period)) + 1;
            k1 = static_cast<long long>(std::ceil((x1 - base) / period)) - 1;
        }
        for (long long k = k0; k <= k1; ++k) {
            const double left = base + static_cast<double>(k) * period;
            if (left >= x1 || left + w <= x0) continue;
            if (static_cast<int>(out.size()) >= MARQUEE_MAX_ITEMS) return;
            sc_item copy = it;
            copy.rotation = 0.0f;
            // Cut whole picture pixels off where the box leaves the clip, and move the box by what was cut, so
            // the picture is never squeezed.
            const double cut_left = std::max(0.0, x0 - left), cut_right = std::max(0.0, left + w - x1);
            const int px_left = static_cast<int>(std::ceil(cut_left / it.scale));
            const int px_right = static_cast<int>(std::ceil(cut_right / it.scale));
            copy.crop[0] += px_left;
            copy.crop[2] += px_right;
            copy.x = static_cast<float>(left + px_left * static_cast<double>(it.scale));
            const double kept = w - (px_left + px_right) * static_cast<double>(it.scale);
            if (kept < 0.5) continue;  // nothing worth drawing is left inside the clip
            out.push_back(copy);
        }
    }
}

}  // namespace sc
