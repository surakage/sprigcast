// The frame budget keeper (engine.cpp, gl_engine.cpp): watches how long each frame takes against the time a frame
// has (16.7 ms at 60 fps) and, when frames come close to running late, lowers what the streamer sees least first so
// the stream and the recording keep every frame. Step 1 holds previews (preview windows and the pictures Python
// paints) to 30 a second, step 2 to 15, step 3 to 10. Each step is said in the log with the numbers behind it, and
// in sc_engine_stats (budget_step, preview_cap_fps) so the app can say it too.
//
// Up a step: frames took over UP_SHARE of their time on average over the last second, or frames ran late in it
// while drawing took at least LATE_SHARE of their time. Frames that run late while drawing takes almost nothing
// are late for another reason (the system woke the frame thread late: an idle Mac, build 9, eased previews 30 ->
// 15 -> 10 a second with frames at 0.4 ms), and fewer previews wouldn't help them. Late frames count only after
// LATE_WINDOWS seconds in a row of them: a burst of a second or two is the whole computer pausing (Maple, Mac build
// 13: helpers starting 30 s after launch eased previews 30 -> 15 with frames at 5 ms of 16.7), not drawing.
// Down a step: under DOWN_SHARE for a while. That while doubles (up to MAX_CALM_S) each time a step down had to be
// taken back within a minute, so a PC on the edge isn't switched back and forth. Off: SPRIGCAST_NO_FRAME_BUDGET=1.
#pragma once

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <string>

namespace sc {

class FrameBudget {
  public:
    static constexpr int STEPS = 3;
    static constexpr int CAP_FPS[STEPS + 1] = {0, 30, 15, 10};  // previews' most pictures a second per step
    static constexpr double UP_SHARE = 0.85;
    static constexpr double DOWN_SHARE = 0.5;
    static constexpr double LATE_SHARE = 0.25;
    static constexpr int LATE_WINDOWS = 3;
    static constexpr double WINDOW_S = 1.0;
    static constexpr double CALM_S = 10.0;
    static constexpr double MAX_CALM_S = 320.0;
    static constexpr double BOUNCE_S = 60.0;

    FrameBudget() {
#ifdef _MSC_VER  // getenv is a C4996 warning there (an error in our build)
        char *off = nullptr;
        size_t n = 0;
        on_ = !(_dupenv_s(&off, &n, "SPRIGCAST_NO_FRAME_BUDGET") == 0 && off && *off && *off != '0');
        std::free(off);
#else
        const char *off = std::getenv("SPRIGCAST_NO_FRAME_BUDGET");
        on_ = !(off && *off && *off != '0');
#endif
    }

    // One frame drawn: how long it took (ms), the time a frame has (ms), frames late with it, the engine's clock
    // (seconds). Returns true when the step changed; then what() says why, for the log.
    bool feed(double ms, double period_ms, uint64_t late, double now) {
        if (!on_ || period_ms <= 0) return false;
        if (window_start_ < 0) window_start_ = now;
        sum_ms_ += ms;
        ++frames_;
        late_ += late;
        if (now - window_start_ < WINDOW_S) return false;
        const double avg = sum_ms_ / std::max<uint64_t>(1, frames_);
        const uint64_t late_frames = late_;
        window_start_ = now;
        sum_ms_ = 0;
        frames_ = 0;
        late_ = 0;
        last_avg_ = avg;
        const double share = avg / period_ms;
        const bool late_now = late_frames > 0 && share >= LATE_SHARE;
        late_windows_ = late_now ? late_windows_ + 1 : 0;
        if ((share > UP_SHARE || late_windows_ >= LATE_WINDOWS) && step_ < STEPS) {
            late_windows_ = 0;
            if (now - stepped_down_at_ < BOUNCE_S) calm_s_ = std::min(MAX_CALM_S, calm_s_ * 2);  // went back up soon
            ++step_;
            calm_since_ = -1;
            char text[300];
            std::snprintf(text, sizeof text,
                          "engine: frames take %.1f ms of their %.1f ms%s; previews now show at most %d pictures a "
                          "second so the stream and recording keep every frame",
                          avg, period_ms,
                          late_frames ? (", " + std::to_string(late_frames) + " ran late").c_str() : "",
                          CAP_FPS[step_]);
            what_ = text;
            return true;
        }
        if (step_ > 0 && share < DOWN_SHARE && (!late_frames || share < LATE_SHARE)) {
            if (calm_since_ < 0) calm_since_ = now;
            if (now - calm_since_ >= calm_s_) {
                --step_;
                calm_since_ = -1;
                stepped_down_at_ = now;
                char text[300];
                if (step_ == 0)
                    std::snprintf(text, sizeof text,
                                  "engine: frames take %.1f ms of their %.1f ms again; previews back to full speed", avg,
                                  period_ms);
                else
                    std::snprintf(text, sizeof text,
                                  "engine: frames take %.1f ms of their %.1f ms; previews up to %d pictures a second",
                                  avg, period_ms, CAP_FPS[step_]);
                what_ = text;
                return true;
            }
        } else {
            calm_since_ = -1;
        }
        return false;
    }

    // A preview's most pictures a second (0 = as many as frames) with this step's cap applied, or the floor's when
    // that is lower (power.h: on battery, or hot).
    int cap(int max_fps) const {
        const int c = CAP_FPS[std::max(step_, floor_)];
        if (!c) return max_fps;
        return max_fps > 0 ? std::min(max_fps, c) : c;
    }

    int step() const { return step_; }  // the budget's own (frames running long), never the floor
    int cap_fps() const { return CAP_FPS[std::max(step_, floor_)]; }  // previews' cap now, whatever the reason
    // The least step whatever the frames take (power.h): 0 none, 1 at most 30 a second, 2 at most 15.
    void set_floor(int floor) { floor_ = std::clamp(floor, 0, STEPS); }
    int floor() const { return floor_; }
    const std::string &what() const { return what_; }
    double last_avg_ms() const { return last_avg_; }
    bool on() const { return on_; }
    void set_on(bool on) { on_ = on; if (!on) step_ = 0; }  // the checks

  private:
    bool on_ = true;
    int step_ = 0, floor_ = 0;
    double window_start_ = -1, sum_ms_ = 0, last_avg_ = 0;
    uint64_t frames_ = 0, late_ = 0;
    int late_windows_ = 0;  // seconds in a row with frames late while drawing took LATE_SHARE or more
    double calm_since_ = -1, calm_s_ = CALM_S, stepped_down_at_ = -1e9;
    std::string what_;
};

// Next-level item 15: whether the frame thread's time on each source is counted (sc_engine_costs_take). Off:
// SPRIGCAST_NO_SOURCE_COSTS=1.
inline bool source_costs_on() {
    static const bool on = [] {
#ifdef _MSC_VER  // getenv is a C4996 warning there (an error in our build)
        char *off = nullptr;
        size_t n = 0;
        const bool said = _dupenv_s(&off, &n, "SPRIGCAST_NO_SOURCE_COSTS") == 0 && off && *off && *off != '0';
        std::free(off);
        return !said;
#else
        const char *off = std::getenv("SPRIGCAST_NO_SOURCE_COSTS");
        return !(off && *off && *off != '0');
#endif
    }();
    return on;
}

}  // namespace sc
