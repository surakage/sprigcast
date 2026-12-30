// Mac and Linux: when nothing of Python's has run for a minute (its lock is held and never let go), every thread's
// place is written to crash.log from a thread that needs no lock. The 24/7 Mac stood still at 11:34 on 2026-12-30:
// its log, its stats and the stall watch all stopped in one moment, so nothing said what held them.
#include "../include/sprigcore.h"

#include <atomic>
#include <chrono>
#include <csignal>
#include <cstdio>
#include <cstdint>
#include <thread>
#include <unistd.h>

namespace {
std::atomic<uint64_t> beats{0};
std::atomic<bool> watching{false};
}  // namespace

extern "C" {

void sc_freeze_beat(void) { beats.fetch_add(1, std::memory_order_relaxed); }

int sc_freeze_watch(int file, int seconds, int with_signal) {
    if (file < 0 || seconds <= 0 || with_signal <= 0) return SC_ERR_ARGUMENT;
    if (watching.exchange(true)) return SC_OK;
    std::thread([file, seconds, with_signal] {
        uint64_t last = beats.load();
        int still = 0;
        bool said = false;
        for (;;) {
            // Counted second by second: a computer that slept adds one, not the hours it was away.
            std::this_thread::sleep_for(std::chrono::seconds(1));
            const uint64_t now = beats.load();
            if (now != last || now == 0) {
                last = now;
                still = 0;
                said = false;
                continue;
            }
            if (said || ++still < seconds) continue;
            said = true;  // once for each freeze
            char line[160];
            const int n = std::snprintf(line, sizeof line,
                                        "\nSprigCast is frozen: nothing ran for %d s. Where each thread was:\n", still);
            if (n > 0 && write(file, line, static_cast<size_t>(n)) < 0) continue;
            // Python's faulthandler answers this signal (core/pacing.py note_freezes) here, on this thread, so no
            // other thread is interrupted; it reads the stacks without the lock.
            std::raise(with_signal);
        }
    }).detach();
    return SC_OK;
}

}  // extern "C"
