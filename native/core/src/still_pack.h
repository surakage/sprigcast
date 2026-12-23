// The engine keeps a copy of every still picture (a card, a timer's box, a plugin's drawing) to put back after the
// graphics card is lost. Kept as they came, a garden of 35 plugins held 22 MB of them; they are mostly see-through
// or one colour, so runs of the same pixel are kept as one (0.7 MB). Packed on the thread that sends the picture,
// never on the frame thread; a picture that doesn't pack to half its size (a photo) stays as it is.
//
// Packed: 32-bit words. n | RUN, then a pixel: that pixel n times. n, then n pixels: those pixels.
#pragma once

#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <vector>

namespace sc {

constexpr uint32_t STILL_RUN = 0x80000000u;
constexpr size_t STILL_LEAST = 64 * 1024;  // smaller pictures aren't worth it

// SPRIGCAST_STILLS_UNPACKED=1: every still is kept as it came.
inline bool stills_unpacked() {
    static const bool off = [] {
#ifdef _MSC_VER
        char *value = nullptr;
        size_t length = 0;
        const bool on = _dupenv_s(&value, &length, "SPRIGCAST_STILLS_UNPACKED") == 0 && value && value[0] == '1';
        std::free(value);
        return on;
#else
        const char *value = std::getenv("SPRIGCAST_STILLS_UNPACKED");
        return value && value[0] == '1';
#endif
    }();
    return off;
}

// `bytes` of picture packed into `out`, or out left empty: it wouldn't come to half the size.
inline void still_pack(const uint8_t *data, size_t bytes, std::vector<uint32_t> &out) {
    out.clear();
    if (bytes < STILL_LEAST || bytes % 4 || bytes / 4 >= STILL_RUN) return;
    const size_t n = bytes / 4, room = n / 2;
    const auto pixel = [data](size_t i) {
        uint32_t v;
        std::memcpy(&v, data + i * 4, 4);
        return v;
    };
    std::vector<uint32_t> made;
    size_t from = 0;  // the first pixel not written yet
    const auto plain = [&](size_t to) {
        if (to == from) return;
        made.push_back(static_cast<uint32_t>(to - from));
        for (size_t i = from; i < to; ++i) made.push_back(pixel(i));
        from = to;
    };
    for (size_t i = 0; i < n;) {
        const uint32_t v = pixel(i);
        size_t end = i + 1;
        while (end < n && pixel(end) == v) ++end;
        if (end - i >= 4) {
            plain(i);
            made.push_back(static_cast<uint32_t>(end - i) | STILL_RUN);
            made.push_back(v);
            from = end;
        }
        i = end;
        // Not packing well past its first eighth: given up, so a photo costs a fraction of a millisecond.
        const size_t size = made.size() + (i - from);
        if (size > room || (i > n / 8 && size > i / 2)) return;
    }
    plain(n);
    if (made.size() > room) return;
    made.shrink_to_fit();
    out.swap(made);
}

inline void still_unpack(const std::vector<uint32_t> &packed, std::vector<uint8_t> &out) {
    size_t n = 0;
    for (size_t i = 0; i < packed.size();) {
        const size_t count = packed[i] & ~STILL_RUN;
        n += count;
        i += packed[i] & STILL_RUN ? 2 : 1 + count;
    }
    out.resize(n * 4);
    uint8_t *to = out.data();
    for (size_t i = 0; i < packed.size();) {
        const size_t count = packed[i] & ~STILL_RUN;
        if (packed[i] & STILL_RUN) {
            for (size_t k = 0; k < count; ++k) std::memcpy(to + k * 4, &packed[i + 1], 4);
            i += 2;
        } else {
            std::memcpy(to, &packed[i + 1], count * 4);
            i += 1 + count;
        }
        to += count * 4;
    }
}

}  // namespace sc
