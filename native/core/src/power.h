// Next-level engine item 10: battery and heat aware. On battery the engine's previews show at most 30 pictures a
// second, and while a Mac says it is getting hot (its thermal state serious or critical) at most 15; the stream and
// recording never change. Looked at every 10 s; the log says when it changes. SPRIGCAST_NO_POWER_SAVE=1: never.
#pragma once

#include <cstdio>
#include <cstdlib>
#include <string>

namespace sc {

enum { POWER_BATTERY = 1, POWER_HOT = 2 };

// What the PC says now: POWER_BATTERY when it runs on its battery, POWER_HOT when it asks apps to do less for
// heat (a Mac's thermal state). 0 when plugged in and cool, or when it can't tell (power.cpp, power_mac.mm).
int power_now();

// Every screen asleep (a Mac's displays off: a dark wake, Power Nap, or the screen left to sleep). Then the engine
// draws nothing until one wakes: a frame drawn in a dark wake waited seconds on the graphics card (2018 MacBook
// Pro, build 9: 60 frames of 4.5 s, one of 18.4 s, "most of it finishing the frame"). SprigCast keeps the screens
// awake while live or recording (core/awake.py), so nothing going out waits. A screenshot asked for meanwhile is still
// drawn (one waited 2 s a canvas for nothing, then woke Python's drawing: Mac, build 4). Mac only (false elsewhere).
// Off switch: SPRIGCAST_NO_SCREEN_SLEEP_WAIT=1.
bool screens_asleep();

class PowerWatch {
  public:
    static constexpr double EVERY_S = 10.0;

    PowerWatch() {
#ifdef _MSC_VER  // getenv is a C4996 warning there (an error in our build)
        char *off = nullptr;
        size_t n = 0;
        on_ = !(_dupenv_s(&off, &n, "SPRIGCAST_NO_POWER_SAVE") == 0 && off && *off && *off != '0');
        std::free(off);
#else
        const char *off = std::getenv("SPRIGCAST_NO_POWER_SAVE");
        on_ = !(off && *off && *off != '0');
#endif
    }

    // Looks again when due (seconds: the engine's clock). True when the state changed: floor() and what() say how.
    bool poll(double seconds) { return on_ && seconds >= next_ && (next_ = seconds + EVERY_S, set(power_now())); }

    // The state as given (the checks).
    bool set(int state) {
        if (state == state_) return false;
        state_ = state;
        if (state & POWER_HOT)
            what_ = "engine: the computer says it is getting hot; previews show at most 15 pictures a second until it "
                    "cools (the stream and recording are unchanged)";
        else if (state & POWER_BATTERY)
            what_ = "engine: on battery; previews show at most 30 pictures a second to save power (the stream and "
                    "recording are unchanged)";
        else
            what_ = "engine: plugged in and cool again; previews back to their own speed";
        return true;
    }

    // The frame budget's least step for this state (frame_budget.h CAP_FPS: 1 = 30, 2 = 15).
    int floor() const { return (state_ & POWER_HOT) ? 2 : (state_ & POWER_BATTERY) ? 1 : 0; }
    int state() const { return state_; }
    const std::string &what() const { return what_; }

  private:
    bool on_ = true;
    int state_ = 0;
    double next_ = 0;
    std::string what_;
};

}  // namespace sc
