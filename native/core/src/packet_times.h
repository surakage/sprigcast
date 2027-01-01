// Packet time checks for the writer (writer.cpp), kept apart so core_tests can check them.
#pragma once

#include <cstddef>
#include <cstdint>
#include <limits>
#include <string>

namespace sc {

// A packet can't be decoded after it's shown. When an encoder hands back a decode time later than the
// picture time (never right, B-frames or not), the picture time stands in for it. true when it changed.
inline bool even_out_dts(int64_t pts, int64_t &dts) {
    constexpr int64_t none = std::numeric_limits<int64_t>::min();  // AV_NOPTS_VALUE
    if (pts == none || dts == none || dts <= pts) return false;
    dts = pts;
    return true;
}


// Does this H.264 (hevc false) or HEVC (hevc true) packet start a picture a decoder can begin at: an IDR (H.264
// type 5), or HEVC's IDR/CRA (19-21)? Packets come in Annex B (start codes) or with 4-byte lengths. -1: neither
// form could be read (another codec), so nothing is said about it. Mikedog151's Twitch stream 2026-12-04 smeared
// for 13 s across several 2 s keyframes; this tells a keyframe the decoder can't start at from one lost on the way.
inline int starts_fresh(const uint8_t *data, size_t size, bool hevc) {
    auto fresh = [hevc](uint8_t head) {
        const int type = hevc ? (head >> 1) & 0x3F : head & 0x1F;
        return hevc ? type >= 19 && type <= 21 : type == 5;
    };
    const bool annex_b = size >= 4 && data[0] == 0 && data[1] == 0 && (data[2] == 1 || (data[2] == 0 && data[3] == 1));
    if (annex_b) {
        for (size_t i = 0; i + 3 < size; ++i) {
            if (data[i] == 0 && data[i + 1] == 0 && data[i + 2] == 1) {
                if (fresh(data[i + 3])) return 1;
                i += 2;
            }
        }
        return 0;
    }
    size_t at = 0;
    while (at + 4 < size) {
        const size_t length = (size_t{data[at]} << 24) | (size_t{data[at + 1]} << 16) | (size_t{data[at + 2]} << 8) |
                              size_t{data[at + 3]};
        if (length == 0 || length > size - at - 4) return -1;
        if (fresh(data[at + 4])) return 1;
        at += 4 + length;
    }
    return at == size ? 0 : -1;
}

// A stream connection's picture checks, logged by its thread: decode times that go backwards or repeat (a
// decoder shows those pictures wrong until the next keyframe), keyframes a decoder can't start at, and the
// longest wait between keyframes sent.
struct PictureCheck {
    int64_t last_dts = std::numeric_limits<int64_t>::min();
    double last_key = -1, longest_gap = 0;
    uint64_t pictures = 0, keys = 0, backwards = 0, not_fresh = 0;
    // One picture sent at `seconds` (the writer's time). Returns what's wrong with it: 0 nothing, 1 its decode
    // time isn't after the last one's, 2 a keyframe a decoder can't start at.
    int see(int64_t dts, bool key, int fresh, double seconds) {
        ++pictures;
        int wrong = 0;
        if (last_dts != std::numeric_limits<int64_t>::min() && dts <= last_dts) {
            ++backwards;
            wrong = 1;
        }
        last_dts = dts;
        if (key) {
            ++keys;
            if (last_key >= 0 && seconds - last_key > longest_gap) longest_gap = seconds - last_key;
            last_key = seconds;
            if (fresh == 0) {
                ++not_fresh;
                wrong = 2;
            }
        }
        return wrong;
    }
};

// How long a sum is about, in its real time: "in the last 14 minutes". A sum waits for the next thing that is off, so a
// quiet stretch before it was told as "the last 5 minutes" (Dew's live, build 17, 2026-12-31).
inline std::string last_minutes(double seconds) {
    const long minutes = static_cast<long>(seconds / 60.0 + 0.5);
    return minutes <= 1 ? "in the last minute" : "in the last " + std::to_string(minutes) + " minutes";
}

}  // namespace sc
