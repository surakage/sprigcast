// Video, GIF and sound files (phase 3, docs/native-engine.md): sources/media.py's player, moved here method for
// method so a file plays the same on either engine. A thread of the engine's own reads and decodes a little
// ahead; the render and mixer threads take what is due on the file's clock. None of it needs Python's lock.
//
// FFmpeg is not linked: the engine loads the copy SprigCast already ships with PyAV (sc_media_ffmpeg_load) and
// calls it through the table below. The headers it is compiled against (native/third_party/ffmpeg) are the same
// version, and the libraries' major versions are checked before anything is called.
//
// This file needs no graphics card and nothing of Windows but the library loader, so its checks also run on
// Linux (tests/test_native_media.py).
#include "base.h"
#include "media.h"
#include "phone_turn.h"
#include "simd_rows.h"
#include "memory_cap.h"

#include "camera_backlog.h"
#include "camera_reader.h"
#include "ffmpeg.h"

#ifdef _WIN32
#  include <windows.h>
#  include <d3d11.h>
#  include <psapi.h>
extern "C" {
#  include <libavutil/hwcontext_d3d11va.h>
}
#else
#  include <dlfcn.h>
#  include <sys/resource.h>
#  include <time.h>
#endif

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstdio>
#include <cctype>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <filesystem>
#include <map>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <string>
#include <thread>
#include <utility>
#include <vector>

namespace {

// dshow's rtbufsize for a camera mode ("video_size=2560x1440:framerate=60:..."): room for six raw pictures, 16 MB at
// least and 64 MB at most. At 16 MB a 2560x1440 card had room for two pictures and dropped one whenever reading
// paused a moment ("real-time buffer too full (69% of 16000000)", an HD60 X, 2026-11-27). Small modes keep 16 MB.
// The same sum as sources/camera.py rtbuf_size.
std::string rtbuf_size(const std::string &options) {
    long long bytes = 16000000;
    const size_t at = options.find("video_size=");
    if (at != std::string::npos) {
        char *end = nullptr;  // (strtol, not sscanf: MSVC warns about that one, and warnings are errors here)
        const long w = std::strtol(options.c_str() + at + 11, &end, 10);
        const long h = end && *end == 'x' ? std::strtol(end + 1, nullptr, 10) : 0;
        if (w > 0 && h > 0 && w <= 16384 && h <= 16384)
            bytes = std::max(bytes, std::min<long long>(64000000, static_cast<long long>(w) * h * 2 * 6));
    }
    return std::to_string(bytes);
}

using sc::ffm::av_text;
using sc::ffm::ff;
using sc::ffm::ff_lock;
using sc::ffm::ff_ready;
std::atomic<bool> devices_ready{false};  // libavdevice loaded and registered (cameras: sc_media_set_device)
using sc::ffm::find_symbol;
using sc::ffm::FFmpeg;
using sc::ffm::open_library;

// ---- decoding on the graphics card --------------------------------------------------------------------------

// One device for every player that decodes on the graphics card (Direct3D 11 on Windows), made when first wanted.
// Making one per file started a device per video; if it can't be made, every file decodes on the CPU and the log
// says why once.
std::mutex hw_lock;
AVBufferRef *hw_device = nullptr;
AVHWDeviceType hw_type = AV_HWDEVICE_TYPE_NONE;
bool hw_tried = false;

// The engine's own Direct3D device (sc::media_card): videos decoded on it hand their pictures to the compositor
// on the card, with no copy to memory and back. Its serial changes with the device (a rebuild).
void *card_device = nullptr;  // ID3D11Device, with a reference of ours
#ifdef _WIN32
AVBufferRef *card_ref = nullptr;
#endif
uint64_t card_serial = 0;
bool card_failed = false;  // FFmpeg wouldn't decode on it: FFmpeg's own device, as before
std::atomic<void *> card_now{nullptr};
std::atomic<bool> card_refused{false};  // the engine couldn't take a picture on the card: memory it is
std::atomic<bool> card_shrinks{false};  // the engine's card can shrink a camera's pictures (media_card_shrinks)

#ifdef _WIN32
// Called with hw_lock held.
AVBufferRef *card_device_ref() {
    if (!card_device || card_failed) return nullptr;
    if (!card_ref) {
        AVBufferRef *made = ff.av_hwdevice_ctx_alloc(AV_HWDEVICE_TYPE_D3D11VA);
        if (!made) return nullptr;
        auto *hw = reinterpret_cast<AVHWDeviceContext *>(made->data);
        auto *d3d = static_cast<AVD3D11VADeviceContext *>(hw->hwctx);
        d3d->device = static_cast<ID3D11Device *>(card_device);
        d3d->device->AddRef();  // FFmpeg lets go of it when the last decoder and picture do
        const int r = ff.av_hwdevice_ctx_init(made);
        if (r < 0) {
            ff.av_buffer_unref(&made);
            card_failed = true;
            sc::log_line(SC_LOG_INFO, std::string("media: videos can't decode on the engine's graphics device (") +
                                          av_text(r) + "); they decode on their own and are copied");
            return nullptr;
        }
        card_ref = made;
        sc::log_line(SC_LOG_INFO, "media: videos decode on the engine's graphics device: pictures stay on the card");
    }
    return ff.av_buffer_ref(card_ref);
}
#endif

AVBufferRef *hw_device_ref(AVHWDeviceType &type) {
    std::lock_guard<std::mutex> hold(hw_lock);
#ifdef _WIN32
    if (AVBufferRef *engine = card_device_ref()) {
        type = AV_HWDEVICE_TYPE_D3D11VA;
        return engine;
    }
#endif
    if (!hw_tried) {
        hw_tried = true;
#ifdef _WIN32
        const char *name = "d3d11va";
#elif defined(__APPLE__)
        const char *name = "videotoolbox";  // a Mac's own decoder (H.264, HEVC; not on the CPU)
#else
        const char *name = "vaapi";
#endif
        hw_type = ff.av_hwdevice_find_type_by_name(name);
        int r = hw_type == AV_HWDEVICE_TYPE_NONE ? AVERROR(ENOSYS)
                                                 : ff.av_hwdevice_ctx_create(&hw_device, hw_type, nullptr, nullptr, 0);
        if (r < 0) {
            hw_device = nullptr;
            sc::log_line(SC_LOG_INFO, std::string("media: decoding on the graphics card isn't available (") + name +
                                          ": " + av_text(r) + "); videos decode on the CPU");
        } else {
            sc::log_line(SC_LOG_INFO, std::string("media: videos asked to can decode on the graphics card (") + name +
                                          ")");
        }
    }
    type = hw_type;
    return hw_device ? ff.av_buffer_ref(hw_device) : nullptr;
}

// Mac cameras through FFmpeg's AVFoundation input: an open waits for the camera's first picture in a loop that
// never ends and spins a core when none comes (Maple's Mac, 2026-12-09: the FaceTime camera, two stuck opens at
// 100% each after two garden switches). An open of a camera still stuck in one is not started again: one stuck
// thread at most, and the leaf says the camera isn't answering. Cleared when (if ever) that open returns.
std::mutex stuck_lock;
std::map<std::string, double> opening_cameras;  // "format\nname" -> when its open began (now_s())
constexpr double STUCK_OPEN_S = 4.0;
constexpr const char *CAMERA_NOT_ANSWERING =
    "the camera isn't answering: another app may be using it, or it was just switched off";

// A live input whose sound is kept (a phone's own stream, sources/phone_stream.py): cameras' sound stays out.
bool live_sound(const std::string &format) { return format == "mpegts"; }

// The decoder's choice of picture format: the graphics card's when it offers it, else the first the CPU makes.
AVPixelFormat pick_format(AVCodecContext *ctx, const AVPixelFormat *offered) {
    const auto want = static_cast<AVPixelFormat>(reinterpret_cast<intptr_t>(ctx->opaque));
    for (const AVPixelFormat *p = offered; *p != AV_PIX_FMT_NONE; ++p) {
        if (*p == want) return *p;
    }
    for (const AVPixelFormat *p = offered; *p != AV_PIX_FMT_NONE; ++p) {
        const AVPixFmtDescriptor *d = ff.av_pix_fmt_desc_get(*p);
        if (d && !(d->flags & AV_PIX_FMT_FLAG_HWACCEL)) return *p;
    }
    return offered[0];
}

// ---- the player -----------------------------------------------------------------------------------------------

constexpr size_t MAX_HELD_FRAMES = 128;   // a held-back camera keeps at most this many (1 s at 120 fps)
constexpr size_t SMALL_HELD_BYTES = size_t(64) << 20;  // and on a small PC (memory_cap.h) at most this much
constexpr double MAX_DELAY_S = 1.0;
constexpr size_t AHEAD_FRAMES = 3;       // pictures decoded ahead of the one on screen (a 1080p picture is 3-5 MB)
constexpr double AHEAD_AUDIO_S = 1.0;    // sound decoded ahead of what's playing
constexpr double SYNC_S = 0.08;          // sound further off the clock than this is skipped or waited for
constexpr double SOUND_EXACT_S = 0.004;  // after a gap: closer than this is on time (a mixer block comes that unevenly)
// A live input with sound (a phone's stream): played as it comes, no clock. More than this past its start wait and
// whole pieces go (a gap you hear: only after a long stall); a little over it plays 1% fast until it's back (heard
// as nothing), since the phone's clock and the computer's drift and a stall leaves a backlog (Hawthorn 2026-12-09:
// 9 pieces dropped at 277 ms waiting, each a blip).
constexpr double LIVE_SOUND_MAX_S = 0.3;
constexpr double LIVE_SOUND_EASY_S = 0.04;     // more than this past the start wait: played 1% fast
constexpr double LIVE_SOUND_FAST = 1.01;
// Where a phone's sound stops (ran dry) or starts again (after running dry, or after old pieces went), it fades over
// this many frames (5 ms) instead of a hard cut: a cut mid-wave is the click you hear (Hawthorn 2026-12-09, a stop
// recorded as a cut to zero, then a burst from zero).
constexpr size_t LIVE_SOUND_FADE = 240;
constexpr double LIVE_SOUND_UNHEARD_S = 0.5;     // its sound not asked for this long: not played, not kept
constexpr int PHONE_INVALID_MAX = 500;         // reads in a row that aren't MPEG-TS before a phone's stream reopens
constexpr double PHONE_NO_PICTURES_S = 6.0;    // a phone repeats a still screen every 0.25-0.5 s: this long is lost
// A phone's stream that sends nothing gives up instead of waiting for ever (build 8, S25 HEVC screen share: after a
// turn the reopened stream sat in "reading what the camera gives" for minutes with no picture, while each new
// open would have asked the phone for a keyframe). Opening it and looking at what it carries get PHONE_OPEN_S in
// all; after that a read waits PHONE_READ_LIMIT_US at most (a Wi-Fi stall shorter than that plays on as before).
// Then it opens again in 2 s. Off switch: SPRIGCAST_NO_PHONE_READ_LIMIT=1.
constexpr double PHONE_OPEN_S = 6.0;
constexpr const char *PHONE_SENT_NOTHING = "nothing came from the phone while opening its stream; opening it again";
constexpr const char *PHONE_READ_LIMIT_US = "15000000";

// An off switch (NAME=1) set: asked at each open, so it can be flipped without a restart.
bool switched_off(const char *name) {
#ifdef _WIN32
    char buffer[8] = {};
    const DWORD n = GetEnvironmentVariableA(name, buffer, sizeof buffer);
    return !(n == 0 || n >= sizeof buffer || buffer[0] == '0');
#else
    const char *value = std::getenv(name);
    return !(!value || !*value || *value == '0');
#endif
}

// A phone's sound comes in bursts over Wi-Fi: playing starts (and starts again after running dry) only once this much
// waits, so a late burst doesn't cut the sound into clicks (Hawthorn 2026-12-09: static on the iPhone's sound).
constexpr double LIVE_SOUND_START_S = 0.06;

// The CPU time the calling thread has used, in nanoseconds (sc_media_cpu_seconds).
int64_t thread_cpu_ns() {
#ifdef _WIN32
    FILETIME made, gone, kernel, user;
    if (!GetThreadTimes(GetCurrentThread(), &made, &gone, &kernel, &user)) return 0;
    const auto ticks = [](const FILETIME &f) {
        return (static_cast<int64_t>(f.dwHighDateTime) << 32) | static_cast<int64_t>(f.dwLowDateTime);
    };
    return (ticks(kernel) + ticks(user)) * 100;
#else
    timespec ts{};
    if (clock_gettime(CLOCK_THREAD_CPUTIME_ID, &ts) != 0) return 0;
    return static_cast<int64_t>(ts.tv_sec) * 1000000000 + ts.tv_nsec;
#endif
}  // sc_media_live_get: nothing for this long is not live
constexpr double LIVE_HEALTH_QUIET_S = 2.0;  // sc_media_live_get: nothing for this long is not live
// Each time it runs dry anyway (a busy Mac's 80 ms stall, user 2026-12-09 "if the mac gets busy it blips") that wait
// grows by this, up to LIVE_SOUND_START_MAX_S; what waits may then be LIVE_SOUND_MAX_S more before the oldest goes.
constexpr double LIVE_SOUND_GROW_S = 0.04;
constexpr double LIVE_SOUND_START_MAX_S = 0.2;
// ...and once it has played this long without running dry, the wait gives back LIVE_SOUND_SHRINK_S (never below
// LIVE_SOUND_START_S): one bad minute on the Wi-Fi no longer keeps the sound 200 ms behind its picture for the rest of
// the stream (next-level phone item 2). The 1% fast play catches up what is given back, so nothing is heard.
constexpr double LIVE_SOUND_CALM_S = 30.0;
constexpr double LIVE_SOUND_SHRINK_S = 0.02;
constexpr double LIVE_SOUND_GAP_S = 0.03;      // a phone's sound whose times jump more than this has a hole
constexpr double LIVE_SOUND_REPORT_S = 10.0;   // how often the phone's sound counts are logged (only when not all 0)
constexpr size_t LOOP_KEEP_BYTES = 48u * 1024 * 1024;  // a silent loop (a GIF) this small is decoded once
constexpr int MAX_W = 1920, MAX_H = 1920;  // bigger videos are shrunk while decoding: no canvas needs more
constexpr int RATE = 48000;
constexpr int BAD_PACKETS = 50;          // this many packets in a row that won't decode: the file is given up

double now_s() {
    return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

float clamp_speed(float value) {
    if (!(value == value)) return 1.0f;
    return std::min(4.0f, std::max(0.1f, value));
}

// Decoder threads for a video this size. FFmpeg's own choice is one per CPU thread, started again each time a
// looping file comes round; two decode up to 1080p far faster than real time (sources/media.py decode_threads).
int decode_threads(int width, int height) { return width * height <= 1920 * 1088 ? 2 : 4; }

struct Error : std::runtime_error {
    using std::runtime_error::runtime_error;
};

struct Picture {
    std::vector<uint8_t> data;
    int format = SC_FMT_RGBA;
    int width = 0, height = 0, stride = 0;
    int matrix = 601, full = 0;
    // Left on the graphics card (the engine's own device): the decoder's picture, `width` x `height` NV12 in one
    // slice of its texture, with nothing in `data`. Only the engine can take it (media_due).
    std::shared_ptr<AVFrame> card;
    int turn = 0;  // quarter turns clockwise that stand it upright (a phone's note, phone_turn.h)
    int fit_w = 0, fit_h = 0;  // NV12 in `data`, whole: the engine's card shrinks it to this (Core::whole_picture)
};
using PicturePtr = std::shared_ptr<const Picture>;

// The memory of pictures let go of, taken again for the next ones. A new 3-8 MB picture each frame was fresh
// memory from Windows each time, zeroed page by page: live with three cameras and a clip the PC took ~420,000
// page faults a second (2026-11-21), kernel time ~30%. Kept: at most SPARE_PICTURES of them, SPARE_BYTES in all.
constexpr size_t SPARE_PICTURES = 16;
constexpr size_t SPARE_BYTES = size_t(96) << 20;
constexpr size_t SPARE_AT_LEAST = size_t(256) << 10;  // smaller ones the heap reuses well by itself
// A small PC (memory_cap.h) keeps half as many spares, and a third of the bytes; the log says so once.
size_t spare_pictures() { return sc::small_memory() ? SPARE_PICTURES / 2 : SPARE_PICTURES; }
size_t spare_bytes_cap() {
    static const bool held = [] {  // not "small": Windows headers #define small as char
        const bool on = sc::small_memory();
        if (on) {
            char text[200];
            std::snprintf(text, sizeof text,
                          "media: this %s has %.1f GB of memory, so the engine keeps less in hand (spare pictures, "
                          "pictures decoded ahead, a held-back camera at most 64 MB)",
                          sc::machine_word(), static_cast<double>(sc::memory_total()) / (1024.0 * 1024.0 * 1024.0));
            sc::log_line(SC_LOG_INFO, text);
        }
        return on;
    }();
    return held ? SPARE_BYTES / 3 : SPARE_BYTES;
}

struct Spares {
    std::mutex lock;
    std::deque<std::vector<uint8_t>> kept;  // oldest first
    size_t bytes = 0;
};

Spares &spares() {
    static Spares *all = new Spares();  // never destroyed: a picture may be let go of after statics are gone
    return *all;
}

// Memory for n bytes of picture: one let go of of about that size (not one far bigger), else none (empty).
std::vector<uint8_t> spare_bytes(size_t n) {
    if (n < SPARE_AT_LEAST) return {};
    Spares &s = spares();
    std::lock_guard<std::mutex> hold(s.lock);
    for (auto it = s.kept.rbegin(); it != s.kept.rend(); ++it) {  // newest first: still in the CPU's caches
        if (it->capacity() >= n && it->capacity() <= n + n / 2) {
            std::vector<uint8_t> found = std::move(*it);
            s.kept.erase(std::next(it).base());
            s.bytes -= found.capacity();
            return found;
        }
    }
    return {};
}

void keep_bytes(std::vector<uint8_t> &&bytes) {
    const size_t cap = spare_bytes_cap();  // (first: its log line says a small PC's cap once, whatever this is)
    if (bytes.capacity() < SPARE_AT_LEAST || bytes.capacity() > cap) return;
    std::vector<std::vector<uint8_t>> dropped;  // freed after the lock
    Spares &s = spares();
    std::lock_guard<std::mutex> hold(s.lock);
    while (!s.kept.empty() && (s.kept.size() >= spare_pictures() || s.bytes + bytes.capacity() > cap)) {
        s.bytes -= s.kept.front().capacity();
        dropped.push_back(std::move(s.kept.front()));
        s.kept.pop_front();
    }
    s.bytes += bytes.capacity();
    s.kept.push_back(std::move(bytes));
}

// A new picture whose memory is kept for the next one when it is let go of.
std::shared_ptr<Picture> new_picture() {
    return std::shared_ptr<Picture>(new Picture(), [](Picture *p) {
        keep_bytes(std::move(p->data));
        delete p;
    });
}

// The picture's memory, n bytes: a spare one when there is one (already that size: nothing is zeroed again).
void size_data(Picture &pic, size_t n) {
    if (pic.data.capacity() < n) {
        std::vector<uint8_t> spare = spare_bytes(n);
        if (spare.capacity() >= n) pic.data = std::move(spare);
    }
    pic.data.resize(n);
}

struct Chunk {
    double start = 0;                              // timeline time of the sample at `at`
    std::shared_ptr<std::vector<float>> samples;   // stereo, interleaved
    size_t at = 0;                                 // frames already played
    size_t frames() const { return samples->size() / 2 - at; }
};

// The open file and decoders of one decoder thread, kept from one play to the next: a wake, seek or restart
// reuses them instead of opening the file and starting FFmpeg's threads again. Only that thread touches them.
struct Held {
    std::string key;
    AVFormatContext *fmt = nullptr;
    AVCodecContext *vdec = nullptr, *adec = nullptr;
    int vi = -1, ai = -1;
    int di = -1;  // a phone's turn notes (phone_turn.h)
    AVPacket *pkt = nullptr;
    AVFrame *frame = nullptr;
    AVFrame *cpu = nullptr;  // a picture decoded on the graphics card, copied here to be packed
    bool hardware = false;   // the video decoder decodes on the graphics card
    SwsContext *sws = nullptr;
    int sws_key[7] = {0, 0, 0, 0, 0, 0, 0};
    std::vector<uint8_t> planes[4];  // where the scaler writes (padded rows), before a picture is packed
    // A camera read by SprigCast's own reader (camera_reader.h) instead of FFmpeg's input: no fmt, no decoder.
    std::unique_ptr<sc::cam::Reader> own;

    void release() {
        key.clear();
        own.reset();
        if (sws) ff.sws_freeContext(sws);
        sws = nullptr;
        if (vdec) ff.avcodec_free_context(&vdec);
        if (adec) ff.avcodec_free_context(&adec);
        if (fmt) ff.avformat_close_input(&fmt);
        if (pkt) ff.av_packet_free(&pkt);
        if (frame) ff.av_frame_free(&frame);
        if (cpu) ff.av_frame_free(&cpu);
        hardware = false;
        vi = ai = -1;
    }
    // After a fault inside FFmpeg nothing of it is touched again: what it held is left behind.
    void abandon() {
        (void)own.release();
        fmt = nullptr;
        vdec = adec = nullptr;
        pkt = nullptr;
        frame = nullptr;
        cpu = nullptr;
        sws = nullptr;
    }
};

struct Resampler {
    SwrContext *ctx = nullptr;
    int rate = 0, format = -1, channels = 0, out_rate = RATE;
    ~Resampler() {
        if (ctx) ff.swr_free(&ctx);
    }
};

struct Core : std::enable_shared_from_this<Core> {
    std::mutex lock;
    std::condition_variable wake;

    // settings
    std::string path;
    // A camera (sc_media_set_device): opened through an FFmpeg input device, its newest picture always shown,
    // no clock and no end; unplugged, it is opened again every 2 s.
    bool live = false;
    std::string device_format;
    std::atomic<bool> phone_stream{false};  // a phone's own stream (live MPEG-TS): rejoins on its own when it goes wrong
    std::atomic<double> open_until{0.0};     // a phone's stream opening: given up at this time (0: no limit)
    static int open_too_long(void *core) {   // FFmpeg asks while it waits (AVIOInterruptCB)
        const double until = static_cast<Core *>(core)->open_until.load();
        return until > 0.0 && now_s() > until ? 1 : 0;
    }
    std::vector<std::pair<std::string, std::string>> device_choices;  // (input name, "key=value:..." options)
    double live_gap = 0;           // packets closer than this are skipped (a camera faster than wanted)
    std::string refusal_said;      // the modes a camera refused, as last logged (said again only when it changes)
    bool opening_said = false;     // "opening a camera" is in the log for this run of tries (until it opens)
    std::atomic<bool> mirror{false};
    // A phone that sends turn notes (phone_turn.h): the turn of the newest picture decoded, and what the log said.
    std::atomic<int> turn_latest{0};
    int turn_said = -1;
    // A camera's pictures held back this long before they show (sc_media_set_delay): lines a camera up with a mic
    // whose sound arrives late through other apps (a voice 0.4 s behind the mouth on the PC, 2026-11-25).
    double live_delay = 0;
    bool loop = false, clear_on_end = false, restart_on_show = true;
    float speed_setting = 1.0f;

    // what's decoded and waiting
    std::deque<std::pair<double, PicturePtr>> frames;
    std::deque<Chunk> audio;
    double audio_s = 0;
    // a phone's sound (live): playing once LIVE_SOUND_START_S waits; what was dropped, ran dry or had holes
    bool live_primed = false;
    double live_start_s = LIVE_SOUND_START_S;  // grows each time it runs dry (kept for the player's life)
    double live_frac = 0, live_fast_s = 0;     // between two samples while played fast; time caught up that way
    size_t live_fade_in = 0;                   // frames still to fade in (after a gap or dropped pieces)
    double live_last_read = 0;                 // when its sound was last asked for while shown (now_s())
    std::atomic<uint64_t> live_bad{0};         // pieces of its sound that wouldn't decode (the decoder's thread)
    uint64_t live_trimmed = 0, live_dry = 0, live_holes = 0, live_chunks = 0;
    double live_next = -1, live_report_at = 0, live_trimmed_s = 0;
    bool live_reported = false;
    // Before it first plays (share start, or shown again): what came in a rush then was sent before anyone listened
    // (4.16 s at once at an iPhone's share start, Hawthorn 2026-12-09); dropped to keep sound with the picture, but
    // said apart from pieces dropped for coming late in a burst while playing.
    bool live_played = false;
    uint64_t live_backlog = 0;
    double live_backlog_s = 0;
    // The longest time between two pieces arriving, and the least sound waiting when a read began, in each report:
    // whether running dry was the network (a long wait between pieces) or the cushion.
    double live_pushed_at = 0, live_push_gap_max = 0, live_wait_min = -1;
    double live_calm_since = 0;  // when it last ran dry (or first played): the wait shrinks after a calm while
    // Picture and sound on the stream's one clock: the time of the picture shown last and when it went up, so each read
    // of the sound can say how far behind its picture the sound plays (said in the report: lip sync, in ms).
    double live_pic_pts = -1, live_pic_at = 0;
    double live_sync_sum = 0, live_sync_max = 0;
    uint64_t live_sync_n = 0;
    // For sc_media_live_get (a phone's health line): kept from the start, never reset by the 10 s report.
    uint64_t health_came = 0, health_shown = 0, health_dry = 0;
    // Next-level item 15 (sc_media_cpu_seconds): CPU time of its reading thread, the threads that ended added up
    // and the running one's as last noted (on each picture or sound it gives).
    std::atomic<int64_t> cpu_done_ns{0}, cpu_now_ns{0};
    std::atomic<std::thread::id> runner{};
    double health_pic_at = 0, health_sound_at = 0;  // when a picture / sound last came (now_s())
    double health_window_at = 0, health_fps = 0;    // pictures counted over about a second
    uint64_t health_window_n = 0;
    double health_behind = 0;                       // the sound behind its picture, smoothed
    bool health_behind_said = false;

    // A file's sound had a gap (its decoder was held up, or it was asleep): what comes next starts exactly on the
    // clock. Within SYNC_S of it was good enough before, and the sound then stayed that far off its picture for good:
    // 90 ms late after Sapwood started again (Dew, 0.7 build 13).
    bool sound_gap = false;

    // the clock and the state (sources/media.py MediaSource, field for field)
    int state = SC_MEDIA_PLAYING;
    double base = 0;             // position when the clock last stopped or jumped
    bool running = false;        // the clock runs from `anchor`
    double anchor = 0;
    uint64_t generation = 0;     // bumped by a seek or restart: the decoder starts over
    double start_at = 0;
    bool finished = false;       // the file (not looping) is fully decoded: the timeline ends at finished_at
    double finished_at = 0;
    bool has_shown = false;
    double shown = 0;
    // The picture on screen now, for whoever shows it (Python's renderer, the engine's compositor): each remembers
    // the serial it last took, so a newcomer gets the picture at once and nobody takes one twice.
    PicturePtr on_screen;
    bool on_screen_blank = false;
    uint64_t screen_serial = 0;
    bool hidden = false, paused_by_hide = false;
    float speed = 1.0f;          // the speed the decoder and clock run at now
    bool blank = false;
    int width = 0, height = 0;
    int given_width = 0, given_height = 0;  // what the file or device gives, before it is fitted
    int hdr = 0;                 // tagged HDR: 1 PQ, 2 HLG (core/hdr_follow.py adds the HDR look)
    double duration = 0;         // 0 = unknown
    bool has_video = true;
    bool parked = false;         // asleep
    std::string status = "no file";
    bool faulted = false;
    bool replaying = false;
    uint64_t decoded = 0, passes = 0, picture_bytes = 0;

    std::atomic<float> shrink{1.0f};
    std::atomic<int> picture_format{0};              // sc_media_set_picture
    std::atomic<bool> grow{false};
    std::atomic<bool> hardware{false};             // sc_media_set_decode: decode on the graphics card when it can
    bool on_card = false;                          // the pictures now are decoded there
    std::atomic<double> engine_took{-1e9};         // when the engine last asked for a picture (media_due)
    std::atomic<double> python_took{-1e9};         // when Python last did (sc_media_video_frame)

    // A picture decoded on the engine's own device, kept there for the engine (Picture::card), when only the
    // engine is taking this file's pictures. Null: copy it to memory as before.
    PicturePtr card_picture(const AVFrame *f) const;
    // A camera's NV12 picture that shows smaller, whole, for the engine's card to shrink. Null: shrink it here.
    PicturePtr whole_picture(const AVFrame *f, int ow, int oh);
    std::atomic<int> max_w{MAX_W}, max_h{MAX_H};
    std::atomic<int> fault{0};
    // A camera's pictures with these edges left off (sc_media_set_crop: left, top, right, bottom), and what its
    // pictures look like before that (sc_media_set_look: a phone's own black bars, sources/android_screen.py).
    std::atomic<int> crop[4] = {};
    std::atomic<int> look_dark{0};  // 0: nobody looks
    std::atomic<bool> live_hold{false};  // sc_media_set_hold: a camera's pictures are decoded but don't show
    sc_media_look look = {};
    double looked_at = -1e9;
    // SprigCast's own camera reader (Windows, camera_reader.h): off for this player once it failed in a way of
    // its own, and what it last said when it didn't open the camera (said again only when that changes).
    bool own_off = false;
    std::string own_said;
    int reader = 0;  // what reads the camera now: 1 FFmpeg, 2 SprigCast's own (sc_media_info.reader)

    // threads: `thread` is the serial of the decoder thread that counts (0 = none). An older one that is still
    // finishing sees it isn't the one any more and ends by itself: nothing ever waits for it.
    uint64_t thread = 0, next_thread = 0;
    int alive = 0;
    std::condition_variable ended;

    // ---- the clock (lock held) ----
    double position() const { return running ? base + (now_s() - anchor) * speed : base; }
    void run_clock() {  // starts once the first picture or sound is decoded, so nothing at the start is lost
        if (state == SC_MEDIA_PLAYING && !running && (!frames.empty() || !audio.empty())) {
            running = true;
            anchor = now_s();
        }
    }
    void clear_queues() {
        frames.clear();
        audio.clear();
        audio_s = 0;
        live_primed = false;
        live_played = false;
        live_next = -1;
    }
    void jump(double seconds, int to) {
        ++generation;
        start_at = base = seconds;
        running = false;
        state = to;
        paused_by_hide = false;
        speed = clamp_speed(speed_setting);
        finished = false;
        clear_queues();
        has_shown = false;
        if (to == SC_MEDIA_STOPPED && has_video) blank = true;
        wake.notify_all();
    }
    void check_end() {
        if (state == SC_MEDIA_PLAYING && finished && position() >= finished_at && frames.empty() && audio.empty()) {
            base = finished_at;
            running = false;
            state = SC_MEDIA_ENDED;
            if (clear_on_end && has_video) blank = true;
        }
    }
    bool current(uint64_t gen, uint64_t mine) const { return thread == mine && generation == gen; }
    // Moves on to the picture due now on the file's clock (sources/media.py video_frame).
    void advance() {
        if (parked) return;  // asleep: nothing is due (the engine may still ask for a frame or two)
        if (blank) {
            blank = false;
            on_screen = nullptr;
            on_screen_blank = true;
            ++screen_serial;
            return;
        }
        if (live && live_delay > 0) {  // a held-back camera: the newest picture that has waited long enough
            const double due = now_s() - live_delay;
            size_t found = frames.size();
            for (size_t i = 0; i < frames.size() && frames[i].first <= due; ++i) found = i;
            if (found < frames.size()) {
                on_screen = frames[found].second;
                on_screen_blank = false;
                ++screen_serial;
                ++health_shown;
                has_shown = true;
                frames.erase(frames.begin(), frames.begin() + static_cast<std::ptrdiff_t>(found) + 1);
                wake.notify_all();
            }
            return;
        }
        if (live) {  // a camera: the newest picture, as soon as it's decoded
            if (!frames.empty()) {
                live_pic_pts = frames.back().first;
                live_pic_at = now_s();
                on_screen = frames.back().second;
                on_screen_blank = false;
                ++screen_serial;
                ++health_shown;
                has_shown = true;
                frames.clear();
                wake.notify_all();
            }
            return;
        }
        if (state != SC_MEDIA_PLAYING && has_shown) return;
        run_clock();
        const double now = position();
        while (frames.size() >= 2 && frames[1].first <= now) {
            frames.pop_front();
            wake.notify_all();
        }
        if (!frames.empty() && (frames[0].first <= now + 0.005 || !has_shown)) {
            const double at = frames[0].first;
            const bool fresh = !has_shown || at != shown;
            if (fresh) {
                on_screen = frames[0].second;
                on_screen_blank = false;
                ++screen_serial;
                has_shown = true;
                shown = at;
            }
            if (frames.size() == 1) {  // the last one decoded: hand it over and make room
                frames.pop_front();
                wake.notify_all();
            }
            if (fresh) return;
        }
        check_end();
    }

    // ---- controls (any thread) ----
    void start(bool ensure);
    void close();
    void control(int what, double value);

    // ---- the decoder thread ----
    void run(uint64_t serial);
    bool play_once(Held &held, uint64_t serial);
    bool decode(const std::string &file, uint64_t gen, uint64_t serial, double from, float at_speed, Held &held);
    void open(Held &held, const std::string &file);
    bool open_own(Held &held);
    bool decode_jpeg(Held &held, const sc::cam::Frame &got);
    void say_gives(const std::string &gives, int given_w, int given_h, double rate, const char *matrix,
                   const char *transfer, const char *range);
    bool rewind(Held &held);
    void probe(const std::string &file);
    void wait_for_change(uint64_t gen, uint64_t serial, double timeout);
    void note_cpu() {  // on the reading thread only: a camera reader's own thread isn't this one's to count
        if (runner.load() == std::this_thread::get_id()) cpu_now_ns.store(thread_cpu_ns());
    }
    bool push_frame(double t, PicturePtr picture, uint64_t gen, uint64_t serial);
    bool push_audio(double t, std::shared_ptr<std::vector<float>> samples, uint64_t gen, uint64_t serial);
    void check_fault();
};

void Core::start(bool ensure) {
    std::unique_lock<std::mutex> hold(lock);
    if (ensure && parked) return;  // wake starts one
    if (thread != 0 || faulted) return;
    const uint64_t serial = ++next_thread;
    thread = serial;
    ++alive;
    wake.notify_all();  // an old thread still waiting sees it isn't the one any more
    auto self = shared_from_this();
    // Named for what it reads: every player was "SprigCast media player", so a camera's decoding (16% of a core
    // on the PC, 2026-11-21) read as a clip playing when none was.
    const wchar_t *name = live ? L"SprigCast camera reader" : has_video ? L"SprigCast video player"
                                                                         : L"SprigCast sound file player";
    hold.unlock();
    try {
        std::thread([self, serial, name] {
            sc::name_thread(name);
            self->run(serial);
        }).detach();
    } catch (...) {
        std::lock_guard<std::mutex> again(lock);
        if (thread == serial) thread = 0;
        --alive;
        status = "can't play: no thread";
        throw;
    }
}

void Core::close() {
    std::unique_lock<std::mutex> hold(lock);
    parked = false;
    thread = 0;
    wake.notify_all();
    ended.wait_for(hold, std::chrono::seconds(2), [this] { return alive == 0; });
    clear_queues();
}

void Core::control(int what, double value) {
    bool begin = false;
    {
        std::lock_guard<std::mutex> hold(lock);
        switch (what) {
        case SC_MEDIA_PLAY:
            paused_by_hide = false;
            if (state == SC_MEDIA_ENDED || state == SC_MEDIA_STOPPED) {
                jump(0, SC_MEDIA_PLAYING);
            } else if (state == SC_MEDIA_PAUSED) {
                state = SC_MEDIA_PLAYING;
                wake.notify_all();
            }
            break;
        case SC_MEDIA_PAUSE:
            paused_by_hide = false;
            if (state == SC_MEDIA_PLAYING) {
                base = position();
                running = false;
                state = SC_MEDIA_PAUSED;
            }
            break;
        case SC_MEDIA_RESTART:
            jump(0, SC_MEDIA_PLAYING);
            break;
        case SC_MEDIA_STOP:
            jump(0, SC_MEDIA_STOPPED);
            break;
        case SC_MEDIA_SEEK: {
            const int to = state == SC_MEDIA_PAUSED ? SC_MEDIA_PAUSED : SC_MEDIA_PLAYING;
            const double limit = duration > 0 ? duration : value;
            const bool by_hide = paused_by_hide;
            jump(std::min(std::max(0.0, value), std::max(0.0, limit - 0.05)), to);
            paused_by_hide = by_hide;
            break;
        }
        case SC_MEDIA_SLEEP: {
            const double at = position();
            running = false;
            base = at;
            parked = true;
            ++generation;  // the decoder stops where it is
            clear_queues();
            has_shown = false;
            on_screen = nullptr;  // off air nothing is kept: the canvas has its last picture as a texture
            wake.notify_all();
            break;
        }
        case SC_MEDIA_WAKE: {
            const bool resume = paused_by_hide;  // its eye was off when it went to sleep: it plays when shown
            hidden = paused_by_hide = false;     // the renderer says again if its eye is off
            parked = false;
            begin = true;
            if (restart_on_show) {
                jump(0, SC_MEDIA_PLAYING);
            } else if (state == SC_MEDIA_ENDED) {
                if (clear_on_end || duration <= 0) {
                    blank = true;  // nothing, as when it ended
                    begin = false;
                } else {
                    jump(std::max(0.0, duration - 0.1), SC_MEDIA_PLAYING);  // its last picture, then ended again
                }
            } else {
                jump(duration > 0 ? std::fmod(base, duration) : base, resume ? SC_MEDIA_PLAYING : state);
            }
            break;
        }
        case SC_MEDIA_HIDE:
            if (!has_video || hidden) break;
            hidden = true;
            if (state == SC_MEDIA_PLAYING) {
                base = position();
                running = false;
                state = SC_MEDIA_PAUSED;
                paused_by_hide = true;
            }
            break;
        case SC_MEDIA_SHOW:
            if (!has_video || !hidden) break;
            hidden = false;
            if (restart_on_show) {
                jump(0, SC_MEDIA_PLAYING);
            } else if (paused_by_hide) {
                paused_by_hide = false;
                state = SC_MEDIA_PLAYING;
                wake.notify_all();
            }
            break;
        case SC_MEDIA_RESPEED:  // decode again from here: its sound is resampled for the new speed
            if (state == SC_MEDIA_PLAYING || state == SC_MEDIA_PAUSED) {
                const bool by_hide = paused_by_hide;
                jump(position(), state);
                paused_by_hide = by_hide;
            } else {
                speed = clamp_speed(speed_setting);
            }
            break;
        default:
            break;
        }
    }
    if (what == SC_MEDIA_START) start(value != 0);
    if (what == SC_MEDIA_CLOSE) close();
    if (begin) start(false);
}

// ---- the decoder thread ---------------------------------------------------------------------------------------

void Core::check_fault() {
    const int kind = fault.exchange(0);
    if (kind == 1) throw std::logic_error("deliberate fault");
#if defined(_MSC_VER)
    if (kind == 2) {
        volatile int *nowhere = nullptr;
        *nowhere = 1;  // an access violation: /EHa turns it into something catch (...) stops
    }
#else
    if (kind == 2) throw std::logic_error("deliberate fault");
#endif
}

void Core::run(uint64_t serial) {
    runner.store(std::this_thread::get_id());
    cpu_now_ns.store(0);
    Held held;
    try {
        for (;;) {
            uint64_t gen;
            {
                std::lock_guard<std::mutex> hold(lock);
                if (thread != serial) break;
                if (parked) {  // asleep: this thread is done, and wake starts another
                    thread = 0;
                    break;
                }
                gen = generation;
            }
            if (play_once(held, serial)) {
                // Played to the end (or waiting for play): let everything go, unless a control just asked for more.
                std::lock_guard<std::mutex> hold(lock);
                if (generation == gen && thread == serial) {
                    thread = 0;
                    break;
                }
            }
        }
        held.release();  // on this thread, after its last frame: nothing else ever touches them
    } catch (...) {
        // Crash gate: a fault in FFmpeg or in our own code ends this file, never the app. Nothing of FFmpeg's is
        // touched again (it may be what broke): the open file and decoders are left behind.
        held.abandon();
        sc::log_line(SC_LOG_ERROR, "media: the decoder faulted; this file is given up");
        std::lock_guard<std::mutex> hold(lock);
        faulted = true;
        status = "can't play: the decoder faulted";
        finished = true;
        finished_at = position();
        clear_queues();
    }
    cpu_done_ns.fetch_add(thread_cpu_ns());
    cpu_now_ns.store(0);
    std::lock_guard<std::mutex> hold(lock);
    if (thread == serial) thread = 0;
    replaying = false;
    --alive;
    ended.notify_all();
}

void Core::wait_for_change(uint64_t gen, uint64_t serial, double timeout) {
    std::unique_lock<std::mutex> hold(lock);
    auto changed = [&] { return thread != serial || generation != gen || parked; };
    if (timeout > 0) {
        wake.wait_for(hold, std::chrono::duration<double>(timeout), changed);
    } else {
        wake.wait(hold, changed);
    }
}

bool Core::play_once(Held &held, uint64_t serial) {
    std::string file;
    uint64_t gen;
    double from;
    float at_speed;
    {
        std::lock_guard<std::mutex> hold(lock);
        file = path;
        gen = generation;
        from = start_at;
        at_speed = speed;
        if (parked) return false;
        if (file.empty()) status = "no file";
    }
    if (file.empty()) {
        held.release();
        wait_for_change(gen, serial, 0);
        return false;
    }
    try {
        return decode(file, gen, serial, from, at_speed, held);
    } catch (const Error &e) {
        held.release();  // broken partway: open it fresh next time
        bool camera;
        {
            std::lock_guard<std::mutex> hold(lock);
            camera = live;
            if (camera) {
                status = (std::string(status == "ok" ? "camera disconnected, retrying: " : "camera not available, "
                                                                                          "retrying: ") + e.what())
                             .substr(0, 80);
            }
        }
        if (camera) {  // unplugged or busy: opened again in a moment, as Python's feed did
            sc::log_line(SC_LOG_INFO, std::string("media: a camera couldn't be read: ") + e.what());
            wait_for_change(gen, serial, 2.0);
            return false;
        }
        sc::log_line(SC_LOG_WARNING, "media: " + file + " could not be played: " + e.what());
        bool started;
        {
            std::lock_guard<std::mutex> hold(lock);
            started = status == "ok";
            status = (std::string("can't play: ") + e.what()).substr(0, 80);
            replaying = false;
            if (started && generation == gen) {  // it broke partway: end there, never start over by itself
                finished = true;
                finished_at = position();
            }
        }
        // Couldn't open it: try again in a bit (a file still copying, a drive waking up).
        wait_for_change(gen, serial, started ? 0 : 5.0);
        return false;
    }
}

void Core::probe(const std::string &file) {
    AVFormatContext *fmt = nullptr;
    int r = ff.avformat_open_input(&fmt, file.c_str(), nullptr, nullptr);
    if (r < 0) throw Error(av_text(r));
    r = ff.avformat_find_stream_info(fmt, nullptr);
    bool video = false;
    for (unsigned i = 0; r >= 0 && i < fmt->nb_streams; ++i) {
        const AVStream *s = fmt->streams[i];
        video = video || (s->codecpar->codec_type == AVMEDIA_TYPE_VIDEO &&
                          !(s->disposition & AV_DISPOSITION_ATTACHED_PIC));
    }
    const int64_t length = fmt->duration;
    ff.avformat_close_input(&fmt);
    if (r < 0) throw Error(av_text(r));
    std::lock_guard<std::mutex> hold(lock);
    has_video = video;
    if (length != AV_NOPTS_VALUE) duration = std::max(0.04, static_cast<double>(length) / 1e6);
}

// What a camera gives, on every open: size, format and rate, then its colors (whichever reader reads it).
void Core::say_gives(const std::string &gives, int given_w, int given_h, double rate, const char *matrix,
                     const char *transfer, const char *range) {
    // A card that mirrors its input (the PC's HD60 X fed 1440p lists nothing smaller) gives more than was asked:
    // the picture is shrunk to the size asked as it is read, said here so the line isn't read as "shown at 1440p".
    const double fit_k = grow.load() ? 1.0
                                     : std::min({1.0, static_cast<double>(max_w.load()) / std::max(1, given_w),
                                                 static_cast<double>(max_h.load()) / std::max(1, given_h)});
    const int shown_w = std::max(2, static_cast<int>(given_w * fit_k) / 2 * 2);
    const int shown_h = std::max(2, static_cast<int>(given_h * fit_k) / 2 * 2);
    // A Mac's AVFoundation says no rate (0) for a FaceTime camera that gives 30 a second: "at 0 fps" read as a
    // camera giving nothing (0.6 test build 3). Its rate is then said as not told.
    char rate_text[32];
    if (rate > 0) std::snprintf(rate_text, sizeof rate_text, "at %.4g fps", rate);
    else std::snprintf(rate_text, sizeof rate_text, "(rate not told)");
    char text[300];
    if (fit_k < 1.0)
        std::snprintf(text, sizeof text, "media: the camera gives %dx%d %s %s, shrunk to %dx%d as it is read",
                      given_w, given_h, gives.c_str(), rate_text, shown_w, shown_h);
    else
        std::snprintf(text, sizeof text, "media: the camera gives %dx%d %s %s", given_w, given_h, gives.c_str(),
                      rate_text);
    sc::log_line(SC_LOG_INFO, text);
    std::snprintf(text, sizeof text, "media: the camera's colors: matrix %s, transfer %s, range %s", matrix, transfer,
                  range);
    sc::log_line(SC_LOG_INFO, text);
}

void Core::open(Held &held, const std::string &file) {
    int r = 0;
    bool camera;
    std::string refused;  // a camera: the modes it refused and why
    std::string format;
    std::vector<std::pair<std::string, std::string>> choices;
    {
        std::lock_guard<std::mutex> hold(lock);
        camera = live;
        format = device_format;
        choices = device_choices;
    }
    if (camera) {  // each name and mode in turn, best first (sources/camera.py chooses them)
        const AVInputFormat *input = ff.av_find_input_format(format.c_str());
        if (!input) throw Error("this FFmpeg can't open " + format + " devices");
        r = AVERROR(ENODEV);
        // Said before the first try: a card with no signal can hold an open for a long time, and the log had
        // nothing at all about a camera whose open never came back (PC, 2026-11-21).
        bool first_try;
        {
            std::lock_guard<std::mutex> hold(lock);
            first_try = !opening_said;
            opening_said = true;
        }
        if (first_try)
            sc::log_line(SC_LOG_INFO, "media: opening a camera, " + std::to_string(choices.size()) + " modes to try");
        const bool guarded = format == "avfoundation";
        for (const auto &[name, options] : choices) {
            const std::string key = format + "\n" + name;
            if (guarded) {
                std::lock_guard<std::mutex> stuck(stuck_lock);
                const auto was = opening_cameras.find(key);
                if (was != opening_cameras.end() && now_s() - was->second > STUCK_OPEN_S) {
                    // Not another open: it would get stuck the same way. Tried again in 2 s, as an unplugged one.
                    throw Error(CAMERA_NOT_ANSWERING);
                }
                opening_cameras[key] = now_s();
            }
            AVDictionary *opts = nullptr;
            if (!options.empty()) ff.av_dict_parse_string(&opts, options.c_str(), "=", ":", 0);
            ff.av_dict_set(&opts, "rtbufsize", rtbuf_size(options).c_str(), 0);
            if (phone_stream.load() && !switched_off("SPRIGCAST_NO_PHONE_READ_LIMIT")) {
                ff.av_dict_set(&opts, "rw_timeout", PHONE_READ_LIMIT_US, AV_DICT_DONT_OVERWRITE);
                held.fmt = ff.avformat_alloc_context();
                if (held.fmt) {
                    held.fmt->interrupt_callback.callback = &Core::open_too_long;
                    held.fmt->interrupt_callback.opaque = this;
                    open_until.store(now_s() + PHONE_OPEN_S);
                }
            }
            r = ff.avformat_open_input(&held.fmt, name.c_str(), input, &opts);
            ff.av_dict_free(&opts);
            if (guarded) {
                std::lock_guard<std::mutex> stuck(stuck_lock);
                opening_cameras.erase(key);
            }
            if (r < 0 && refused.size() < 240)  // (the mode only: a device's name can hold its path)
                refused += (refused.empty() ? "" : "; ") + (options.empty() ? std::string("its own mode") : options) +
                           ": " + av_text(r);
            if (r >= 0) {
                sc::log_line(SC_LOG_INFO, "media: a camera opened with " + (options.empty() ? std::string("its own mode")
                                                                                            : options));
                // Its own mode after the ones asked were refused: say which and why (the PC's HD60 X with no signal
                // came up in its own, far bigger than asked, with nothing in the log about the modes it refused).
                if (!refused.empty()) sc::log_line(SC_LOG_INFO, "media: the camera refused " + refused);
                std::lock_guard<std::mutex> hold(lock);
                status = "ok";
                opening_said = false;
                refusal_said.clear();
                reader = 1;
                break;
            }
            held.fmt = nullptr;
        }
    } else {
        r = ff.avformat_open_input(&held.fmt, file.c_str(), nullptr, nullptr);
    }
    if (r < 0 && open_until.exchange(0.0) > 0.0 && r == AVERROR_EXIT) {
        held.fmt = nullptr;
        throw Error(PHONE_SENT_NOTHING);
    }
    if (r < 0) {
        held.fmt = nullptr;
        if (camera) {  // none opened: say which modes it refused and why, once (it is tried again every 2 s)
            const std::string refused_all = refused.empty() ? av_text(r) : refused;
            bool news;
            {
                std::lock_guard<std::mutex> hold(lock);
                news = refusal_said != refused_all;
                refusal_said = refused_all;
            }
            // (All of them were tried; the list below is cut short. It read as if only one size had been.)
            if (news)
                sc::log_line(SC_LOG_WARNING, "media: the camera opened in none of the " + std::to_string(choices.size()) +
                                                 " modes tried (every size it lists, then its own); the first said: " +
                                                 refused_all);
        }
        throw Error(av_text(r));
    }
    if (camera) sc::log_line(SC_LOG_INFO, "media: reading what the camera gives");
    r = ff.avformat_find_stream_info(held.fmt, nullptr);
    if (open_until.exchange(0.0) > 0.0 && r == AVERROR_EXIT) throw Error(PHONE_SENT_NOTHING);
    if (r < 0) throw Error(av_text(r));
    held.vi = held.ai = held.di = -1;
    for (unsigned i = 0; i < held.fmt->nb_streams; ++i) {
        AVStream *s = held.fmt->streams[i];
        const AVMediaType type = s->codecpar->codec_type;
        // A sound file's cover picture is not a video.
        if (type == AVMEDIA_TYPE_VIDEO && held.vi < 0 && !(s->disposition & AV_DISPOSITION_ATTACHED_PIC)) {
            held.vi = static_cast<int>(i);
        } else if (type == AVMEDIA_TYPE_AUDIO && held.ai < 0 && (!camera || live_sound(format))) {
            held.ai = static_cast<int>(i);
        } else if (type == AVMEDIA_TYPE_DATA && held.di < 0 && phone_stream.load() &&
                   s->codecpar->codec_tag == sc::TURN_NOTE_TAG) {
            held.di = static_cast<int>(i);  // the phone says which way it is turned (phone_turn.h)
        } else {
            s->discard = AVDISCARD_ALL;
        }
    }
    if (held.vi < 0 && held.ai < 0) throw Error("no picture or sound in the file");
    if (camera && held.vi >= 0) {  // what it gives, on every open: size, format and rate
        const AVStream *v = held.fmt->streams[held.vi];
        const AVCodec *codec = ff.avcodec_find_decoder(v->codecpar->codec_id);
        std::string gives = codec && codec->name ? codec->name : "an unknown format";
        if (v->codecpar->codec_id == AV_CODEC_ID_RAWVIDEO) {
            const int f = v->codecpar->format;
            gives = f == AV_PIX_FMT_NV12 ? "nv12" : f == AV_PIX_FMT_YUYV422 ? "yuyv422" : f == AV_PIX_FMT_UYVY422 ? "uyvy422"
                     : f == AV_PIX_FMT_YUV420P ? "yuv420p" : f == AV_PIX_FMT_BGR24 ? "bgr24" : f == AV_PIX_FMT_BGRA ? "bgra"
                     : f == AV_PIX_FMT_BGR0 ? "bgr0" : "raw format " + std::to_string(f);
        }
        const double rate = v->avg_frame_rate.den > 0 ? av_q2d(v->avg_frame_rate) : 0.0;
        // Its colors as the camera tags them: an HDR game through a capture card (PQ, BT.2020) and the same card in
        // SDR look alike in the log otherwise (the PC's HD60 X, 2026-11-30: "the game looked out of tone").
        const AVCodecParameters *cp = v->codecpar;
        const char *matrix = cp->color_space == AVCOL_SPC_BT709 ? "BT.709"
                             : cp->color_space == AVCOL_SPC_BT2020_NCL || cp->color_space == AVCOL_SPC_BT2020_CL ? "BT.2020"
                             : cp->color_space == AVCOL_SPC_BT470BG || cp->color_space == AVCOL_SPC_SMPTE170M ? "BT.601"
                                                                                                           : "untagged";
        const char *transfer = cp->color_trc == AVCOL_TRC_SMPTE2084      ? "PQ (HDR10)"
                               : cp->color_trc == AVCOL_TRC_ARIB_STD_B67 ? "HLG (HDR)"
                               : cp->color_trc == AVCOL_TRC_UNSPECIFIED  ? "untagged"
                                                                         : "SDR";
        const char *range = cp->color_range == AVCOL_RANGE_JPEG ? "full" : cp->color_range == AVCOL_RANGE_MPEG ? "TV" : "untagged";
        say_gives(gives, v->codecpar->width, v->codecpar->height, rate, matrix, transfer, range);
    }
    auto decoder = [&](int index, bool video) -> AVCodecContext * {
        const AVStream *s = held.fmt->streams[index];
        const AVCodec *codec = nullptr;
        // FFmpeg's own VP8 and VP9 decoders drop the see-through part of a WebM; libvpx keeps it. Only for a WebM
        // that has one (Matroska's AlphaMode): libvpx decodes on the CPU alone, and a plain VP9 clip (the in-app
        // MP4 to WebM converter's) cost the PC a dropped camera frame and half of YouTube's bitrate as it started
        // (2026-11-21). FFmpeg's own decoder can decode it on the graphics card.
        const AVDictionaryEntry *alpha = ff.av_dict_get(s->metadata, "alpha_mode", nullptr, 0);
        const bool see_through = video && alpha && alpha->value && std::strcmp(alpha->value, "0") != 0;
        if (see_through && s->codecpar->codec_id == AV_CODEC_ID_VP9) codec = ff.avcodec_find_decoder_by_name("libvpx-vp9");
        if (see_through && s->codecpar->codec_id == AV_CODEC_ID_VP8) codec = ff.avcodec_find_decoder_by_name("libvpx");
        if (!codec) codec = ff.avcodec_find_decoder(s->codecpar->codec_id);
        if (!codec) return nullptr;
        AVCodecContext *ctx = ff.avcodec_alloc_context3(codec);
        if (!ctx) throw std::bad_alloc();
        int e = ff.avcodec_parameters_to_context(ctx, s->codecpar);
        if (e >= 0) {
            ctx->pkt_timebase = s->time_base;
            if (video) {
                // A camera's MJPEG: one thread decodes 1080p60 in a few ms, and each more holds its own frames.
                ctx->thread_count = camera ? 1 : decode_threads(s->codecpar->width, s->codecpar->height);
                // A phone's screen (H.264 as it comes): each picture out as soon as it's in, not a few later.
                if (camera && s->codecpar->codec_id == AV_CODEC_ID_H264) ctx->flags |= AV_CODEC_FLAG_LOW_DELAY;
                if (see_through) {  // libvpx (a stinger's see-through clip): picture and alpha, all on the CPU
                    const int cores = static_cast<int>(std::thread::hardware_concurrency());
                    ctx->thread_count = std::max(ctx->thread_count, std::min(4, std::max(1, cores)));
                }
                ctx->thread_type = FF_THREAD_FRAME | FF_THREAD_SLICE;
                AVHWDeviceType type = AV_HWDEVICE_TYPE_NONE;
                // A live input asked to (a phone's H.264 or HEVC, sources/phone*.py) decodes on the card too: a
                // phone's screen in software cost a 2018 MacBook Pro most of a core. A camera's MJPEG stays on the CPU.
                const bool live_card = camera && (s->codecpar->codec_id == AV_CODEC_ID_H264 ||
                                                  s->codecpar->codec_id == AV_CODEC_ID_HEVC);
                AVBufferRef *device = hardware.load() && (!camera || live_card) ? hw_device_ref(type) : nullptr;
                AVPixelFormat hw_format = AV_PIX_FMT_NONE;
                for (int i = 0; device; ++i) {  // libvpx (see-through WebM) has none: it stays on the CPU
                    const AVCodecHWConfig *config = ff.avcodec_get_hw_config(codec, i);
                    if (!config) break;
                    if ((config->methods & AV_CODEC_HW_CONFIG_METHOD_HW_DEVICE_CTX) && config->device_type == type) {
                        hw_format = config->pix_fmt;
                        break;
                    }
                }
                if (hw_format != AV_PIX_FMT_NONE) {
                    ctx->hw_device_ctx = device;  // the decoder keeps this reference
                    ctx->opaque = reinterpret_cast<void *>(static_cast<intptr_t>(hw_format));
                    ctx->get_format = pick_format;
                    ctx->thread_count = 1;  // the card decodes; FFmpeg's frame threads would only add copies
                    // Pictures left on the card hold their surface until shown and taken: room for those
                    // decoded ahead, the one on screen and the one being taken.
                    ctx->extra_hw_frames = static_cast<int>(AHEAD_FRAMES) + 3;
                    held.hardware = true;
                } else if (device) {
                    ff.av_buffer_unref(&device);
                }
            } else {
                ctx->thread_count = 1;
            }
            e = ff.avcodec_open2(ctx, codec, nullptr);
        }
        if (e < 0) {
            ff.avcodec_free_context(&ctx);
            return nullptr;
        }
        return ctx;
    };
    if (held.vi >= 0) {
        held.vdec = decoder(held.vi, true);
        if (!held.vdec) throw Error("no decoder for this video");
    }
    if (held.ai >= 0) {
        held.adec = decoder(held.ai, false);
        if (!held.adec) {
            if (held.vi < 0) throw Error("no decoder for this sound");
            sc::log_line(SC_LOG_WARNING, "media: " + file + ": no decoder for its sound; it plays silent");
            held.fmt->streams[held.ai]->discard = AVDISCARD_ALL;
            held.ai = -1;
        }
    }
    if (!held.pkt) held.pkt = ff.av_packet_alloc();
    if (!held.frame) held.frame = ff.av_frame_alloc();
    if (!held.pkt || !held.frame) throw std::bad_alloc();
}

// A phone's own stream whose pictures don't say their colours (Android's encoder often leaves them out): read as an
// HD picture's (BT.709), as players read an untagged HD video, not as BT.601, which turned the phone's reds and
// greens a little off on the PC. SPRIGCAST_NO_PHONE_HD_COLOURS=1 reads them as BT.601 again. Asked at each open.
bool phone_hd_colours_wanted() { return !switched_off("SPRIGCAST_NO_PHONE_HD_COLOURS"); }

// An untagged picture this big is HD (either way round: a phone's tall screen too).
bool hd_size(int w, int h) { return std::max(w, h) >= 1280 || std::min(w, h) >= 720; }

#if defined(_WIN32) || defined(__linux__) || defined(__APPLE__)
// SPRIGCAST_CAMERA_READER=ffmpeg reads every camera through FFmpeg's input, as before SprigCast had its own (to
// compare the two on one PC). Asked at each open.
bool own_reader_wanted() {
#ifdef _WIN32
    char buffer[16] = {};
    const DWORD n = GetEnvironmentVariableA("SPRIGCAST_CAMERA_READER", buffer, sizeof buffer);
    if (n == 0 || n >= sizeof buffer) return true;
    std::string v(buffer);
#else
    const char *value = std::getenv("SPRIGCAST_CAMERA_READER");
    if (!value) return true;
    std::string v(value);
#endif
    for (char &c : v) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    return v != "ffmpeg";
}

// A camera through SprigCast's own reader (Windows, camera_reader.h): the modes asked in turn, best first, until one
// asks for something only FFmpeg reads (MJPEG, H.264). False: FFmpeg opens it, trying every mode as before.
bool Core::open_own(Held &held) {
    std::string format;
    std::vector<std::pair<std::string, std::string>> choices;
    double gap;
    {
        std::lock_guard<std::mutex> hold(lock);
        if (own_off) return false;
        format = device_format;
        choices = device_choices;
        gap = live_gap;
    }
    // Windows: DirectShow; Linux: V4L2 (PyAV's FFmpeg there has no V4L2 input, so it is the only reader); a Mac:
    // AVFoundation (camera_reader_mac.mm).
    if ((format != "dshow" && format != "v4l2" && format != "avfoundation") || !own_reader_wanted() || choices.empty() ||
        !sc::cam::reader_takes(choices.front().first, choices.front().second))
        return false;
    bool first_try;
    {
        std::lock_guard<std::mutex> hold(lock);
        first_try = !opening_said;
        opening_said = true;
    }
    if (first_try)
        sc::log_line(SC_LOG_INFO, "media: opening a camera, " + std::to_string(choices.size()) + " modes to try");
    std::string refused;  // (the mode only: a device's name can hold its path)
    std::string missing;  // a name no camera has: its other modes aren't looked for
    for (const auto &[name, options] : choices) {
        if (!sc::cam::reader_takes(name, options)) break;
        if (name == missing) continue;
        sc::cam::Outcome outcome = sc::cam::Outcome::broken;
        std::string why;
        std::unique_ptr<sc::cam::Reader> got = sc::cam::open_reader(name, options, gap, outcome, why);
        if (got) {
            const std::string mode = options.empty() ? std::string("its own mode") : options;
            sc::log_line(SC_LOG_INFO, "media: a camera opened with " + mode + " (SprigCast's own reader: its pictures "
                                      "go into memory kept for them, not new memory each time)");
            if (!refused.empty()) sc::log_line(SC_LOG_INFO, "media: the camera refused " + refused);
            const sc::cam::Colors &c = got->colors;
            say_gives(got->format, got->width, got->height, got->fps,
                      c.matrix == 709 ? "BT.709" : c.matrix == 2020 ? "BT.2020" : c.matrix == 601 ? "BT.601" : "untagged",
                      c.transfer == 2 ? "PQ (HDR10)" : c.transfer == 3 ? "HLG (HDR)" : c.transfer == 1 ? "SDR" : "untagged",
                      c.range == 1 ? "full" : c.range == 2 ? "TV" : "untagged");
            held.own = std::move(got);
            if (!held.frame) held.frame = ff.av_frame_alloc();
            if (!held.frame) throw std::bad_alloc();
            std::lock_guard<std::mutex> hold(lock);
            status = "ok";
            opening_said = false;
            refusal_said.clear();
            own_said.clear();
            reader = 2;
            return true;
        }
        if (refused.size() < 240)
            refused += (refused.empty() ? "" : "; ") + (options.empty() ? std::string("its own mode") : options) + ": " + why;
        if (outcome == sc::cam::Outcome::refused && why == "not found") missing = name;
        // A Mac camera whose start never came back: FFmpeg's open would hang the same way. Tried again in 2 s, as an
        // unplugged one (the stuck start is let go by itself).
        if (outcome == sc::cam::Outcome::busy && why == "the camera isn't answering") throw Error(CAMERA_NOT_ANSWERING);
        if (outcome == sc::cam::Outcome::broken) {
            sc::log_line(SC_LOG_WARNING, "media: SprigCast's own camera reader failed (" + why +
                                             "); FFmpeg reads this camera from now on");
            std::lock_guard<std::mutex> hold(lock);
            own_off = true;
            return false;
        }
        if (outcome != sc::cam::Outcome::refused) break;  // busy, or FFmpeg's from here: FFmpeg tries them all
    }
    bool news;
    {
        std::lock_guard<std::mutex> hold(lock);
        news = own_said != refused;
        own_said = refused;
    }
    if (news && !refused.empty())
        sc::log_line(SC_LOG_INFO, "media: SprigCast's own reader didn't open the camera (" + refused +
                                      "); FFmpeg's input tries every mode");
    return false;
}
#endif  // _WIN32 || __linux__ || __APPLE__

// One JPEG picture from SprigCast's own reader (a Linux webcam's MJPEG) into held.frame, with FFmpeg's MJPEG decoder
// (held.vdec, made at the first). False: a broken picture, left out.
bool Core::decode_jpeg(Held &held, const sc::cam::Frame &got) {
    if (!held.vdec) {
        const AVCodec *codec = ff.avcodec_find_decoder(AV_CODEC_ID_MJPEG);
        if (!codec) throw Error("this FFmpeg has no MJPEG decoder");
        held.vdec = ff.avcodec_alloc_context3(codec);
        if (!held.vdec) throw std::bad_alloc();
        held.vdec->thread_count = 1;  // one picture at a time, as Python's reader decoded them
        if (ff.avcodec_open2(held.vdec, codec, nullptr) < 0) throw Error("the MJPEG decoder wouldn't open");
    }
    if (!held.pkt) held.pkt = ff.av_packet_alloc();
    if (!held.pkt) throw std::bad_alloc();
    held.pkt->data = const_cast<uint8_t *>(got.data);  // not counted: the decoder copies what it keeps
    held.pkt->size = static_cast<int>(got.size);
    const int sent = ff.avcodec_send_packet(held.vdec, held.pkt);
    held.pkt->data = nullptr;
    held.pkt->size = 0;
    if (sent < 0) return false;
    return ff.avcodec_receive_frame(held.vdec, held.frame) >= 0;
}

// Back to the start of an open file for the next pass of a loop, with its decoders reset. False if the file
// can't seek (then it's opened again). Opening the file on every pass started FFmpeg's threads again each time.
bool Core::rewind(Held &held) {
    if (ff.av_seek_frame(held.fmt, -1, 0, AVSEEK_FLAG_BACKWARD) < 0) return false;
    if (held.vdec) ff.avcodec_flush_buffers(held.vdec);
    if (held.adec) ff.avcodec_flush_buffers(held.adec);
    return true;
}

PicturePtr card_to_memory(const Picture &on_card);

bool Core::push_frame(double t, PicturePtr picture, uint64_t gen, uint64_t serial) {
    note_cpu();
    std::unique_lock<std::mutex> hold(lock);
    if (live && live_hold.load()) return current(gen, serial);  // held: the picture on screen stays
    if (live && live_delay > 0) {  // held back: kept, by when it came, until it is due (advance)
        if (picture->card) {  // the decoder's own textures are few: a held picture waits in memory
            hold.unlock();
            PicturePtr copy = card_to_memory(*picture);
            hold.lock();
            if (!copy) return current(gen, serial);
            picture = std::move(copy);
        }
        t = now_s();
        while (frames.size() >= MAX_HELD_FRAMES) frames.pop_front();
        if (sc::small_memory()) {  // a small PC: at most SMALL_HELD_BYTES held back (the oldest go first)
            size_t held = picture->data.size();
            for (const auto &f : frames) held += f.second->data.size();
            while (!frames.empty() && held > SMALL_HELD_BYTES) {
                held -= frames.front().second->data.size();
                frames.pop_front();
            }
        }
    } else if (live) {  // a camera never waits for the screen: an older picture nobody took is dropped
        while (frames.size() >= 2) frames.pop_front();
    } else {
        const size_t ahead = sc::small_memory() ? AHEAD_FRAMES - 1 : AHEAD_FRAMES;  // a small PC: one less
        wake.wait(hold, [&] { return !current(gen, serial) || frames.size() < ahead; });
    }
    if (!current(gen, serial)) return false;
    picture_bytes = std::max<uint64_t>(picture_bytes, picture->data.size());
    frames.emplace_back(t, std::move(picture));
    if (live) {
        const double at = now_s();
        ++health_came;
        health_pic_at = at;
        if (health_window_at <= 0 || at - health_window_at > 3.0) {  // first, or after a pause: start counting again
            health_window_at = at;
            health_window_n = 0;
        }
        ++health_window_n;
        if (at - health_window_at >= 1.0) {
            health_fps = static_cast<double>(health_window_n - 1) / (at - health_window_at);
            health_window_at = at;
            health_window_n = 1;
        }
    }
    return true;
}

bool Core::push_audio(double t, std::shared_ptr<std::vector<float>> samples, uint64_t gen, uint64_t serial) {
    note_cpu();
    std::unique_lock<std::mutex> hold(lock);
    if (live) {  // a phone's stream: never waits (its pictures would stop); the oldest sound goes instead
        if (!current(gen, serial)) return false;
        const double span = static_cast<double>(samples->size() / 2) / RATE;
        if (live_next >= 0 && std::abs(t - live_next) > LIVE_SOUND_GAP_S) ++live_holes;
        live_next = t + span;
        health_sound_at = now_s();
        if (now_s() - live_last_read > LIVE_SOUND_UNHEARD_S) {
            // nobody plays it (its leaf isn't shown): nothing kept, nothing counted as late; it starts fresh when
            // shown (Dew 2026-12-09: "470 pieces, 470 dropped for being late" every 10 s while hidden)
            audio.clear();
            audio_s = 0;
            live_primed = false;
            live_played = false;
            live_pushed_at = 0;
            return true;
        }
        ++live_chunks;
        {
            const double at = now_s();
            if (live_pushed_at > 0) live_push_gap_max = std::max(live_push_gap_max, at - live_pushed_at);
            live_pushed_at = at;
        }
        audio_s += span;
        audio.push_back(Chunk{t, std::move(samples), 0});
        while (audio.size() > 1 && audio_s > live_start_s + LIVE_SOUND_MAX_S) {
            const double gone = static_cast<double>(audio.front().frames()) / RATE;
            audio_s -= gone;
            if (live_played) {
                live_trimmed_s += gone;
                ++live_trimmed;
            } else {
                live_backlog_s += gone;
                ++live_backlog;
            }
            if (live_primed) live_fade_in = LIVE_SOUND_FADE;  // what plays next doesn't follow what played
            audio.pop_front();
        }
        const double now = now_s();
        if (live_report_at == 0) live_report_at = now + LIVE_SOUND_REPORT_S;
        if (now < live_report_at) return true;
        live_report_at = now + LIVE_SOUND_REPORT_S;
        const uint64_t bad_pieces = live_bad.exchange(0);
        const bool any = live_trimmed || live_dry || live_holes || bad_pieces;
        char sync[96] = "";
        if (live_sync_n)
            std::snprintf(sync, sizeof sync, "; the sound plays about %.0f ms behind its picture (at most %.0f ms)",
                          1000.0 * live_sync_sum / static_cast<double>(live_sync_n), 1000.0 * live_sync_max);
        live_sync_sum = live_sync_max = 0;
        live_sync_n = 0;
        if (!any && live_reported) {
            live_chunks = live_backlog = 0;
            live_backlog_s = live_push_gap_max = 0;
            live_wait_min = -1;
            return true;
        }
        char text[700];
        std::snprintf(text, sizeof text,
                      "media: a phone's sound over %.0f s: %llu pieces, %llu dropped for being late (%.2f s), "
                      "%llu sent before it was played dropped (%.2f s), "
                      "ran dry %llu times, %llu holes in its times, %llu that wouldn't decode, %.0f ms caught up by playing 1%% fast; %.0f ms waiting "
                      "(plays once %.0f ms waits; least waiting %.0f ms; longest between pieces %.0f ms)%s",
                      LIVE_SOUND_REPORT_S, static_cast<unsigned long long>(live_chunks),
                      static_cast<unsigned long long>(live_trimmed), live_trimmed_s,
                      static_cast<unsigned long long>(live_backlog), live_backlog_s,
                      static_cast<unsigned long long>(live_dry), static_cast<unsigned long long>(live_holes),
                      static_cast<unsigned long long>(bad_pieces), live_fast_s * 1000.0, audio_s * 1000.0, live_start_s * 1000.0,
                      std::max(0.0, live_wait_min) * 1000.0, live_push_gap_max * 1000.0, sync);
        live_reported = true;
        live_chunks = live_trimmed = live_dry = live_holes = live_backlog = 0;
        live_trimmed_s = live_fast_s = live_backlog_s = live_push_gap_max = 0;
        live_wait_min = -1;
        hold.unlock();
        sc::log_line(any ? SC_LOG_WARNING : SC_LOG_INFO, text);
        return true;
    }
    wake.wait(hold, [&] {
        return !current(gen, serial) || audio_s < AHEAD_AUDIO_S || (has_video && frames.size() < 2);
    });
    if (!current(gen, serial)) return false;
    audio_s += static_cast<double>(samples->size() / 2) / RATE;
    audio.push_back(Chunk{t, std::move(samples), 0});
    return true;
}

// The video's size shrunk (never grown) to fit inside the limit, kept even (render/stinger.py fit_size).
void fit_size(int w, int h, int max_w, int max_h, bool grow, int &out_w, int &out_h) {
    if (grow) {  // fitted to the box whichever way (store/instant_replay.py fit_into)
        const double k = std::min(static_cast<double>(max_w) / std::max(1, w),
                                  static_cast<double>(max_h) / std::max(1, h));
        out_w = std::max(2, static_cast<int>(std::lround(w * k / 2)) * 2);
        out_h = std::max(2, static_cast<int>(std::lround(h * k / 2)) * 2);
        return;
    }
    const double scale = std::min({1.0, static_cast<double>(max_w) / std::max(1, w),
                                   static_cast<double>(max_h) / std::max(1, h)});
    out_w = std::max(2, static_cast<int>(w * scale) / 2 * 2);
    out_h = std::max(2, static_cast<int>(h * scale) / 2 * 2);
}

// The picture size for a video shown at `shrink` of its size (1, 1/2 or 1/4), even on both sides.
void shrunk(int w, int h, float shrink, int &out_w, int &out_h) {
    out_w = w;
    out_h = h;
    if (shrink >= 1.0f) return;
    out_w = std::max(2, static_cast<int>(std::ceil(w * static_cast<double>(shrink) / 2)) * 2);
    out_h = std::max(2, static_cast<int>(std::ceil(h * static_cast<double>(shrink) / 2)) * 2);
}

void copy_rows(uint8_t *to, int to_stride, const uint8_t *from, int from_stride, int bytes, int rows) {
    for (int y = 0; y < rows; ++y) std::memcpy(to + static_cast<size_t>(y) * to_stride, from + y * from_stride, bytes);
}

// Scales or converts a decoded frame into held.planes (padded rows: the scaler may write past a row's end).
void scale(Held &held, const AVFrame *f, int ow, int oh, AVPixelFormat to, bool smaller, int strides[4]) {
    const int flags = smaller ? SWS_AREA : SWS_BILINEAR;
    const int key[7] = {f->width, f->height, f->format, ow, oh, to, flags};
    if (!held.sws || std::memcmp(key, held.sws_key, sizeof key) != 0) {
        if (held.sws) ff.sws_freeContext(held.sws);
        held.sws = ff.sws_getContext(f->width, f->height, static_cast<AVPixelFormat>(f->format), ow, oh, to, flags,
                                     nullptr, nullptr, nullptr);
        if (!held.sws) throw Error("its pictures can't be converted");
        std::memcpy(held.sws_key, key, sizeof key);
    }
    const bool rgba = to == AV_PIX_FMT_RGBA || to == AV_PIX_FMT_BGRA;
    const int planes = rgba ? 1 : (to == AV_PIX_FMT_YUVA420P ? 4 : 3);
    uint8_t *data[4] = {nullptr, nullptr, nullptr, nullptr};
    for (int i = 0; i < 4; ++i) strides[i] = 0;
    for (int i = 0; i < planes; ++i) {
        const bool chroma = !rgba && (i == 1 || i == 2);
        const int w = rgba ? ow * 4 : (chroma ? ow / 2 : ow);
        const int rows = chroma ? oh / 2 : oh;
        strides[i] = (w + 63) / 64 * 64;
        held.planes[i].resize(static_cast<size_t>(strides[i]) * rows + 64);
        data[i] = held.planes[i].data();
    }
    if (ff.sws_scale(held.sws, f->data, f->linesize, 0, f->height, data, strides) <= 0) {
        throw Error("its pictures can't be converted");
    }
}

// The picture to show for a decoded frame, ow x oh (even). 4:2:0 video stays as it is, packed into one
// 1-channel picture for the card to convert (sources/media.py pack_i420): Y rows, then rows of U | V side by
// side, then the alpha rows. Anything else becomes RGBA.
// as: 1 RGBA, 2 BGRA whatever the file holds (straight alpha), for whoever can't draw planar pictures; 0 as the
// file has them.
// How the compositor reads a picture's colours: untagged video is BT.601 TV range, as FFmpeg's own conversion.
void colours_of(const AVFrame *f, Picture &pic) {
    switch (f->colorspace) {
    case AVCOL_SPC_BT709: pic.matrix = 709; break;
    case AVCOL_SPC_BT2020_NCL:
    case AVCOL_SPC_BT2020_CL: pic.matrix = 2020; break;
    default: pic.matrix = 601; break;
    }
    pic.full = f->color_range == AVCOL_RANGE_JPEG || f->format == AV_PIX_FMT_YUVJ420P ||
               f->format == AV_PIX_FMT_YUVJ422P || f->format == AV_PIX_FMT_YUVJ444P;
}

PicturePtr Core::card_picture(const AVFrame *f) const {
#ifdef _WIN32
    constexpr double TAKER_S = 1.0;  // a taker that asked this recently is still taking
    if (f->format != AV_PIX_FMT_D3D11 || !f->hw_frames_ctx || card_refused.load()) return nullptr;
    const double now = now_s();
    if (now - engine_took.load() > TAKER_S || now - python_took.load() < TAKER_S) return nullptr;
    if (f->width < 2 || f->height < 2 || f->width % 2 || f->height % 2) return nullptr;
    auto *texture = reinterpret_cast<ID3D11Texture2D *>(f->data[0]);
    if (!texture) return nullptr;
    ID3D11Device *on = nullptr;
    texture->GetDevice(&on);
    if (on) on->Release();
    if (!on || on != card_now.load()) return nullptr;  // decoded on a device the engine no longer has
    AVFrame *held_frame = ff.av_frame_clone(f);
    if (!held_frame) return nullptr;
    auto pic = new_picture();
    pic->card = std::shared_ptr<AVFrame>(held_frame, [](AVFrame *g) { ff.av_frame_free(&g); });
    pic->format = SC_FMT_NV12;
    pic->width = pic->stride = f->width;
    pic->height = f->height;
    colours_of(f, *pic);
    return pic;
#else
    (void)f;
    return nullptr;
#endif
}

// Shrinking a 1440p card's pictures to 1080p here took most of its reading thread's time (Dew, the owner's PC); the
// card does it in passing. Only while the engine is the only one taking them, as card_picture.
PicturePtr Core::whole_picture(const AVFrame *f, int ow, int oh) {
    constexpr double TAKER_S = 1.0;
    const int w = f->width, h = f->height;
    if (!card_shrinks.load() || f->format != AV_PIX_FMT_NV12 || (w == ow && h == oh) || w < ow || h < oh ||
        w > 2 * ow || h > 2 * oh || (w | h | ow | oh) % 2)
        return nullptr;
    const double now = now_s();
    if (now - engine_took.load() > TAKER_S || now - python_took.load() < TAKER_S) return nullptr;
    {
        std::lock_guard<std::mutex> hold(lock);
        if (live_delay > 0) return nullptr;  // held back: many wait in memory, so they wait small
    }
    auto pic = new_picture();
    pic->format = SC_FMT_NV12;
    pic->width = pic->stride = w;
    pic->height = h + h / 2;
    pic->fit_w = ow;
    pic->fit_h = oh;
    size_data(*pic, static_cast<size_t>(w) * pic->height);
    copy_rows(pic->data.data(), w, f->data[0], f->linesize[0], w, h);
    copy_rows(pic->data.data() + static_cast<size_t>(w) * h, w, f->data[1], f->linesize[1], w, h / 2);
    colours_of(f, *pic);
    return pic;
}

// A picture left on the card, copied to memory in the I420 layout make_picture gives NV12 (for Python's reads).
// Null if the card won't give it.
PicturePtr card_to_memory(const Picture &on_card) {
    AVFrame *cpu = ff.av_frame_alloc();
    if (!cpu) return nullptr;
    std::shared_ptr<AVFrame> hold_cpu(cpu, [](AVFrame *g) { ff.av_frame_free(&g); });
    if (ff.av_hwframe_transfer_data(cpu, on_card.card.get(), 0) < 0 || cpu->format != AV_PIX_FMT_NV12) return nullptr;
    const int w = on_card.width, h = on_card.height, cw = w / 2, ch = h / 2;
    auto pic = new_picture();
    pic->format = SC_FMT_I420;
    pic->width = pic->stride = w;
    pic->height = h + ch;
    pic->matrix = on_card.matrix;
    pic->full = on_card.full;
    pic->turn = on_card.turn;
    size_data(*pic, static_cast<size_t>(w) * pic->height);
    uint8_t *y = pic->data.data();
    uint8_t *uv = y + static_cast<size_t>(w) * h;
    copy_rows(y, w, cpu->data[0], cpu->linesize[0], w, h);
    for (int row = 0; row < ch; ++row) {
        uint8_t *to_row = uv + static_cast<size_t>(row) * w;
        sc::split_uv(cpu->data[1] + row * cpu->linesize[1], to_row, to_row + cw, cw);
    }
    return pic;
}

// Left to right, in place: a mirrored camera (RGBA or BGRA pixels, or packed I420 planes).
void mirror_rows(Picture &pic) {
    uint8_t *data = pic.data.data();
    if (pic.format != SC_FMT_I420 && pic.format != SC_FMT_I420A) {
        for (int y = 0; y < pic.height; ++y) sc::flip_pixels(data + static_cast<size_t>(y) * pic.stride, pic.width);
        return;
    }
    const int w = pic.width, cw = w / 2;
    const int h = pic.format == SC_FMT_I420A ? pic.height * 2 / 5 : pic.height * 2 / 3;  // height = h + h/2 (+ h)
    for (int y = 0; y < h; ++y) sc::flip_bytes(data + static_cast<size_t>(y) * w, w);
    for (int y = h; y < h + h / 2; ++y) {
        sc::flip_bytes(data + static_cast<size_t>(y) * w, cw);
        sc::flip_bytes(data + static_cast<size_t>(y) * w + cw, cw);
    }
    for (int y = h + h / 2; y < pic.height; ++y) sc::flip_bytes(data + static_cast<size_t>(y) * w, w);
}

PicturePtr make_picture(Held &held, const AVFrame *f, int ow, int oh, bool smaller, int as, bool camera = false,
                        bool mirrored = false) {
    auto pic = new_picture();
    int kind = 0;
    AVPixelFormat to = AV_PIX_FMT_RGBA;
    switch (f->format) {
    case AV_PIX_FMT_YUV420P: kind = 1; to = AV_PIX_FMT_YUV420P; break;
    case AV_PIX_FMT_YUVJ420P: kind = 1; to = AV_PIX_FMT_YUVJ420P; break;
    case AV_PIX_FMT_NV12: kind = 1; to = AV_PIX_FMT_YUV420P; break;
    case AV_PIX_FMT_YUVA420P: kind = 2; to = AV_PIX_FMT_YUVA420P; break;
    default: break;
    }
    // A camera's 4:2:2 (MJPEG's yuvj422p, raw YUY2) goes to the card as 4:2:0 planes, as Python's feed sent it:
    // half the bytes of RGBA, and the card makes the colour.
    if (camera && !kind) {
        switch (f->format) {
        case AV_PIX_FMT_YUVJ422P: case AV_PIX_FMT_YUVJ444P: kind = 1; to = AV_PIX_FMT_YUVJ420P; break;
        case AV_PIX_FMT_YUV422P: case AV_PIX_FMT_YUYV422: case AV_PIX_FMT_UYVY422: case AV_PIX_FMT_YUV444P:
            kind = 1;
            to = AV_PIX_FMT_YUV420P;
            break;
        default: break;
        }
    }
    if (as) kind = 0;
    if (kind && (ow % 2 || oh % 2)) kind = 0;  // 4:2:0 needs even sizes
    const bool direct = f->format == AV_PIX_FMT_YUV420P || f->format == AV_PIX_FMT_YUVJ420P ||
                        f->format == AV_PIX_FMT_NV12 || f->format == AV_PIX_FMT_YUVA420P;
    if (!kind) {
        int strides[4];
        scale(held, f, ow, oh, as == 2 ? AV_PIX_FMT_BGRA : AV_PIX_FMT_RGBA, smaller, strides);
        pic->format = as == 2 ? SC_FMT_BGRA : SC_FMT_RGBA;
        pic->width = ow;
        pic->height = oh;
        pic->stride = ow * 4;
        size_data(*pic, static_cast<size_t>(ow) * 4 * oh);
        copy_rows(pic->data.data(), ow * 4, held.planes[0].data(), strides[0], ow * 4, oh);
        if (mirrored) mirror_rows(*pic);
        return pic;
    }
    const int cw = ow / 2, ch = oh / 2;
    pic->format = kind == 2 ? SC_FMT_I420A : SC_FMT_I420;
    pic->width = pic->stride = ow;
    pic->height = oh + ch + (kind == 2 ? oh : 0);
    size_data(*pic, static_cast<size_t>(ow) * pic->height);
    uint8_t *y = pic->data.data();
    uint8_t *uv = y + static_cast<size_t>(ow) * oh;
    uint8_t *a = uv + static_cast<size_t>(ow) * ch;
    if (f->width == ow && f->height == oh && direct) {
        copy_rows(y, ow, f->data[0], f->linesize[0], ow, oh);
        if (f->format == AV_PIX_FMT_NV12) {  // U and V share one plane, UVUV...
            for (int row = 0; row < ch; ++row) {
                uint8_t *to_row = uv + static_cast<size_t>(row) * ow;
                sc::split_uv(f->data[1] + row * f->linesize[1], to_row, to_row + cw, cw);
            }
        } else {
            copy_rows(uv, ow, f->data[1], f->linesize[1], cw, ch);
            copy_rows(uv + cw, ow, f->data[2], f->linesize[2], cw, ch);
        }
        if (kind == 2) copy_rows(a, ow, f->data[3], f->linesize[3], ow, oh);
    } else {
        int strides[4];
        scale(held, f, ow, oh, to, smaller, strides);
        copy_rows(y, ow, held.planes[0].data(), strides[0], ow, oh);
        copy_rows(uv, ow, held.planes[1].data(), strides[1], cw, ch);
        copy_rows(uv + cw, ow, held.planes[2].data(), strides[2], cw, ch);
        if (kind == 2) copy_rows(a, ow, held.planes[3].data(), strides[3], ow, oh);
    }
    colours_of(f, *pic);
    if (mirrored) mirror_rows(*pic);
    return pic;
}

// A picture kept whole for the card (Core::whole_picture), shrunk here after all: Python asked for it.
PicturePtr whole_to_fitted(const Picture &whole) {
    AVFrame *f = ff.av_frame_alloc();
    if (!f) return nullptr;
    std::shared_ptr<AVFrame> hold_f(f, [](AVFrame *g) { ff.av_frame_free(&g); });
    f->format = AV_PIX_FMT_NV12;
    f->width = whole.width;
    f->height = whole.height * 2 / 3;
    f->data[0] = const_cast<uint8_t *>(whole.data.data());  // (only read)
    f->data[1] = f->data[0] + static_cast<size_t>(whole.stride) * f->height;
    f->linesize[0] = f->linesize[1] = whole.stride;
    Held scaler;
    PicturePtr made = make_picture(scaler, f, whole.fit_w, whole.fit_h, true, 0, true);
    scaler.release();
    auto &pic = const_cast<Picture &>(*made);  // made just now: nobody else holds it yet
    pic.matrix = whole.matrix;
    pic.full = whole.full;
    pic.turn = whole.turn;
    return made;
}

// A decoded sound frame as stereo floats at the resampler's rate.
std::shared_ptr<std::vector<float>> resample(Resampler &rs, const AVFrame *f) {
    const int channels = f->ch_layout.nb_channels;
    if (channels <= 0 || f->sample_rate <= 0 || f->nb_samples <= 0) return nullptr;
    if (!rs.ctx || rs.rate != f->sample_rate || rs.format != f->format || rs.channels != channels) {
        if (rs.ctx) ff.swr_free(&rs.ctx);
        AVChannelLayout stereo, in = f->ch_layout;
        ff.av_channel_layout_default(&stereo, 2);
        if (in.order == AV_CHANNEL_ORDER_UNSPEC) ff.av_channel_layout_default(&in, channels);
        int r = ff.swr_alloc_set_opts2(&rs.ctx, &stereo, AV_SAMPLE_FMT_FLT, rs.out_rate, &in,
                                       static_cast<AVSampleFormat>(f->format), f->sample_rate, 0, nullptr);
        if (r >= 0) r = ff.swr_init(rs.ctx);
        if (r < 0) {
            if (rs.ctx) ff.swr_free(&rs.ctx);
            throw Error("its sound can't be converted (" + av_text(r) + ")");
        }
        rs.rate = f->sample_rate;
        rs.format = f->format;
        rs.channels = channels;
    }
    const int room = std::max(0, ff.swr_get_out_samples(rs.ctx, f->nb_samples));
    auto out = std::make_shared<std::vector<float>>(static_cast<size_t>(room) * 2);
    if (!room) return nullptr;
    uint8_t *to[1] = {reinterpret_cast<uint8_t *>(out->data())};
    const int got = ff.swr_convert(rs.ctx, to, room, const_cast<const uint8_t *const *>(f->extended_data),
                                   f->nb_samples);
    if (got <= 0) return nullptr;
    out->resize(static_cast<size_t>(got) * 2);
    return out;
}

// How long a camera's picture is black from each side (luma under `dark` on every 8th row or column), and its
// brightest sample: what sources/android_screen.py's black_edges and boxed read from a picture, read here so no
// picture goes through Python for it.
void look_at(const AVFrame *f, int dark, sc_media_look &out) {
    const int w = f->width, h = f->height;
    out.width = w;
    out.height = h;
    out.left = out.top = out.right = out.bottom = out.brightest = 0;
    if (w < 16 || h < 16 || !f->data[0]) return;
    std::vector<uint8_t> cols(static_cast<size_t>(w), 0), rows(static_cast<size_t>(h), 0);
    int brightest = 0;
    for (int y = 0; y < h; y += 8) {
        const uint8_t *row = f->data[0] + static_cast<ptrdiff_t>(y) * f->linesize[0];
        for (int x = 0; x < w; ++x) cols[static_cast<size_t>(x)] = std::max(cols[static_cast<size_t>(x)], row[x]);
    }
    for (int y = 0; y < h; ++y) {
        const uint8_t *row = f->data[0] + static_cast<ptrdiff_t>(y) * f->linesize[0];
        uint8_t most = 0;
        for (int x = 0; x < w; x += 8) most = std::max(most, row[x]);
        rows[static_cast<size_t>(y)] = most;
        brightest = std::max<int>(brightest, most);
    }
    for (int x = 0; x < w; ++x) brightest = std::max<int>(brightest, cols[static_cast<size_t>(x)]);
    auto run = [dark](const std::vector<uint8_t> &line, bool back) {
        const int n = static_cast<int>(line.size());
        int count = 0;
        while (count < n && line[static_cast<size_t>(back ? n - 1 - count : count)] < dark) ++count;
        return count;
    };
    out.left = run(cols, false);
    out.right = run(cols, true);
    out.top = run(rows, false);
    out.bottom = run(rows, true);
    out.brightest = brightest;
}

// A 4:2:0 picture in memory with these edges left off, in place (its planes start further in; nothing is copied).
// False when it can't be (another format, too little left): shown whole.
bool crop_in_place(AVFrame *f, int left, int top, int right, int bottom) {
    if (f->format != AV_PIX_FMT_YUV420P && f->format != AV_PIX_FMT_YUVJ420P) return false;
    left = left / 2 * 2;
    top = top / 2 * 2;
    const int w = (f->width - left - right) / 2 * 2, h = (f->height - top - bottom) / 4 * 4;
    if (left < 0 || top < 0 || right < 0 || bottom < 0 || w < 16 || h < 16) return false;
    f->data[0] += static_cast<ptrdiff_t>(top) * f->linesize[0] + left;
    f->data[1] += static_cast<ptrdiff_t>(top / 2) * f->linesize[1] + left / 2;
    f->data[2] += static_cast<ptrdiff_t>(top / 2) * f->linesize[2] + left / 2;
    f->width = w;
    f->height = h;
    return true;
}

// ---- a camera's minute in the log ----

double thread_cpu_s() {  // CPU time of the calling thread
#ifdef _WIN32
    FILETIME made, ended, kernel, user;
    if (!GetThreadTimes(GetCurrentThread(), &made, &ended, &kernel, &user)) return 0;
    auto seconds = [](const FILETIME &t) {
        return static_cast<double>(static_cast<uint64_t>(t.dwHighDateTime) << 32 | t.dwLowDateTime) / 1e7;
    };
    return seconds(kernel) + seconds(user);
#else
    timespec t{};  // Linux and macOS alike (macOS has no RUSAGE_THREAD)
    if (clock_gettime(CLOCK_THREAD_CPUTIME_ID, &t) != 0) return 0;
    return static_cast<double>(t.tv_sec) + static_cast<double>(t.tv_nsec) / 1e9;
#endif
}

uint64_t process_faults() {  // SprigCast's page faults so far (soft and hard: Windows gives one count)
#ifdef _WIN32
    PROCESS_MEMORY_COUNTERS counters = {};
    counters.cb = sizeof counters;
    return GetProcessMemoryInfo(GetCurrentProcess(), &counters, sizeof counters) ? counters.PageFaultCount : 0;
#else
    rusage r{};
    if (getrusage(RUSAGE_SELF, &r) != 0) return 0;
    return static_cast<uint64_t>(r.ru_minflt + r.ru_majflt);
#endif
}

// A camera's reading in the log: pictures read and skipped, the reading thread's share of a core, and the page
// faults SprigCast took a second. A page fault here is mostly fresh memory from Windows, zeroed page by page:
// FFmpeg's input made new memory for each picture (a 1440p60 card, ~440 MB a second); SprigCast's own reader copies
// into three buffers it keeps. The line says which read it, so the two compare on one PC
// (SPRIGCAST_CAMERA_READER=ffmpeg for FFmpeg's).
// Looked at each minute, told every 10 minutes while the camera keeps its rate, and at once when it starts or stops
// sending fewer than 80% of its pictures (Dew, build 10: a line a minute per camera, 237 in a 2-hour stream, none
// saying which camera). SPRIGCAST_CAMERA_LINE_EVERY_MINUTE=1: a line each minute again.
std::string camera_label(const std::string &name) {
    std::string who = name.rfind("video=", 0) == 0 ? name.substr(6) : name;
    const size_t sound = who.find(":audio=");
    if (sound != std::string::npos) who.resize(sound);
    // (a device's other name is its path: "@device_pnp_\\?\usb#vid_...": not in the log)
    if (who.empty() || who.find("@device") != std::string::npos || who.find('\\') != std::string::npos ||
        who.find('#') != std::string::npos)
        return "a camera";
    return "\"" + who + "\"";
}

struct CameraMinute {
    static constexpr double LOOK_S = 60.0, SAY_S = 600.0, SHORT_OF = 0.8;
    std::string who = "a camera";
    double fps = 0;  // the rate it sends (0: not known: never "short")
    double since = now_s(), looked = since;
    double cpu = thread_cpu_s();
    uint64_t faults = process_faults();
    uint64_t read = 0, skipped = 0;  // FFmpeg's input, since the last line
    uint64_t behind = 0;             // FFmpeg's input: skipped as waited in the device's buffer
    uint64_t came_look = 0;          // pictures that came, at the last look
    sc::cam::Tally own_then;          // SprigCast's own reader, at the last line
    bool short_said = false;          // the last line said it sent too few

    static bool every_minute() {
        static const bool yes = switched_off("SPRIGCAST_CAMERA_LINE_EVERY_MINUTE");
        return yes;
    }

    void tick(sc::cam::Reader *own) {
        const double now = now_s();
        if (now - looked < LOOK_S) return;
        const uint64_t came = own ? own->tally().arrived : read + skipped + behind + own_then.arrived;
        const bool short_now = fps > 0 && static_cast<double>(came - came_look) < SHORT_OF * fps * (now - looked);
        came_look = came;
        looked = now;
        if (!every_minute() && short_now == short_said && now - since < SAY_S) return;
        const double span = now - since;
        const double cpu_now = thread_cpu_s();
        const uint64_t faults_now = process_faults();
        const double share = 100.0 * std::max(0.0, cpu_now - cpu) / span;
        const double per_s = static_cast<double>(faults_now >= faults ? faults_now - faults : 0) / span;
        char note[120] = "";
        if (short_now)
            std::snprintf(note, sizeof note, " (the last minute it sent fewer than %.0f%% of its %.0f a second)",
                          SHORT_OF * 100.0, fps);
        else if (short_said)
            std::snprintf(note, sizeof note, " (back to its %.0f a second)", fps);
        char text[600];
        if (own) {
            const sc::cam::Tally t = own->tally();
            std::snprintf(text, sizeof text,
                          "media: %s, the last %.0f s, SprigCast's own reader: %llu pictures came, %llu skipped as "
                          "faster than wanted, %llu read, %llu replaced by a newer one first; this thread %.1f%% of a "
                          "core; SprigCast took %.0f page faults a second%s",
                          who.c_str(), span, static_cast<unsigned long long>(t.arrived - own_then.arrived),
                          static_cast<unsigned long long>(t.skipped - own_then.skipped),
                          static_cast<unsigned long long>(t.taken - own_then.taken),
                          static_cast<unsigned long long>(t.replaced - own_then.replaced), share, per_s, note);
            own_then = t;
        } else {
            std::snprintf(text, sizeof text,
                          "media: %s, the last %.0f s, FFmpeg's input: %llu pictures read, %llu skipped as faster "
                          "than wanted, %llu skipped as waited in the device's buffer; this thread %.1f%% of a core; "
                          "SprigCast took %.0f page faults a second%s",
                          who.c_str(), span, static_cast<unsigned long long>(read),
                          static_cast<unsigned long long>(skipped), static_cast<unsigned long long>(behind), share,
                          per_s, note);
            own_then.arrived += read + skipped + behind;  // (FFmpeg's: the count before this line, for the next look)
        }
        sc::log_line(SC_LOG_INFO, text);
        short_said = short_now;
        since = now;
        cpu = cpu_now;
        faults = faults_now;
        read = skipped = behind = 0;
    }
};

// A picture of SprigCast's own camera reader as an AVFrame over its memory (nothing copied, nothing made): packed
// by make_picture exactly as one from FFmpeg's input.
void own_view(const sc::cam::Frame &got, const sc::cam::Colors &colors, AVFrame *f) {
    using sc::cam::Layout;
    uint8_t *base = const_cast<uint8_t *>(got.data);
    const int stride = got.stride;
    const ptrdiff_t plane = static_cast<ptrdiff_t>(stride) * got.height;
    f->width = got.width;
    f->height = got.height;
    switch (got.layout) {
    case Layout::nv12:
        f->format = AV_PIX_FMT_NV12;
        f->data[0] = base;
        f->data[1] = got.chroma ? const_cast<uint8_t *>(got.chroma) : base + plane;
        f->linesize[0] = stride;
        f->linesize[1] = got.chroma ? got.chroma_stride : stride;
        break;
    case Layout::i420:
    case Layout::yv12: {
        f->format = AV_PIX_FMT_YUV420P;
        uint8_t *first = base + plane, *second = base + plane + plane / 4;
        f->data[0] = base;
        f->data[1] = got.layout == Layout::i420 ? first : second;  // YV12: V before U
        f->data[2] = got.layout == Layout::i420 ? second : first;
        f->linesize[0] = stride;
        f->linesize[1] = f->linesize[2] = stride / 2;
        break;
    }
    case Layout::yuy2:
    case Layout::uyvy:
    case Layout::bgr0:
    case Layout::bgr24:
    case Layout::mjpeg:  // (decoded before: Core::decode_jpeg)
        f->format = got.layout == Layout::yuy2   ? AV_PIX_FMT_YUYV422
                    : got.layout == Layout::uyvy ? AV_PIX_FMT_UYVY422
                    : got.layout == Layout::bgr0 ? AV_PIX_FMT_BGR0
                                                 : AV_PIX_FMT_BGR24;
        // RGB the right way up: from its last row, upwards
        f->data[0] = got.bottom_up ? base + plane - stride : base;
        f->linesize[0] = got.bottom_up ? -stride : stride;
        break;
    }
    f->colorspace = colors.matrix == 709    ? AVCOL_SPC_BT709
                    : colors.matrix == 2020 ? AVCOL_SPC_BT2020_NCL
                    : colors.matrix == 601  ? AVCOL_SPC_SMPTE170M
                                            : AVCOL_SPC_UNSPECIFIED;
    f->color_range = colors.range == 1 ? AVCOL_RANGE_JPEG : colors.range == 2 ? AVCOL_RANGE_MPEG : AVCOL_RANGE_UNSPECIFIED;
    f->color_trc = colors.transfer == 2   ? AVCOL_TRC_SMPTE2084
                   : colors.transfer == 3 ? AVCOL_TRC_ARIB_STD_B67
                   : colors.transfer == 1 ? AVCOL_TRC_BT709
                                          : AVCOL_TRC_UNSPECIFIED;
}

// Decode until the end, a jump or sleep. True when it played out (or is a file waiting for play).
bool Core::decode(const std::string &file, uint64_t gen, uint64_t serial, double from, float at_speed, Held &held) {
    bool camera;
    double gap;
    {
        std::lock_guard<std::mutex> hold(lock);
        camera = live;
        gap = live_gap;
    }
    if (!camera) {
        std::error_code ec;
        const std::u8string text(reinterpret_cast<const char8_t *>(file.data()), file.size());
        if (!std::filesystem::exists(std::filesystem::path(text), ec)) throw Error("file not found");
    }
    std::string key = file;  // asked anew, or the engine's device changed: reopened
    if (hardware.load()) {
        std::lock_guard<std::mutex> hold(hw_lock);
        key += "\n(on the graphics card " + std::to_string(card_serial) + ")";
    }
    if (held.key != key) held.release();
    held.key = key;
    if (camera) key = "camera\n" + key;
    double offset = 0;  // added to each pass's times when looping, so the timeline keeps running
    Resampler rs;       // one per play: a loop's next pass carries on with it
    rs.out_rate = std::max(8000, static_cast<int>(std::lround(RATE / static_cast<double>(at_speed))));
    // A silent looping clip small enough (LOOP_KEEP_BYTES): its first whole pass is kept and later passes play
    // from memory, with the file and decoder closed.
    std::vector<std::pair<double, PicturePtr>> kept, replay;
    bool keeping = false;
    size_t kept_bytes = 0;
    float kept_shrink = shrink.load();
    const double step = static_cast<double>(at_speed) / RATE;  // timeline seconds per resampled sample

    for (;;) {
        bool want_loop, stopped, known;
        double length;
        {
            std::lock_guard<std::mutex> hold(lock);
            if (!current(gen, serial)) return false;
            check_end();
            stopped = state == SC_MEDIA_STOPPED;
            known = duration > 0;
            want_loop = loop;
            length = duration;
            replaying = !stopped && !replay.empty() && kept_shrink == shrink.load() && want_loop;
        }
        if (stopped) {  // waiting for play: just learn what the file is
            if (!known) probe(file);
            std::lock_guard<std::mutex> hold(lock);
            status = "ok";
            return true;  // play starts a thread again
        }
        if (!replay.empty() && kept_shrink == shrink.load() && want_loop) {
            for (const auto &entry : replay) {  // from memory: nothing opened, nothing decoded
                if (!push_frame(offset + entry.first, entry.second, gen, serial)) return false;
            }
            offset += length;
            std::lock_guard<std::mutex> hold(lock);
            ++passes;
            continue;
        }
        replay.clear();  // shown at another size now (or loop turned off): decode as before
        if (held.own) {
            // a camera already open in SprigCast's own reader (a jump): read on
        } else if (!held.fmt) {
#if defined(_WIN32) || defined(__linux__) || defined(__APPLE__)
            if (!camera || !open_own(held)) open(held, file);
#else
            open(held, file);
#endif
        } else if (!rewind(held)) {  // the next pass: from the top of the open file
            held.release();
            held.key = key;
            open(held, file);
        }
        sc::cam::Reader *own = held.own.get();
        const AVStream *video = !own && held.vi >= 0 ? held.fmt->streams[held.vi] : nullptr;
        const AVStream *sound = !own && held.ai >= 0 ? held.fmt->streams[held.ai] : nullptr;
        const int video_w = own ? own->width : video ? held.vdec->width : 0;
        const int video_h = own ? own->height : video ? held.vdec->height : 0;
        int size_w = 0, size_h = 0;
        int fitted_from_w = 0, fitted_from_h = 0;  // the picture size size_w, size_h were fitted from
        const int as = picture_format.load();
        if (video_w > 0) {
            fit_size(video_w, video_h, max_w.load(), max_h.load(), grow.load(), size_w, size_h);
            fitted_from_w = video_w;
            fitted_from_h = video_h;
        }
        {
            std::lock_guard<std::mutex> hold(lock);
            has_video = video != nullptr || own != nullptr;
            if (own) {
                // a camera: no length
            } else if (held.fmt->duration != AV_NOPTS_VALUE) {
                duration = std::max(0.04, static_cast<double>(held.fmt->duration) / 1e6);
            } else if (video && video->duration != AV_NOPTS_VALUE && video->time_base.den) {
                duration = std::max(0.04, static_cast<double>(video->duration) * av_q2d(video->time_base));
            }
            length = duration;
            width = size_w;
            height = size_h;
            given_width = video_w;
            given_height = video_h;
            hdr = own ? (own->colors.transfer == 2 ? 1 : own->colors.transfer == 3 ? 2 : 0)
                  : !video ? 0
                  : held.vdec->color_trc == AVCOL_TRC_SMPTE2084   ? 1
                  : held.vdec->color_trc == AVCOL_TRC_ARIB_STD_B67 ? 2
                                                                   : 0;
            status = "ok";
        }
        // Times in the file can start above 0 (MPEG-TS, some MP4s): count from the file's start.
        const double origin = own || held.fmt->start_time == AV_NOPTS_VALUE
                                  ? 0.0
                                  : static_cast<double>(held.fmt->start_time) / 1e6;
        const double skip_to = offset == 0.0 ? from : 0.0;
        kept.clear();
        kept_bytes = 0;
        kept_shrink = shrink.load();
        keeping = !camera && !sound && video && skip_to <= 0.0 && want_loop && length > 0.05;
        if (skip_to > 0.5) {
            const AVStream *target = video ? video : sound;
            const int64_t ts = static_cast<int64_t>((skip_to + origin) / av_q2d(target->time_base));
            // If it can't seek it reads on from the start, and what comes before skip_to is thrown away below.
            ff.av_seek_frame(held.fmt, target->index, ts, AVSEEK_FLAG_BACKWARD);
            if (held.vdec) ff.avcodec_flush_buffers(held.vdec);
            if (held.adec) ff.avcodec_flush_buffers(held.adec);
        }
        int bad = 0;
        // A phone's turn notes (phone_turn.h) its pictures haven't reached yet, by time, and the turn now: each
        // picture takes the newest note at or before its own time.
        std::deque<std::pair<double, sc::TurnNote>> notes;
        int turn_now = turn_latest.load();
        auto turn_for = [&](double at) -> int {
            while (!notes.empty() && (notes.front().first <= at + 0.001 || notes.size() > 8)) {
                turn_now = notes.front().second.turns;
                notes.pop_front();
            }
            if (turn_now != turn_said) {
                if (turn_said >= 0 || turn_now)
                    sc::log_line(SC_LOG_INFO, "media: the phone's pictures stand upright after " +
                                                  std::to_string(turn_now) +
                                                  " quarter turn(s) clockwise; the engine turns them (no new size "
                                                  "on the phone)");
                turn_said = turn_now;
            }
            turn_latest.store(turn_now);
            return turn_now;
        };
        // A phone's untagged pictures: BT.709 when HD (phone_hd_colours_wanted); said once an open.
        const bool phone_hd = phone_stream.load() && phone_hd_colours_wanted();
        bool phone_colours_said = false;
        auto phone_colours = [&](const PicturePtr &picture, AVColorSpace tagged, int w, int h) {
            if (!phone_hd || tagged != AVCOL_SPC_UNSPECIFIED || !hd_size(w, h) || picture->matrix == 709) return;
            const_cast<Picture &>(*picture).matrix = 709;  // made just now: nobody else holds it yet
            if (phone_colours_said) return;
            phone_colours_said = true;
            sc::log_line(SC_LOG_INFO, "media: the phone's pictures don't say their colours; read as HD (BT.709, " +
                                          std::string(picture->full ? "full" : "TV") + " range)");
        };
        bool have_sound_time = false;
        double sound_time = 0;

        const bool shrink_on_card = camera && !switched_off("SPRIGCAST_NO_CAMERA_SHRINK_ON_CARD");
        // A picture ready in memory (decoded, or a camera's from SprigCast's own reader) made into the one shown.
        // False: stop decoding (a jump).
        auto show = [&](AVFrame *f, double at) -> bool {
            if (camera) {
                if (const int dark = look_dark.load(); dark > 0 && !f->hw_frames_ctx && now_s() - looked_at >= 0.3) {
                    sc_media_look seen = {};
                    look_at(f, dark, seen);
                    std::lock_guard<std::mutex> hold(lock);
                    seen.serial = look.serial + 1;
                    look = seen;
                    looked_at = now_s();
                }
                const int cl = crop[0].load(), ct = crop[1].load(), cr = crop[2].load(), cb = crop[3].load();
                const int whole_w = f->width, whole_h = f->height;
                if ((cl | ct | cr | cb) && !f->hw_frames_ctx) crop_in_place(f, cl, ct, cr, cb);
                // Cut (or whole again, or another size than it opened at): the size it shows at follows.
                if (f->width != fitted_from_w || f->height != fitted_from_h) {
                    fitted_from_w = f->width;
                    fitted_from_h = f->height;
                    fit_size(f->width, f->height, max_w.load(), max_h.load(), grow.load(), size_w, size_h);
                    std::lock_guard<std::mutex> hold(lock);
                    width = size_w;
                    height = size_h;
                    given_width = whole_w;
                    given_height = whole_h;
                }
            }
            const float shrink_now = shrink.load();  // a new size shows from the next picture on
            int ow, oh;
            shrunk(size_w, size_h, shrink_now, ow, oh);
            const AVColorSpace tagged = f->colorspace;
            const int made_w = f->width, made_h = f->height;
            const bool mirrored = camera && mirror.load();
            PicturePtr picture = shrink_on_card && !as && !mirrored ? whole_picture(f, ow, oh) : nullptr;
            if (!picture)
                picture = make_picture(held, f, ow, oh, ow < f->width || oh < f->height, as, camera, mirrored);
            const_cast<Picture &>(*picture).turn = turn_for(at);  // made just now: nobody else holds it yet
            phone_colours(picture, tagged, made_w, made_h);
            ff.av_frame_unref(f);
            {
                std::lock_guard<std::mutex> hold(lock);
                on_card = held.hardware;
            }
            if (keeping && shrink_now != kept_shrink) keeping = false;  // pictures of two sizes: not kept
            if (keeping) {
                kept_bytes += picture->data.size();
                if (kept_bytes > LOOP_KEEP_BYTES) {
                    keeping = false;  // too big: decoded each pass
                } else {
                    kept.emplace_back(at, picture);
                }
            }
            if (!keeping) kept.clear();
            {
                std::lock_guard<std::mutex> hold(lock);
                ++decoded;
            }
            return push_frame(offset + at, std::move(picture), gen, serial);
        };

        // One packet (or the end of the file, pkt = nullptr) through a decoder. False: stop decoding (a jump).
        auto pictures = [&](const AVPacket *pkt) -> bool {
            int r = ff.avcodec_send_packet(held.vdec, pkt);
            if (r < 0 && r != AVERROR(EAGAIN) && r != AVERROR_EOF) {
                if (++bad > BAD_PACKETS) throw Error(av_text(r));
                return true;
            }
            for (;;) {
                r = ff.avcodec_receive_frame(held.vdec, held.frame);
                if (r == AVERROR(EAGAIN) || r == AVERROR_EOF) return true;
                if (r < 0) {
                    if (++bad > BAD_PACKETS) throw Error(av_text(r));
                    return true;
                }
                bad = 0;
                AVFrame *f = held.frame;
                int64_t pts = f->pts != AV_NOPTS_VALUE ? f->pts : f->best_effort_timestamp;
                if (pts == AV_NOPTS_VALUE && pkt) pts = pkt->pts;
                if (PicturePtr on_card_picture = card_picture(f)) {  // left on the engine's card, as it is
                    phone_colours(on_card_picture, f->colorspace, f->width, f->height);
                    // A camera's or phone's new size (a phone's screen share going sideways sends a new SPS:
                    // 590x1280 -> 1280x590) is followed here too, not only on the copied path (show): the leaf
                    // kept its first shape and drew the new pictures squeezed into it (build 8, S25 screen share).
                    if (camera && (f->width != fitted_from_w || f->height != fitted_from_h)) {
                        fitted_from_w = f->width;
                        fitted_from_h = f->height;
                        fit_size(f->width, f->height, max_w.load(), max_h.load(), grow.load(), size_w, size_h);
                        std::lock_guard<std::mutex> hold(lock);
                        width = size_w;
                        height = size_h;
                        given_width = f->width;
                        given_height = f->height;
                    }
                    const double at_card =
                        (pts != AV_NOPTS_VALUE ? static_cast<double>(pts) * av_q2d(video->time_base) : 0.0) - origin;
                    ff.av_frame_unref(f);
                    if (at_card < skip_to - 0.001) continue;
                    const_cast<Picture &>(*on_card_picture).turn = turn_for(at_card);  // made just now
                    {
                        std::lock_guard<std::mutex> hold(lock);
                        on_card = true;
                        ++decoded;
                    }
                    keeping = false;  // a loop of these is decoded each pass: they belong to the decoder
                    kept.clear();
                    if (!push_frame(offset + at_card, std::move(on_card_picture), gen, serial)) return false;
                    continue;
                }
                if (f->hw_frames_ctx) {  // decoded on the graphics card: copied to memory (as NV12) to be packed
                    if (!held.cpu) held.cpu = ff.av_frame_alloc();
                    if (!held.cpu) throw std::bad_alloc();
                    ff.av_frame_unref(held.cpu);
                    const int got = ff.av_hwframe_transfer_data(held.cpu, f, 0);
                    held.cpu->colorspace = f->colorspace;
                    held.cpu->color_range = f->color_range;
                    ff.av_frame_unref(f);
                    if (got < 0) {
                        if (++bad > BAD_PACKETS) throw Error(av_text(got));
                        continue;
                    }
                    f = held.cpu;
                }
                const double at = (pts != AV_NOPTS_VALUE ? static_cast<double>(pts) * av_q2d(video->time_base) : 0.0)
                                  - origin;
                if (at < skip_to - 0.001) {
                    ff.av_frame_unref(f);
                    continue;
                }
                if (!show(f, at)) return false;
            }
        };
        auto sounds = [&](const AVPacket *pkt) -> bool {
            int r = ff.avcodec_send_packet(held.adec, pkt);
            if (r < 0 && r != AVERROR(EAGAIN) && r != AVERROR_EOF) {
                if (live) ++live_bad;  // a piece of the phone's sound that wouldn't decode: a gap you hear
                if (++bad > BAD_PACKETS) throw Error(av_text(r));
                return true;
            }
            for (;;) {
                r = ff.avcodec_receive_frame(held.adec, held.frame);
                if (r == AVERROR(EAGAIN) || r == AVERROR_EOF) return true;
                if (r < 0) {
                    if (live) ++live_bad;
                    if (++bad > BAD_PACKETS) throw Error(av_text(r));
                    return true;
                }
                bad = 0;
                AVFrame *f = held.frame;
                const int64_t pts = f->pts != AV_NOPTS_VALUE ? f->pts : f->best_effort_timestamp;
                auto samples = resample(rs, f);
                ff.av_frame_unref(f);
                if (pts != AV_NOPTS_VALUE) {
                    sound_time = static_cast<double>(pts) * av_q2d(sound->time_base) - origin;
                    have_sound_time = true;
                }
                if (!samples || !have_sound_time) continue;
                const double at = sound_time;
                const double span = static_cast<double>(samples->size() / 2) * step;
                sound_time += span;  // a frame without a time of its own follows the one before
                if (at + span < skip_to) continue;
                if (!push_audio(offset + at, std::move(samples), gen, serial)) return false;
            }
        };

        if (own) {  // a camera through SprigCast's own reader: its newest picture as it comes, nothing to decode
            CameraMinute minute;
            minute.who = camera_label(file);
            minute.fps = own->fps;
            for (;;) {
                {
                    std::lock_guard<std::mutex> hold(lock);
                    if (!current(gen, serial)) return false;
                }
                check_fault();
                minute.tick(own);
                sc::cam::Frame got;
                if (!own->next(got, 0.25)) {  // none yet (a card with no signal sends nothing), or it went
                    const std::string why = own->lost();
                    if (!why.empty()) throw Error(why);
                    continue;
                }
                AVFrame *f = held.frame;
                ff.av_frame_unref(f);
                if (got.layout == sc::cam::Layout::mjpeg) {  // a Linux webcam's JPEG: decoded here, one thread
                    if (!decode_jpeg(held, got)) continue;
                } else {
                    own_view(got, own->colors, f);
                }
                if (!show(f, 0.0)) return false;
            }
        }

        // A camera faster than the rate asked for (a Facecam's 120 for 60): MJPEG and raw pictures stand alone, so
        // the extra ones are skipped before they're decoded.
        // Only a camera really faster than wanted: one at the wanted rate arrives with jitter, and arrival times
        // alone left about a third of a 59.9999 fps virtual camera's pictures on a 60 fps canvas (build 36).
        AVRational given{0, 1};
        if (held.fmt && held.vi >= 0) {
            const AVStream *vs = held.fmt->streams[held.vi];
            given = vs->avg_frame_rate.num > 0 ? vs->avg_frame_rate : vs->r_frame_rate;
        }
        const double given_fps = given.den > 0 ? static_cast<double>(given.num) / given.den : 0.0;
        const bool faster = gap > 0 && given_fps > (0.95 / gap) * 1.1;
        const bool skippable = camera && faster && held.vdec &&
                               (held.vdec->codec_id == AV_CODEC_ID_MJPEG || held.vdec->codec_id == AV_CODEC_ID_RAWVIDEO ||
                                held.vdec->codec_id == AV_CODEC_ID_WRAPPED_AVFRAME);
        double last_packet = 0;
        CameraMinute minute;
        minute.who = camera_label(file);
        minute.fps = given_fps;
        // A phone's stream mends itself: bytes that aren't MPEG-TS are skipped (the demuxer finds the next packet), a
        // track that turns up after the open (or pictures that stop coming) opens it again, which finds what it
        // carries now within one keyframe (Dew 2026-12-09, a Galaxy S25 Ultra on Windows: "Invalid data found" 38 s
        // in, then 0 pictures for 6 min after the reopen while its sound came through).
        const bool phone = phone_stream.load();
        const unsigned tracks_at_open = held.fmt ? held.fmt->nb_streams : 0;
        // Pictures that waited in the device's buffer (dshow's rtbufsize holds several) while this thread was busy:
        // read one by one, the picture stayed that far behind its sound for as long as reading only kept pace
        // (Mikedog151's VOD, build 19, E2-7110 at 100% CPU: "sometimes the sound is ahead of the video"). Pictures
        // that stand alone (MJPEG, raw) and came more than a few frames later than they could have are skipped.
        const bool standalone = camera && !phone && held.vdec &&
                                (held.vdec->codec_id == AV_CODEC_ID_MJPEG ||
                                 held.vdec->codec_id == AV_CODEC_ID_RAWVIDEO ||
                                 held.vdec->codec_id == AV_CODEC_ID_WRAPPED_AVFRAME) &&
                                !switched_off("SPRIGCAST_NO_CAMERA_CATCH_UP");
        const double pic_tb = held.fmt && held.vi >= 0 ? av_q2d(held.fmt->streams[held.vi]->time_base) : 0.0;
        sc::CameraBacklog backlog(given_fps > 0 ? 1.0 / given_fps : gap);
        double backlog_said = -1e9;
        int invalid_in_row = 0;
        double last_picture = now_s();
        bool said_invalid = false;
        for (;;) {
            {
                std::lock_guard<std::mutex> hold(lock);
                if (!current(gen, serial)) return false;
            }
            check_fault();
            if (camera) minute.tick(nullptr);
            const int r = ff.av_read_frame(held.fmt, held.pkt);
            if (r == AVERROR(EAGAIN)) {
                std::this_thread::sleep_for(std::chrono::milliseconds(2));
                continue;
            }
            if (r == AVERROR_EOF && camera) throw Error("the camera stopped sending pictures");
            if (r == AVERROR_EOF) break;
            if (phone && r == AVERROR_INVALIDDATA && ++invalid_in_row < PHONE_INVALID_MAX) {
                if (!said_invalid) sc::log_line(SC_LOG_INFO, "media: the phone's stream had bytes that aren't a "
                                                             "picture or sound; skipped");
                said_invalid = true;
                continue;
            }
            if (r < 0) throw Error(av_text(r));
            invalid_in_row = 0;
            if (phone) {
                const unsigned at = static_cast<unsigned>(held.pkt->stream_index);
                if (at >= tracks_at_open && at < held.fmt->nb_streams) {
                    const AVMediaType type = held.fmt->streams[at]->codecpar->codec_type;
                    if ((type == AVMEDIA_TYPE_VIDEO && held.vi < 0) || (type == AVMEDIA_TYPE_AUDIO && held.ai < 0))
                        throw Error("the phone's stream now carries a track it didn't at the start; opening it again");
                }
                if (held.vi >= 0 && held.pkt->stream_index == held.vi) {
                    last_picture = now_s();
                } else if (held.vi >= 0 && now_s() - last_picture > PHONE_NO_PICTURES_S) {
                    throw Error("no pictures in the phone's stream for " + std::to_string(int(PHONE_NO_PICTURES_S)) +
                                " s; opening it again");
                }
            }
            if (skippable && held.pkt->stream_index == held.vi && held.pkt->size) {
                const double now = now_s();
                if (now - last_packet < gap) {
                    ff.av_packet_unref(held.pkt);
                    ++minute.skipped;
                    continue;
                }
                const double beat = gap / 0.95;  // on a steady beat: a late picture doesn't push the next one out
                last_packet = now - last_packet < 2 * beat ? last_packet + beat : now;
            }
            if (standalone && held.pkt->stream_index == held.vi && held.pkt->size &&
                held.pkt->pts != AV_NOPTS_VALUE && backlog.stale(now_s(), held.pkt->pts * pic_tb)) {
                ff.av_packet_unref(held.pkt);  // waited in the device's buffer: the newer one behind it is shown
                ++minute.behind;
                continue;
            }
            if (standalone) {
                uint64_t count = 0;
                double worst = 0;
                if (backlog.take_run(count, worst) && now_s() - backlog_said >= 60.0) {
                    backlog_said = now_s();
                    char text[300];
                    std::snprintf(text, sizeof text,
                                  "media: %s: %llu pictures waited in the device's buffer while SprigCast was busy "
                                  "(up to %.0f ms behind their sound); skipped to the newest so the picture stays "
                                  "with its sound",
                                  minute.who.c_str(), static_cast<unsigned long long>(count), worst * 1000.0);
                    sc::log_line(SC_LOG_INFO, text);
                }
            }
            bool go = true;
            if (held.pkt->stream_index == held.vi) {
                ++minute.read;
                go = pictures(held.pkt);
            } else if (held.pkt->stream_index == held.ai) {
                go = sounds(held.pkt);
            } else if (held.pkt->stream_index == held.di) {
                sc::TurnNote note;
                if (read_turn_note(held.pkt->data, held.pkt->size, note)) {
                    const AVStream *d = held.fmt->streams[held.di];
                    const double at = held.pkt->pts != AV_NOPTS_VALUE
                                          ? static_cast<double>(held.pkt->pts) * av_q2d(d->time_base) - origin
                                          : -1e9;  // no time: from the next picture
                    notes.emplace_back(at, note);
                }
            }
            ff.av_packet_unref(held.pkt);
            if (!go) return false;
        }
        // The end of the file: the last pictures and sound the decoders were holding back.
        if (held.vdec && !pictures(nullptr)) return false;
        if (held.adec && !sounds(nullptr)) return false;

        bool again;
        {
            std::lock_guard<std::mutex> hold(lock);
            ++passes;
            again = loop && length > 0.05;
            if (!again && generation == gen) {
                finished = true;
                finished_at = offset + length;
            }
        }
        if (!again) return true;  // played out: the thread closes the file and ends (run)
        if (keeping && !kept.empty()) {  // the whole pass was kept: later passes play from memory
            replay.swap(kept);
            kept.clear();
            held.release();
            held.key = key;
        }
        offset += length;
    }
}

int need_ffmpeg() {
    if (ff_ready.load()) return SC_OK;
    return sc::fail(SC_ERR_DEVICE, "media: FFmpeg isn't loaded");
}

}  // namespace

struct sc_media {
    std::shared_ptr<Core> core;
};

namespace sc {

std::shared_ptr<void> media_hold(sc_media *media) { return media ? media->core : nullptr; }

void media_card(void *device) {
    std::lock_guard<std::mutex> hold(hw_lock);
    if (device == card_device) return;
#ifdef _WIN32
    if (card_ref) ff.av_buffer_unref(&card_ref);  // decoders and pictures on it keep it until they end
    if (card_device) static_cast<ID3D11Device *>(card_device)->Release();
    if (device) static_cast<ID3D11Device *>(device)->AddRef();
#endif
    card_device = device;
    card_now.store(device);
    card_failed = false;
    card_refused.store(false);
    card_shrinks.store(false);  // until said of this one
    ++card_serial;
}

void media_card_shrinks(bool can) { card_shrinks.store(can); }

void media_card_gone(void *device) {
    {
        std::lock_guard<std::mutex> hold(hw_lock);
        if (device != card_device) return;
    }
    media_card(nullptr);
}

void media_card_refused() {
    if (!card_refused.exchange(true))
        log_line(SC_LOG_WARNING, "media: the engine can't take videos' pictures on the card; they come in memory");
}

void media_due(const std::shared_ptr<void> &player, uint64_t *seen, MediaDue *out) {
    out->what = SC_MEDIA_NO_PICTURE;
    out->keep.reset();
    out->texture = nullptr;
    out->slice = 0;
    out->fit_w = out->fit_h = 0;
    Core &c = *static_cast<Core *>(player.get());
    c.engine_took.store(now_s());
    std::lock_guard<std::mutex> hold(c.lock);
    c.advance();
    if (*seen == c.screen_serial) return;
    *seen = c.screen_serial;
    if (c.on_screen_blank || !c.on_screen) {
        if (c.on_screen_blank) out->what = SC_MEDIA_BLANK;
        return;
    }
    const Picture &pic = *c.on_screen;
    out->what = SC_MEDIA_PICTURE;
    out->keep = c.on_screen;
    out->data = pic.data.data();
    out->how = sc_upload{};
    out->how.format = pic.format;
    out->how.width = pic.width;
    out->how.height = pic.height;
    out->how.stride = pic.stride;
    out->how.layout_width = c.width;
    out->how.layout_height = c.height;
    out->turn = pic.turn;
    out->pic_w = c.width;
    out->pic_h = c.height;
    out->fit_w = pic.fit_w;
    out->fit_h = pic.fit_h;
    if (pic.card) {  // NV12 in one slice of the decoder's texture: rows of Y, then half as many of UV
        out->texture = pic.card->data[0];
        out->slice = static_cast<unsigned>(reinterpret_cast<intptr_t>(pic.card->data[1]));
        out->how.height = pic.height * 3 / 2;
        out->data = nullptr;
    }
    // sprigcore.py YUV_MATRICES: Kr, Kb, then 1 for full range.
    out->how.yuv[0] = pic.matrix == 709 ? 0.2126f : pic.matrix == 2020 ? 0.2627f : 0.299f;
    out->how.yuv[1] = pic.matrix == 709 ? 0.0722f : pic.matrix == 2020 ? 0.0593f : 0.114f;
    out->how.yuv[2] = pic.full ? 1.0f : 0.0f;
}

}  // namespace sc

extern "C" {

SC_API int sc_media_ffmpeg_load(const char *avutil, const char *avcodec, const char *avformat, const char *swscale,
                                const char *swresample) {
    return sc::guarded("sc_media_ffmpeg_load", [&]() -> int {
        std::lock_guard<std::mutex> hold(ff_lock);
        if (ff_ready.load()) return SC_OK;
        const char *paths[5] = {avutil, avcodec, avformat, swscale, swresample};
        void *libraries[5];
        for (int i = 0; i < 5; ++i) {
            if (!paths[i] || !*paths[i]) return sc::fail(SC_ERR_ARGUMENT, "media: an FFmpeg library path is missing");
            libraries[i] = open_library(paths[i]);
            if (!libraries[i]) return sc::fail(SC_ERR_DEVICE, std::string("media: couldn't load ") + paths[i]);
        }
        FFmpeg table;
#define X(lib, name)                                                                                               \
    table.name = reinterpret_cast<decltype(table.name)>(find_symbol(libraries[lib], #name));                       \
    if (!table.name) return sc::fail(SC_ERR_DEVICE, "media: FFmpeg has no " #name);
        SC_FF_FUNCTIONS(X)
#undef X
        const unsigned have[5] = {table.avutil_version() >> 16, table.avcodec_version() >> 16,
                                  table.avformat_version() >> 16, table.swscale_version() >> 16,
                                  table.swresample_version() >> 16};
        const unsigned want[5] = {LIBAVUTIL_VERSION_MAJOR, LIBAVCODEC_VERSION_MAJOR, LIBAVFORMAT_VERSION_MAJOR,
                                  LIBSWSCALE_VERSION_MAJOR, LIBSWRESAMPLE_VERSION_MAJOR};
        for (int i = 0; i < 5; ++i) {
            if (have[i] != want[i]) {
                return sc::fail(SC_ERR_DEVICE, std::string("media: ") + paths[i] + " is version " +
                                                   std::to_string(have[i]) + ", the engine was built for " +
                                                   std::to_string(want[i]));
            }
        }
        ff = table;
        ff_ready.store(true);
        sc::log_line(SC_LOG_INFO, "media: FFmpeg loaded (libavcodec " + std::to_string(have[1]) + ")");
        return SC_OK;
    });
}

SC_API int sc_media_ffmpeg_ready(void) { return ff_ready.load() ? 1 : 0; }

SC_API int sc_media_ffmpeg_load_devices(const char *avdevice) {
    return sc::guarded("sc_media_ffmpeg_load_devices", [&]() -> int {
        std::lock_guard<std::mutex> hold(ff_lock);
        if (!ff_ready.load()) return sc::fail(SC_ERR_ARGUMENT, "media: FFmpeg isn't loaded yet");
        if (devices_ready.load()) return SC_OK;
        if (!avdevice || !*avdevice) return sc::fail(SC_ERR_ARGUMENT, "media: no libavdevice path");
        void *library = open_library(avdevice);
        if (!library) return sc::fail(SC_ERR_DEVICE, std::string("media: couldn't load ") + avdevice);
        using Version = unsigned (*)(void);
        using Register = void (*)(void);
        auto version = reinterpret_cast<Version>(find_symbol(library, "avdevice_version"));
        auto register_all = reinterpret_cast<Register>(find_symbol(library, "avdevice_register_all"));
        if (!version || !register_all) return sc::fail(SC_ERR_DEVICE, "media: libavdevice has no avdevice_register_all");
        register_all();
        devices_ready.store(true);
        sc::log_line(SC_LOG_INFO, "media: FFmpeg's devices loaded (libavdevice " + std::to_string(version() >> 16) +
                                      ")");
        return SC_OK;
    });
}

SC_API int sc_media_set_device(sc_media *media, const char *format, const char *choices, int fps, int mirror) {
    return sc::guarded("sc_media_set_device", [&]() -> int {
        if (!media || !format || !*format || !choices || !*choices || fps < 0 || fps > 1000)
            return sc::fail(SC_ERR_ARGUMENT, "sc_media_set_device: no device format or choices");
        if (!devices_ready.load()) return sc::fail(SC_ERR_DEVICE, "sc_media_set_device: FFmpeg's devices aren't loaded");
        std::vector<std::pair<std::string, std::string>> parsed;
        const std::string text(choices);
        for (size_t at = 0; at <= text.size();) {
            size_t end = text.find('\n', at);
            if (end == std::string::npos) end = text.size();
            const std::string line = text.substr(at, end - at);
            const size_t tab = line.find('\t');
            if (!line.empty()) parsed.emplace_back(line.substr(0, tab), tab == std::string::npos ? "" : line.substr(tab + 1));
            at = end + 1;
        }
        if (parsed.empty()) return sc::fail(SC_ERR_ARGUMENT, "sc_media_set_device: no choices");
        Core &c = *media->core;
        c.mirror.store(mirror != 0);
        {
            std::lock_guard<std::mutex> hold(c.lock);
            c.live = true;
            c.device_format = format;
            c.phone_stream.store(live_sound(format));
            c.device_choices = std::move(parsed);
            c.live_gap = fps > 0 ? 0.95 / fps : 0.0;
            c.path = c.device_choices.front().first;
            c.has_video = true;
            c.duration = 0;
            c.width = c.height = 0;
            c.loop = false;
            c.status = "starting";
            c.jump(0, SC_MEDIA_PLAYING);
        }
        c.start(false);  // a camera is read from now on (a file waits for play)
        return SC_OK;
    });
}

SC_API int sc_media_set_mirror(sc_media *media, int mirror) {
    if (!media) return SC_ERR_ARGUMENT;
    media->core->mirror.store(mirror != 0);
    return SC_OK;
}

SC_API int sc_media_set_delay(sc_media *media, double seconds) {
    if (!media || !(seconds >= 0)) return SC_ERR_ARGUMENT;
    Core &c = *media->core;
    std::lock_guard<std::mutex> hold(c.lock);
    c.live_delay = std::min(seconds, MAX_DELAY_S);
    if (c.live_delay <= 0) {  // from now on the newest picture only
        while (c.frames.size() >= 2) c.frames.pop_front();
    }
    return SC_OK;
}

SC_API int sc_media_create(int playing, sc_media **out) {
    return sc::guarded("sc_media_create", [&]() -> int {
        if (!out) return sc::fail(SC_ERR_ARGUMENT, "sc_media_create: no place for the player");
        *out = nullptr;
        if (int r = need_ffmpeg()) return r;
        auto media = std::make_unique<sc_media>();
        media->core = std::make_shared<Core>();
        media->core->state = playing ? SC_MEDIA_PLAYING : SC_MEDIA_STOPPED;
        *out = media.release();
        return SC_OK;
    });
}

SC_API void sc_media_destroy(sc_media *media) {
    if (!media) return;
    sc::guarded("sc_media_destroy", [&]() -> int {
        media->core->close();
        return SC_OK;
    });
    delete media;
}

SC_API int sc_media_set_options(sc_media *media, const sc_media_options *options) {
    return sc::guarded("sc_media_set_options", [&]() -> int {
        if (!media || !options) return sc::fail(SC_ERR_ARGUMENT, "sc_media_set_options: nothing given");
        Core &c = *media->core;
        std::lock_guard<std::mutex> hold(c.lock);
        c.loop = options->loop != 0;
        c.clear_on_end = options->clear_on_end != 0;
        c.restart_on_show = options->restart_on_show != 0;
        c.speed_setting = clamp_speed(options->speed);
        return SC_OK;
    });
}

SC_API int sc_media_set_decode(sc_media *media, int hardware) {
    return sc::guarded("sc_media_set_decode", [&]() -> int {
        if (!media) return sc::fail(SC_ERR_ARGUMENT, "sc_media_set_decode: no player");
        media->core->hardware = hardware != 0;
        return SC_OK;
    });
}

SC_API int sc_media_set_picture(sc_media *media, int format, int max_width, int max_height, int grow) {
    return sc::guarded("sc_media_set_picture", [&]() -> int {
        if (!media) return sc::fail(SC_ERR_ARGUMENT, "sc_media_set_picture: no player");
        Core &c = *media->core;
        if (format < 0 || format > 2) return sc::fail(SC_ERR_ARGUMENT, "sc_media_set_picture: unknown format");
        c.picture_format = format;
        c.grow = grow != 0 && max_width > 0 && max_height > 0;
        c.max_w = max_width > 0 ? std::max(2, max_width) : MAX_W;
        c.max_h = max_height > 0 ? std::max(2, max_height) : MAX_H;
        return SC_OK;
    });
}

SC_API int sc_media_set_file(sc_media *media, const char *path, int video, int playing) {
    return sc::guarded("sc_media_set_file", [&]() -> int {
        if (!media) return sc::fail(SC_ERR_ARGUMENT, "sc_media_set_file: no player");
        Core &c = *media->core;
        std::lock_guard<std::mutex> hold(c.lock);
        c.path = path ? path : "";
        c.has_video = video != 0;
        c.duration = 0;
        c.width = c.height = 0;
        c.status = c.path.empty() ? "no file" : "starting";
        c.jump(0, playing ? SC_MEDIA_PLAYING : SC_MEDIA_STOPPED);
        return SC_OK;
    });
}

SC_API int sc_media_control(sc_media *media, int what, double value) {
    return sc::guarded("sc_media_control", [&]() -> int {
        if (!media) return sc::fail(SC_ERR_ARGUMENT, "sc_media_control: no player");
        if (what < SC_MEDIA_PLAY || what > SC_MEDIA_CLOSE) {
            return sc::fail(SC_ERR_ARGUMENT, "sc_media_control: no such control");
        }
        media->core->control(what, value);
        return SC_OK;
    });
}

SC_API int sc_media_set_crop(sc_media *media, int left, int top, int right, int bottom) {
    if (!media || left < 0 || top < 0 || right < 0 || bottom < 0) return SC_ERR_ARGUMENT;
    Core &c = *media->core;
    c.crop[0].store(left);
    c.crop[1].store(top);
    c.crop[2].store(right);
    c.crop[3].store(bottom);
    return SC_OK;
}

SC_API int sc_media_set_hold(sc_media *media, int hold) {
    if (!media) return SC_ERR_ARGUMENT;
    Core &c = *media->core;
    std::lock_guard<std::mutex> held(c.lock);
    c.live_hold.store(hold != 0);
    if (hold && c.live) c.frames.clear();  // those still waiting their delay don't show either
    return SC_OK;
}

SC_API int sc_media_set_look(sc_media *media, int dark) {
    if (!media || dark < 0 || dark > 255) return SC_ERR_ARGUMENT;
    media->core->look_dark.store(dark);
    return SC_OK;
}

SC_API int sc_media_look_get(sc_media *media, sc_media_look *out) {
    if (!media || !out) return SC_ERR_ARGUMENT;
    Core &c = *media->core;
    std::lock_guard<std::mutex> hold(c.lock);
    *out = c.look;
    return SC_OK;
}

SC_API int sc_media_set_shrink(sc_media *media, float shrink) {
    if (!media) return SC_ERR_ARGUMENT;
    media->core->shrink.store(shrink > 0 ? shrink : 1.0f);
    return SC_OK;
}

SC_API int sc_media_info_get(sc_media *media, sc_media_info *out) {
    return sc::guarded("sc_media_info_get", [&]() -> int {
        if (!media || !out) return sc::fail(SC_ERR_ARGUMENT, "sc_media_info_get: nothing given");
        Core &c = *media->core;
        std::lock_guard<std::mutex> hold(c.lock);
        c.check_end();
        std::memset(out, 0, sizeof *out);
        out->state = c.state;
        out->has_video = c.has_video;
        out->width = c.width;
        out->height = c.height;
        if (c.turn_latest.load() & 1) std::swap(out->width, out->height);  // a phone on its side: shown turned
        out->hidden = c.hidden;
        out->thread = c.thread != 0;
        out->faulted = c.faulted;
        out->replaying = c.replaying;
        const double p = c.position();
        out->position = c.duration > 0 && c.loop ? std::fmod(p, c.duration) : p;
        out->duration = c.duration;
        out->speed = c.speed;
        out->decoded = c.decoded;
        out->passes = c.passes;
        out->picture_bytes = c.picture_bytes;
        out->hardware = c.on_card;
        out->given_width = c.given_width;
        out->given_height = c.given_height;
        out->hdr = c.hdr;
        out->reader = c.reader;
        std::snprintf(out->status, sizeof out->status, "%s", c.status.c_str());
        return SC_OK;
    });
}

SC_API int sc_media_live_get(sc_media *media, sc_media_live *out) {
    return sc::guarded("sc_media_live_get", [&]() -> int {
        if (!media || !out) return sc::fail(SC_ERR_ARGUMENT, "sc_media_live_get: nothing given");
        Core &c = *media->core;
        std::lock_guard<std::mutex> hold(c.lock);
        std::memset(out, 0, sizeof *out);
        if (!c.live) return SC_OK;
        const double now = now_s();
        const bool pictures = c.health_pic_at > 0 && now - c.health_pic_at < LIVE_HEALTH_QUIET_S;
        out->live = pictures;
        out->sound = c.health_sound_at > 0 && now - c.health_sound_at < LIVE_HEALTH_QUIET_S;
        out->fps = pictures ? c.health_fps : 0.0;
        out->pictures = c.health_came;
        out->shown = c.health_shown;
        out->since_picture_ms = c.health_pic_at > 0 ? (now - c.health_pic_at) * 1000.0 : -1.0;
        out->sound_waiting_ms = c.live_primed ? c.audio_s * 1000.0 : 0.0;
        out->cushion_ms = c.live_start_s * 1000.0;
        out->sound_ran_dry = c.health_dry;
        out->sync_measured = c.health_behind_said;
        out->sound_behind_ms = c.health_behind_said ? c.health_behind * 1000.0 : 0.0;
        return SC_OK;
    });
}

SC_API int sc_media_cpu_seconds(sc_media *media, double *seconds) {
    return sc::guarded("sc_media_cpu_seconds", [&]() -> int {
        if (!media || !seconds) return sc::fail(SC_ERR_ARGUMENT, "sc_media_cpu_seconds: nothing given");
        const Core &c = *media->core;
        *seconds = static_cast<double>(c.cpu_done_ns.load() + c.cpu_now_ns.load()) / 1e9;
        return SC_OK;
    });
}

SC_API int sc_media_video_frame(sc_media *media, uint64_t *seen, sc_media_picture *picture, uint8_t *out,
                                size_t capacity) {
    return sc::guarded("sc_media_video_frame", [&]() -> int {
        if (!media || !picture || !seen) return sc::fail(SC_ERR_ARGUMENT, "sc_media_video_frame: nothing given");
        Core &c = *media->core;
        PicturePtr found;
        double at = 0;
        PicturePtr on_card;
        {
            std::lock_guard<std::mutex> hold(c.lock);
            c.python_took.store(now_s());  // from now on the decoder copies its pictures to memory again
            c.advance();
            if (*seen == c.screen_serial) return SC_MEDIA_NO_PICTURE;
            if (c.on_screen && (c.on_screen->card || c.on_screen->fit_w)) on_card = c.on_screen;
        }
        if (on_card) {  // the one on screen was left on the card, or whole, for the engine: made here, once, for Python
            PicturePtr copied = on_card->card ? card_to_memory(*on_card) : whole_to_fitted(*on_card);
            std::lock_guard<std::mutex> hold(c.lock);
            if (c.on_screen == on_card) {
                if (!copied) return SC_MEDIA_NO_PICTURE;  // the next one comes in memory
                c.on_screen = copied;
            }
        }
        {
            std::lock_guard<std::mutex> hold(c.lock);
            c.advance();
            if (*seen == c.screen_serial) return SC_MEDIA_NO_PICTURE;
            if (c.on_screen && (c.on_screen->card || c.on_screen->fit_w)) return SC_MEDIA_NO_PICTURE;
            if (c.on_screen_blank || !c.on_screen) {
                *seen = c.screen_serial;
                return c.on_screen_blank ? SC_MEDIA_BLANK : SC_MEDIA_NO_PICTURE;
            }
            if (!out || capacity < c.on_screen->data.size()) {
                picture->bytes = c.on_screen->data.size();
                return SC_MEDIA_TOO_SMALL;
            }
            *seen = c.screen_serial;
            found = c.on_screen;
            at = c.shown;
        }
        // Copied with the lock let go: the decoder and the mixer never wait on a picture being copied.
        int turned_w = 0, turned_rows = 0, turned_stride = 0;
        const bool turned = found->turn && sc::turn_picture(found->data.data(), found->format, found->width,
                                                            found->height, found->stride, found->turn, out,
                                                            turned_w, turned_rows, turned_stride);
        if (!turned) std::memcpy(out, found->data.data(), found->data.size());
        picture->format = found->format;
        picture->width = turned ? turned_w : found->width;
        picture->height = turned ? turned_rows : found->height;
        picture->stride = turned ? turned_stride : found->stride;
        picture->matrix = found->matrix;
        picture->full_range = found->full;
        picture->bytes = found->data.size();
        picture->time = at;
        return SC_MEDIA_PICTURE;
    });
}

SC_API int sc_media_read_audio(sc_media *media, float *out, int count, int asleep) {
    return sc::guarded("sc_media_read_audio", [&]() -> int {
        if (!media || !out || count < 0) return sc::fail(SC_ERR_ARGUMENT, "sc_media_read_audio: nothing given");
        std::memset(out, 0, static_cast<size_t>(count) * 2 * sizeof(float));
        Core &c = *media->core;
        std::lock_guard<std::mutex> hold(c.lock);
        if (c.state == SC_MEDIA_PLAYING && asleep) c.sound_gap = true;
        if (c.state != SC_MEDIA_PLAYING || asleep) return SC_OK;
        if (c.live) {
            c.live_last_read = now_s();  // a phone's sound: as it comes, in order (push_audio keeps it short); none yet is silence
            if (!c.live_primed) {
                if (c.audio_s < c.live_start_s) return SC_OK;
                c.live_primed = true;
                c.live_played = true;
                c.live_fade_in = LIVE_SOUND_FADE;
            }
            if (c.live_wait_min < 0 || c.audio_s < c.live_wait_min) c.live_wait_min = c.audio_s;
            const double read_at = c.live_last_read;
            if (!c.audio.empty() && c.live_pic_pts >= 0 && read_at - c.live_pic_at < 1.0) {
                // where the picture's clock is now (the one shown, moved on by the time since) against the sound
                // about to play: how far behind its picture the sound is heard (before the mixer's own block)
                const Chunk &next = c.audio.front();
                const double sound_pts = next.start + static_cast<double>(next.at) / RATE;  // live: start stays put
                const double behind = c.live_pic_pts + (read_at - c.live_pic_at) - sound_pts;
                if (std::abs(behind) < 5.0) {  // a stream restarted or a clock jumped: not a sync reading
                    c.live_sync_sum += behind;
                    c.live_sync_max = c.live_sync_n ? std::max(c.live_sync_max, behind) : behind;
                    ++c.live_sync_n;
                    // asked for every mixer block (about 100 a second): this settles within about half a second
                    c.health_behind = c.health_behind_said ? c.health_behind + 0.05 * (behind - c.health_behind) : behind;
                    c.health_behind_said = true;
                }
            }
            // One frame (stereo) k past what plays next, across pieces; false when it hasn't come.
            auto frame = [&c](size_t k, const float *&p) -> bool {
                for (const Chunk &ch : c.audio) {
                    const size_t n = ch.frames();
                    if (k < n) {
                        p = ch.samples->data() + (ch.at + k) * 2;
                        return true;
                    }
                    k -= n;
                }
                return false;
            };
            auto forward = [&c] {  // one frame played
                Chunk &ch = c.audio.front();
                ++ch.at;
                c.audio_s -= 1.0 / RATE;
                if (ch.frames() == 0) c.audio.pop_front();
            };
            size_t filled = 0;
            const size_t want = static_cast<size_t>(count);
            const bool fast = c.audio_s > c.live_start_s + LIVE_SOUND_EASY_S;
            if (!fast) c.live_frac = 0;  // caught up: less than a sample's step left over, not heard
            if (!fast) {  // on time: copied as it is
                while (!c.audio.empty() && filled < want) {
                    Chunk &chunk = c.audio.front();
                    const size_t have = chunk.frames();
                    const size_t take = std::min(want - filled, have);
                    std::memcpy(out + filled * 2, chunk.samples->data() + chunk.at * 2, take * 2 * sizeof(float));
                    filled += take;
                    c.audio_s -= static_cast<double>(take) / RATE;
                    if (take == have) {
                        c.audio.pop_front();
                    } else {
                        chunk.at += take;
                    }
                }
            } else {  // behind: 1% fast, each sample between two (no gap, no click)
                const double step = LIVE_SOUND_FAST;
                const float *a = nullptr, *b = nullptr;
                while (filled < want && frame(0, a) && frame(1, b)) {
                    const float k = static_cast<float>(c.live_frac);
                    out[filled * 2] = a[0] + (b[0] - a[0]) * k;
                    out[filled * 2 + 1] = a[1] + (b[1] - a[1]) * k;
                    ++filled;
                    c.live_frac += step;
                    c.live_fast_s += (step - 1.0) / RATE;
                    while (c.live_frac >= 1.0) {
                        forward();
                        c.live_frac -= 1.0;
                    }
                }
            }
            for (size_t i = 0; i < filled && c.live_fade_in > 0; ++i, --c.live_fade_in) {
                const float g = static_cast<float>(LIVE_SOUND_FADE - c.live_fade_in) / LIVE_SOUND_FADE;
                out[i * 2] *= g;
                out[i * 2 + 1] *= g;
            }
            if (filled < want) {  // ran dry: silence until a little waits again, rather than a click per piece
                const size_t fade = std::min(filled, LIVE_SOUND_FADE);  // what played last fades out
                for (size_t i = 0; i < fade; ++i) {
                    const float g = static_cast<float>(i) / static_cast<float>(fade);
                    out[(filled - 1 - i) * 2] *= g;
                    out[(filled - 1 - i) * 2 + 1] *= g;
                }
                ++c.live_dry;
                ++c.health_dry;
                c.live_primed = false;
                c.live_frac = 0;
                c.live_start_s = std::min(LIVE_SOUND_START_MAX_S, c.live_start_s + LIVE_SOUND_GROW_S);
                c.live_calm_since = read_at;
            } else if (c.live_calm_since <= 0) {
                c.live_calm_since = read_at;
            } else if (read_at - c.live_calm_since >= LIVE_SOUND_CALM_S && c.live_start_s > LIVE_SOUND_START_S) {
                c.live_start_s = std::max(LIVE_SOUND_START_S, c.live_start_s - LIVE_SOUND_SHRINK_S);
                c.live_calm_since = read_at;  // another calm while before the next step back
            }
            return SC_OK;
        }
        c.run_clock();
        static const bool loose = switched_off("SPRIGCAST_LOOSE_FILE_SOUND");  // =1: as before, up to SYNC_S off
        const double now = loose ? c.position() : std::max(c.base, c.position() - sc::mix_behind_s * c.speed);
        const double step = static_cast<double>(c.speed) / RATE;  // timeline seconds per sample
        size_t filled = 0;
        const size_t want = static_cast<size_t>(count);
        auto drop = [&] {
            c.audio_s -= static_cast<double>(c.audio.front().frames()) / RATE;
            c.audio.pop_front();
            c.wake.notify_all();
        };
        while (!c.audio.empty() && filled < want) {
            Chunk &chunk = c.audio.front();
            const double cursor = now + static_cast<double>(filled) * step;
            const size_t have = chunk.frames();
            if (chunk.start + static_cast<double>(have) * step < cursor - SYNC_S) {  // fell behind the clock: skip it
                c.sound_gap = true;
                drop();
                continue;
            }
            if (chunk.start > cursor + SYNC_S) break;  // ahead of the clock: silence until it's due
            if (c.sound_gap && !loose) {
                const double off = cursor - chunk.start;  // over 0: late
                if (off > SOUND_EXACT_S) {  // the part that was due in the gap is left out
                    const size_t skip = std::min(have, static_cast<size_t>(off / step));
                    if (skip == have) {
                        drop();
                        continue;
                    }
                    chunk.at += skip;
                    chunk.start += static_cast<double>(skip) * step;
                    c.audio_s -= static_cast<double>(skip) / RATE;
                    c.sound_gap = false;
                    continue;
                }
                if (off < -SOUND_EXACT_S) {  // a little early: silence until it's due
                    filled += std::min(want - filled, static_cast<size_t>(-off / step));
                    c.sound_gap = filled >= want;
                    continue;
                }
                c.sound_gap = false;
            }
            const size_t take = std::min(want - filled, have);
            std::memcpy(out + filled * 2, chunk.samples->data() + chunk.at * 2, take * 2 * sizeof(float));
            filled += take;
            if (take == have) {
                drop();
            } else {
                chunk.at += take;
                chunk.start += static_cast<double>(take) * step;
                c.audio_s -= static_cast<double>(take) / RATE;
            }
        }
        if (filled < want) c.sound_gap = true;
        if (!c.has_video) c.check_end();
        return SC_OK;
    });
}

SC_API int sc_media_debug_fault(sc_media *media, int kind) {
    if (!media) return SC_ERR_ARGUMENT;
    media->core->fault.store(kind);
    return SC_OK;
}

}  // extern "C"
