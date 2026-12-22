#pragma once
// What this thread's pictures for the graphics card spent their time on, for the late-frames line (late_steps.h):
// copying the picture's bytes, and waiting while another of the engine's threads used the card (sc_device::lock). The
// rest of such a step is the graphics driver's own. The owner's 0.7 build 2 stream had late frames with 10-12 ms in
// "uploading a video's picture" (Dew, 2026-12-21) where the copy itself is well under a millisecond.
// Light: two clock readings around each.
#include <chrono>
#include <mutex>

namespace sc {

struct CardTime {
    double copy_ms = 0, turn_ms = 0;  // since the thread began; late_steps.h takes the difference over a step
};

inline CardTime &card_time() {
    thread_local CardTime mine;
    return mine;
}

class CardTimer {  // adds its own lifetime to `to`
  public:
    explicit CardTimer(double &to) : to_(to), from_(std::chrono::steady_clock::now()) {}
    ~CardTimer() {
        to_ += std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - from_).count();
    }
    CardTimer(const CardTimer &) = delete;
    CardTimer &operator=(const CardTimer &) = delete;

  private:
    double &to_;
    std::chrono::steady_clock::time_point from_;
};

// The device's lock, its wait counted.
inline std::unique_lock<std::mutex> card_turn(std::mutex &lock) {
    CardTimer timer(card_time().turn_ms);
    return std::unique_lock<std::mutex>(lock);
}

}  // namespace sc
