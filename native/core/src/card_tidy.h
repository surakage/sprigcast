// When to ask the graphics driver for its memory back (engine.cpp tidy_card). The engine lets a bloom's pictures go
// once nothing shows them, but the driver keeps their memory for the next ones: on the tester's PC 262 MB stayed on
// the card after a plugin bloom, and about 185 MB of SprigCast's memory with it, until something made it tidy up
// (0.7 test build 5, 2026-12-27). Kept apart from Direct3D so a test can run it anywhere.
#pragma once

#include <algorithm>
#include <cstdint>
#include <cstdlib>

namespace sc {

// SPRIGCAST_CARD_TIDY_MB: how much less than its most the engine holds before it asks; 999999 never asks.
// `said`: that variable's words, or null.
inline uint64_t card_tidy_drop(const char *said) {
    const double mb = said && *said ? std::max(std::atof(said), 0.0) : 32.0;
    return static_cast<uint64_t>(mb * 1024.0 * 1024.0);
}

class CardTidy {
public:
    // Looked at every few seconds with the bytes the engine's pictures hold. True: ask now. Twice in a row that
    // much lower, so a switch between two blooms doesn't ask, and never while a stream or recording takes frames
    // (the driver makes its buffers again for the next frames): the drop is remembered until it has ended.
    bool look(uint64_t held, bool busy, uint64_t drop) {
        most_ = std::max(most_, held);
        if (most_ - held < std::max<uint64_t>(drop, 1)) {
            low_ = 0;
            return false;
        }
        if (busy) {
            low_ = 0;
            return false;
        }
        if (++low_ < 2) return false;
        low_ = 0;
        most_ = held;
        return true;
    }

    void forget() {  // a new graphics device: nothing kept
        most_ = 0;
        low_ = 0;
    }

private:
    uint64_t most_ = 0;
    int low_ = 0;
};

}  // namespace sc
