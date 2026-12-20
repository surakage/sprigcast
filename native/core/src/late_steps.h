#pragma once
// Where the frames that ran late spent their time, told once a minute (engine.cpp on Windows, gl_engine.cpp on
// Mac and Linux: Maple's Mac 24/7 run, build 21, had bursts of 7-11 late frames with nothing saying why).
//
// The owner's build 20 stream (Dew, 2026-12-19): 2,432 frames ran into the next frame's time, ~1,100 of them in five
// minutes, and the log had no word on why: the engine only fed the frame budget, which eased the previews and said
// so. Each step of a frame (engine.cpp at()) is timed; a frame that ran late adds its steps to the minute's tally,
// and a minute with SAY_FROM late frames or more ends with one line naming the steps that took their time, and how
// late the frame thread woke for them (a PC busy elsewhere wakes it late; a slow step is the engine's own).
// Light: a pointer, a clock reading and a short list per step; the line at most once a minute.
// SPRIGCAST_NO_LATE_STEPS_LINE=1: no line (engine.cpp).
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <utility>
#include <vector>

namespace sc {

struct LateSteps {
    static constexpr double EVERY_S = 60.0;
    static constexpr int SAY_FROM = 30;  // late frames in a minute (0.8% at 60 fps): fewer, nothing said
    static constexpr int NAMED = 3;      // steps named in the line

    using Steps = std::vector<std::pair<const char *, double>>;  // step -> ms

    // One frame being drawn: begin(), step() at each step, end().
    void begin(double now_ms, double woke_late_ms) {
        frame_.clear();
        what_ = nullptr;
        step_at_ = now_ms;
        woke_late_ = woke_late_ms;
    }
    void step(const char *what, double now_ms) {
        if (what_) add(frame_, what_, now_ms - step_at_);
        what_ = what;
        step_at_ = now_ms;
    }
    // Ends the frame; true when the minute is up and a line is ready (line()).
    bool end(double now_ms, double frame_ms, bool late, double seconds) {
        step(nullptr, now_ms);
        if (since_ < 0) since_ = seconds;
        ++frames_;
        if (late) {
            ++late_;
            late_ms_ += frame_ms;
            if (frame_ms > late_max_) late_max_ = frame_ms;
            late_woke_ += woke_late_;
            for (const auto &[what, ms] : frame_) add(minute_, what, ms);
        }
        if (seconds - since_ < EVERY_S) return false;
        const bool say = late_ >= SAY_FROM;
        if (say) line_ = make_line(seconds - since_);
        since_ = seconds;
        frames_ = late_ = 0;
        late_ms_ = late_max_ = late_woke_ = 0;
        minute_.clear();
        return say;
    }
    const std::string &line() const { return line_; }

  private:
    static void add(Steps &steps, const char *what, double ms) {
        for (auto &s : steps) {
            if (s.first == what || std::strcmp(s.first, what) == 0) {
                s.second += ms;
                return;
            }
        }
        steps.emplace_back(what, ms);
    }

    std::string make_line(double span) const {
        Steps sorted = minute_;
        for (size_t i = 0; i < sorted.size(); ++i)  // (a few steps: a plain selection sort, biggest first)
            for (size_t j = i + 1; j < sorted.size(); ++j)
                if (sorted[j].second > sorted[i].second) std::swap(sorted[i], sorted[j]);
        const double n = late_ > 0 ? static_cast<double>(late_) : 1.0;
        char head[200];
        std::snprintf(head, sizeof head,
                      "engine: %d of %d frames ran late in the last %.0f s (%.1f ms each on average, longest %.1f ms; "
                      "the frame thread woke %.1f ms late for them on average)",
                      late_, frames_, span, late_ms_ / n, late_max_, late_woke_ / n);
        std::string text = head;
        int named = 0;
        for (const auto &[what, ms] : sorted) {
            if (named == NAMED || ms / n < 0.05) break;
            char part[120];
            std::snprintf(part, sizeof part, "%s%s %.1f ms", named ? ", " : "; most of it ", what, ms / n);
            text += part;
            ++named;
        }
        return text;
    }

    Steps frame_, minute_;
    const char *what_ = nullptr;
    double step_at_ = 0, woke_late_ = 0, since_ = -1;
    int frames_ = 0, late_ = 0;
    double late_ms_ = 0, late_max_ = 0, late_woke_ = 0;
    std::string line_;
};

inline bool late_steps_on() {
    static const bool on = [] {
#ifdef _MSC_VER  // getenv is a C4996 warning there (an error in our build)
        char *off = nullptr;
        size_t n = 0;
        const bool said = _dupenv_s(&off, &n, "SPRIGCAST_NO_LATE_STEPS_LINE") == 0 && off && *off && *off != '0';
        std::free(off);
        return !said;
#else
        const char *off = std::getenv("SPRIGCAST_NO_LATE_STEPS_LINE");
        return !(off && *off && *off != '0');
#endif
    }();
    return on;
}

}  // namespace sc
