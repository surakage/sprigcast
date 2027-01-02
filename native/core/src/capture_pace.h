#pragma once
// Which of a captured screen's pictures are taken: at most one a step (the canvas's rate, or the sprig's limit).
#include <algorithm>

namespace sc {

// Steady on a grid while pictures keep up, with a quarter step of slack so 60 on a 60 Hz game doesn't drop to 30.
// Times in seconds. Asked only when there is a new picture: one that isn't due is let go for good.
struct CapturePace {
    static constexpr double OWED = 0.7;  // (under 0.75, or two at the same moment would both be taken)
    double step = 0.0, next = -1e18;

    bool due(double now, bool late_starts_over = false) {
        if (step <= 0) return true;
        if (now < next - step / 4) return false;
        // Pictures a little slower than the step (16.7 ms against 16) slip behind the grid. Starting it over from a
        // picture that was looked at late made the next one, looked at on time, "too soon": a 60 a second window gave
        // 51 to 55 on the user's stream (PC, 2027-01-01). So a late one is owed up to OWED of a step, and no more.
        next = late_starts_over ? (next > now - step ? next + step : now + step) : std::max(next, now - OWED * step) + step;
        return true;
    }
    void over() { next = -1e18; }
};

}  // namespace sc
