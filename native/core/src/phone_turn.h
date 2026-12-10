// A phone that says which way it is turned instead of turning its pictures (Hawthorn, Briar, Oak 2026-12-10).
// Turning the pictures on the phone meant a new size, so the phone's encoder started again on every turn: a
// keyframe, a burst of bits and a moment of no pictures. Now the phone sends its pictures as its screen makes them,
// and a small note on SprigCast's own MPEG-TS track (PID 0x102, stream type 0x06, registration "SPRG") says how many
// quarter turns clockwise stand the picture upright. 8 bytes: 1 (version), turns (0-3), mirrored (0/1), 0, a
// counter (u32 big-endian). Sent on each turn and with each keyframe, at that picture's time.
//
// The player (media.cpp) gives each picture the turn of the newest note at or before its time. The engine draws
// the picture turned on the graphics card: the picture goes to a hidden source and the phone's source is drawn
// from it (sc_source_draws), which costs one small draw per new picture only while the phone is on its side.
// A turn eases round over TURN_SPIN_S. Python's own drawing (no engine) gets the picture turned in memory.
// A note marked mirrored is read but not drawn mirrored yet (no phone sends one).
// Off switch: SPRIGCAST_NO_PHONE_TURN_NOTES=1 (the phone isn't told SprigCast reads them, and turns its pictures
// itself as before; app/phone_server.py).
#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>

#include "sprigcore.h"

namespace sc {

constexpr uint32_t TURN_NOTE_TAG = 0x47525053u;  // "SPRG" as FFmpeg reads a registration (little-endian)
constexpr double TURN_SPIN_S = 0.3;              // a turn eases round this long
// The hidden source a turned picture goes to: the phone's own source id with these bits flipped.
constexpr uint64_t TURN_RAW_BITS = 0x5350524700000000ull;

inline uint64_t turn_raw_id(uint64_t id) { return id ^ TURN_RAW_BITS; }

struct TurnNote {
    int turns = 0;
    bool mirrored = false;
    uint32_t count = 0;
};

// A note's bytes, or false when they aren't one (another version, too short).
inline bool read_turn_note(const uint8_t *data, int size, TurnNote &out) {
    if (!data || size < 8 || data[0] != 1) return false;
    out.turns = data[1] & 3;
    out.mirrored = (data[2] & 1) != 0;
    out.count = (uint32_t(data[4]) << 24) | (uint32_t(data[5]) << 16) | (uint32_t(data[6]) << 8) | uint32_t(data[7]);
    return true;
}

// One plane of `w` x `h` cells of `cell` bytes, turned `turns` quarter turns clockwise into `to` (rows of
// `to_stride` bytes; the result is h x w for odd turns).
inline void turn_plane(const uint8_t *from, int stride, int w, int h, int cell, int turns, uint8_t *to,
                       int to_stride) {
    turns &= 3;
    const int ow = turns & 1 ? h : w, oh = turns & 1 ? w : h;
    for (int y = 0; y < oh; ++y) {
        uint8_t *row = to + static_cast<size_t>(y) * to_stride;
        for (int x = 0; x < ow; ++x) {
            int sx, sy;  // where (x, y) of the turned picture comes from
            if (turns == 1) {
                sx = y;
                sy = h - 1 - x;
            } else if (turns == 2) {
                sx = w - 1 - x;
                sy = h - 1 - y;
            } else if (turns == 3) {
                sx = w - 1 - y;
                sy = x;
            } else {
                sx = x;
                sy = y;
            }
            std::memcpy(row + static_cast<size_t>(x) * cell, from + static_cast<size_t>(sy) * stride +
                                                                   static_cast<size_t>(sx) * cell, cell);
        }
    }
}

// A picture as the player hands it out (sc_media_picture: RGBA rows, or I420 as Y rows then half as many rows of
// U | V side by side), turned into `to` (as many bytes). Its new width, packed rows and stride in the out_ values.
// False for a layout it can't turn (it is then copied as it is).
inline bool turn_picture(const uint8_t *from, int format, int width, int rows, int stride, int turns, uint8_t *to,
                         int &out_width, int &out_rows, int &out_stride) {
    turns &= 3;
    if (format == SC_FMT_RGBA || format == SC_FMT_BGRA) {
        const int w = width, h = rows;
        out_width = turns & 1 ? h : w;
        out_rows = turns & 1 ? w : h;
        out_stride = out_width * 4;
        if (static_cast<int64_t>(out_stride) * out_rows > static_cast<int64_t>(stride) * rows) return false;
        turn_plane(from, stride, w, h, 4, turns, to, out_stride);
        return true;
    }
    if (format == SC_FMT_I420) {
        const int w = width, h = rows * 2 / 3;
        if (w % 2 || h % 2 || stride != w || rows != h * 3 / 2) return false;
        const int cw = w / 2, ch = h / 2;
        const int ow = turns & 1 ? h : w, oh = turns & 1 ? w : h, ocw = ow / 2;
        turn_plane(from, w, w, h, 1, turns, to, ow);
        const uint8_t *u = from + static_cast<size_t>(w) * h, *v = u + cw;
        uint8_t *to_u = to + static_cast<size_t>(ow) * oh, *to_v = to_u + ocw;
        turn_plane(u, w, cw, ch, 1, turns, to_u, ow);  // rows w apart: each holds a U row, then a V row
        turn_plane(v, w, cw, ch, 1, turns, to_v, ow);
        out_width = ow;
        out_rows = oh * 3 / 2;
        out_stride = ow;
        return true;
    }
    return false;
}

// The engine's side: one phone source's turn, from picture to picture.
struct TurnDraw {
    int turns = -1;          // the turn shown now, -1 before the first picture
    double from_deg = 0;     // a turn easing round: from this angle...
    double started = -1;     // ...since this time (seconds), -1 when still
    bool raw = false;        // its pictures go to turn_raw_id (it is on its side, or easing round)
    int pic_w = 0, pic_h = 0;  // the picture's laid-out size, as it comes (unturned)
    int box_w = 0, box_h = 0;  // what its source is drawn at: its leaf's size, or the picture's turned

    // A new picture with `t` quarter turns: starts easing round when the turn changed (not on the first).
    void take(int t, double now, bool spin) {
        t &= 3;
        if (turns >= 0 && t != turns && spin) {
            from_deg = angle(now);
            started = now;
        } else if (turns < 0 || t != turns) {
            started = -1;
        }
        turns = t;
    }

    // The angle the picture is drawn at now, degrees clockwise; the shortest way round from from_deg.
    double angle(double now) const {
        const double to = 90.0 * (turns < 0 ? 0 : turns);
        if (started < 0) return to;
        const double k = std::clamp((now - started) / TURN_SPIN_S, 0.0, 1.0);
        double span = std::fmod(to - from_deg, 360.0);
        if (span > 180.0) span -= 360.0;
        if (span < -180.0) span += 360.0;
        const double eased = 1.0 - (1.0 - k) * (1.0 - k) * (1.0 - k);  // ease out
        return to - span * (1.0 - eased);
    }

    bool spinning(double now) const { return started >= 0 && now - started < TURN_SPIN_S; }
};

// The item that draws the picture `raw` (laid out pw x ph, as it comes) turned `degrees` clockwise into a
// tw x th target: as big as fits, its middle on the target's middle (a box the other way round from the picture
// gets bars, not a squeezed picture).
inline sc_item turn_item(uint64_t raw, int pw, int ph, int tw, int th, double degrees) {
    sc_item it{};
    it.source = raw;
    it.scale = it.scale_y = 1.0f;
    it.align = 4;
    it.bounds = 3;
    it.bounds_align = 4;
    it.fade = 1.0f;
    it.effects = -1;
    const double rad = degrees * 3.14159265358979323846 / 180.0;
    const double c = std::abs(std::cos(rad)), s = std::abs(std::sin(rad));
    const double across = pw * c + ph * s, down = pw * s + ph * c;
    const double k = across > 0 && down > 0 ? std::min(tw / across, th / down) : 0.0;
    const double bw = pw * k, bh = ph * k;
    it.bounds_size[0] = static_cast<float>(bw);
    it.bounds_size[1] = static_cast<float>(bh);
    it.x = static_cast<float>((tw - bw) / 2.0);
    it.y = static_cast<float>((th - bh) / 2.0);
    // Whole quarter turns land exactly (cos 90 isn't quite 0 in doubles).
    const double whole = std::round(degrees / 90.0) * 90.0;
    it.rotation = static_cast<float>(std::abs(degrees - whole) < 1e-6 ? whole : degrees);
    return it;
}

}  // namespace sc
