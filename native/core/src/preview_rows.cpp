// sc_preview_keep: the picture a preview on screen shows, kept in the byte order and form Qt copies straight to the
// window. Given RGBA, Qt converted and blended every pixel through its general path, on several threads: with the
// previews up that was about 40% of a core on the 2018 MacBook Pro with nothing live (0.7 test build 5, 2026-12-26).
#include "base.h"

#include <algorithm>
#include <cstdint>
#include <cstring>
#include <vector>

extern "C" SC_API int sc_preview_keep(const uint8_t *rgba, uint8_t *kept, int width, int height, int *box, int *solid) {
    return sc::guarded("sc_preview_keep", [&]() -> int {
        if (!rgba || !kept || !box || !solid || width <= 0 || height <= 0)
            return sc::fail(SC_ERR_ARGUMENT, "sc_preview_keep: no picture, or no size");
        const size_t count = static_cast<size_t>(width), stride = count * 4;
        std::vector<uint32_t> row(count);
        int left = width, top = height, right = 0, bottom = 0;
        uint32_t all = 0xFFFFFFFFu;
        for (int y = 0; y < height; ++y) {
            const uint8_t *from = rgba + stride * static_cast<size_t>(y);
            uint8_t *to = kept + stride * static_cast<size_t>(y);
            uint32_t changed = 0;
            uint32_t *out = row.data();
            for (size_t x = 0; x < count; ++x) {  // (plain, so every compiler makes it several pixels at a time)
                uint32_t pixel, was;
                std::memcpy(&pixel, from + x * 4, 4);
                std::memcpy(&was, to + x * 4, 4);
                const uint32_t bgra = (pixel & 0xFF00FF00u) | ((pixel >> 16) & 0xFFu) | ((pixel & 0xFFu) << 16);
                changed |= bgra ^ was;
                all &= bgra;
                out[x] = bgra;
            }
            if (!changed) continue;
            top = std::min(top, y);
            bottom = y + 1;
            const auto differs = [&](int x) { return std::memcmp(out + x, to + static_cast<size_t>(x) * 4, 4) != 0; };
            int x = 0;
            while (x < left && !differs(x)) ++x;
            left = std::min(left, x);
            x = width;
            while (x > right && !differs(x - 1)) --x;
            right = std::max(right, x);
            std::memcpy(to, out, stride);
        }
        *solid = (all >> 24) == 0xFFu ? 1 : 0;
        if (bottom == 0) return 0;
        box[0] = left;
        box[1] = top;
        box[2] = right;
        box[3] = bottom;
        return 1;
    });
}
