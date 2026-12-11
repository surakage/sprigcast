// The parts of a picture that moved (engine item 7, Oak 2026-12-10), as the writer hands them to the encoder:
// kept apart from writer.cpp so core_tests can check them without an encoder.
#pragma once

#include <algorithm>
#include <cmath>
#include <cstring>
#include <vector>

namespace sc {

struct RegionBox {
    int top = 0, bottom = 0, left = 0, right = 0;  // pixels: top/left inside, bottom/right just past
};

constexpr int REGIONS_MAX = 32;            // more boxes than this: the first 32 (the encoder's work stays small)
constexpr double REGIONS_MOSTLY = 0.85;    // boxes covering this much of the picture: no hint (all of it moved)

// boxes: count x (x0, y0, x1, y1) as shares 0..1 of the picture. Pixel boxes, each at least 16 x 16 and clamped
// to the picture; empty when there is nothing to hint (no boxes, or they cover most of the picture anyway).
inline std::vector<RegionBox> region_boxes(const float *boxes, int count, int width, int height) {
    std::vector<RegionBox> out;
    if (!boxes || count <= 0 || width <= 0 || height <= 0) return out;
    count = std::min(count, REGIONS_MAX);
    double area = 0;
    for (int i = 0; i < count; ++i) {
        const float *b = boxes + 4 * i;
        if (!(std::isfinite(b[0]) && std::isfinite(b[1]) && std::isfinite(b[2]) && std::isfinite(b[3]))) continue;
        const double x0 = std::clamp<double>(std::min(b[0], b[2]), 0.0, 1.0);
        const double x1 = std::clamp<double>(std::max(b[0], b[2]), 0.0, 1.0);
        const double y0 = std::clamp<double>(std::min(b[1], b[3]), 0.0, 1.0);
        const double y1 = std::clamp<double>(std::max(b[1], b[3]), 0.0, 1.0);
        RegionBox r;
        constexpr double slack = 1e-3;  // a float share (0.9f is 0.8999...) lands on the pixel it means
        r.left = static_cast<int>(std::floor(x0 * width + slack));
        r.right = static_cast<int>(std::ceil(x1 * width - slack));
        r.top = static_cast<int>(std::floor(y0 * height + slack));
        r.bottom = static_cast<int>(std::ceil(y1 * height - slack));
        if (r.right <= r.left || r.bottom <= r.top) continue;  // nothing in it
        if (r.right - r.left < 16) {  // smaller than a macroblock: grown around its middle
            const int mid = (r.left + r.right) / 2;
            r.left = std::max(0, mid - 8);
            r.right = std::min(width, r.left + 16);
        }
        if (r.bottom - r.top < 16) {
            const int mid = (r.top + r.bottom) / 2;
            r.top = std::max(0, mid - 8);
            r.bottom = std::min(height, r.top + 16);
        }
        area += static_cast<double>(r.right - r.left) * (r.bottom - r.top);
        out.push_back(r);
    }
    if (area >= REGIONS_MOSTLY * width * height) out.clear();  // (overlaps count twice: then too, no hint is fine)
    return out;
}

// Encoders FFmpeg hands the regions to (AV_FRAME_DATA_REGIONS_OF_INTEREST); others never get them.
inline bool regions_taken_by(const char *encoder) {
    if (!encoder) return false;
    for (const char *name : {"libx264", "libx265", "h264_nvenc", "hevc_nvenc", "h264_qsv", "hevc_qsv"})
        if (std::strcmp(encoder, name) == 0) return true;
    return false;
}

// Whether this encoder, with these options, uses regions of interest: x264 only with adaptive quantization on,
// which its ultrafast preset turns off unless aq-mode says otherwise (it logs "skipping ROI" and ignores them).
inline bool regions_with(const char *encoder, const char *preset, const char *aq_mode) {
    if (!encoder || std::strcmp(encoder, "libx264") != 0) return true;
    if (aq_mode && *aq_mode) return std::strcmp(aq_mode, "0") != 0;
    return !(preset && std::strcmp(preset, "ultrafast") == 0);
}

}  // namespace sc
