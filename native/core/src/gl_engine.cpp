// The engine's own frame loop on macOS and Linux (docs/native-engine.md "Mac and Linux", step 2c), drawing with the
// OpenGL compositor (gl_compositor.cpp, gl_transition.cpp). The same sc_engine_* calls and the same rules as
// engine.cpp's Direct3D 11 loop on Windows: Python hands work over through calls that only copy it into a queue,
// a frame thread paced by the clock takes the queue at the start of each frame and draws every canvas something
// takes a picture of, and a watchdog says when a frame is stuck. Previews, recordings and streams get their
// pictures by copies back that the frame thread never waits for (a pixel buffer per copy and a fence that says
// when it is done), so neither side ever waits on the other's slow work, nor on the graphics card.
//
// What only Windows has stays out (each call says so and Python does that part as before): preview windows the
// engine shows itself (Python shows the copies), screen and window capture, the virtual camera's block, and frames
// kept on the card for an encoder. Browser pages and helpers' pictures come from their shared memory (shm_open),
// as on Windows. Move transitions (move.cpp) and items' own shaders (Prism, as GLSL) are drawn here as on Windows.
//
// Crash gates: a fault inside a frame ends that device, not the engine: a new one is made and given everything
// again from the engine's own copies; more than five in a minute and the engine stops and says so (faulted), and
// Python's engine takes over.
#include "phone_turn.h"  // after internal.h, as turn_hold.h
#include "turn_hold.h"
#include "compose_math.h"
#include "frame_budget.h"
#include "late_steps.h"
#include "power.h"
#include "marquee.h"
#include "gl_internal.h"
#include "media.h"
#include "visual.h"
#include "writer.h"

#include <fcntl.h>
#include <pthread.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

#include <cstdlib>
#include <algorithm>
#include <atomic>
#include <cerrno>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstdio>
#include <cstring>
#include <deque>
#include <iterator>
#include <mutex>
#include <set>
#include <stdexcept>
#include <string>
#include <thread>
#include <time.h>
#include <unordered_map>
#include <unordered_set>
#include <vector>

using namespace sc;
using namespace sc::gl;

namespace {

constexpr double HANG_S = 2.0;           // one frame this long and the watchdog reports the engine hung
constexpr int REBUILDS_PER_MINUTE = 5;   // more than this and the engine gives up (faulted)
constexpr int BUILD_TRIES = 10;          // a new device that can't be made after this many tries: faulted
constexpr int WAIT_MS = 2000;            // how long Python waits for the frame thread before giving up
constexpr int READ_WAIT_MAX_MS = 10000;  // the most sc_engine_canvas_read waits while frames still come
constexpr int FRAME_WAIT_MS = 500;       // how long a Python call waits for a frame to let go
constexpr int SC_NOT_YET = 1;            // sc_source_hold: nothing to copy yet (tried again next frame)

// The engine's clock: nanoseconds on the clock Python's time.perf_counter() reads, so the times Python hands over
// (a link's start) and the ones the engine gives back (when a frame was drawn) are on one clock. Linux:
// CLOCK_MONOTONIC (steady_clock). macOS: mach_absolute_time, which stops while the Mac sleeps; libc++'s
// steady_clock there keeps counting through sleep (a 2018 MacBook Pro was 121,548 s ahead after a few days).
int64_t qpc() {
#if defined(__APPLE__)
    return static_cast<int64_t>(clock_gettime_nsec_np(CLOCK_UPTIME_RAW));  // mach_absolute_time, in nanoseconds
#else
    return std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now().time_since_epoch())
        .count();
#endif
}

constexpr int64_t qpf() { return 1000000000; }

// How long the computer has slept since it started, in nanoseconds: the clock that counts sleep minus the one
// that doesn't. A jump means it just woke, and the first frames after a wake can wait seconds on the graphics
// card waking too (a 2018 MacBook Pro, build 49: 4.1 s), which is the computer's, not a stuck engine.
int64_t slept_ns() {
#if defined(__APPLE__)
    return static_cast<int64_t>(clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW)) -
           static_cast<int64_t>(clock_gettime_nsec_np(CLOCK_UPTIME_RAW));
#elif defined(CLOCK_BOOTTIME)
    timespec boot{}, mono{};
    clock_gettime(CLOCK_BOOTTIME, &boot);
    clock_gettime(CLOCK_MONOTONIC, &mono);
    return (static_cast<int64_t>(boot.tv_sec) - mono.tv_sec) * 1000000000 + (boot.tv_nsec - mono.tv_nsec);
#else
    return 0;
#endif
}
constexpr double WOKE_GRACE_S = 30.0;  // a long frame this soon after a wake is told as the wake, not as stuck
// The first frames after start: a software renderer (llvmpipe) or a cold driver builds its shaders here, and one
// took 2.2 s on Lichen's VM (0.6 test build 3). Told as start-up, not as stuck.
constexpr uint64_t START_FRAMES = 3;

void name_this_thread(const char *name) {
#if defined(__APPLE__)
    pthread_setname_np(name);
#else
    pthread_setname_np(pthread_self(), name);  // 15 characters at most
#endif
}

// The device is broken: the frame stops here and the engine rebuilds.
struct Gone : std::runtime_error {
    using std::runtime_error::runtime_error;
};

struct Pic {
    std::vector<uint8_t> data;
    sc_upload how{};
    bool keep = false;
};

struct DrawList {  // sc_engine_source_draws: count < 0 drops it
    int width = 0, height = 0, count = -1;
    std::vector<sc_item> items;
    bool moving = false;      // sc_engine_source_marquee: the frame thread slides part of it (marquee.h)
    sc::Marquee marquee;
    double shift_drawn = std::nan("");  // how far it had slid when last drawn (not a number before that)
};

// A list as it is drawn at `clock` (Python's perf_counter() seconds): a marquee's moving part slid there.
int draw_list_now(sc_device *dev, uint64_t id, DrawList &d, double clock) {
    if (!d.moving || d.count < 0) return sc_source_draws(dev, id, d.width, d.height, d.items.data(), d.count);
    const double shift = sc::marquee_shift(d.marquee, clock);
    std::vector<sc_item> drawn;
    sc::marquee_items(d.items, d.marquee, shift, drawn);
    d.shift_drawn = shift;
    return sc_source_draws(dev, id, d.width, d.height, drawn.data(), static_cast<int>(drawn.size()));
}

// A browser page's or a helper's pictures in its shared memory (sc_engine_source_shared): Python's
// multiprocessing.shared_memory block (app/browser_helper.py FrameSlot), "/<name>" to shm_open. A 64-byte header,
// u64 counter then u32 width, height and slot, the size of a slot at byte 32 (u64), and two slots after it. Pictures
// on the card (slot 2) are Windows' only: none come here.
//
// "fd:<descriptor>:<inode>": a Mac screen helper's file (sources/mac_screen.py), already open in this process. It
// has no header: where each picture is (BGRA, its slot, size and row length) comes from Python's reader of the
// helper's lines (sc_engine_source_shared_frame), so the 28 MB of a Retina picture never pass through Python.
struct SharedFrame {
    uint64_t seq = 0;
    uint32_t slot = 0, width = 0, height = 0, stride = 0;
    uint64_t slot_bytes = 0;
};

struct SharedPictures {
    static constexpr size_t HEADER = 64;
    std::string name;
    const uint8_t *view = nullptr;
    size_t size = 0;
    uint64_t seen = 0;
    bool said = false;  // a block that won't open is said once

    SharedPictures() = default;
    SharedPictures(const SharedPictures &) = delete;
    SharedPictures &operator=(const SharedPictures &) = delete;
    ~SharedPictures() { close(); }

    void close() {
        if (view) munmap(const_cast<uint8_t *>(view), size);
        view = nullptr;
        size = 0;
        seen = 0;
    }
    bool open(const std::string &want) {
        if (name != want) said = false;
        close();
        name = want;
        int fd = -1;
        if (want.rfind("fd:", 0) == 0) {  // the descriptor Python holds: a copy of it, if it is still that file
            unsigned long long number = 0, inode = 0;
            struct stat about {};
            if (std::sscanf(want.c_str() + 3, "%llu:%llu", &number, &inode) == 2 &&
                fstat(static_cast<int>(number), &about) == 0 && static_cast<unsigned long long>(about.st_ino) == inode)
                fd = fcntl(static_cast<int>(number), F_DUPFD_CLOEXEC, 0);
            else
                errno = EBADF;
        } else {
            const std::string path = want.empty() || want[0] == '/' ? want : "/" + want;
            fd = shm_open(path.c_str(), O_RDONLY, 0);
        }
        struct stat about {};
        if (fd >= 0 && fstat(fd, &about) == 0 && static_cast<size_t>(about.st_size) > (external() ? 0 : HEADER)) {
            void *mapped = mmap(nullptr, static_cast<size_t>(about.st_size), PROT_READ, MAP_SHARED, fd, 0);
            if (mapped != MAP_FAILED) {
                view = static_cast<const uint8_t *>(mapped);
                size = static_cast<size_t>(about.st_size);
            }
        }
        const int error = errno;
        if (fd >= 0) ::close(fd);  // the mapping stays
        if (!view) {
            if (!said) {
                said = true;
                log_line(SC_LOG_WARNING, "engine: a browser page's pictures can't be read (error " +
                                             std::to_string(error) + "); it keeps its picture");
            }
            return false;
        }
        return true;
    }
    bool external() const { return name.rfind("fd:", 0) == 0; }
    // An "fd:" block's newest picture, as Python's reader said where it is; 0 when there is none new.
    uint64_t newest_said(const SharedFrame &f, const uint8_t **data, sc_upload *how) const {
        if (!view || !f.seq || f.seq == seen) return 0;
        const uint64_t end = f.slot_bytes * f.slot + static_cast<uint64_t>(f.stride) * f.height;
        if (!f.width || !f.height || f.width > 16384 || f.height > 16384 || f.stride < f.width * 4 ||
            f.stride > 16384 * 4 + 4096 || static_cast<uint64_t>(f.stride) * f.height > f.slot_bytes || end > size)
            return 0;
        *data = view + f.slot_bytes * f.slot;
        *how = sc_upload{};
        how->format = SC_FMT_BGRA;
        how->width = static_cast<int>(f.width);
        how->height = static_cast<int>(f.height);
        how->stride = static_cast<int>(f.stride);
        return f.seq;
    }
    uint64_t counter() const {
        const uint64_t value = *reinterpret_cast<const volatile uint64_t *>(view);
        std::atomic_thread_fence(std::memory_order_acquire);
        return value;
    }
    // The counter of a picture not taken yet, with where it is and how to read it; 0 when there is none.
    uint64_t newest(const uint8_t **data, sc_upload *how) const {
        if (!view) return 0;
        const uint64_t seq = counter();
        if (seq == 0 || seq == seen) return 0;
        uint32_t head[3];
        std::memcpy(head, view + 8, sizeof head);
        const size_t room = (size - HEADER) / 2;
        uint64_t slot_bytes = 0;
        std::memcpy(&slot_bytes, view + 32, sizeof slot_bytes);
        const size_t capacity = slot_bytes > 0 && slot_bytes <= room ? static_cast<size_t>(slot_bytes) : room;
        const size_t bytes = static_cast<size_t>(head[0]) * head[1] * 4;
        if (!head[0] || !head[1] || head[0] > 16384 || head[1] > 16384 || bytes > capacity || head[2] > 1) return 0;
        *data = view + HEADER + head[2] * capacity;
        *how = sc_upload{};
        how->format = SC_FMT_RGBA;
        how->width = static_cast<int>(head[0]);
        how->height = static_cast<int>(head[1]);
        how->stride = static_cast<int>(head[0]) * 4;
        return seq;
    }
};

struct LookData {
    std::vector<float> table;
    int n = 0;
};

struct MaskData {
    std::vector<uint8_t> rgba;
    int width = 0, height = 0;
    bool luma = false;
};

struct SnapData {
    std::vector<sc_scene> scenes;
    std::vector<sc_item> items;
    std::vector<sc_effects> effects;
};

struct CanvasCfg {
    int width = 0, height = 0;
    uint64_t scene = 0;
};

struct HoldWant {  // shared: a still copy of a source's or a sprig's picture, for one frozen item
    uint64_t source = 0, scene = 0;
    uint64_t serial = 0;
};

struct TransitionCfg {  // shared: the transition Python started last on a canvas
    uint64_t from = 0;
    sc_transition how{};
    uint64_t serial = 0;
    std::shared_ptr<const sc::MovePlan> move;  // a Move's pieces (how.mode SC_TRANSITION_MOVE)
};

struct RunningTransition {  // the frame thread's
    uint64_t from = 0;
    sc_transition how{};
    std::shared_ptr<const sc::MovePlan> move;
    double start = 0;
    uint64_t serial = 0;
    bool on = false;
};

struct Watch {  // shared: what Python asked for and the newest picture
    int width = 0, height = 0, max_fps = 0;
    std::vector<uint8_t> latest;
    int latest_w = 0, latest_h = 0;
    double drawn = 0;
    uint64_t seq = 0;
};

// A copy on its way back from the card: a pixel buffer the picture is read into, and a fence after it. Made, used
// and dropped with the device's context current (the frame thread's, or the destroyer's after it stopped).
struct Copy {
    GLuint buffer = 0;
    size_t bytes = 0;
    GLsync fence = nullptr;
    bool pending = false;
    double drawn = 0;
    uint64_t serial = 0;
    int width = 0, height = 0;
    std::vector<float> moved;  // an output's: where its frame changed (OutFrame::moved)

    Copy() = default;
    Copy(const Copy &) = delete;
    Copy &operator=(const Copy &) = delete;
    ~Copy() { reset(); }
    void reset() {
        if (fence) glDeleteSync(fence);
        if (buffer) glDeleteBuffers(1, &buffer);
        forget();
    }
    void forget() {  // its context is gone: the objects went with it
        fence = nullptr;
        buffer = 0;
        bytes = 0;
        pending = false;
    }
    // A buffer of `want` bytes bound as the pack buffer.
    void bind_for(size_t want) {
        if (!buffer) glGenBuffers(1, &buffer);
        glBindBuffer(GL_PIXEL_PACK_BUFFER, buffer);
        if (bytes != want) {
            glBufferData(GL_PIXEL_PACK_BUFFER, static_cast<GLsizeiptr>(want), nullptr, GL_STREAM_READ);
            bytes = want;
        }
    }
    void mark() {
        if (fence) glDeleteSync(fence);
        fence = glFenceSync(GL_SYNC_GPU_COMMANDS_COMPLETE, 0);
        pending = true;
    }
};

// A target whose context is gone: its objects went with it, nothing to delete.
void forget_target(Target &t) {
    t.fbo = 0;
    t.texture.id = 0;
    t.texture.width = t.texture.height = 0;
}

// Whether the card has reached a fence. Never waits.
bool reached(GLsync fence) {
    if (!fence) return true;
    const GLenum r = glClientWaitSync(fence, 0, 0);
    return r == GL_ALREADY_SIGNALED || r == GL_CONDITION_SATISFIED || r == GL_WAIT_FAILED;
}

// A finished copy's bytes, lent to `use(bytes, count)` where they lie; false when they couldn't be read.
template <class Use>
bool lend(Copy &c, Use &&use) {
    glBindBuffer(GL_PIXEL_PACK_BUFFER, c.buffer);
    const void *mapped = glMapBufferRange(GL_PIXEL_PACK_BUFFER, 0, static_cast<GLsizeiptr>(c.bytes), GL_MAP_READ_BIT);
    const bool ok = mapped != nullptr;
    if (ok) {
        use(static_cast<const uint8_t *>(mapped), c.bytes);
        glUnmapBuffer(GL_PIXEL_PACK_BUFFER);
    }
    glBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
    if (c.fence) glDeleteSync(c.fence);
    c.fence = nullptr;
    c.pending = false;
    return ok;
}

// A finished copy's bytes into `out` (resized); false when it couldn't be read.
bool collect(Copy &c, std::vector<uint8_t> &out) {
    return lend(c, [&](const uint8_t *bytes, size_t count) { out.assign(bytes, bytes + count); });
}

struct Reader {  // the frame thread's: a small picture of a canvas and three copies of it on their way back
    Target target;
    Copy copies[3];
    int next = 0;
    int64_t last = 0;
    uint64_t copied = 0;  // the canvas drawing (sc_engine::drawings) the last copy was made from; 0 none
    void reset() {
        target.reset();
        for (Copy &c : copies) c.reset();
        next = 0;
        last = 0;
        copied = 0;
    }
    void forget_all() {
        forget_target(target);
        for (Copy &c : copies) c.forget();
        next = 0;
        last = 0;
        copied = 0;
    }
};

struct OutFrame {
    std::vector<uint8_t> data;
    double drawn = 0;
    std::vector<float> moved;  // where it changed since the output's last frame (sc::writer_regions; empty: no hint)
};

// An output linked to a writer (sc_engine_output_link): the frame thread hands it each finished frame itself.
struct Link {
    std::mutex use;                // held while a frame is handed over (and to change the fields below)
    std::shared_ptr<void> writer;  // the writer's insides (writer.h); empty once the link ended
    double start = 0, fill = 0;
    int fps_num = 30, fps_den = 1;
    int64_t last = -1;  // the last frame number handed over
    bool keep = false;  // still queue frames for sc_engine_output_take
    std::atomic<bool> ended{false};
};

struct Output {  // shared: an output Python asked for and its finished frames
    int width = 0, height = 0, scale = 0;
    bool share = false;   // asked for frames on the card: there are none here (sc_engine_output_take_texture)
    uint64_t serial = 0;  // bumped on every change: frames made for an older setting are let go
    std::deque<OutFrame> ready;
    std::vector<std::vector<uint8_t>> spare;  // buffers to reuse
    uint64_t dropped = 0;
    std::shared_ptr<Link> link;  // the writer it feeds itself, if any
};

// engine.cpp's numbering, word for word: a finished frame numbered as Python's recorder numbers its frames
// (output/recorder.py _assign_pts): a draw a little late still gets the next number, a spare draw (a 60 fps
// canvas, a 30 fps file) is skipped, a draw really late leaves a gap, and a gap up to `fill` seconds is filled
// with this picture. The frame numbers a draw at `drawn` fills (first .. pts), or false for a spare draw.
bool frame_numbers(double start, int fps_num, int fps_den, int64_t last, double fill, double drawn, int64_t &first,
                   int64_t &pts) {
    const double fps = static_cast<double>(fps_num) / fps_den;
    const double x = (drawn - start) * fps;
    const int64_t expected = last + 1;
    if (x < static_cast<double>(expected) - 0.4) return false;
    if (last < 0) {
        pts = std::max<int64_t>(0, static_cast<int64_t>(std::floor(x + 0.3)));
    } else {
        pts = x < static_cast<double>(expected) + 0.9 ? expected : std::llround(x);
    }
    first = pts;
    if (last >= 0 && pts - last > 1 && static_cast<double>(pts - last - 1) <= fill * fps) first = last + 1;
    return true;
}

// What the writer said about a frame: the numbering goes on, or the link ends. `use` must be held.
void link_result(Link &l, int r, int64_t pts) {
    if (r == SC_WRITER_LATE) {
        l.last = std::max(pts, sc::writer_last(l.writer));
    } else if (r == SC_OK || r == SC_WRITER_DROPPED) {
        l.last = pts;
    } else {  // finished, failed, or not its size any more: the link ends
        sc::log_line(r == SC_WRITER_REFUSED ? SC_LOG_DEBUG : SC_LOG_WARNING,
                     r == SC_WRITER_REFUSED ? "output link: the writer is done; link ended"
                                            : "output link: the frame doesn't fit the writer (size); link ended");
        l.writer.reset();
        l.ended = true;
    }
}

// Hands a finished frame to a linked writer. Returns whether the frame should also be queued for Python (keep).
// Never throws: a link that fails just ends.
bool hand_over(Link &l, const OutFrame &f, const uint8_t *nv12, int w, int h) {
    std::lock_guard<std::mutex> hold(l.use);
    if (!l.writer) return true;
    try {
        int64_t first = 0, pts = 0;
        if (!frame_numbers(l.start, l.fps_num, l.fps_den, l.last, l.fill, f.drawn, first, pts)) return l.keep;
        sc::writer_regions(l.writer, f.moved.data(), static_cast<int>(f.moved.size() / 4));
        link_result(l, sc::writer_feed(l.writer, nv12, w, h, first, pts), pts);
        if (l.ended) return true;
    } catch (...) {
        sc::log_line(SC_LOG_WARNING, "output link: handing a frame to the writer failed; link ended");
        l.writer.reset();
        l.ended = true;
        return true;
    }
    return l.keep;
}

// SPRIGCAST_COPY_STREAM_PICTURES_TWICE=1: a writer's pictures through a buffer of the engine's own, as before.
bool copy_twice() {
    static const bool on = [] {
        const char *value = std::getenv("SPRIGCAST_COPY_STREAM_PICTURES_TWICE");
        return value && *value && *value != '0';
    }();
    return on;
}

struct OutputWant {  // the frame thread's copy of what Python asked for
    int width = 0, height = 0, scale = 0;
    uint64_t serial = 0;
    bool share = false;
    std::shared_ptr<Link> link;
};

struct OutReader {  // the frame thread's: an output's two planes and three copies of them on their way back
    Target y, uv;
    Copy copies[3];
    int next = 0;
    // output_due's: the frame number the last draw for a linked writer got (the link's own `last` lags while that
    // frame is still on its way back), and the writer and start it was counted for.
    int64_t due_last = -1;
    const void *due_writer = nullptr;
    double due_start = 0;
    uint64_t moved_since = 0;  // the device frame its last frame was drawn in (sc::gl::canvas_moved)
    void reset() {
        y.reset();
        uv.reset();
        for (Copy &c : copies) c.reset();
        next = 0;
        due_last = -1;
        due_writer = nullptr;
        due_start = 0;
    }
    void forget_all() {
        forget_target(y);
        forget_target(uv);
        for (Copy &c : copies) c.forget();
        next = 0;
        due_last = -1;
        due_writer = nullptr;
        due_start = 0;
    }
};

// How far behind the card may be before frames go undrawn for it (card_behind), and the most frames marked at once.
constexpr double CARD_BEHIND_S = 0.1;
constexpr int CARD_MARKS = 8;
constexpr double CARD_WAIT_MAX_S = 2.0;
constexpr double SLOW_FRAME_S = 0.25;
constexpr double CARD_SAID_EVERY_S = 10.0;

}  // namespace

struct sc_engine {
    int adapter = -1, flags = 0;
    int64_t born = 0;

    // ---- shared with Python's threads: guarded by `state` ----
    std::mutex state;
    std::condition_variable changed;  // a frame finished
    int rate_num = 60, rate_den = 1;
    bool rate_changed = true;
    CanvasCfg canvases[SC_ENGINE_CANVASES];
    Watch watches[SC_ENGINE_CANVASES];
    TransitionCfg transitions[SC_ENGINE_CANVASES];
    Output outputs[SC_ENGINE_CANVASES][SC_ENGINE_OUTPUTS];
    std::unordered_map<uint64_t, Pic> uploads;                  // the newest picture per source, not yet sent
    std::unordered_map<uint64_t, std::vector<uint8_t>> spare;   // buffers to reuse for the next picture
    std::set<uint64_t> forgets;
    std::unordered_map<uint64_t, std::shared_ptr<void>> medias;  // sources shown straight from a media player
    std::unordered_map<uint64_t, std::pair<int, int>> media_sizes;
    std::unordered_map<uint64_t, std::pair<int, int>> media_sized;  // frame thread: the size its picture has now
    std::unordered_map<uint64_t, sc::TurnHold> turns;  // turned videos held a moment (turn_hold.h)
    std::unordered_map<uint64_t, sc::TurnDraw> turn_draws;  // phones that say which way they're turned (phone_turn.h)
    const bool turn_hold_on = sc::turn_hold_allowed();
    std::unordered_map<uint64_t, std::string> shareds;           // sources shown from another process's memory
    std::set<uint64_t> shared_held;  // shareds held still (a freeze): their pictures taken, not shown
    std::unordered_map<uint64_t, SharedFrame> shared_frames;    // "fd:" shareds: where the newest picture is
    std::unordered_map<uint64_t, std::shared_ptr<void>> visuals; // sources an audio visualizer draws (visual.cpp)
    std::unordered_map<uint64_t, DrawList> draws;                // the newest list per source, not yet sent
    std::unordered_map<uint64_t, LookData> looks;
    std::unordered_map<uint64_t, MaskData> masks;
    std::unordered_map<uint64_t, std::string> shaders;  // items' own shaders (GLSL), "" = forget it
    std::shared_ptr<const SnapData> snapshot;
    bool snapshot_new = false;
    int fault = 0;
    sc_engine_stats stats{};
    sc::FrameBudget budget;  // the frame thread's (frame_budget.h); its step is copied into stats
    sc::PowerWatch power;    // the frame thread's (power.h): battery and heat
    uint64_t budget_late = 0;  // stats.late when the budget was last fed
    sc::LateSteps late_steps;  // the frame thread's (late_steps.h): where late frames' time went, once a minute
    int64_t frame_due_at = 0, frame_began = 0;  // this frame's time on the grid and when its drawing began
    std::unordered_map<uint64_t, HoldWant> holds;  // still copies asked for (sc_engine_source_hold), by their id
    uint64_t hold_serial = 0;
    int read_asks[SC_ENGINE_CANVASES] = {};  // frames each canvas is still drawn for a sc_engine_canvas_read
    // sc_engine_canvas_read, done by the frame thread (no OpenGL on Python's threads, whose own context it would
    // knock off: Python's compositor draws there): the ask's number, the frame from which it is read, the answer.
    uint64_t read_asked[SC_ENGINE_CANVASES] = {}, read_done[SC_ENGINE_CANVASES] = {};
    uint64_t read_from[SC_ENGINE_CANVASES] = {};
    std::vector<uint8_t> read_pixels[SC_ENGINE_CANVASES];
    int read_code[SC_ENGINE_CANVASES] = {};
    uint64_t read_ticket = 0;
    std::unordered_map<uint64_t, uint32_t> redrawn_by;  // sc_engine_redraws_take
    // Next-level item 15: the frame thread's own time on each source's pictures (sc_engine_costs_take). cost_*
    // are the frame thread's; costs is under `state`, added to once a frame.
    uint64_t cost_id = 0;
    int64_t cost_from = 0;
    std::unordered_map<uint64_t, int64_t> cost_run, costs;
    int made = 1;  // sc_engine_create's answer from the frame thread: 1 until it has tried to make the device

    // ---- the frame thread's own (canvas reads borrow them under `frame`) ----
    std::timed_mutex frame;  // held by a frame; Python's calls that need it wait 0.5 s at most
    sc_device *dev = nullptr;
    sc_canvas *gpu[SC_ENGINE_CANVASES] = {};
    uint64_t drawings[SC_ENGINE_CANVASES] = {};  // each canvas's drawings so far: previews copy only new ones
    // Next-level item 7: each canvas's bloom as last drawn, and the device frame it was last drawn whole (a switch,
    // a transition, its first picture): what moved since an output's last frame is only told after that.
    uint64_t moved_scene[SC_ENGINE_CANVASES] = {};
    uint64_t whole_at[SC_ENGINE_CANVASES] = {};
    std::unordered_map<uint64_t, uint64_t> holds_made;  // still copy -> the ask (HoldWant.serial) it was made for
    uint32_t canvas_draws = 0;
    struct Still {  // a canvas whose picture is still the one drawn last (engine.cpp's)
        bool valid = false;
        uint64_t scene = 0;
        int64_t drawn = 0;
        uint64_t why = 0;
    };
    Still still[SC_ENGINE_CANVASES];
    Reader readers[SC_ENGINE_CANVASES];
    OutReader out_readers[SC_ENGINE_CANVASES][SC_ENGINE_OUTPUTS];
    RunningTransition running[SC_ENGINE_CANVASES];
    std::unordered_map<uint64_t, Pic> kept_sources;
    std::unordered_map<uint64_t, DrawList> kept_draws;
    std::unordered_map<uint64_t, std::pair<const void *, uint64_t>> media_seen;  // source -> (player, serial taken)
    std::unordered_map<uint64_t, SharedPictures> shared_open;
    std::unordered_map<uint64_t, LookData> kept_looks;
    std::unordered_map<uint64_t, MaskData> kept_masks;
    std::unordered_map<uint64_t, std::string> kept_shaders;
    std::shared_ptr<const SnapData> kept_snapshot;
    std::deque<int64_t> rebuild_times;
    bool lost = false;
    int build_failures = 0;
    int64_t next_build = 0;
    // The card's own pace (card_behind): a fence after each frame's work, and when it was put there (0: reached).
    GLsync frame_marks[CARD_MARKS] = {};
    int64_t frame_marked[CARD_MARKS] = {};
    int64_t behind_since = 0;
    bool frame_held = false;
    uint64_t held_frames = 0, held_of = 0;
    int64_t held_said = 0;

    // ---- threads ----
    std::mutex poke_lock;
    std::condition_variable poke;  // something changed or the engine stops: look again now
    bool poked = false;
    std::thread threads[2];
    std::atomic<bool> stop{false};
    std::atomic<bool> dead{false};
    std::atomic<int64_t> tick_started{0};
    std::atomic<bool> hung{false};
    std::atomic<bool> hung_at_wake{false};  // that long frame came right after the computer woke from sleep
    std::atomic<bool> hung_quiet{false};  // that long frame wasn't said (on the CPU, one said within the minute)
    std::atomic<bool> on_cpu{false};  // the device draws on a software renderer (llvmpipe): long frames are its pace
    std::atomic<const char *> doing{"between frames"};
    // The frame thread's own: which step of this frame took longest, for the slow-frame line.
    const char *step_what = nullptr, *slowest_what = nullptr;
    int64_t step_start = 0, slowest = 0, slow_said = 0;
    std::atomic<uint64_t> doing_id{0};
};

namespace {

sc_snapshot view_of(const SnapData &s) {
    sc_snapshot v{};
    v.scenes = s.scenes.data();
    v.scene_count = static_cast<int>(s.scenes.size());
    v.items = s.items.data();
    v.item_count = static_cast<int>(s.items.size());
    v.effects = s.effects.data();
    v.effects_count = static_cast<int>(s.effects.size());
    return v;
}

double qpc_ms(int64_t ticks) { return static_cast<double>(ticks) * 1000.0 / static_cast<double>(qpf()); }

void at(sc_engine &e, const char *what, uint64_t id = 0) {
    const int64_t now = qpc();
    if (sc::late_steps_on()) e.late_steps.step(what, qpc_ms(now), id);
    if (e.step_what && now - e.step_start > e.slowest) {
        e.slowest = now - e.step_start;
        e.slowest_what = e.step_what;
    }
    e.step_what = what;
    e.step_start = now;
    if (e.cost_id) {
        e.cost_run[e.cost_id] += now - e.cost_from;
        e.cost_id = 0;
    }
    e.doing_id.store(id, std::memory_order_relaxed);
    e.doing.store(what, std::memory_order_release);
}

// A step for one source: its time until the next step is put down to it (sc_engine_costs_take).
void at_source(sc_engine &e, const char *what, uint64_t id) {
    at(e, what, id);
    if (sc::source_costs_on()) {
        e.cost_id = id;
        e.cost_from = e.step_start;
    }
}

// An engine call's answer, from the frame thread: a bad value was already logged and the frame goes on; a
// faulted device ends the frame and the engine rebuilds.
void check(int code) {
    switch (code) {
    case SC_OK:
    case SC_ERR_ARGUMENT:
    case SC_ERR_DEVICE:          // one thing couldn't be made (too big, out of video memory): the rest goes on
    case SC_ERR_OUT_OF_MEMORY:
    case SC_ERR_SHADER:
        return;
    default:
        throw Gone(sc_last_error());
    }
}

// An OpenGL error after a step of the frame: out of memory is said and the frame goes on; anything else is a bug or
// a broken driver, and the device is made again.
void gl_check(const char *what) {
    const GLenum error = glGetError();
    if (error == GL_NO_ERROR) return;
    if (error == GL_OUT_OF_MEMORY) {
        log_line(SC_LOG_WARNING, std::string("engine: ") + what + ": the graphics card is out of memory");
        return;
    }
    throw Gone(std::string(what) + ": OpenGL error " + std::to_string(error));
}

void wake(sc_engine *e) {
    {
        std::lock_guard<std::mutex> lock(e->poke_lock);
        e->poked = true;
    }
    e->poke.notify_all();
}

// Lets go of the device and everything made on it. Runs with no frame under way.
void drop_gpu(sc_engine &e) {
    e.media_seen.clear();  // a new device gets each player's picture again
    e.turn_draws.clear();  // and turned phones go through a hidden source on it again
    for (auto &[id, block] : e.shared_open) block.seen = 0;
    if (e.dev) {
        {
            Current current(*e.dev->context);
            if (current.ok()) {
                for (auto &r : e.readers) r.reset();
                for (auto &row : e.out_readers)
                    for (auto &r : row) r.reset();
                for (int k = 0; k < CARD_MARKS; ++k) {
                    if (e.frame_marks[k]) glDeleteSync(e.frame_marks[k]);
                    e.frame_marks[k] = nullptr;
                    e.frame_marked[k] = 0;
                }
            } else {  // the context is gone with the driver: its objects go with it, forgotten here
                for (auto &r : e.readers) r.forget_all();
                for (auto &row : e.out_readers)
                    for (auto &r : row) r.forget_all();
                for (int k = 0; k < CARD_MARKS; ++k) {
                    e.frame_marks[k] = nullptr;
                    e.frame_marked[k] = 0;
                }
            }
        }
        for (auto &c : e.gpu) {
            sc_canvas_destroy(c);
            c = nullptr;
        }
        sc_device_destroy(e.dev);
        e.dev = nullptr;
    }
    e.behind_since = 0;
}

void give_up(sc_engine &e, const std::string &why) {
    drop_gpu(e);
    e.kept_sources.clear();
    e.kept_draws.clear();
    e.kept_looks.clear();
    e.kept_masks.clear();
    e.kept_shaders.clear();
    e.kept_snapshot.reset();
    e.dead.store(true);
    {
        std::lock_guard<std::mutex> lock(e.state);
        e.stats.faulted = 1;
        e.uploads.clear();
        e.spare.clear();
        e.looks.clear();
        e.masks.clear();
        e.shaders.clear();
    }
    log_line(SC_LOG_ERROR, "engine: " + why + "; the engine has stopped (SprigCast's own engine takes over)");
    e.changed.notify_all();
}

void teardown(sc_engine &e, const std::string &why) {
    log_line(SC_LOG_ERROR, "engine: " + why + "; rebuilding the device");
    drop_gpu(e);
    e.lost = true;
    const int64_t now = qpc();
    e.rebuild_times.push_back(now);
    while (!e.rebuild_times.empty() && now - e.rebuild_times.front() > 60 * qpf()) e.rebuild_times.pop_front();
    if (static_cast<int>(e.rebuild_times.size()) > REBUILDS_PER_MINUTE)
        give_up(e, "more than " + std::to_string(REBUILDS_PER_MINUTE) + " rebuilds in a minute");
}

// Draws a tiny bloom (one plain picture) and its NV12 planes once on a new device, then lets them go. Software
// renderers (Mesa's llvmpipe, Apple's) build a shader for the textures it is drawn with on its first draw: over
// 2 s on CI machines, which inside a frame stalled every reader. Here it happens while the device is made.
void warm(sc_device &dev) {
    Current current(*dev.context);
    if (!current.ok() || dev.warm_up() != SC_OK) return;
    constexpr uint64_t WARM_SOURCE = ~0ull - 1, WARM_SCENE = ~0ull - 2;
    const uint8_t pixels[2 * 2 * 4] = {200, 120, 40, 255, 40, 200, 120, 255, 120, 40, 200, 255, 255, 255, 255, 128};
    sc_upload how{};
    how.format = SC_FMT_RGBA;
    how.width = how.height = 2;
    how.stride = 8;
    if (sc_source_upload(&dev, WARM_SOURCE, pixels, &how) != SC_OK) return;
    // And one of each other kind of texture a bloom draws, so the first real bloom finds the driver's versions of
    // the shader for them made: a camera's or video's planes (one 8-bit channel, I420 and with alpha), a capture's
    // BGRA (swizzled) and a picture's RGB. Maple's Mac, 0.6 test build 5: the first bloom took 456 ms, "most of it
    // drawing a bloom", after the warm-up had drawn RGBA only.
    constexpr uint64_t WARM_I420 = ~0ull - 3, WARM_I420A = ~0ull - 4, WARM_BGRA = ~0ull - 5, WARM_RGB = ~0ull - 6;
    const uint8_t planes[4 * 10] = {16,  80,  160, 235, 16,  80,  160, 235, 16,  80,  160, 235, 16,  80,
                                    160, 235, 90,  160, 120, 200, 110, 60,  140, 100, 255, 255, 255, 255,
                                    255, 200, 150, 100, 255, 255, 255, 255, 128, 128, 128, 128};
    const uint8_t rgb[2 * 2 * 3] = {200, 120, 40, 40, 200, 120, 120, 40, 200, 255, 255, 255};
    std::vector<uint64_t> kinds{WARM_SOURCE};
    auto add = [&](uint64_t id, int format, int width, int height, int stride, const uint8_t *data) {
        sc_upload other{};
        other.format = format;
        other.width = width;
        other.height = height;
        other.stride = stride;
        other.yuv[0] = 0.2126f;
        other.yuv[1] = 0.0722f;
        if (sc_source_upload(&dev, id, data, &other) == SC_OK) kinds.push_back(id);
    };
    add(WARM_I420, SC_FMT_I420, 4, 6, 4, planes);
    add(WARM_I420A, SC_FMT_I420A, 4, 10, 4, planes);
    add(WARM_BGRA, SC_FMT_BGRA, 2, 2, 8, pixels);
    add(WARM_RGB, SC_FMT_RGB, 2, 2, 6, rgb);
    std::vector<sc_item> items(kinds.size());
    for (size_t i = 0; i < kinds.size(); ++i) {
        sc_item &item = items[i];
        item.source = kinds[i];
        item.scale = 1.0f;
        item.scale_y = -1.0f;
        item.fade = 1.0f;
        item.effects = -1;
    }
    sc_scene scene{WARM_SCENE, 16, 16, 0, static_cast<int>(items.size())};
    sc_snapshot snap{&scene, 1, items.data(), static_cast<int>(items.size()), nullptr, 0};
    sc_canvas *canvas = nullptr;
    if (sc_snapshot_set(&dev, &snap) == SC_OK && sc_canvas_create(&dev, 16, 16, &canvas) == SC_OK) {
        if (sc_canvas_render(canvas, WARM_SCENE, 0.0) == SC_OK) {
            Target y, uv;
            draw_nv12(*canvas, y, uv, 16, 16, 0);
            // Read back as the outputs and previews do (into a pack buffer, RED + RG planes, then RGBA): a driver
            // may build its copy path on the first such read (Maple's Mac, 0.6 test build 4: a 394-476 ms frame
            // right as the virtual camera's first output started).
            if (y.fbo && uv.fbo) {
                GLuint buffer = 0;
                glGenBuffers(1, &buffer);
                glBindBuffer(GL_PIXEL_PACK_BUFFER, buffer);
                glBufferData(GL_PIXEL_PACK_BUFFER, 16 * 16 * 4, nullptr, GL_STREAM_READ);
                glPixelStorei(GL_PACK_ALIGNMENT, 1);
                glPixelStorei(GL_PACK_ROW_LENGTH, 0);
                glBindFramebuffer(GL_READ_FRAMEBUFFER, y.fbo);
                glReadPixels(0, 0, 16, 16, GL_RED, GL_UNSIGNED_BYTE, nullptr);
                glBindFramebuffer(GL_READ_FRAMEBUFFER, uv.fbo);
                glReadPixels(0, 0, 8, 8, GL_RG, GL_UNSIGNED_BYTE, reinterpret_cast<void *>(16 * 16));
                glBindFramebuffer(GL_READ_FRAMEBUFFER, canvas->target.fbo);
                glReadPixels(0, 0, 16, 16, GL_RGBA, GL_UNSIGNED_BYTE, nullptr);
                glBindFramebuffer(GL_READ_FRAMEBUFFER, 0);
                if (const void *mapped = glMapBufferRange(GL_PIXEL_PACK_BUFFER, 0, 16 * 16 * 4, GL_MAP_READ_BIT)) {
                    (void)mapped;
                    glUnmapBuffer(GL_PIXEL_PACK_BUFFER);
                }
                glBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
                glDeleteBuffers(1, &buffer);
            }
        }
        glFinish();
        sc_canvas_destroy(canvas);
    }
    const sc_snapshot none{nullptr, 0, nullptr, 0, nullptr, 0};
    sc_snapshot_set(&dev, &none);
    for (uint64_t id : kinds) sc_source_forget(&dev, id);
    while (glGetError() != GL_NO_ERROR) {
    }
}

// warm(), timed in the log. On every device the frame thread makes: its first one too (until build 9 only a
// device made again after a fault was warmed, so a Mac's first bloom took 633 ms "drawing a bloom" and the log
// had no "shaders made ready" line). Off switch: SPRIGCAST_NO_FIRST_WARM=1 (the first device only).
// What draws, in the log's words: "the graphics card", or on a software renderer "the CPU's drawing (llvmpipe)" (its
// GL_RENDERER up to the first bracket). Linux with no graphics card said "the graphics card's shaders made ready"
// and "the graphics card is behind" (Lichen's VM, build 19); the user wants each system said in its own words.
std::string drawer(const sc_device *dev) {
    if (!dev || !dev->context || !dev->context->software) return "the graphics card";
    std::string name = dev->context->renderer.substr(0, dev->context->renderer.find(" ("));
    return "the CPU's drawing (" + (name.empty() ? std::string("no graphics card") : name) + ")";
}

void warm_and_say(sc_device &dev) {
    const int64_t warm_from = qpc();
    warm(dev);
    const std::string ms = std::to_string(static_cast<int>((qpc() - warm_from) * 1000 / qpf()));
    if (dev.context && dev.context->software)
        log_line(SC_LOG_INFO, "engine: shaders made ready in " + ms + " ms (" + drawer(&dev) + ")");
    else
        log_line(SC_LOG_INFO, "engine: the graphics card's shaders made ready in " + ms + " ms");
}

bool first_warm_on() {
    const char *off = std::getenv("SPRIGCAST_NO_FIRST_WARM");
    return !(off && *off && *off != '0');
}

// Makes the device (again). After a fault, gives it back everything the engine kept.
bool build(sc_engine &e) {
    const int64_t now = qpc();
    if (now < e.next_build) return false;
    sc_device *made = nullptr;
    const int code = sc_device_create(e.adapter, e.flags, &made);
    if (code != SC_OK) {
        ++e.build_failures;
        if (e.build_failures >= BUILD_TRIES) {
            give_up(e, "no OpenGL device after " + std::to_string(BUILD_TRIES) + " tries");
            return false;
        }
        e.next_build = now + qpf() * std::min(e.build_failures, 5);  // 1 s, 2 s ... 5 s apart
        return false;
    }
    e.dev = made;
    e.on_cpu = made->context && made->context->software;
    e.build_failures = 0;
    warm_and_say(*made);
    e.holds_made.clear();
    if (e.lost) {
        e.lost = false;
        for (auto &[id, pic] : e.kept_sources) check(sc_source_upload(e.dev, id, pic.data.data(), &pic.how));
        for (auto &[id, d] : e.kept_draws)
            check(draw_list_now(e.dev, id, d, static_cast<double>(qpc()) / static_cast<double>(qpf())));
        for (auto &[id, look] : e.kept_looks) check(sc_look_set(e.dev, id, look.table.data(), look.n));
        for (auto &[id, m] : e.kept_masks)
            check(sc_mask_set(e.dev, id, m.rgba.data(), m.width, m.height, m.luma ? 1 : 0));
        for (auto &[id, text] : e.kept_shaders)
            check(sc_shader_set(e.dev, id, text.data(), static_cast<int>(text.size())));
        if (e.kept_snapshot) {
            sc_snapshot v = view_of(*e.kept_snapshot);
            check(sc_snapshot_set(e.dev, &v));
        }
        int rebuilds;
        {
            std::lock_guard<std::mutex> lock(e.state);
            rebuilds = ++e.stats.rebuilds;
        }
        log_line(SC_LOG_WARNING, "engine: the device is rebuilt (rebuild " + std::to_string(rebuilds) +
                                     "); kept pictures, looks, shapes and the snapshot are back");
    }
    return true;
}

bool picture_due(int max_fps, int64_t last, int64_t now) {
    return !(max_fps > 0 && last && (now - last) < qpf() * 9 / (10 * max_fps));
}

// Whether the card is behind (engine.cpp's card_behind, with fences): work handed to it CARD_BEHIND_S ago still
// isn't done, or CARD_MARKS frames wait. Then this frame draws nothing new, so the work waiting on the card never
// grows without end; after CARD_WAIT_MAX_S one is drawn all the same.
bool card_behind(sc_engine &e, int64_t now) {
    bool room = false;
    int64_t oldest = 0;
    for (int k = 0; k < CARD_MARKS; ++k) {
        if (e.frame_marked[k] && reached(e.frame_marks[k])) {
            glDeleteSync(e.frame_marks[k]);
            e.frame_marks[k] = nullptr;
            e.frame_marked[k] = 0;
        }
        if (!e.frame_marked[k]) room = true;
        else if (!oldest || e.frame_marked[k] < oldest) oldest = e.frame_marked[k];
    }
    const double f = static_cast<double>(qpf());
    if (room && (!oldest || static_cast<double>(now - oldest) < CARD_BEHIND_S * f)) {
        e.behind_since = 0;
        return false;
    }
    if (!e.behind_since) e.behind_since = now;
    if (static_cast<double>(now - e.behind_since) < CARD_WAIT_MAX_S * f) return true;
    e.behind_since = now;
    return false;
}

void mark_frame(sc_engine &e, int64_t now) {
    for (int k = 0; k < CARD_MARKS; ++k) {
        if (e.frame_marked[k]) continue;
        e.frame_marks[k] = glFenceSync(GL_SYNC_GPU_COMMANDS_COMPLETE, 0);
        e.frame_marked[k] = e.frame_marks[k] ? std::max<int64_t>(1, now) : 0;
        return;
    }
}

void say_held(sc_engine &e, int64_t now) {
    ++e.held_of;
    if (e.frame_held) ++e.held_frames;
    if (!e.held_said) e.held_said = now;
    if (static_cast<double>(now - e.held_said) < CARD_SAID_EVERY_S * static_cast<double>(qpf())) return;
    if (e.held_frames) {
        char line[260];
        std::snprintf(line, sizeof line,
                      "engine: %s is behind: %llu of the last %llu frames weren't drawn, so it could catch up",
                      drawer(e.dev).c_str(), static_cast<unsigned long long>(e.held_frames),
                      static_cast<unsigned long long>(e.held_of));
        log_line(SC_LOG_INFO, line);
    }
    e.held_said = now;
    e.held_frames = e.held_of = 0;
}

// A watched canvas: collect the copies that are done, then (when one is due) draw the small picture and start its
// copy back, never waiting on the card. hold: only collect.
void read_back(sc_engine &e, int index, const sc_canvas *canvas, const Watch &want, double seconds, int64_t now,
               bool hold) {
    Reader &r = e.readers[index];
    if (!canvas || want.width <= 0) {
        r.reset();
        return;
    }
    at(e, "read-back: collecting finished copies", static_cast<uint64_t>(index) + 1);
    for (int k = 0; k < 3; ++k) {  // oldest first
        Copy &c = r.copies[(r.next + k) % 3];
        if (!c.pending) continue;
        if (!reached(c.fence)) break;
        std::vector<uint8_t> picture;
        {
            std::lock_guard<std::mutex> st(e.state);
            picture.swap(e.watches[index].latest);  // reuse the last buffer
        }
        if (!collect(c, picture)) {
            log_line(SC_LOG_WARNING, "engine: a canvas picture's copy couldn't be read");
            continue;
        }
        std::lock_guard<std::mutex> st(e.state);
        Watch &out = e.watches[index];
        out.latest.swap(picture);
        out.latest_w = c.width;
        out.latest_h = c.height;
        out.drawn = c.drawn;
        ++out.seq;
    }
    if (hold || !picture_due(e.budget.cap(want.max_fps), r.last, now)) return;
    if (r.target.width() != want.width || r.target.height() != want.height) {
        r.reset();
        check(make_target(want.width, want.height, r.target));
        if (!r.target.fbo) return;
    }
    // A still canvas (kept, not drawn again) gives nothing new: no copy, so Python paints nothing either.
    if (r.copied == e.drawings[index]) return;
    Copy &c = r.copies[r.next];
    if (c.pending) return;  // all three still on their way: the card is behind, skip this one
    at(e, "read-back: drawing the small picture", static_cast<uint64_t>(index) + 1);
    // Shrunk (or grown) as the compositor samples, bilinear; canvas row 0 stays row 0.
    glBindFramebuffer(GL_READ_FRAMEBUFFER, canvas->target.fbo);
    glBindFramebuffer(GL_DRAW_FRAMEBUFFER, r.target.fbo);
    glBlitFramebuffer(0, 0, canvas->width, canvas->height, 0, 0, want.width, want.height, GL_COLOR_BUFFER_BIT,
                      canvas->width == want.width && canvas->height == want.height ? GL_NEAREST : GL_LINEAR);
    glBindFramebuffer(GL_DRAW_FRAMEBUFFER, 0);
    at(e, "read-back: starting its copy", static_cast<uint64_t>(index) + 1);
    glBindFramebuffer(GL_READ_FRAMEBUFFER, r.target.fbo);
    c.bind_for(static_cast<size_t>(want.width) * want.height * 4);
    glPixelStorei(GL_PACK_ALIGNMENT, 1);
    glPixelStorei(GL_PACK_ROW_LENGTH, 0);
    glReadPixels(0, 0, want.width, want.height, GL_RGBA, GL_UNSIGNED_BYTE, nullptr);
    glBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
    glBindFramebuffer(GL_READ_FRAMEBUFFER, 0);
    c.mark();
    c.drawn = seconds;
    c.width = want.width;
    c.height = want.height;
    r.next = (r.next + 1) % 3;
    r.last = now;
    r.copied = e.drawings[index];
    gl_check("Copying a canvas back");
}

// Next-level item 7: where the frame just drawn for a linked output changed since that output's last one (boxes for
// sc::writer_regions; empty: no hint), and `since` moved on to this frame. Only for an output a writer takes.
void moved_since_last(sc_engine &e, int index, int slot, const sc_canvas &canvas, uint64_t &since,
                      std::vector<float> &out) {
    out.clear();
    {
        std::lock_guard<std::mutex> st(e.state);
        if (!e.outputs[index][slot].link) {
            since = 0;
            return;
        }
    }
    uint64_t now = 0;
    const uint64_t scene = e.moved_scene[index];
    const bool hint = scene && e.whole_at[index] <= since &&
                      sc::gl::canvas_moved(*e.dev, scene, canvas.width, canvas.height, since, out, now);
    if (!hint) {
        out.clear();
        now = e.dev->comp.frame;
    }
    since = now;
}

// An output's frames: collect the copies that are done into its queue (or hand them to its writer), then, when it
// takes this frame (due), draw it as NV12 and start its copy back, never waiting on the card.
void output_back(sc_engine &e, int index, int slot, const sc_canvas *canvas, const OutputWant &want, double drawn,
                 bool due) {
    OutReader &r = e.out_readers[index][slot];
    if (!canvas || want.width <= 0 || want.share) {  // nothing here makes frames that stay on the card
        r.reset();
        return;
    }
    for (int k = 0; k < 3; ++k) {  // oldest first
        Copy &c = r.copies[(r.next + k) % 3];
        if (!c.pending) continue;
        if (!reached(c.fence)) break;
        OutFrame frame;
        frame.drawn = c.drawn;
        frame.moved.swap(c.moved);
        const uint64_t serial = c.serial;
        const int w = c.width, h = c.height;
        std::shared_ptr<Link> link;
        bool wanted;
        {
            std::lock_guard<std::mutex> st(e.state);
            Output &out = e.outputs[index][slot];
            wanted = out.serial == serial;  // else made for a setting Python has since changed
            link = out.link;
            if (!out.spare.empty()) {
                frame.data.swap(out.spare.back());
                out.spare.pop_back();
            }
        }
        // A linked writer copies the picture from the card's buffer itself; it is copied here only for Python.
        bool keep = true;
        const bool read = lend(c, [&](const uint8_t *bytes, size_t count) {
            if (!wanted) return;
            const bool straight = link && !copy_twice();
            if (!straight) frame.data.assign(bytes, bytes + count);
            if (link) keep = hand_over(*link, frame, straight ? bytes : frame.data.data(), w, h);  // outside `state`
            if (keep && straight) frame.data.assign(bytes, bytes + count);
        });
        if (!read) {
            log_line(SC_LOG_WARNING, "engine: an output frame's copy couldn't be read");
            continue;
        }
        if (!wanted) continue;
        std::lock_guard<std::mutex> st(e.state);
        Output &out = e.outputs[index][slot];
        if (link && link->ended.load() && out.link == link) out.link.reset();
        if (out.serial != serial) continue;
        if (!keep) {
            if (out.spare.size() < 2) out.spare.push_back(std::move(frame.data));
            continue;
        }
        out.ready.push_back(std::move(frame));
        while (out.ready.size() > SC_ENGINE_OUTPUT_QUEUE) {  // Python fell behind: the oldest goes
            out.spare.push_back(std::move(out.ready.front().data));
            out.ready.pop_front();
            ++out.dropped;
        }
    }
    if (!due) return;
    Copy &c = r.copies[r.next];
    if (c.pending) {  // all three still on their way: the card is behind, this frame is missed
        std::lock_guard<std::mutex> st(e.state);
        ++e.outputs[index][slot].dropped;
        return;
    }
    at(e, "an output's frame", static_cast<uint64_t>(index) + 1);
    check(draw_nv12(*const_cast<sc_canvas *>(canvas), r.y, r.uv, want.width, want.height, want.scale));
    if (!r.y.fbo || !r.uv.fbo) return;
    const size_t y_size = static_cast<size_t>(want.width) * want.height;
    c.bind_for(y_size * 3 / 2);
    glPixelStorei(GL_PACK_ALIGNMENT, 1);
    glPixelStorei(GL_PACK_ROW_LENGTH, 0);
    glBindFramebuffer(GL_READ_FRAMEBUFFER, r.y.fbo);
    glReadPixels(0, 0, want.width, want.height, GL_RED, GL_UNSIGNED_BYTE, nullptr);
    glBindFramebuffer(GL_READ_FRAMEBUFFER, r.uv.fbo);
    glReadPixels(0, 0, want.width / 2, want.height / 2, GL_RG, GL_UNSIGNED_BYTE, reinterpret_cast<void *>(y_size));
    glBindFramebuffer(GL_READ_FRAMEBUFFER, 0);
    glBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
    c.mark();
    c.drawn = drawn;
    c.serial = want.serial;
    moved_since_last(e, index, slot, *canvas, r.moved_since, c.moved);
    c.width = want.width;
    c.height = want.height;
    r.next = (r.next + 1) % 3;
    gl_check("An output's frame");
}

// engine.cpp's output_due: whether an output takes a frame drawn at `clock`. One linked to a writer takes one at its
// own rate (a 30 fps stream on a 60 fps canvas takes every other frame, and the canvas needn't be drawn between);
// anything else takes every frame.
bool output_due(sc_engine &e, int index, int slot, const OutputWant &want, double clock) {
    if (want.width <= 0 || want.share) return false;
    const std::shared_ptr<Link> &l = want.link;
    if (!l || l->ended.load()) return true;
    OutReader &r = e.out_readers[index][slot];
    std::lock_guard<std::mutex> hold(l->use);
    if (!l->writer || l->keep) return true;
    if (r.due_writer != l->writer.get() || r.due_start != l->start) {
        r.due_writer = l->writer.get();
        r.due_start = l->start;
        r.due_last = -1;
    }
    int64_t first = 0, pts = 0;
    if (!frame_numbers(l->start, l->fps_num, l->fps_den, std::max(l->last, r.due_last), 0, clock, first, pts))
        return false;
    r.due_last = pts;
    return true;
}

bool canvas_taken(sc_engine &e, int index, const Watch &watch, const bool *due, int64_t now) {
    for (int o = 0; o < SC_ENGINE_OUTPUTS; ++o) {
        if (due[o]) return true;
    }
    return watch.width > 0 && picture_due(e.budget.cap(watch.max_fps), e.readers[index].last, now);
}

// A frame of a Move on a canvas, under the crash gate: the bloom it moves to, once the one it moves from is gone from
// the snapshot (as sc_canvas_render_transition does).
int render_move_on(sc_canvas *c, uint64_t from, uint64_t to, const sc::MovePlan &plan, double seconds,
                   float progress) {
    return sc::gl::device_call(c->device, "Move", [&]() -> int {
        const auto &snap = c->device->comp.snapshot;
        if (!snap || !snap->by_id.count(from))
            return sc::gl::render_scene(*c->device, c->target.fbo, c->width, c->height, to, seconds);
        return sc::gl::render_move(*c, plan, seconds, progress);
    });
}

bool scene_still(sc_device &dev, uint64_t scene, const std::unordered_set<uint64_t> &changed, uint64_t *why) {
    std::shared_ptr<const Snapshot> snap = dev.comp.snapshot;
    if (!snap) return false;
    std::set<uint64_t> seen;
    uint64_t found = 0;
    const bool still = sc::still_walk(*snap, scene, changed, seen, 0, found);
    if (why) *why = found;
    return still;
}

// One frame: take Python's work, send it to the card, draw every canvas something takes a picture of, and start
// the copies back. The context is current for all of it.
void draw_frame(sc_engine &e, double seconds, int64_t now) {
    int fault;
    {
        std::lock_guard<std::mutex> lock(e.state);
        fault = e.fault;
        e.fault = 0;
    }
    if (fault == 1 || fault == 2) throw std::runtime_error("a deliberate fault (crash gate check)");
    if (fault == 3) throw Gone("a pretend broken device (crash gate check)");
    if (fault == 4) std::this_thread::sleep_for(std::chrono::seconds(3));  // a stuck frame: the watchdog says it

    at(e, "making the OpenGL device");
    if (!e.dev && !build(e)) return;
    Current current(*e.dev->context);
    if (!current.ok()) throw Gone("the OpenGL context couldn't be made current");

    CanvasCfg canvases[SC_ENGINE_CANVASES];
    Watch watches[SC_ENGINE_CANVASES];
    TransitionCfg transitions[SC_ENGINE_CANVASES];
    OutputWant outputs[SC_ENGINE_CANVASES][SC_ENGINE_OUTPUTS];
    std::unordered_map<uint64_t, Pic> uploads;
    std::unordered_map<uint64_t, DrawList> draws;
    std::set<uint64_t> forgets;
    std::unordered_map<uint64_t, LookData> looks;
    std::unordered_map<uint64_t, MaskData> masks;
    std::unordered_map<uint64_t, std::string> shaders;
    std::shared_ptr<const SnapData> snapshot;
    std::vector<std::pair<uint64_t, std::shared_ptr<void>>> medias;
    std::unordered_map<uint64_t, std::pair<int, int>> media_sizes;
    std::vector<std::pair<uint64_t, std::shared_ptr<void>>> visuals;
    std::vector<std::pair<uint64_t, std::string>> shareds;
    std::set<uint64_t> shared_held;
    std::unordered_map<uint64_t, SharedFrame> shared_frames;
    bool read_asked[SC_ENGINE_CANVASES] = {};
    std::vector<std::pair<uint64_t, HoldWant>> holds;
    std::unordered_set<uint64_t> changed;
    bool all_changed = false;
    at(e, "taking what Python sent");
    {
        std::lock_guard<std::mutex> lock(e.state);
        holds.assign(e.holds.begin(), e.holds.end());
        for (int i = 0; i < SC_ENGINE_CANVASES; ++i) {
            read_asked[i] = e.read_asks[i] > 0;
            if (read_asked[i]) --e.read_asks[i];
        }
        medias.assign(e.medias.begin(), e.medias.end());
        media_sizes = e.media_sizes;
        visuals.assign(e.visuals.begin(), e.visuals.end());
        shareds.assign(e.shareds.begin(), e.shareds.end());
        shared_held = e.shared_held;
        shared_frames = e.shared_frames;
        std::copy(std::begin(e.canvases), std::end(e.canvases), canvases);
        std::copy(std::begin(e.transitions), std::end(e.transitions), transitions);
        for (int i = 0; i < SC_ENGINE_CANVASES; ++i) {
            watches[i].width = e.watches[i].width;
            watches[i].height = e.watches[i].height;
            watches[i].max_fps = e.watches[i].max_fps;
            for (int o = 0; o < SC_ENGINE_OUTPUTS; ++o) {
                const Output &out = e.outputs[i][o];
                outputs[i][o] = OutputWant{out.width, out.height, out.scale, out.serial, out.share, out.link};
            }
        }
        uploads.swap(e.uploads);
        draws.swap(e.draws);
        forgets.swap(e.forgets);
        looks.swap(e.looks);
        masks.swap(e.masks);
        shaders.swap(e.shaders);
        if (e.snapshot_new) snapshot = e.snapshot;
        e.snapshot_new = false;
    }

    if (!forgets.empty() || !looks.empty() || !masks.empty() || !shaders.empty() || snapshot) all_changed = true;
    for (uint64_t id : forgets) {
        at_source(e, "letting a source go", id);
        e.kept_sources.erase(id);
        e.kept_draws.erase(id);
        check(sc_source_forget(e.dev, id));
    }
    // Videos, GIFs and sound files the engine plays: the picture due now, straight from the player.
    for (auto found = e.media_seen.begin(); found != e.media_seen.end();) {
        auto same = [&](const auto &m) { return m.first == found->first; };
        const bool here = std::any_of(medias.begin(), medias.end(), same) ||
                          std::any_of(visuals.begin(), visuals.end(), same);
        found = here ? std::next(found) : e.media_seen.erase(found);
    }
    for (auto found = e.media_sized.begin(); found != e.media_sized.end();) {
        const auto same = [&](const auto &m) { return m.first == found->first; };
        found = std::any_of(medias.begin(), medias.end(), same) ? std::next(found) : e.media_sized.erase(found);
    }
    for (auto found = e.turns.begin(); found != e.turns.end();) {
        const auto same = [&](const auto &m) { return m.first == found->first; };
        found = std::any_of(medias.begin(), medias.end(), same) ? std::next(found) : e.turns.erase(found);
    }
    for (auto found = e.turn_draws.begin(); found != e.turn_draws.end();) {
        const auto same = [&](const auto &m) { return m.first == found->first; };
        if (std::any_of(medias.begin(), medias.end(), same)) {
            ++found;
            continue;
        }
        if (found->second.raw) check(sc_source_forget(e.dev, sc::turn_raw_id(found->first)));
        found = e.turn_draws.erase(found);
    }
    for (auto &[id, player] : medias) {
        auto &seen = e.media_seen[id];
        if (seen.first != player.get()) seen = {player.get(), 0};
        const auto sized = media_sizes.find(id);
        const std::pair<int, int> size = sized == media_sizes.end() ? std::pair<int, int>{0, 0} : sized->second;
        auto &has = e.media_sized[id];
        if (has != size) {
            has = size;
            seen.second = 0;
        }
        MediaDue due;
        at_source(e, "asking a video for its picture", id);
        media_due(player, &seen.second, &due);
        const int own_w = due.how.layout_width, own_h = due.how.layout_height;  // the picture as it comes
        if (due.what == SC_MEDIA_PICTURE && size.first > 0 && size.second > 0) {
            due.how.layout_width = size.first;
            due.how.layout_height = size.second;
        }
        if (due.what == SC_MEDIA_PICTURE && e.turn_hold_on) {  // turned before its leaf: the old picture a moment
            const auto &snap = snapshot ? snapshot : e.kept_snapshot;
            const int box = snap ? sc::turn_box_shape(snap->items, id, size) : -2;
            sc::TurnHold &turn = e.turns[id];
            const double now_s = static_cast<double>(now) / static_cast<double>(qpf());
            const bool was = turn.until >= 0;
            const double began = was ? turn.until - sc::TURN_HOLD_S : now_s;
            // Its shape as it shows: a phone on its side (phone_turn.h) is drawn turned.
            const int shown_w = own_w > 0 ? own_w : due.how.width, shown_h = own_h > 0 ? own_h : due.how.height;
            const bool hold = due.turn & 1 ? turn.feed(shown_h, shown_w, box, now_s)
                                           : turn.feed(shown_w, shown_h, box, now_s);
            if (was && !hold)
                log_line(SC_LOG_INFO, "engine: a turned video's last picture stayed " +
                                          std::to_string(static_cast<int>(1000 * (now_s - began))) +
                                          " ms, until " + (box == turn.shape ? std::string("its leaf turned too")
                                          : now_s - began >= sc::TURN_HOLD_S ? std::string("the most it waits (1 s)")
                                                                             : std::string("its leaf stopped needing it")));
            if (hold) {
                seen.second = 0;  // the newest picture is asked for again next frame
                continue;
            }
        }
        // A phone on its side (phone_turn.h): its picture goes to a hidden source, and its own source is drawn from
        // that, turned (easing round for a moment after each turn).
        sc::TurnDraw &turned = e.turn_draws[id];
        const double turn_now = static_cast<double>(now) / static_cast<double>(qpf());
        if (due.what == SC_MEDIA_PICTURE) turned.take(due.turn, turn_now, true);
        const bool to_raw = due.what == SC_MEDIA_PICTURE && (turned.turns != 0 || turned.spinning(turn_now));
        const uint64_t to = to_raw ? sc::turn_raw_id(id) : id;
        if (to_raw) {
            turned.pic_w = own_w > 0 ? own_w : due.how.width;
            turned.pic_h = own_h > 0 ? own_h : due.how.height;
            const bool odd = turned.turns & 1;
            turned.box_w = size.first > 0 && size.second > 0 ? size.first : odd ? turned.pic_h : turned.pic_w;
            turned.box_h = size.first > 0 && size.second > 0 ? size.second : odd ? turned.pic_w : turned.pic_h;
            due.how.layout_width = turned.pic_w;  // the hidden picture is laid out as it comes
            due.how.layout_height = turned.pic_h;
        }
        if (due.what == SC_MEDIA_PICTURE && due.data) {
            changed.insert(id);
            at_source(e, "uploading a video's picture", id);
            e.kept_sources.erase(id);
            check(sc_source_upload(e.dev, to, due.data, &due.how));
        } else if (due.what == SC_MEDIA_BLANK) {
            static const uint8_t nothing[16] = {};
            sc_upload how{};
            how.format = SC_FMT_RGBA;
            how.width = how.height = 2;
            how.stride = 8;
            changed.insert(id);
            e.kept_sources.erase(id);
            check(sc_source_upload(e.dev, id, nothing, &how));
        }
        if (to_raw || (turned.raw && turned.started >= 0)) {  // drawn turned: each new picture, and while easing
            turned.raw = true;
            const double degrees = turned.angle(turn_now);
            if (turned.started >= 0 && turn_now - turned.started >= sc::TURN_SPIN_S) turned.started = -1;
            const sc_item item = sc::turn_item(sc::turn_raw_id(id), turned.pic_w, turned.pic_h, turned.box_w,
                                               turned.box_h, degrees);
            at(e, "turning a phone's picture", id);
            check(sc_source_draws(e.dev, id, turned.box_w, turned.box_h, &item, 1));
            changed.insert(id);
        } else if (turned.raw && due.what != SC_MEDIA_NO_PICTURE) {  // upright again: shown straight from here on
            turned.raw = false;
            check(sc_source_forget(e.dev, sc::turn_raw_id(id)));
        }
    }
    for (auto &[id, drawings] : visuals) {
        auto &seen = e.media_seen[id];
        if (seen.first != drawings.get()) seen = {drawings.get(), 0};
        MediaDue due;
        at_source(e, "a visualizer's drawing", id);
        visual_due(drawings, &seen.second, &due);
        if (due.what == SC_MEDIA_PICTURE && due.data) {
            changed.insert(id);
            e.kept_sources.erase(id);
            check(sc_source_upload(e.dev, id, due.data, &due.how));
        }
    }
    // Browser pages and helpers (another process's shared memory): the newest picture, copied onto the card.
    for (auto found = e.shared_open.begin(); found != e.shared_open.end();) {
        const bool here = std::any_of(shareds.begin(), shareds.end(),
                                      [&](const auto &s) { return s.first == found->first; });
        found = here ? std::next(found) : e.shared_open.erase(found);
    }
    for (auto &[id, name] : shareds) {
        at_source(e, "a browser page or helper's picture", id);
        SharedPictures &block = e.shared_open[id];
        if (block.name != name || !block.view) {
            if (block.name == name && block.said) continue;  // said once already: it doesn't open
            if (!block.open(name)) continue;
        }
        const uint8_t *data = nullptr;
        sc_upload how{};
        const bool said = block.external();
        const auto frame = said ? shared_frames.find(id) : shared_frames.end();
        if (said && frame == shared_frames.end()) continue;
        const uint64_t seq = said ? block.newest_said(frame->second, &data, &how) : block.newest(&data, &how);
        if (!seq) continue;
        // A picture captured smaller than its source is laid out (a Mac screen shown small): drawn at the source's
        // own size, as a video's is (sc_engine_source_media_size). Unset, it filled a quarter of its leaf.
        const auto sized = media_sizes.find(id);
        if (sized != media_sizes.end() && sized->second.first > 0 && sized->second.second > 0) {
            how.layout_width = sized->second.first;
            how.layout_height = sized->second.second;
        }
        if (shared_held.count(id)) {  // frozen: taken so the page goes on, the picture kept
            block.seen = seq;
            continue;
        }
        e.kept_sources.erase(id);
        check(sc_source_upload(e.dev, id, data, &how));
        changed.insert(id);
        if (said || block.counter() <= seq + 1) block.seen = seq;  // else overwritten while copied: again next frame
    }
    std::vector<std::pair<uint64_t, std::vector<uint8_t>>> used;
    for (auto &[id, pic] : uploads) {
        at_source(e, "uploading a picture from Python", id);
        check(sc_source_upload(e.dev, id, pic.data.data(), &pic.how));
        changed.insert(id);
        e.kept_draws.erase(id);
        if (pic.keep) {
            e.kept_sources[id] = std::move(pic);
        } else {
            e.kept_sources.erase(id);
            used.emplace_back(id, std::move(pic.data));
        }
    }
    const double list_clock = static_cast<double>(now) / static_cast<double>(qpf());  // Python's perf_counter()
    for (auto &[id, d] : draws) {
        at_source(e, "drawing a source's list", id);
        check(draw_list_now(e.dev, id, d, list_clock));
        changed.insert(id);
        if (d.count < 0) {
            e.kept_draws.erase(id);
        } else {
            e.kept_sources.erase(id);
            e.kept_draws[id] = std::move(d);
        }
    }
    // Marquees slide on their own (Ticker's words): drawn again once they have moved half a pixel, and only then,
    // so a slow one doesn't redraw its canvas every frame. Lazily: the list is drawn for the next canvas needing it.
    for (auto &[id, d] : e.kept_draws) {
        if (!d.moving || d.count < 0) continue;
        double moved = std::fabs(sc::marquee_shift(d.marquee, list_clock) - d.shift_drawn);
        if (d.marquee.period > 0.0f) moved = std::min(moved, static_cast<double>(d.marquee.period) - moved);
        if (!std::isnan(d.shift_drawn) && moved < sc::MARQUEE_STEP_PX) continue;
        at_source(e, "sliding a source's list", id);
        check(draw_list_now(e.dev, id, d, list_clock));
        changed.insert(id);
    }
    for (auto &[id, look] : looks) {
        check(sc_look_set(e.dev, id, look.table.data(), look.n));
        e.kept_looks[id] = std::move(look);
    }
    for (auto &[id, m] : masks) {
        check(sc_mask_set(e.dev, id, m.rgba.data(), m.width, m.height, m.luma ? 1 : 0));
        e.kept_masks[id] = std::move(m);
    }
    for (auto &[id, text] : shaders) {  // compiled here (the context is this thread's); one the driver refuses is said
        const int code = sc_shader_set(e.dev, id, text.data(), static_cast<int>(text.size()));
        if (code == SC_ERR_SHADER)
            log_line(SC_LOG_WARNING, std::string("engine: an item's shader isn't drawn: ") + sc_last_error());
        check(code);
        if (text.empty() || code != SC_OK) e.kept_shaders.erase(id);
        else e.kept_shaders[id] = std::move(text);
    }
    at(e, "setting looks, masks and the blooms");
    if (snapshot) {
        sc_snapshot v = view_of(*snapshot);
        check(sc_snapshot_set(e.dev, &v));
        e.kept_snapshot = snapshot;
    }
    for (auto made = e.holds_made.begin(); made != e.holds_made.end();) {
        const bool wanted = std::any_of(holds.begin(), holds.end(),
                                        [&](const auto &h) { return h.first == made->first; });
        made = wanted ? std::next(made) : e.holds_made.erase(made);
    }
    for (const auto &[id, want] : holds) {
        auto made = e.holds_made.find(id);
        if (made != e.holds_made.end() && made->second == want.serial) continue;
        at_source(e, "copying a frozen item's picture", id);
        const int code = sc_source_hold(e.dev, id, want.source, want.scene, seconds);
        if (code == SC_NOT_YET) continue;
        check(code);
        changed.insert(id);
        e.holds_made[id] = want.serial;
    }

    const double clock = static_cast<double>(now) / static_cast<double>(qpf());  // Python's perf_counter()
    at(e, "asking how far the card is");
    const bool held = e.frame_held = card_behind(e, now);
    say_held(e, now);
    bool due[SC_ENGINE_CANVASES][SC_ENGINE_OUTPUTS];
    for (int i = 0; i < SC_ENGINE_CANVASES; ++i) {
        for (int o = 0; o < SC_ENGINE_OUTPUTS; ++o)
            due[i][o] = !(held && !read_asked[i]) && output_due(e, i, o, outputs[i][o], clock);
    }
    {  // what changed this frame, for pictures through a shader that stand while their source does (shade_still)
        auto &comp = e.dev->comp;  // the frame thread's own (the GL device has no lock)
        ++comp.frame;
        sc::note_changes(comp.changed_at, comp.all_changed_at, comp.frame, changed, all_changed);
    }
    for (int i = 0; i < SC_ENGINE_CANVASES; ++i) {
        const CanvasCfg &cfg = canvases[i];
        sc_canvas *&c = e.gpu[i];
        if (c && (c->width != cfg.width || c->height != cfg.height)) {
            sc_canvas_destroy(c);
            c = nullptr;
        }
        if (cfg.width <= 0) continue;
        at(e, "drawing a canvas", static_cast<uint64_t>(i));
        auto &still = e.still[i];
        if (!c) {
            still.valid = false;
            at(e, "making a canvas", static_cast<uint64_t>(i));
            const int code = sc_canvas_create(e.dev, cfg.width, cfg.height, &c);
            at(e, "drawing a canvas", static_cast<uint64_t>(i));
            check(code);
            if (code != SC_OK) continue;
        }
        RunningTransition &run = e.running[i];
        if (transitions[i].serial != run.serial) {
            run.serial = transitions[i].serial;
            run.from = transitions[i].from;
            run.how = transitions[i].how;
            run.move = transitions[i].move;
            run.start = seconds;
            run.on = run.from != 0;
        }
        // Still canvases keep their picture (engine.cpp's rules: drawn again once a second all the same).
        uint64_t why = 0;
        bool kept = false;
        if (!still.valid) why = still.why ? still.why : SC_REDRAW_STARTED;
        else if (all_changed) why = SC_REDRAW_EVERYTHING;
        else if (run.on || still.scene != cfg.scene) why = SC_REDRAW_SWITCH;
        else if (!(kept = !cfg.scene || scene_still(*e.dev, cfg.scene, changed, &why)) && !why)
            why = SC_REDRAW_OTHER;
        if (!kept && still.valid) {
            still.valid = false;
            still.why = why;
        }
        if (!read_asked[i] && (held || !canvas_taken(e, i, watches[i], due[i], now))) continue;
        if (still.valid && now - still.drawn < qpf()) continue;
        ++e.canvas_draws;
        ++e.drawings[i];
        if (kept) why = SC_REDRAW_SECOND;
        {
            std::lock_guard<std::mutex> lock(e.state);
            if (e.redrawn_by.size() < 4096 || e.redrawn_by.count(why)) ++e.redrawn_by[why];
        }
        if (run.on || !cfg.scene || still.scene != cfg.scene || why == SC_REDRAW_STARTED)
            e.whole_at[i] = e.dev->comp.frame;
        e.moved_scene[i] = cfg.scene;
        still.valid = false;
        still.why = run.on ? SC_REDRAW_SWITCH : 0;
        at(e, "drawing a bloom", static_cast<uint64_t>(i));  // (the steps before it: what changed, who reads it)
        if (run.on) {
            const double progress = (seconds - run.start) / std::max(0.001, static_cast<double>(run.how.seconds));
            if (progress < 1.0 && run.how.mode == SC_TRANSITION_MOVE) {
                if (run.move) {
                    check(render_move_on(c, run.from, cfg.scene, *run.move, seconds, static_cast<float>(progress)));
                    continue;
                }
            } else if (progress < 1.0) {
                const int easing = run.how.mode == SC_TRANSITION_STINGER ? 0 : run.how.easing;
                const double eased = easing > 0 ? sc::move_ease(easing - 1, progress) : progress;
                check(sc_canvas_render_transition(c, run.from, cfg.scene, seconds, &run.how,
                                                  static_cast<float>(eased)));
                continue;
            }
            run.on = false;
        }
        if (cfg.scene) check(sc_canvas_render(c, cfg.scene, seconds));
        else check(sc_canvas_clear(c, 0, 0, 0, 0));
        still.valid = true;
        still.scene = cfg.scene;
        still.drawn = now;
    }
    at(e, "reading the canvases back for the previews");
    for (int i = 0; i < SC_ENGINE_CANVASES; ++i)
        read_back(e, i, e.gpu[i], watches[i], seconds, now, held && !read_asked[i]);
    at(e, "making the outputs' frames");
    for (int i = 0; i < SC_ENGINE_CANVASES; ++i) {
        for (int o = 0; o < SC_ENGINE_OUTPUTS; ++o) output_back(e, i, o, e.gpu[i], outputs[i][o], clock, due[i][o]);
    }
    at(e, "reading canvases for Python");
    for (int i = 0; i < SC_ENGINE_CANVASES; ++i) {
        uint64_t ticket, from;
        {
            std::lock_guard<std::mutex> lock(e.state);
            ticket = e.read_asked[i];
            from = e.read_from[i];
            if (ticket == e.read_done[i] || e.stats.ticks < from) continue;
        }
        const sc_canvas *c = e.gpu[i];
        std::vector<uint8_t> pixels;
        int code = SC_ERR_TIMEOUT;  // the canvas isn't drawn yet, or not at the size asked
        if (c && c->width == canvases[i].width && c->height == canvases[i].height) {
            pixels.resize(static_cast<size_t>(c->width) * c->height * 4);
            code = sc_canvas_read_bgra(const_cast<sc_canvas *>(c), pixels.data(), c->width * 4);
        }
        std::lock_guard<std::mutex> lock(e.state);
        e.read_pixels[i].swap(pixels);
        e.read_code[i] = code;
        e.read_done[i] = ticket;
    }
    at(e, "finishing the frame");
    if (!held) mark_frame(e, now);
    glFlush();  // the fences and copies go to the card now, not when the driver gets round to them

    std::lock_guard<std::mutex> lock(e.state);
    for (const auto &[id, ticks] : e.cost_run)  // this frame's time on each source (sc_engine_costs_take)
        if (e.costs.size() < 4096 || e.costs.count(id)) e.costs[id] += ticks;
    e.cost_run.clear();
    for (auto &[id, buffer] : used) {
        if (!e.uploads.count(id) && !e.forgets.count(id)) e.spare[id] = std::move(buffer);
    }
}

void tick(sc_engine &e) {
    std::lock_guard<std::timed_mutex> frame(e.frame);
    const int64_t start = qpc();
    e.tick_started.store(start);
    e.frame_began = start;
    if (sc::late_steps_on())
        e.late_steps.begin(qpc_ms(start), e.frame_due_at ? qpc_ms(std::max<int64_t>(0, start - e.frame_due_at)) : 0.0);
    e.cost_id = 0;  // (a frame that ended early left one open: the time between frames is nobody's)
    e.cost_run.clear();
    e.step_what = e.slowest_what = nullptr;
    e.slowest = 0;
    const double seconds = static_cast<double>(start - e.born) / static_cast<double>(qpf());
    bool drew = false;
    if (!e.dead.load()) {
        std::string why;
        try {
            draw_frame(e, seconds, start);
            drew = e.dev != nullptr;
        } catch (const std::exception &x) {
            why = std::string("a fault while drawing: ") + x.what();
        } catch (...) {
            why = "a fault while drawing";
        }
        if (!why.empty()) {
            try {
                at(e, "rebuilding after a fault");
                teardown(e, why);
            } catch (...) {
                give_up(e, "a fault while rebuilding");
            }
        }
    }
    const int64_t end = qpc();
    e.tick_started.store(0);
    at(e, "between frames");
    // A frame over SLOW_FRAME_S says where its time went, at most once every 10 s (a light, factual reading).
    if (static_cast<double>(end - start) > SLOW_FRAME_S * static_cast<double>(qpf()) && e.slowest_what &&
        (!e.slow_said || end - e.slow_said > 10 * qpf())) {
        e.slow_said = end;
        const double f = static_cast<double>(qpf()) / 1000.0;
        char line[200];
        std::snprintf(line, sizeof line, "engine: a slow frame (%.0f ms), most of it %s (%.0f ms)",
                      static_cast<double>(end - start) / f, e.slowest_what, static_cast<double>(e.slowest) / f);
        log_line(SC_LOG_WARNING, line);
    }
    if (e.hung.exchange(false) && !e.hung_quiet.exchange(false)) {
        char line[160];
        std::snprintf(line, sizeof line, "engine: the frame thread is going again (that frame took %.1f s)",
                      static_cast<double>(end - start) / static_cast<double>(qpf()));
        log_line(e.hung_at_wake.exchange(false) ? SC_LOG_INFO : SC_LOG_WARNING, line);
    }
    const int sources = e.dev ? static_cast<int>(e.dev->comp.sources.size()) : 0;  // the frame thread's own
    if (e.power.poll(seconds)) {  // on battery or hot: previews slower (power.h); the stream is unchanged
        e.budget.set_floor(e.power.floor());
        log_line(SC_LOG_INFO, e.power.what());
    }
    {
        std::lock_guard<std::mutex> lock(e.state);
        sc_engine_stats &s = e.stats;
        const double ms = static_cast<double>(end - start) * 1000.0 / static_cast<double>(qpf());
        if (drew) {
            ++s.ticks;
            s.render_ms_last = ms;
            s.render_ms_avg = s.ticks == 1 ? ms : s.render_ms_avg + (ms - s.render_ms_avg) * 0.05;
            s.render_ms_max = std::max(s.render_ms_max, ms);
        }
        if (drew && e.frame_held) ++s.late;  // a frame time nothing was drawn for
        if (drew && e.budget.feed(ms, 1000.0 * e.rate_den / std::max(1, e.rate_num), s.late - e.budget_late, seconds))
            log_line(SC_LOG_INFO, e.budget.what());
        e.budget_late = s.late;
        s.budget_step = e.budget.step();
        s.preview_cap_fps = e.budget.cap_fps();
        s.canvases = static_cast<int>(
            std::count_if(std::begin(e.gpu), std::end(e.gpu), [](sc_canvas *c) { return c != nullptr; }));
        s.previews = 0;
        s.sources = sources;
        s.canvas_draws = static_cast<int32_t>(e.canvas_draws & 0x7fffffffu);
    }
    e.changed.notify_all();
}

// Nothing to draw and nothing to take: the frame thread sleeps instead of waking 60 times a second.
bool idle(sc_engine &e) {
    if (e.dead.load()) return true;
    if (e.dev && std::any_of(std::begin(e.gpu), std::end(e.gpu), [](sc_canvas *c) { return c != nullptr; }))
        return false;
    std::lock_guard<std::mutex> lock(e.state);
    if (std::any_of(std::begin(e.canvases), std::end(e.canvases), [](const CanvasCfg &c) { return c.width > 0; }))
        return false;
    return e.uploads.empty() && e.forgets.empty() && e.looks.empty() && e.masks.empty() && e.shaders.empty() &&
           !e.snapshot_new &&
           !e.fault;
}

int64_t frame_due(int64_t start, int64_t n, int num, int den) {
    const int64_t f = qpf();
    return start + (n / num) * den * f + ((n % num) * den * f) / num;
}

int64_t frame_at(int64_t start, int64_t now, int num, int den) {
    const int64_t span = static_cast<int64_t>(den) * qpf(), elapsed = now - start;
    return (elapsed / span) * num + ((elapsed % span) * num) / span;
}

// Waits until `until` (qpc), a poke or the stop, whichever comes first. True when poked or stopping.
bool nap(sc_engine &e, int64_t until) {
    std::unique_lock<std::mutex> lock(e.poke_lock);
    // Waits for the time left on the engine's clock (its own, not the condition variable's: they differ on a Mac).
    const int64_t left = std::max<int64_t>(0, until - qpc());
    e.poke.wait_for(lock, std::chrono::nanoseconds(left), [&] { return e.poked || e.stop.load(); });
    const bool woke = e.poked || e.stop.load();
    e.poked = false;
    return woke;
}

void frame_main(sc_engine *engine) {
    sc_engine &e = *engine;
    {  // the device is made here, on the thread that uses it: sc_engine_create waits for the answer
        int code = SC_ERR_INTERNAL;
        try {
            code = sc_device_create(e.adapter, e.flags, &e.dev);
            // Before sc_engine_create has its answer, so a picture asked for at once isn't waiting behind it (a
            // read waits 2 s for a frame; llvmpipe on CI takes about that to build every shader): the first frames
            // find the driver's shaders made.
            if (code == SC_OK) e.on_cpu = e.dev->context && e.dev->context->software;
            if (code == SC_OK && first_warm_on()) warm_and_say(*e.dev);
        } catch (...) {
        }
        {
            std::lock_guard<std::mutex> lock(e.state);
            e.made = code;
            if (code != SC_OK) e.stats.running = 0;
        }
        e.changed.notify_all();
        if (code != SC_OK) return;
    }
    try {
        name_this_thread("sc engine frame");
        int num = 60, den = 1;
        int64_t start = qpc(), n = 0;
        bool restart = true;
        int64_t screens_looked = 0;
        bool screens_off = false;
        while (!e.stop.load()) {
            {
                std::lock_guard<std::mutex> lock(e.state);
                if (e.rate_changed) {
                    num = e.rate_num;
                    den = e.rate_den;
                    e.rate_changed = false;
                    restart = true;
                }
            }
            if (idle(e)) {
                nap(e, qpc() + qpf() / 2);
                restart = true;
                continue;
            }
            if (qpc() >= screens_looked) {  // (power.h: a Mac's screens all asleep; asked twice a second)
                screens_looked = qpc() + qpf() / 2;
                const bool asleep = sc::screens_asleep();
                if (asleep != screens_off)
                    log_line(SC_LOG_INFO, asleep ? "engine: every screen is asleep; nothing is drawn until one wakes"
                                                 : "engine: a screen woke; drawing again");
                screens_off = asleep;
            }
            if (screens_off) {
                nap(e, screens_looked);
                restart = true;
                continue;
            }
            if (restart) {
                start = qpc();
                n = 0;
                restart = false;
            }
            const int64_t due = frame_due(start, n, num, den);
            if (due > qpc() && nap(e, due)) continue;  // stop, or a change: look again
            e.frame_due_at = due;
            tick(e);
            const int64_t now = qpc();
            const int64_t at_frame = frame_at(start, now, num, den);
            if (sc::late_steps_on() &&
                e.late_steps.end(qpc_ms(now), qpc_ms(now - e.frame_began), at_frame > n,
                                 static_cast<double>(now - e.born) / static_cast<double>(qpf())))
                log_line(SC_LOG_INFO, e.late_steps.line().c_str());
            if (at_frame > n) {  // the frame ran into the next frame's time: skip those, never queue them up
                std::lock_guard<std::mutex> lock(e.state);
                e.stats.late += static_cast<uint64_t>(at_frame - n);
                n = at_frame + 1;
            } else {
                ++n;
            }
        }
    } catch (...) {
        log_line(SC_LOG_ERROR, "engine: the frame thread failed outside a frame");
        e.dead.store(true);
    }
    try {
        std::lock_guard<std::timed_mutex> frame(e.frame);
        drop_gpu(e);  // here, where its context was used
    } catch (...) {
        log_line(SC_LOG_ERROR, "engine: a fault while letting the device go");
    }
    {
        std::lock_guard<std::mutex> lock(e.state);
        e.stats.running = 0;
    }
    e.changed.notify_all();
}

bool cpu_slow_is_stuck() {
    static const bool yes = [] {
        const char *v = std::getenv("SPRIGCAST_ENGINE_CPU_SLOW_IS_STUCK");
        return v && *v && *v != '0';
    }();
    return yes;
}

void watchdog_main(sc_engine *engine) {
    sc_engine &e = *engine;
    name_this_thread("sc engine watch");
    int64_t slept = slept_ns(), woke = 0;
    int64_t cpu_said = 0;  // when a long frame on the CPU was last said: at most one a minute (Lichen, build 15: 9)
    uint64_t cpu_quiet = 0;  // ... and how many weren't since
    while (true) {
        {
            std::unique_lock<std::mutex> lock(e.poke_lock);
            if (e.poke.wait_for(lock, std::chrono::milliseconds(250), [&] { return e.stop.load(); })) return;
        }
        const int64_t now = qpc(), slept_now = slept_ns();
        if (slept_now - slept > qpf()) woke = now;  // more than 1 s of sleep since the last look: it just woke
        slept = slept_now;
        const int64_t started = e.tick_started.load();
        if (started && static_cast<double>(now - started) > HANG_S * static_cast<double>(qpf()) &&
            !e.hung.exchange(true)) {
            const bool at_wake = woke && static_cast<double>(now - woke) < WOKE_GRACE_S * static_cast<double>(qpf());
            uint64_t ticks = 0;
            {
                std::lock_guard<std::mutex> lock(e.state);
                ticks = e.stats.ticks;
            }
            const bool at_start = !at_wake && ticks < START_FRAMES;
            // On a software renderer (no graphics card: llvmpipe) a 2 s frame is slow, not stuck (Lichen's VM,
            // build 10: one read-back 10 s after start, then on again): a WARNING that says so, not an ERROR.
            // SPRIGCAST_ENGINE_CPU_SLOW_IS_STUCK=1 tells it as stuck again.
            const bool on_cpu = !at_wake && !at_start && e.on_cpu.load() && !cpu_slow_is_stuck();
            e.hung_at_wake = at_wake || at_start;  // (an expected wait: told as INFO, here and when it goes again)
            if (on_cpu && cpu_said && now - cpu_said < 60 * qpf()) {
                ++cpu_quiet;
                e.hung_quiet = true;  // (nor its "going again")
                continue;
            }
            const uint64_t id = e.doing_id.load(std::memory_order_relaxed);
            std::string line = at_wake ? "engine: one frame has taken more than 2 s right after the computer woke "
                                         "from sleep (waiting on the graphics card to wake) at: "
                               : at_start ? "engine: one of the first frames has taken more than 2 s (the graphics "
                                            "driver is getting its shaders ready at start) at: "
                               : on_cpu ? "engine: one frame has taken more than 2 s (drawn on the CPU: no graphics "
                                          "card here) at: "
                                        : "engine: one frame has taken more than 2 s (the frame thread is stuck) at: ";
            line += e.doing.load(std::memory_order_acquire);
            if (id) line += " (" + std::to_string(id) + ")";
            if (on_cpu) {
                if (cpu_quiet)
                    line += "; " + std::to_string(cpu_quiet) + " more since the last one said";
                cpu_said = now;
                cpu_quiet = 0;
            }
            log_line(e.hung_at_wake ? SC_LOG_INFO : on_cpu ? SC_LOG_WARNING : SC_LOG_ERROR, line);
        }
    }
}

template <typename F>
int engine_call(sc_engine *e, const char *name, F &&body) {
    if (!e) return fail(SC_ERR_ARGUMENT, std::string(name) + ": no engine");
    if (e->dead.load()) return fail(SC_ERR_FAULTED, std::string(name) + ": the engine stopped after repeated faults");
    return guarded(name, body);
}

int not_here(const char *name, const char *what) {
    return fail(SC_ERR_DEVICE, std::string(name) + ": " + what + " is Windows' only (this engine draws with OpenGL)");
}

int upload_bytes(const sc_upload &how, size_t &bytes) {
    const int fmt = how.format, w = how.width, h = how.height, stride = how.stride;
    if (fmt < SC_FMT_RGBA || fmt > SC_FMT_NV12) return fail(SC_ERR_ARGUMENT, "Upload: unknown format");
    const bool planar = fmt == SC_FMT_I420 || fmt == SC_FMT_I420A || fmt == SC_FMT_NV12;
    const bool three = fmt == SC_FMT_RGB || fmt == SC_FMT_BGR;
    const int bpp = planar ? 1 : (three ? 3 : 4);
    if (w < 1 || h < 1 || w > 16384 || h > 16384 || stride < w * bpp || stride > 16384 * 4)
        return fail(SC_ERR_ARGUMENT, "Upload: bad size or stride");
    if (planar && (w % 2 || h < 3)) return fail(SC_ERR_ARGUMENT, "Upload: bad planar size");
    if (fmt == SC_FMT_NV12 && (h % 3 || (h / 3) % 2)) return fail(SC_ERR_ARGUMENT, "Upload: bad NV12 size");
    bytes = static_cast<size_t>(h - 1) * stride + static_cast<size_t>(w) * bpp;
    return SC_OK;
}

}  // namespace

extern "C" {

SC_API int sc_engine_create(int adapter, int flags, sc_engine **out) {
    return guarded("sc_engine_create", [&]() -> int {
        if (!out) return fail(SC_ERR_ARGUMENT, "sc_engine_create: no output");
        *out = nullptr;
        auto e = std::make_unique<sc_engine>();
        e->adapter = adapter;
        e->flags = flags;
        e->born = qpc();
        e->stats.running = 1;
        try {
            e->threads[0] = std::thread(frame_main, e.get());
        } catch (const std::system_error &) {
            return fail(SC_ERR_INTERNAL, "sc_engine_create: couldn't start its frame thread");
        }
        int made;
        {  // the device is made on the frame thread: a computer without OpenGL hears it now
            std::unique_lock<std::mutex> lock(e->state);
            e->changed.wait(lock, [&] { return e->made != 1; });
            made = e->made;
        }
        if (made != SC_OK) {
            e->threads[0].join();
            return fail(made, std::string("sc_engine_create: ") + sc_last_error());
        }
        try {
            e->threads[1] = std::thread(watchdog_main, e.get());
        } catch (const std::system_error &) {
            e->stop.store(true);
            wake(e.get());
            e->threads[0].join();
            return fail(SC_ERR_INTERNAL, "sc_engine_create: couldn't start its watchdog");
        }
        log_line(SC_LOG_INFO, "engine: started (OpenGL)");
        *out = e.release();
        return SC_OK;
    });
}

SC_API void sc_engine_destroy(sc_engine *engine) {
    if (!engine) return;
    try {
        engine->stop.store(true);
        wake(engine);
        engine->changed.notify_all();
        // A frame stuck inside a driver would freeze SprigCast too: give it 5 s, then leave it behind.
        const int64_t until = qpc() + 5 * qpf();
        bool stopped = false;
        while (qpc() < until) {
            {
                std::lock_guard<std::mutex> lock(engine->state);
                if (!engine->stats.running) {
                    stopped = true;
                    break;
                }
            }
            std::this_thread::sleep_for(std::chrono::milliseconds(5));
        }
        if (!stopped) {
            log_line(SC_LOG_ERROR, "engine: the frame thread didn't stop in 5 s; it is left behind");
            for (std::thread &t : engine->threads)
                if (t.joinable()) t.detach();
            return;
        }
        for (std::thread &t : engine->threads)
            if (t.joinable()) t.join();  // the frame thread let go of the device on its way out
        delete engine;
        log_line(SC_LOG_INFO, "engine: stopped");
    } catch (...) {
        log_line(SC_LOG_ERROR, "engine: a fault while stopping");
    }
}

SC_API int sc_engine_set_rate(sc_engine *engine, int fps_num, int fps_den) {
    return engine_call(engine, "sc_engine_set_rate", [&]() -> int {
        if (fps_num < 1 || fps_den < 1 || fps_num > 240 * fps_den || fps_num < fps_den)
            return fail(SC_ERR_ARGUMENT, "sc_engine_set_rate: 1 to 240 frames a second");
        {
            std::lock_guard<std::mutex> lock(engine->state);
            engine->rate_num = fps_num;
            engine->rate_den = fps_den;
            engine->rate_changed = true;
        }
        wake(engine);
        return SC_OK;
    });
}

SC_API int sc_engine_canvas_set(sc_engine *engine, int index, int width, int height) {
    return engine_call(engine, "sc_engine_canvas_set", [&]() -> int {
        if (index < 0 || index >= SC_ENGINE_CANVASES) return fail(SC_ERR_ARGUMENT, "sc_engine_canvas_set: no such slot");
        const bool off = width == 0 && height == 0;
        if (!off && (width < 1 || height < 1 || width > 16384 || height > 16384))
            return fail(SC_ERR_ARGUMENT, "sc_engine_canvas_set: size must be 1 to 16384 each way");
        {
            std::lock_guard<std::mutex> lock(engine->state);
            engine->canvases[index].width = width;
            engine->canvases[index].height = height;
            if (off) engine->canvases[index].scene = 0;
        }
        wake(engine);
        return SC_OK;
    });
}

SC_API int sc_engine_canvas_show(sc_engine *engine, int index, uint64_t scene) {
    return engine_call(engine, "sc_engine_canvas_show", [&]() -> int {
        if (index < 0 || index >= SC_ENGINE_CANVASES) return fail(SC_ERR_ARGUMENT, "sc_engine_canvas_show: no such slot");
        std::lock_guard<std::mutex> lock(engine->state);
        engine->canvases[index].scene = scene;
        return SC_OK;
    });
}

SC_API int sc_engine_source_upload(sc_engine *engine, uint64_t id, const uint8_t *data, const sc_upload *how,
                                   int flags) {
    return engine_call(engine, "sc_engine_source_upload", [&]() -> int {
        if (!data || !how || !id) return fail(SC_ERR_ARGUMENT, "sc_engine_source_upload: no id, data or description");
        size_t bytes = 0;
        const int ok = upload_bytes(*how, bytes);
        if (ok != SC_OK) return ok;
        std::vector<uint8_t> buffer;
        {
            std::lock_guard<std::mutex> lock(engine->state);
            auto found = engine->spare.find(id);
            if (found != engine->spare.end()) {
                buffer.swap(found->second);
                engine->spare.erase(found);
            }
        }
        buffer.resize(bytes);
        std::memcpy(buffer.data(), data, bytes);  // outside the lock: the frame thread never waits on this copy
        std::lock_guard<std::mutex> lock(engine->state);
        Pic &pic = engine->uploads[id];
        std::swap(pic.data, buffer);
        if (buffer.capacity()) engine->spare[id] = std::move(buffer);
        pic.how = *how;
        pic.keep = (flags & SC_UPLOAD_KEEP) != 0;
        engine->forgets.erase(id);
        engine->draws.erase(id);
        return SC_OK;
    });
}

SC_API int sc_engine_source_forget(sc_engine *engine, uint64_t id) {
    return engine_call(engine, "sc_engine_source_forget", [&]() -> int {
        std::lock_guard<std::mutex> lock(engine->state);
        engine->uploads.erase(id);
        engine->spare.erase(id);
        engine->medias.erase(id);
        engine->media_sizes.erase(id);
        engine->visuals.erase(id);
        engine->draws.erase(id);
        engine->shareds.erase(id);
        engine->shared_frames.erase(id);
        engine->shared_held.erase(id);
        engine->holds.erase(id);
        engine->forgets.insert(id);
        return SC_OK;
    });
}

SC_API int sc_engine_source_hold(sc_engine *engine, uint64_t id, uint64_t source, uint64_t scene) {
    return engine_call(engine, "sc_engine_source_hold", [&]() -> int {
        if (!id || (source != 0) == (scene != 0) || id == source)
            return fail(SC_ERR_ARGUMENT, "sc_engine_source_hold: no id, or not exactly one of a source and a scene");
        std::lock_guard<std::mutex> lock(engine->state);
        engine->holds[id] = HoldWant{source, scene, ++engine->hold_serial};
        engine->forgets.erase(id);
        return SC_OK;
    });
}

SC_API int sc_engine_source_media(sc_engine *engine, uint64_t id, sc_media *media) {
    return engine_call(engine, "sc_engine_source_media", [&]() -> int {
        if (!id) return fail(SC_ERR_ARGUMENT, "sc_engine_source_media: no id");
        std::shared_ptr<void> player = media_hold(media);
        std::lock_guard<std::mutex> lock(engine->state);
        engine->visuals.erase(id);
        if (player) {
            engine->medias[id] = std::move(player);
            engine->uploads.erase(id);
            engine->forgets.erase(id);
        } else {
            engine->medias.erase(id);
        }
        return SC_OK;
    });
}

SC_API int sc_engine_source_media_size(sc_engine *engine, uint64_t id, int width, int height) {
    return engine_call(engine, "sc_engine_source_media_size", [&]() -> int {
        if (!id) return fail(SC_ERR_ARGUMENT, "sc_engine_source_media_size: no id");
        std::lock_guard<std::mutex> lock(engine->state);
        if (width > 0 && height > 0) engine->media_sizes[id] = {width, height};
        else engine->media_sizes.erase(id);
        return SC_OK;
    });
}

SC_API int sc_engine_source_draws(sc_engine *engine, uint64_t id, int width, int height, const sc_item *items,
                                  int count) {
    return engine_call(engine, "sc_engine_source_draws", [&]() -> int {
        if (!id) return fail(SC_ERR_ARGUMENT, "sc_engine_source_draws: no id");
        if (count > 4096 || (count > 0 && !items) || width > 8192 || height > 8192)
            return fail(SC_ERR_ARGUMENT, "sc_engine_source_draws: too big, or no items");
        DrawList d;
        d.width = width;
        d.height = height;
        d.count = width > 0 && height > 0 ? count : -1;
        if (d.count > 0) d.items.assign(items, items + count);
        std::lock_guard<std::mutex> lock(engine->state);
        engine->uploads.erase(id);
        engine->forgets.erase(id);
        engine->draws[id] = std::move(d);
        return SC_OK;
    });
}

SC_API int sc_engine_source_marquee(sc_engine *engine, uint64_t id, int width, int height, const sc_item *items,
                                    const float *widths, int count, int moving_from, float px_per_s, float clip_x0,
                                    float clip_x1, float period, double t0) {
    return engine_call(engine, "sc_engine_source_marquee", [&]() -> int {
        if (!id) return fail(SC_ERR_ARGUMENT, "sc_engine_source_marquee: no id");
        if (count > 4096 || (count > 0 && (!items || !widths)) || width > 8192 || height > 8192)
            return fail(SC_ERR_ARGUMENT, "sc_engine_source_marquee: too big, or no items");
        if (moving_from < 0 || moving_from > std::max(0, count) || !std::isfinite(px_per_s) ||
            !std::isfinite(clip_x0) || !std::isfinite(clip_x1) || !std::isfinite(period) || period < 0.0f ||
            !std::isfinite(t0))
            return fail(SC_ERR_ARGUMENT, "sc_engine_source_marquee: bad slide");
        DrawList d;
        d.width = width;
        d.height = height;
        d.count = width > 0 && height > 0 ? count : -1;
        if (d.count > 0) {
            d.items.assign(items, items + count);
            d.moving = true;
            d.marquee.moving_from = moving_from;
            d.marquee.px_per_s = px_per_s;
            d.marquee.clip_x0 = clip_x0;
            d.marquee.clip_x1 = clip_x1;
            d.marquee.period = period;
            d.marquee.t0 = t0;
            d.marquee.widths.assign(widths, widths + count);
        }
        std::lock_guard<std::mutex> lock(engine->state);
        engine->uploads.erase(id);  // the list is newer than a picture sent before it
        engine->forgets.erase(id);
        engine->draws[id] = std::move(d);
        return SC_OK;
    });
}

SC_API int sc_engine_source_visual(sc_engine *engine, uint64_t id, sc_visual *visual) {
    return engine_call(engine, "sc_engine_source_visual", [&]() -> int {
        if (!id) return fail(SC_ERR_ARGUMENT, "sc_engine_source_visual: no id");
        std::shared_ptr<void> drawings = visual_hold(visual);
        std::lock_guard<std::mutex> lock(engine->state);
        engine->medias.erase(id);
        if (drawings) {
            engine->visuals[id] = std::move(drawings);
            engine->uploads.erase(id);
            engine->forgets.erase(id);
        } else {
            engine->visuals.erase(id);
        }
        return SC_OK;
    });
}

SC_API int sc_engine_source_shared(sc_engine *engine, uint64_t id, const wchar_t *name) {
    return engine_call(engine, "sc_engine_source_shared", [&]() -> int {
        if (!id) return fail(SC_ERR_ARGUMENT, "sc_engine_source_shared: no id");
        std::string narrow;  // Python's block names are plain ASCII ("psm_..." or SprigCast's own)
        for (const wchar_t *c = name; c && *c; ++c) {
            if (*c < 0x20 || *c > 0x7E) return fail(SC_ERR_ARGUMENT, "sc_engine_source_shared: not a block name");
            narrow.push_back(static_cast<char>(*c));
        }
        std::lock_guard<std::mutex> lock(engine->state);
        if (!narrow.empty()) {
            engine->shareds[id] = narrow;
            engine->uploads.erase(id);
            engine->forgets.erase(id);
        } else {
            engine->shareds.erase(id);
            engine->shared_held.erase(id);
            engine->shared_frames.erase(id);
        }
        return SC_OK;
    });
}

SC_API int sc_engine_source_shared_frame(sc_engine *engine, uint64_t id, int slot, int width, int height, int stride,
                                         uint64_t slot_bytes) {
    return engine_call(engine, "sc_engine_source_shared_frame", [&]() -> int {
        if (!id || slot < 0 || width <= 0 || height <= 0 || stride <= 0 || !slot_bytes)
            return fail(SC_ERR_ARGUMENT, "sc_engine_source_shared_frame: bad picture");
        std::lock_guard<std::mutex> lock(engine->state);
        SharedFrame &f = engine->shared_frames[id];
        f.seq += 1;
        f.slot = static_cast<uint32_t>(slot);
        f.width = static_cast<uint32_t>(width);
        f.height = static_cast<uint32_t>(height);
        f.stride = static_cast<uint32_t>(stride);
        f.slot_bytes = slot_bytes;
        return SC_OK;
    });
}

SC_API int sc_engine_source_shared_hold(sc_engine *engine, uint64_t id, int held) {
    return engine_call(engine, "sc_engine_source_shared_hold", [&]() -> int {
        if (!id) return fail(SC_ERR_ARGUMENT, "sc_engine_source_shared_hold: no id");
        std::lock_guard<std::mutex> lock(engine->state);
        if (held) engine->shared_held.insert(id);
        else engine->shared_held.erase(id);
        return SC_OK;
    });
}

SC_API int sc_engine_source_capture(sc_engine *engine, uint64_t id, uint64_t window, uint64_t monitor, int flags,
                                    int interval_ms) {
    (void)id;
    (void)flags;
    (void)interval_ms;
    if (!window && !monitor) return engine_call(engine, "sc_engine_source_capture", [] { return SC_OK; });
    return engine_call(engine, "sc_engine_source_capture",
                       [] { return not_here("sc_engine_source_capture", "capture in the engine"); });
}

SC_API int sc_engine_source_capture_hold(sc_engine *engine, uint64_t id, int held) {
    (void)id;
    (void)held;
    return engine_call(engine, "sc_engine_source_capture_hold", [] { return SC_OK; });
}

SC_API int sc_engine_capture_state(sc_engine *engine, uint64_t id, int *state, int *width, int *height,
                                   uint64_t *frames) {
    (void)id;
    return engine_call(engine, "sc_engine_capture_state", [&]() -> int {
        if (state) *state = SC_SCREEN_NONE;
        if (width) *width = 0;
        if (height) *height = 0;
        if (frames) *frames = 0;
        return SC_OK;
    });
}

SC_API int sc_engine_capture_read(sc_engine *engine, uint64_t id, uint8_t *bgra, int stride, int max_width,
                                  int max_height, int *width, int *height) {
    (void)id;
    (void)bgra;
    (void)stride;
    (void)max_width;
    (void)max_height;
    if (width) *width = 0;
    if (height) *height = 0;
    return engine_call(engine, "sc_engine_capture_read",
                       [] { return not_here("sc_engine_capture_read", "capture in the engine"); });
}

// What the engine holds for its sources (the memory map line): textures on the card, sprig drawings, drawn lists,
// browser pages' blocks open, pictures kept for a rebuild.
SC_API int sc_engine_memory_note(sc_engine *engine, char *out, int size) {
    return engine_call(engine, "sc_engine_memory_note", [&]() -> int {
        if (!out || size < 2) return fail(SC_ERR_ARGUMENT, "sc_engine_memory_note: no room");
        out[0] = 0;
        std::unique_lock<std::timed_mutex> frame(engine->frame, std::chrono::milliseconds(FRAME_WAIT_MS));
        if (!frame.owns_lock()) {
            std::snprintf(out, static_cast<size_t>(size), "engine busy drawing, not counted this time");
            return SC_OK;
        }
        if (!engine->dev) return fail(SC_ERR_ARGUMENT, "sc_engine_memory_note: no device yet");
        const Compositor &comp = engine->dev->comp;
        uint64_t card = 0, parts = 0, drawn = 0, big = 0;
        for (auto &[id, src] : comp.sources) {
            const uint64_t texel = src.planar ? 1 : 4;  // planar: one byte a texel (the planes stacked)
            const uint64_t mine = static_cast<uint64_t>(src.texture.width) * src.texture.height * texel;
            card += mine;
            if (mine >= (uint64_t(8) << 20)) ++big;
        }
        for (auto &[id, t] : comp.parts) parts += static_cast<uint64_t>(t.width()) * t.height() * 4;
        for (auto &[id, d] : comp.drawn) drawn += static_cast<uint64_t>(d.target.width()) * d.target.height() * 4;
        size_t pages = 0;
        uint64_t page_bytes = 0;
        for (auto &[id, block] : engine->shared_open) {
            if (!block.view) continue;
            ++pages;
            page_bytes += block.size;
        }
        uint64_t kept = 0;
        for (auto &[id, pic] : engine->kept_sources) kept += pic.data.capacity();
        constexpr double MB = 1024.0 * 1024.0;
        std::snprintf(out, static_cast<size_t>(size),
                      "%zu sources %.0f MB on the card (%llu of 8 MB or more); sprigs %.0f MB; drawn lists %.0f MB; "
                      "browser pages open %zu (%.0f MB shared); kept for a rebuild %.0f MB",
                      comp.sources.size(), card / MB, static_cast<unsigned long long>(big), parts / MB, drawn / MB,
                      pages, page_bytes / MB, kept / MB);
        return SC_OK;
    });
}

SC_API int sc_engine_look_set(sc_engine *engine, uint64_t id, const float *table, int n) {
    return engine_call(engine, "sc_engine_look_set", [&]() -> int {
        if (!table || !id || n < 2 || n > 256) return fail(SC_ERR_ARGUMENT, "sc_engine_look_set: bad look");
        LookData look;
        look.n = n;
        look.table.assign(table, table + static_cast<size_t>(n) * n * n * 3);
        std::lock_guard<std::mutex> lock(engine->state);
        engine->looks[id] = std::move(look);
        return SC_OK;
    });
}

SC_API int sc_engine_mask_set(sc_engine *engine, uint64_t id, const uint8_t *rgba, int width, int height, int luma) {
    return engine_call(engine, "sc_engine_mask_set", [&]() -> int {
        if (!rgba || !id || width < 1 || height < 1 || width > 4096 || height > 4096)
            return fail(SC_ERR_ARGUMENT, "sc_engine_mask_set: bad picture");
        MaskData m;
        m.width = width;
        m.height = height;
        m.luma = luma != 0;
        m.rgba.assign(rgba, rgba + static_cast<size_t>(width) * height * 4);
        std::lock_guard<std::mutex> lock(engine->state);
        engine->masks[id] = std::move(m);
        return SC_OK;
    });
}

// Items' own shaders (Prism): GLSL from core/shader_files.py glsl_engine, compiled on the frame thread (OpenGL is
// that thread's). One the driver refuses is logged and its item drawn as it is.
SC_API int sc_engine_shader_set(sc_engine *engine, uint64_t id, const char *hlsl, int size) {
    return engine_call(engine, "sc_engine_shader_set", [&]() -> int {
        if (!id || size > (1 << 20) || (size > 0 && !hlsl))
            return fail(SC_ERR_ARGUMENT, "sc_engine_shader_set: bad shader");
        std::lock_guard<std::mutex> lock(engine->state);
        engine->shaders[id] = size > 0 ? std::string(hlsl, static_cast<size_t>(size)) : std::string();
        return SC_OK;
    });
}

SC_API int sc_engine_snapshot_set(sc_engine *engine, const sc_snapshot *snapshot) {
    return engine_call(engine, "sc_engine_snapshot_set", [&]() -> int {
        if (!snapshot || snapshot->scene_count < 0 || snapshot->item_count < 0 || snapshot->effects_count < 0 ||
            (snapshot->scene_count && !snapshot->scenes) || (snapshot->item_count && !snapshot->items) ||
            (snapshot->effects_count && !snapshot->effects))
            return fail(SC_ERR_ARGUMENT, "sc_engine_snapshot_set: bad snapshot");
        auto snap = std::make_shared<SnapData>();
        snap->scenes.assign(snapshot->scenes, snapshot->scenes + snapshot->scene_count);
        snap->items.assign(snapshot->items, snapshot->items + snapshot->item_count);
        snap->effects.assign(snapshot->effects, snapshot->effects + snapshot->effects_count);
        for (const sc_scene &scene : snap->scenes) {
            if (scene.first_item < 0 || scene.item_count < 0 ||
                static_cast<int64_t>(scene.first_item) + scene.item_count > snapshot->item_count)
                return fail(SC_ERR_ARGUMENT, "sc_engine_snapshot_set: a scene's items are outside the item list");
        }
        std::lock_guard<std::mutex> lock(engine->state);
        engine->snapshot = std::move(snap);
        engine->snapshot_new = true;
        return SC_OK;
    });
}

SC_API int sc_engine_preview_attach(sc_engine *engine, int canvas, void *hwnd, int max_fps, uint32_t background,
                                    int *out_id) {
    (void)canvas;
    (void)hwnd;
    (void)max_fps;
    (void)background;
    if (out_id) *out_id = 0;
    return engine_call(engine, "sc_engine_preview_attach",
                       [] { return not_here("sc_engine_preview_attach", "a preview window the engine shows"); });
}

SC_API int sc_engine_preview_detach(sc_engine *engine, int id) {
    (void)id;
    return guarded("sc_engine_preview_detach", [&]() -> int {
        if (!engine) return fail(SC_ERR_ARGUMENT, "sc_engine_preview_detach: no engine");
        return fail(SC_ERR_ARGUMENT, "sc_engine_preview_detach: no such preview");
    });
}

SC_API int sc_engine_stats_get(sc_engine *engine, sc_engine_stats *out) {
    return guarded("sc_engine_stats_get", [&]() -> int {
        if (!engine || !out) return fail(SC_ERR_ARGUMENT, "sc_engine_stats_get: no engine or output");
        std::lock_guard<std::mutex> lock(engine->state);
        *out = engine->stats;
        out->time = static_cast<double>(qpc() - engine->born) / static_cast<double>(qpf());
        out->hung = engine->hung.load() ? 1 : 0;
        out->faulted = engine->dead.load() ? 1 : 0;
        return SC_OK;
    });
}

SC_API int sc_engine_costs_take(sc_engine *engine, uint64_t *ids, float *ms, int max, int *count) {
    return guarded("sc_engine_costs_take", [&]() -> int {
        if (!engine || !count || max < 0 || (max > 0 && (!ids || !ms)))
            return fail(SC_ERR_ARGUMENT, "sc_engine_costs_take: no engine or room");
        std::vector<std::pair<uint64_t, int64_t>> all;
        {
            std::lock_guard<std::mutex> lock(engine->state);
            all.assign(engine->costs.begin(), engine->costs.end());
            engine->costs.clear();
        }
        std::sort(all.begin(), all.end(), [](const auto &a, const auto &b) { return a.second > b.second; });
        const int n = std::min(max, static_cast<int>(all.size()));
        for (int i = 0; i < n; ++i) {
            ids[i] = all[static_cast<size_t>(i)].first;
            ms[i] = static_cast<float>(1000.0 * static_cast<double>(all[static_cast<size_t>(i)].second) /
                                       static_cast<double>(qpf()));
        }
        *count = n;
        return SC_OK;
    });
}

SC_API int sc_engine_redraws_take(sc_engine *engine, uint64_t *ids, uint32_t *counts, int max, int *count) {
    return guarded("sc_engine_redraws_take", [&]() -> int {
        if (!engine || !count || max < 0 || (max > 0 && (!ids || !counts)))
            return fail(SC_ERR_ARGUMENT, "sc_engine_redraws_take: no engine or room");
        std::vector<std::pair<uint64_t, uint32_t>> all;
        {
            std::lock_guard<std::mutex> lock(engine->state);
            all.assign(engine->redrawn_by.begin(), engine->redrawn_by.end());
            engine->redrawn_by.clear();
        }
        std::sort(all.begin(), all.end(), [](const auto &a, const auto &b) { return a.second > b.second; });
        const int n = std::min(max, static_cast<int>(all.size()));
        for (int i = 0; i < n; ++i) {
            ids[i] = all[static_cast<size_t>(i)].first;
            counts[i] = all[static_cast<size_t>(i)].second;
        }
        *count = n;
        return SC_OK;
    });
}

SC_API int sc_engine_canvas_read(sc_engine *engine, int index, uint8_t *out, int width, int height) {
    return engine_call(engine, "sc_engine_canvas_read", [&]() -> int {
        if (!out || index < 0 || index >= SC_ENGINE_CANVASES)
            return fail(SC_ERR_ARGUMENT, "sc_engine_canvas_read: bad slot or output");
        std::unique_lock<std::mutex> lock(engine->state);
        const CanvasCfg &cfg = engine->canvases[index];
        if (cfg.width != width || cfg.height != height)
            return fail(SC_ERR_ARGUMENT, "sc_engine_canvas_read: that isn't the canvas's size");
        // Read by the frame thread two frames on: a frame already under way may have taken its work before this
        // call's changes. The canvas is drawn on those frames even with nobody else taking its picture.
        engine->read_asks[index] = 3;
        const uint64_t ticket = ++engine->read_ticket;
        engine->read_asked[index] = ticket;
        engine->read_from[index] = engine->stats.ticks + 2;
        lock.unlock();
        wake(engine);
        lock.lock();
        // Waits while frames keep coming (a slow card or software renderer may take seconds for one frame): gives
        // up after WAIT_MS with no frame finished and none under way, or READ_WAIT_MAX_MS in all.
        const auto give_up_at = std::chrono::steady_clock::now() + std::chrono::milliseconds(READ_WAIT_MAX_MS);
        bool done = false;
        while (true) {
            const uint64_t ticks = engine->stats.ticks;
            done = engine->changed.wait_for(lock, std::chrono::milliseconds(WAIT_MS), [&] {
                return engine->read_done[index] == ticket || engine->dead.load() || !engine->stats.running;
            });
            const bool going = engine->stats.ticks != ticks || engine->tick_started.load() != 0;  // mid-frame
            if (done || !going || std::chrono::steady_clock::now() >= give_up_at) break;
        }
        if (engine->dead.load()) return fail(SC_ERR_FAULTED, "sc_engine_canvas_read: the engine stopped");
        if (!done) return fail(SC_ERR_TIMEOUT, "sc_engine_canvas_read: no frame in 2 s");
        if (engine->read_code[index] == SC_ERR_TIMEOUT)
            return fail(SC_ERR_TIMEOUT, "sc_engine_canvas_read: the canvas isn't drawn yet");
        if (engine->read_code[index] != SC_OK) return fail(engine->read_code[index], "sc_engine_canvas_read: failed");
        const std::vector<uint8_t> &pixels = engine->read_pixels[index];
        if (pixels.size() != static_cast<size_t>(width) * height * 4)
            return fail(SC_ERR_TIMEOUT, "sc_engine_canvas_read: the canvas changed size");
        std::memcpy(out, pixels.data(), pixels.size());
        return SC_OK;
    });
}

SC_API int sc_engine_canvas_transition(sc_engine *engine, int index, uint64_t from, const sc_transition *how) {
    return engine_call(engine, "sc_engine_canvas_transition", [&]() -> int {
        if (index < 0 || index >= SC_ENGINE_CANVASES)
            return fail(SC_ERR_ARGUMENT, "sc_engine_canvas_transition: no such slot");
        const bool stop = from == 0 || !how;
        const bool known = (how && how->mode >= SC_TRANSITION_FADE && how->mode <= SC_TRANSITION_BLOOM) ||
                           (how && how->mode == SC_TRANSITION_STINGER);
        if (!stop && (!known || !(how->seconds > 0)))
            return fail(SC_ERR_ARGUMENT, "sc_engine_canvas_transition: unknown kind or no length");
        std::lock_guard<std::mutex> lock(engine->state);
        TransitionCfg &t = engine->transitions[index];
        t.from = stop ? 0 : from;
        t.how = stop ? sc_transition{} : *how;
        t.move.reset();
        ++t.serial;
        return SC_OK;
    });
}

// engine.cpp's, line for line: the pieces are checked and copied once, and each frame draws them (move.cpp).
SC_API int sc_engine_canvas_move(sc_engine *engine, int index, uint64_t from, float seconds, const sc_move *move) {
    return engine_call(engine, "sc_engine_canvas_move", [&]() -> int {
        if (index < 0 || index >= SC_ENGINE_CANVASES || !from || !move || !(seconds > 0))
            return fail(SC_ERR_ARGUMENT, "sc_engine_canvas_move: no such slot, no scene or move, or no length");
        auto plan = std::make_shared<sc::MovePlan>();
        const char *why = nullptr;
        if (!sc::move_plan(*move, *plan, why))
            return fail(SC_ERR_ARGUMENT, std::string("sc_engine_canvas_move: ") + why);
        std::lock_guard<std::mutex> lock(engine->state);
        TransitionCfg &t = engine->transitions[index];
        t.from = from;
        t.how = sc_transition{};
        t.how.mode = SC_TRANSITION_MOVE;
        t.how.seconds = seconds;
        t.move = std::move(plan);
        ++t.serial;
        return SC_OK;
    });
}

SC_API int sc_engine_canvas_watch(sc_engine *engine, int index, int width, int height, int max_fps) {
    return engine_call(engine, "sc_engine_canvas_watch", [&]() -> int {
        if (index < 0 || index >= SC_ENGINE_CANVASES || max_fps < 0)
            return fail(SC_ERR_ARGUMENT, "sc_engine_canvas_watch: bad slot or rate");
        const bool off = width == 0 && height == 0;
        if (!off && (width < 1 || height < 1 || width > 16384 || height > 16384))
            return fail(SC_ERR_ARGUMENT, "sc_engine_canvas_watch: size must be 1 to 16384 each way");
        std::lock_guard<std::mutex> lock(engine->state);
        Watch &w = engine->watches[index];
        w.width = width;
        w.height = height;
        w.max_fps = max_fps;
        if (off) {
            w.latest = std::vector<uint8_t>();
            w.latest_w = w.latest_h = 0;
        }
        return SC_OK;
    });
}

SC_API int sc_engine_canvas_take(sc_engine *engine, int index, uint8_t *out, int width, int height, uint64_t *seq,
                                 int *fresh, double *drawn) {
    return engine_call(engine, "sc_engine_canvas_take", [&]() -> int {
        if (!out || !seq || !fresh || index < 0 || index >= SC_ENGINE_CANVASES)
            return fail(SC_ERR_ARGUMENT, "sc_engine_canvas_take: bad slot or output");
        *fresh = 0;
        std::lock_guard<std::mutex> lock(engine->state);
        const Watch &w = engine->watches[index];
        if (w.seq <= *seq || w.latest_w != width || w.latest_h != height || w.latest.empty()) return SC_OK;
        std::memcpy(out, w.latest.data(), w.latest.size());
        *seq = w.seq;
        *fresh = 1;
        if (drawn) *drawn = w.drawn;
        return SC_OK;
    });
}

SC_API int sc_engine_output_set(sc_engine *engine, int index, int slot, int width, int height, int scale_mode,
                                int flags) {
    return engine_call(engine, "sc_engine_output_set", [&]() -> int {
        if (index < 0 || index >= SC_ENGINE_CANVASES || slot < 0 || slot >= SC_ENGINE_OUTPUTS)
            return fail(SC_ERR_ARGUMENT, "sc_engine_output_set: no such canvas or output slot");
        if (scale_mode < SC_SCALE_BILINEAR || scale_mode > SC_SCALE_LANCZOS)
            return fail(SC_ERR_ARGUMENT, "sc_engine_output_set: unknown scaling");
        const bool off = width == 0 && height == 0;
        if (!off && (width < 2 || height < 2 || width % 2 || height % 2 || width > 16384 || height > 16384))
            return fail(SC_ERR_ARGUMENT, "sc_engine_output_set: width and height must be even, 2 to 16384");
        std::lock_guard<std::mutex> lock(engine->state);
        Output &out = engine->outputs[index][slot];
        const bool share = !off && (flags & SC_OUTPUT_SHARE) != 0;
        if (out.width == width && out.height == height && out.scale == scale_mode && out.share == share) return SC_OK;
        out.width = width;
        out.height = height;
        out.scale = scale_mode;
        out.share = share;
        ++out.serial;
        out.ready.clear();
        out.spare.clear();
        out.dropped = 0;
        out.link.reset();
        return SC_OK;
    });
}

SC_API int sc_engine_output_link(sc_engine *engine, int index, int slot, const sc_output_link *link) {
    return engine_call(engine, "sc_engine_output_link", [&]() -> int {
        if (!link || !link->writer || index < 0 || index >= SC_ENGINE_CANVASES || slot < 0 ||
            slot >= SC_ENGINE_OUTPUTS || link->fps_num < 1 || link->fps_den < 1 || !(link->fill_seconds >= 0))
            return fail(SC_ERR_ARGUMENT, "sc_engine_output_link: bad slot, writer or rate");
        std::shared_ptr<void> share = sc::writer_share(link->writer);
        int ww = 0, wh = 0;
        sc::writer_size(share, &ww, &wh);
        std::shared_ptr<Link> l;
        {
            std::lock_guard<std::mutex> lock(engine->state);
            Output &out = engine->outputs[index][slot];
            if (out.width != ww || out.height != wh)
                return fail(SC_ERR_ARGUMENT, "sc_engine_output_link: the output isn't the writer's size");
            if (out.share)
                return fail(SC_ERR_ARGUMENT, "sc_engine_output_link: frames on the card are Windows' only");
            l = out.link;
            if (!l || l->ended.load()) l = out.link = std::make_shared<Link>();
        }
        std::lock_guard<std::mutex> hold(l->use);
        if (l->writer.get() != share.get()) {
            l->writer = share;
            l->last = -1;
        }
        l->start = link->start;
        l->fps_num = link->fps_num;
        l->fps_den = link->fps_den;
        l->keep = link->keep != 0;
        l->fill = std::min(link->fill_seconds, 60.0);
        l->last = std::max(l->last, link->last_pts);
        return SC_OK;
    });
}

SC_API int sc_engine_output_unlink(sc_engine *engine, int index, int slot, int64_t *last_pts, int *linked) {
    return guarded("sc_engine_output_unlink", [&]() -> int {  // works on a stopped engine too
        if (last_pts) *last_pts = -1;
        if (linked) *linked = 0;
        if (!engine || index < 0 || index >= SC_ENGINE_CANVASES || slot < 0 || slot >= SC_ENGINE_OUTPUTS)
            return fail(SC_ERR_ARGUMENT, "sc_engine_output_unlink: bad slot");
        std::shared_ptr<Link> l;
        {
            std::lock_guard<std::mutex> lock(engine->state);
            l.swap(engine->outputs[index][slot].link);
        }
        if (!l) return SC_OK;
        std::lock_guard<std::mutex> hold(l->use);  // waits for a frame being handed over
        if (linked) *linked = l->ended.load() ? 0 : 1;
        if (last_pts) *last_pts = l->writer ? std::max(l->last, sc::writer_last(l->writer)) : l->last;
        l->writer.reset();
        l->ended = true;
        return SC_OK;
    });
}

SC_API int sc_engine_output_link_camera(sc_engine *engine, int index, int slot, const wchar_t *name, int width,
                                        int height, int keep) {
    (void)index;
    (void)slot;
    (void)name;
    (void)width;
    (void)height;
    (void)keep;
    return engine_call(engine, "sc_engine_output_link_camera",
                       [] { return not_here("sc_engine_output_link_camera", "the virtual camera's block"); });
}

SC_API int sc_engine_output_camera_frames(sc_engine *engine, int index, int slot, uint64_t *frames) {
    (void)index;
    (void)slot;
    if (frames) *frames = 0;
    return guarded("sc_engine_output_camera_frames", [&]() -> int {
        if (!engine || !frames) return fail(SC_ERR_ARGUMENT, "sc_engine_output_camera_frames: bad slot");
        return SC_OK;
    });
}

SC_API int sc_engine_output_take(sc_engine *engine, int index, int slot, uint8_t *out, size_t bytes, int *fresh,
                                 double *drawn, uint64_t *dropped) {
    return engine_call(engine, "sc_engine_output_take", [&]() -> int {
        if (!out || !fresh || index < 0 || index >= SC_ENGINE_CANVASES || slot < 0 || slot >= SC_ENGINE_OUTPUTS)
            return fail(SC_ERR_ARGUMENT, "sc_engine_output_take: bad slot or output");
        *fresh = 0;
        OutFrame frame;
        {
            std::lock_guard<std::mutex> lock(engine->state);
            Output &o = engine->outputs[index][slot];
            if (dropped) *dropped = o.dropped;
            if (bytes != static_cast<size_t>(o.width) * o.height * 3 / 2)
                return fail(SC_ERR_ARGUMENT, "sc_engine_output_take: that isn't the output's size");
            if (o.ready.empty()) return SC_OK;
            frame = std::move(o.ready.front());
            o.ready.pop_front();
        }
        if (frame.data.size() == bytes) {
            std::memcpy(out, frame.data.data(), bytes);
            *fresh = 1;
            if (drawn) *drawn = frame.drawn;
        }
        std::lock_guard<std::mutex> lock(engine->state);
        Output &o = engine->outputs[index][slot];
        if (o.spare.size() < 2 && frame.data.size() == bytes) o.spare.push_back(std::move(frame.data));
        return SC_OK;
    });
}

SC_API int sc_engine_device(sc_engine *engine, void **device, int *rebuilds) {
    if (device) *device = nullptr;
    (void)rebuilds;
    return engine_call(engine, "sc_engine_device",
                       [] { return not_here("sc_engine_device", "an encoder on the engine's device"); });
}

// No frames stay on the card here: state -1 tells Python this device can't, and the output goes through memory.
SC_API int sc_engine_output_take_texture(sc_engine *engine, int index, int slot, void **texture, uint64_t *pool,
                                         int *entry, double *drawn, int *state, uint64_t *dropped) {
    (void)drawn;
    return engine_call(engine, "sc_engine_output_take_texture", [&]() -> int {
        if (!texture || !pool || !entry || !state || index < 0 || index >= SC_ENGINE_CANVASES || slot < 0 ||
            slot >= SC_ENGINE_OUTPUTS)
            return fail(SC_ERR_ARGUMENT, "sc_engine_output_take_texture: bad slot or output");
        *texture = nullptr;
        *state = -1;
        std::lock_guard<std::mutex> lock(engine->state);
        if (dropped) *dropped = engine->outputs[index][slot].dropped;
        return SC_OK;
    });
}

SC_API int sc_engine_output_give_back(sc_engine *engine, int index, int slot, uint64_t pool, int entry) {
    (void)index;
    (void)slot;
    (void)pool;
    (void)entry;
    return guarded("sc_engine_output_give_back", [&]() -> int {
        if (!engine) return fail(SC_ERR_ARGUMENT, "sc_engine_output_give_back: no engine");
        return SC_OK;
    });
}

SC_API void sc_com_release(void *unknown) { (void)unknown; }

SC_API int sc_engine_debug_fault(sc_engine *engine, int kind) {
    return engine_call(engine, "sc_engine_debug_fault", [&]() -> int {
        if (kind < 1 || kind > 4) return fail(SC_ERR_ARGUMENT, "sc_engine_debug_fault: kind 1 to 4");
        {
            std::lock_guard<std::mutex> lock(engine->state);
            engine->fault = kind;
        }
        wake(engine);
        return SC_OK;
    });
}

}  // extern "C"
