// SprigCast's own camera reader for Windows (DirectShow, camera_reader.cpp), Linux (V4L2, camera_reader_v4l2.cpp) and
// a Mac (AVFoundation, camera_reader_mac.mm): what media.cpp's camera player reads raw pictures
// through instead of FFmpeg's dshow input, which made a new packet for every picture. At 1440p60 from a capture
// card that is ~440 MB a second of fresh memory from Windows, zeroed page by page. This one copies each picture
// into one of three buffers made once and reused for as long as the camera is open, and skips a picture that
// comes faster than wanted before copying it at all.
//
// Raw formats only (NV12, YUY2, UYVY, I420, YV12, RGB32, RGB24): a mode asking MJPEG or H.264 stays with FFmpeg,
// which decodes them. Written from the DirectShow documentation; no code of OBS or FFmpeg is in it.
#pragma once

#include <cstddef>
#include <cstdint>
#include <memory>
#include <string>

namespace sc::cam {

enum class Layout { nv12, yuy2, uyvy, i420, yv12, bgr0, bgr24, mjpeg };  // mjpeg: size bytes of JPEG (Linux)

// One picture, in the reader's own memory until the next call to Reader::next.
struct Frame {
    const uint8_t *data = nullptr;
    size_t size = 0;
    int width = 0, height = 0;
    int stride = 0;          // bytes from one row of the first plane to the next
    Layout layout = Layout::nv12;
    bool bottom_up = false;  // RGB stored last row first
    // NV12 whose chroma isn't right after its luma (the Mac's camera picture itself, read where it is): the CbCr
    // rows and the bytes from one to the next. Null: the chroma follows the luma at `stride`.
    const uint8_t *chroma = nullptr;
    int chroma_stride = 0;
};

// What the camera tags its colors as (DirectShow's extended format), 0 when it doesn't say.
struct Colors {
    int matrix = 0;    // 601, 709, 2020
    int range = 0;     // 1 full (0-255), 2 TV (16-235)
    int transfer = 0;  // 1 SDR, 2 PQ (HDR10), 3 HLG
};

struct Tally {
    uint64_t arrived = 0;   // pictures the camera sent
    uint64_t skipped = 0;   // faster than wanted: left before any copy
    uint64_t copied = 0;    // copied into a buffer
    uint64_t replaced = 0;  // copied but a newer one came before it was taken
    uint64_t taken = 0;     // handed to the player
    uint64_t short_ = 0;    // smaller than its format says: left out
};

class Reader {
public:
    virtual ~Reader() = default;
    // The newest picture, waiting up to timeout_s for one. False when none came in time (a card with no signal
    // sends nothing) or the camera went (lost() says why). The previous picture's memory is reused from here on.
    virtual bool next(Frame &out, double timeout_s) = 0;
    virtual std::string lost() = 0;  // empty while the camera is fine
    virtual Tally tally() = 0;
    int width = 0, height = 0;
    double fps = 0;          // the rate it was set to (0: its own)
    std::string format;      // "nv12", "yuyv422", ... as FFmpeg names them, for the same log lines as before
    Colors colors;
};

// How an open went.
enum class Outcome {
    opened,
    refused,      // the camera has no such mode, or refused it: the next mode is tried
    not_raw,      // the mode asks MJPEG/H.264, or something this reader doesn't know: FFmpeg reads it
    busy,         // found but it wouldn't start (in use by another app): FFmpeg tries, as before
    broken,       // something of the reader's own failed: FFmpeg reads cameras for the rest of this player
};

// Opens a camera named as FFmpeg's dshow input names it ("video=Name" or "video=@device_pnp_\\?\usb#..."), in the
// mode `options` asks ("video_size=1920x1080:framerate=60:pixel_format=nv12", or empty for its current one).
// Pictures closer together than gap seconds are skipped. Null unless it opened; `why` then says what happened.
std::unique_ptr<Reader> open_reader(const std::string &name, const std::string &options, double gap, Outcome &outcome,
                                    std::string &why);

// True when the reader can't take this mode at all (vcodec=, unknown keys or formats): FFmpeg's from here on.
bool reader_takes(const std::string &name, const std::string &options);

#if !defined(_WIN32) && !defined(__linux__) && !defined(__APPLE__)
inline std::unique_ptr<Reader> open_reader(const std::string &, const std::string &, double, Outcome &outcome,
                                           std::string &why) {
    outcome = Outcome::not_raw;
    why = "SprigCast's own camera reader is for Windows, Linux and a Mac";
    return nullptr;
}
inline bool reader_takes(const std::string &, const std::string &) { return false; }
#endif

}  // namespace sc::cam
