// SprigCast's own camera reader for Linux (camera_reader.h): V4L2 straight from the kernel's driver, for every USB
// webcam and capture card. PyAV's FFmpeg on Linux has no V4L2 input, so before this the cameras were read in Python
// through OpenCV, each picture decoded and copied under Python's lock. Here the driver's own buffers are mapped once
// and handed to the player as they come (no copy); MJPEG, which most webcams send at 720p and up, is decoded by the
// player with FFmpeg's MJPEG decoder (Layout::mjpeg).
//
// Names are device paths ("/dev/video0", sources/camera.py v4l2_cameras). Options as on Windows: video_size=WxH,
// framerate=N, and input_format (mjpeg, yuyv422, nv12, ...) to ask for one format; without it, MJPEG first, then raw.
// Written from the kernel's V4L2 documentation; no code of OBS, FFmpeg or OpenCV is in it.
#if defined(__linux__)

#include "camera_reader.h"

#include <fcntl.h>
#include <linux/videodev2.h>
#include <poll.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>

#include <cerrno>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <vector>

namespace sc::cam {
namespace {

double now_s() {
    return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

int xioctl(int fd, unsigned long request, void *arg) {
    int r;
    do {
        r = ioctl(fd, request, arg);
    } while (r == -1 && errno == EINTR);
    return r;
}

struct Want {
    int width = 0, height = 0;
    double fps = 0;
    uint32_t format = 0;  // 0: MJPEG first, then raw ones
};

struct Known {
    const char *name;  // as FFmpeg names it
    uint32_t fourcc;
    Layout layout;
};

constexpr Known KNOWN[] = {
    {"mjpeg", V4L2_PIX_FMT_MJPEG, Layout::mjpeg},     {"mjpeg", V4L2_PIX_FMT_JPEG, Layout::mjpeg},
    {"yuyv422", V4L2_PIX_FMT_YUYV, Layout::yuy2},     {"nv12", V4L2_PIX_FMT_NV12, Layout::nv12},
    {"uyvy422", V4L2_PIX_FMT_UYVY, Layout::uyvy},     {"yuv420p", V4L2_PIX_FMT_YUV420, Layout::i420},
    {"yuv420p", V4L2_PIX_FMT_YVU420, Layout::yv12},   {"bgr24", V4L2_PIX_FMT_BGR24, Layout::bgr24},
    {"bgr0", V4L2_PIX_FMT_XBGR32, Layout::bgr0},      {"bgr0", V4L2_PIX_FMT_BGR32, Layout::bgr0},
};

const Known *known(uint32_t fourcc) {
    for (const Known &k : KNOWN)
        if (k.fourcc == fourcc) return &k;
    return nullptr;
}

bool parse_options(const std::string &options, Want &want, std::string &why) {
    size_t at = 0;
    while (at < options.size()) {
        size_t end = options.find(':', at);
        if (end == std::string::npos) end = options.size();
        const std::string pair = options.substr(at, end - at);
        at = end + 1;
        if (pair.empty()) continue;
        const size_t eq = pair.find('=');
        if (eq == std::string::npos) {
            why = "can't read " + pair;
            return false;
        }
        const std::string key = pair.substr(0, eq), value = pair.substr(eq + 1);
        if (key == "video_size") {
            if (std::sscanf(value.c_str(), "%dx%d", &want.width, &want.height) != 2) {
                why = "can't read the size " + value;
                return false;
            }
        } else if (key == "framerate") {
            want.fps = std::atof(value.c_str());
        } else if (key == "input_format" || key == "pixel_format") {
            want.format = 0;
            for (const Known &k : KNOWN)
                if (value == k.name) {
                    want.format = k.fourcc;
                    break;
                }
            if (!want.format) {
                why = "doesn't know the format " + value;
                return false;
            }
        } else if (key != "rtbufsize") {
            why = "doesn't know " + key;
            return false;
        }
    }
    return true;
}

class V4l2Reader final : public Reader {
public:
    ~V4l2Reader() override {
        if (fd >= 0) {
            v4l2_buf_type type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
            xioctl(fd, VIDIOC_STREAMOFF, &type);
        }
        for (const Mapped &m : maps)
            if (m.start != MAP_FAILED) munmap(m.start, m.length);
        if (fd >= 0) close(fd);
    }

    Outcome open(const std::string &path, const std::string &options, double wanted_gap, std::string &why) {
        Want want;
        if (!parse_options(options, want, why)) return Outcome::not_raw;
        gap = wanted_gap;
        fd = ::open(path.c_str(), O_RDWR | O_NONBLOCK | O_CLOEXEC);
        if (fd < 0) {
            why = errno == ENOENT ? "not found" : errno == EBUSY ? "in use" : std::strerror(errno);
            return errno == ENOENT ? Outcome::refused : errno == EBUSY ? Outcome::busy : Outcome::refused;
        }
        v4l2_capability cap{};
        if (xioctl(fd, VIDIOC_QUERYCAP, &cap) < 0) {
            why = "not a V4L2 device";
            return Outcome::refused;
        }
        const uint32_t caps = (cap.capabilities & V4L2_CAP_DEVICE_CAPS) ? cap.device_caps : cap.capabilities;
        if (!(caps & V4L2_CAP_VIDEO_CAPTURE) || !(caps & V4L2_CAP_STREAMING)) {
            why = "gives no pictures to stream";
            return Outcome::refused;
        }
        // Formats to try, in order: the one asked, else MJPEG (a USB 2 webcam's raw 1080p is 5 fps) then raw ones.
        std::vector<uint32_t> order;
        if (want.format) {
            order.push_back(want.format);
        } else {
            for (const Known &k : KNOWN) order.push_back(k.fourcc);
        }
        v4l2_format fmt{};
        fmt.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        bool set = false;
        if (!want.width && !want.format) {  // its own mode, if it is one this reader knows
            if (xioctl(fd, VIDIOC_G_FMT, &fmt) == 0 && known(fmt.fmt.pix.pixelformat)) set = true;
        }
        for (size_t i = 0; !set && i < order.size(); ++i) {
            v4l2_format ask{};
            ask.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
            if (xioctl(fd, VIDIOC_G_FMT, &ask) < 0) break;
            ask.fmt.pix.pixelformat = order[i];
            if (want.width) {
                ask.fmt.pix.width = static_cast<uint32_t>(want.width);
                ask.fmt.pix.height = static_cast<uint32_t>(want.height);
            }
            ask.fmt.pix.field = V4L2_FIELD_ANY;
            if (xioctl(fd, VIDIOC_TRY_FMT, &ask) < 0) continue;
            if (ask.fmt.pix.pixelformat != order[i]) continue;  // not offered
            if (want.width && (static_cast<int>(ask.fmt.pix.width) != want.width ||
                               static_cast<int>(ask.fmt.pix.height) != want.height))
                continue;  // not at this size
            if (xioctl(fd, VIDIOC_S_FMT, &ask) < 0) {
                if (errno == EBUSY) {
                    why = "in use";
                    return Outcome::busy;
                }
                continue;
            }
            fmt = ask;
            set = true;
        }
        if (!set) {
            why = want.width ? "no format at " + std::to_string(want.width) + "x" + std::to_string(want.height)
                             : "no format this reader knows";
            return Outcome::refused;
        }
        const Known *k = known(fmt.fmt.pix.pixelformat);
        if (!k) {
            why = "no format this reader knows";
            return Outcome::refused;
        }
        layout = k->layout;
        format = k->name;
        width = static_cast<int>(fmt.fmt.pix.width);
        height = static_cast<int>(fmt.fmt.pix.height);
        stride = static_cast<int>(fmt.fmt.pix.bytesperline);
        if (!stride && layout != Layout::mjpeg)
            stride = width * (layout == Layout::yuy2 || layout == Layout::uyvy ? 2
                              : layout == Layout::bgr24                         ? 3
                              : layout == Layout::bgr0                          ? 4
                                                                                : 1);
        // The rate: asked when given; what it really gives is read back.
        v4l2_streamparm parm{};
        parm.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        if (want.fps > 0 && xioctl(fd, VIDIOC_G_PARM, &parm) == 0 &&
            (parm.parm.capture.capability & V4L2_CAP_TIMEPERFRAME)) {
            parm.parm.capture.timeperframe.numerator = 1000;
            parm.parm.capture.timeperframe.denominator = static_cast<uint32_t>(want.fps * 1000 + 0.5);
            xioctl(fd, VIDIOC_S_PARM, &parm);
        }
        std::memset(&parm, 0, sizeof parm);
        parm.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        if (xioctl(fd, VIDIOC_G_PARM, &parm) == 0 && parm.parm.capture.timeperframe.numerator)
            fps = static_cast<double>(parm.parm.capture.timeperframe.denominator) /
                  parm.parm.capture.timeperframe.numerator;
        if (want.fps > 0 && fps > 0 && fps < want.fps * 0.9) {
            why = "gives " + std::to_string(static_cast<int>(fps + 0.5)) + " fps at this size, not " +
                  std::to_string(static_cast<int>(want.fps + 0.5));
            return Outcome::refused;
        }
        // Four of the driver's buffers, mapped once.
        v4l2_requestbuffers req{};
        req.count = 4;
        req.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        req.memory = V4L2_MEMORY_MMAP;
        if (xioctl(fd, VIDIOC_REQBUFS, &req) < 0 || req.count < 2) {
            why = errno == EBUSY ? "in use" : "has no buffers to give";
            return errno == EBUSY ? Outcome::busy : Outcome::broken;
        }
        for (uint32_t i = 0; i < req.count; ++i) {
            v4l2_buffer b{};
            b.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
            b.memory = V4L2_MEMORY_MMAP;
            b.index = i;
            if (xioctl(fd, VIDIOC_QUERYBUF, &b) < 0) {
                why = "couldn't look at its buffers";
                return Outcome::broken;
            }
            void *start = mmap(nullptr, b.length, PROT_READ | PROT_WRITE, MAP_SHARED, fd, b.m.offset);
            maps.push_back({start, b.length});
            if (start == MAP_FAILED) {
                why = "couldn't map its buffers";
                return Outcome::broken;
            }
            if (xioctl(fd, VIDIOC_QBUF, &b) < 0) {
                why = "couldn't queue its buffers";
                return Outcome::broken;
            }
        }
        v4l2_buf_type type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        if (xioctl(fd, VIDIOC_STREAMON, &type) < 0) {
            why = errno == EBUSY ? "in use" : std::string("wouldn't start: ") + std::strerror(errno);
            return errno == EBUSY ? Outcome::busy : Outcome::refused;
        }
        return Outcome::opened;
    }

    bool next(Frame &out, double timeout_s) override {
        give_back();
        const double until = now_s() + timeout_s;
        for (;;) {
            const double left = until - now_s();
            if (left <= 0) return false;
            pollfd p{fd, POLLIN, 0};
            const int r = poll(&p, 1, static_cast<int>(left * 1000) + 1);
            if (r < 0 && errno == EINTR) continue;
            if (r < 0 || (p.revents & (POLLERR | POLLHUP | POLLNVAL))) {
                set_lost("the camera went away");
                return false;
            }
            if (r == 0) return false;
            v4l2_buffer b{};
            b.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
            b.memory = V4L2_MEMORY_MMAP;
            if (xioctl(fd, VIDIOC_DQBUF, &b) < 0) {
                if (errno == EAGAIN) continue;
                set_lost(errno == ENODEV ? "the camera was unplugged" : std::string("the camera stopped: ") +
                                                                            std::strerror(errno));
                return false;
            }
            const double now = now_s();
            {
                std::lock_guard<std::mutex> hold(lock);
                ++counts.arrived;
            }
            const bool bad = (b.flags & V4L2_BUF_FLAG_ERROR) || !b.bytesused;
            if (bad || (gap > 0 && now - last < gap)) {  // faster than wanted, or a broken one: straight back
                std::lock_guard<std::mutex> hold(lock);
                if (bad) ++counts.short_;
                else ++counts.skipped;
                xioctl(fd, VIDIOC_QBUF, &b);
                continue;
            }
            const double beat = gap / 0.95;  // on a steady beat: a late picture doesn't push the next one out
            last = gap > 0 && now - last < 2 * beat ? last + beat : now;
            out.data = static_cast<const uint8_t *>(maps[b.index].start);
            out.size = b.bytesused;
            out.width = width;
            out.height = height;
            out.stride = stride;
            out.layout = layout;
            out.bottom_up = false;
            held = b;
            holding = true;
            std::lock_guard<std::mutex> hold(lock);
            ++counts.copied;
            ++counts.taken;
            return true;
        }
    }

    std::string lost() override {
        std::lock_guard<std::mutex> hold(lock);
        return gone;
    }

    Tally tally() override {
        std::lock_guard<std::mutex> hold(lock);
        return counts;
    }

private:
    struct Mapped {
        void *start;
        size_t length;
    };
    int fd = -1;
    std::vector<Mapped> maps;
    Layout layout = Layout::yuy2;
    int stride = 0;
    double gap = 0, last = 0;
    v4l2_buffer held{};  // the picture the player has now: back to the driver at the next call
    bool holding = false;
    std::mutex lock;
    Tally counts;
    std::string gone;

    void give_back() {
        if (holding) {
            xioctl(fd, VIDIOC_QBUF, &held);
            holding = false;
        }
    }
    void set_lost(const std::string &why) {
        std::lock_guard<std::mutex> hold(lock);
        gone = why;
    }
};

}  // namespace

bool reader_takes(const std::string &name, const std::string &options) {
    Want want;
    std::string why;
    return name.rfind("/dev/video", 0) == 0 && parse_options(options, want, why);
}

std::unique_ptr<Reader> open_reader(const std::string &name, const std::string &options, double gap, Outcome &outcome,
                                    std::string &why) {
    why.clear();
    try {
        auto reader = std::make_unique<V4l2Reader>();
        outcome = reader->open(name, options, gap, why);
        if (outcome == Outcome::opened) return reader;
    } catch (const std::bad_alloc &) {
        outcome = Outcome::broken;
        why = "out of memory";
    }
    return nullptr;
}

}  // namespace sc::cam

#endif  // __linux__
