// The person finder on Macs and Linux: the Backdrop filter's small model (models/selfie-wide.scseg, the one
// segmenter.cpp runs as compute shaders on Windows) run on the processor, on one calm thread of its own. macOS's
// OpenGL stops at 4.1, which has no compute shaders. The thread and the model are there only while pictures come in:
// 10 seconds without one, they go.
#pragma once

#include <cstdint>
#include <vector>

namespace sc::person {

constexpr int WIDTH = 256, HEIGHT = 144;  // the model's own size: pictures come in and masks go out at this

struct Status {
    bool broken = false, too_slow = false;  // no model; over 40 ms a mask: pictures are left as they are
    float ms = -1, masks_per_second = 0;    // processor time a mask, eased (< 0 not measured yet)
    double interval = 1.0 / 15.0;           // how long after one look the next is due
};
Status status();
// The same, asked as a picture is drawn with the filter: one put back on after it was too slow is tried again.
Status wanted();

// Picture `key` as it was drawn at `time` (seconds, steady clock), WIDTH x HEIGHT RGBA rows (colors times alpha), for
// the thread to find the person in. `steady` 0..1: how much of the last mask each new one keeps, against flicker.
// Dropped when one is waiting already or it isn't due.
void offer(uint64_t key, const uint8_t *rgba, float steady, double time);
// The newest mask of picture `key`, if there is one newer than `have` (which it then sets).
bool take(uint64_t key, uint64_t &have, std::vector<uint8_t> &mask);

}  // namespace sc::person
