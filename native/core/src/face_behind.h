// A camera's last pictures held a moment, so what is drawn on a face sits on the very picture that face was found in
// (sc_engine_source_behind). The face finder looks at the newest picture, the canvas shows one from `seconds` ago: by
// then its face is known. The pictures stay on the card, in hidden sources (behind_id) whose textures change places
// with the camera's own when one is due, so nothing is copied or drawn for it. Everything here but the last three
// functions is plain arithmetic, tested without a card (core_tests.cpp).
#pragma once

#include "base.h"

#include <cstdint>

namespace sc::face {

constexpr int BEHIND_SLOTS = 4;
constexpr double BEHIND_ASK_S = 1.5;   // how long one ask lasts
constexpr double BEHIND_MOST_S = 0.25;
constexpr uint64_t BEHIND_BITS = 0x5350424800000000ull;

inline uint64_t behind_id(uint64_t id, int slot) {
    return id ^ (BEHIND_BITS | (static_cast<uint64_t>(slot) << 32));
}

struct Behind {
    double seconds = 0;
    double came[BEHIND_SLOTS] = {};
    bool full[BEHIND_SLOTS] = {};
    int next = -1;          // the one the next frame shows, settled a frame ahead (sc_faces_shown says its time)
    double shown_came = 0;  // when the picture showing now came in (0: not known)
    uint64_t shown = 0;     // for the log: pictures shown, and how long they waited in all
    double waited = 0;

    int newest() const { return pick(1e18); }
    int oldest() const {
        int found = -1;
        for (int i = 0; i < BEHIND_SLOTS; ++i)
            if (full[i] && (found < 0 || came[i] < came[found])) found = i;
        return found;
    }
    // The newest that came at `by` or before, -1 when none did.
    int pick(double by) const {
        int found = -1;
        for (int i = 0; i < BEHIND_SLOTS; ++i)
            if (full[i] && came[i] <= by && (found < 0 || came[i] > came[found])) found = i;
        return found;
    }
    // The start of a frame: the picture to show from now on (its slot is free again once it changed places), or -1.
    int take(double now) {
        const int slot = next;
        next = -1;
        if (slot < 0) return -1;
        shown_came = came[slot];
        ++shown;
        waited += now - shown_came;
        for (int i = 0; i < BEHIND_SLOTS; ++i)
            if (full[i] && came[i] <= shown_came) full[i] = false;
        return slot;
    }
    int room() const {  // (plan never leaves all of them full for the next frame)
        for (int i = 0; i < BEHIND_SLOTS; ++i)
            if (!full[i]) return i;
        return -1;
    }
    void put(int slot, double now) {
        came[slot] = now;
        full[slot] = true;
    }
    // The end of a frame: which picture the next one, at `then`, shows. All slots full: the oldest goes early.
    void plan(double then) {
        next = pick(then - seconds + 0.001);
        if (next < 0 && room() < 0) next = oldest();
    }
    double next_came() const { return next >= 0 ? came[next] : shown_came; }
};

// Where the finder's copy of a camera comes from: the newest picture, which may still be waiting in a hidden source.
struct Newest {
    uint64_t source = 0;  // the hidden source, 0: the camera's own picture is the newest
    double came = 0;
    uint64_t serial = 0;  // another one for each picture
};

bool behind_allowed();  // SPRIGCAST_NO_FACE_WAIT=1: pictures show as they come
void shows(uint64_t source, double came);  // the next frame shows the picture that came then (sc_faces_shown)
void shows_forget(uint64_t source);

}  // namespace sc::face
