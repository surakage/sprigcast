#pragma once
// A captured device that gives nothing for a while, and whose doing that was (sc_capture_pause). Seen from Python, a
// device that stopped, Windows passing nothing on and SprigCast's own reader not getting a turn all look the same: no
// new samples. Mikedog151's mic and capture card both "gave nothing for 1.6 s" while live (E2-7110, 0.7 build 17),
// and the log couldn't say which.
#include <algorithm>
#include <cstdint>

namespace sc::sound {

struct PauseMeter {
    static constexpr double LONG_S = 1.0;  // nothing for this long is a pause

    struct Pause {
        uint64_t count = 0;    // pauses so far
        double seconds = 0.0;  // the last one's length
        double late_s = -1.0;  // the longest the reader went without looking during it (-1: it waits, it doesn't look)
        double lost_s = -1.0;  // what the device recorded meanwhile that never came (-1: not known)
    };
    Pause last;

    // The reader looks now, whether or not anything is there.
    void looked(double now) {
        if (looked_at >= 0) late = std::max(late, now - looked_at);
        looked_at = now;
    }
    // Opened again: the time it took isn't the reader being late, and the device counts from 0.
    void opened() {
        looked_at = late = -1.0;
        next_position = -1;
    }
    // `frames` samples came, the first of them the device's number `position` (-1: not told). True after a pause.
    bool came(double now, int64_t frames, int rate, int64_t position = -1) {
        const bool paused = came_at >= 0 && now - came_at >= LONG_S;
        if (paused) {
            ++last.count;
            last.seconds = now - came_at;
            last.late_s = late;
            last.lost_s = position >= 0 && next_position >= 0 && rate > 0
                              ? static_cast<double>(std::max<int64_t>(0, position - next_position)) / rate
                              : -1.0;
        }
        came_at = now;
        if (looked_at >= 0) late = 0.0;
        next_position = position >= 0 ? position + frames : -1;
        return paused;
    }

  private:
    double came_at = -1.0, looked_at = -1.0, late = -1.0;
    int64_t next_position = -1;
};

}  // namespace sc::sound
