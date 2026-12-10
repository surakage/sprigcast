// SprigCast's own camera reader for a Mac (camera_reader.h): AVFoundation's capture session, read on a queue of its
// own. FFmpeg's avfoundation input made a new packet for every picture and copied it again into the player; its open
// could also hang for good inside AVFoundation (a FaceTime camera on 0.6 test build 5: opens stacked up while the
// first never came back, PR 1469). Here each picture is copied once into one of three buffers made at open and
// reused, a picture faster than wanted is left before any copy, and an open that doesn't answer in a few seconds is
// given up on (the session stays with its own queue; nothing waits on it).
//
// Names as FFmpeg's avfoundation input takes them ("FaceTime HD Camera:none", or a number), modes as
// sources/avfoundation.camera_modes asks ("video_size=1280x720:framerate=30:pixel_format=nv12"). Without
// pixel_format the camera's own format is kept when the player knows it (420v/420f as NV12, 2vuy as UYVY, yuvs as
// YUY2), else NV12. A phone's screen (a "muxed" device, picture and sound together) stays with FFmpeg.
// Written from Apple's AVFoundation and Core Video documentation; no code of OBS or FFmpeg is in it.
#if defined(__APPLE__)

#include "camera_reader.h"

#import <AVFoundation/AVFoundation.h>
#import <CoreMedia/CoreMedia.h>
#import <CoreVideo/CoreVideo.h>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <vector>

namespace sc::cam {
namespace {

constexpr double START_WAIT_S = 4.0;  // an open that hasn't started by then isn't answering (PR 1469's guard)

double now_s() {
    return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

struct Want {
    int width = 0, height = 0;
    double fps = 0;
    bool nv12 = false;  // pixel_format=nv12 asked
};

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
        } else if (key == "pixel_format") {
            if (value != "nv12") {
                why = "doesn't know the format " + value;
                return false;
            }
            want.nv12 = true;
        } else if (key != "rtbufsize") {
            why = "doesn't know " + key;
            return false;
        }
    }
    return true;
}

std::string device_name(const std::string &name) {
    std::string n = name;
    const std::string none = ":none";  // no sound asked for
    if (n.size() >= none.size() && n.compare(n.size() - none.size(), none.size(), none) == 0)
        n.resize(n.size() - none.size());
    return n;
}

NSArray<AVCaptureDevice *> *cameras() {
    NSMutableArray<AVCaptureDeviceType> *types = [NSMutableArray arrayWithObject:AVCaptureDeviceTypeBuiltInWideAngleCamera];
    if (@available(macOS 14.0, *)) {
        [types addObject:AVCaptureDeviceTypeExternal];
        [types addObject:AVCaptureDeviceTypeContinuityCamera];
    } else {
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
        [types addObject:AVCaptureDeviceTypeExternalUnknown];
#pragma clang diagnostic pop
    }
    AVCaptureDeviceDiscoverySession *found =
        [AVCaptureDeviceDiscoverySession discoverySessionWithDeviceTypes:types
                                                               mediaType:AVMediaTypeVideo
                                                                position:AVCaptureDevicePositionUnspecified];
    return found.devices;
}

// The camera with this name (or FFmpeg's number for it: its place among the video devices).
AVCaptureDevice *find_camera(const std::string &wanted) {
    NSArray<AVCaptureDevice *> *all = cameras();
    char *end = nullptr;
    const long index = std::strtol(wanted.c_str(), &end, 10);
    if (!wanted.empty() && end && *end == 0) return index >= 0 && index < static_cast<long>(all.count) ? all[index] : nil;
    for (AVCaptureDevice *d in all)
        if (wanted == d.localizedName.UTF8String) return d;
    return nil;
}

// The device's format for the size and rate asked (its own size when none asked), and the frame time to set.
AVCaptureDeviceFormat *choose_format(AVCaptureDevice *device, const Want &want, CMTime &duration) {
    AVCaptureDeviceFormat *best = nil;
    for (AVCaptureDeviceFormat *f in device.formats) {
        const CMVideoDimensions size = CMVideoFormatDescriptionGetDimensions(f.formatDescription);
        if (want.width && (size.width != want.width || size.height != want.height)) continue;
        if (!want.width && f != device.activeFormat) continue;
        for (AVFrameRateRange *r in f.videoSupportedFrameRateRanges) {
            if (want.fps > 0 && (want.fps < r.minFrameRate - 0.01 || want.fps > r.maxFrameRate + 0.01)) continue;
            if (want.fps > 0) {
                duration = std::abs(want.fps - r.maxFrameRate) < 0.01 ? r.minFrameDuration
                                                                     : CMTimeMake(1000, static_cast<int32_t>(want.fps * 1000));
            } else {
                duration = r.minFrameDuration;
            }
            best = f;
            break;
        }
        if (best) break;
    }
    return best;
}

}  // namespace

class MacReader;

}  // namespace sc::cam

@interface SCCameraOutput : NSObject <AVCaptureVideoDataOutputSampleBufferDelegate>
@property(nonatomic, assign) sc::cam::MacReader *reader;
@end

namespace sc::cam {

class MacReader final : public Reader {
public:
    ~MacReader() override {
        if (stopped_note) [[NSNotificationCenter defaultCenter] removeObserver:stopped_note];
        if (session) [session stopRunning];
        if (queue) {  // a picture still being handed over finishes first; none reaches this reader after
            SCCameraOutput *o = output;
            dispatch_sync(queue, ^{
              o.reader = nullptr;
            });
        }
        for (int i = 0; i < 3; ++i) let_go(i);
    }

    // On the session's queue, for each picture the camera sends.
    void picture(CMSampleBufferRef sample) {
        const double now = now_s();
        {
            std::lock_guard<std::mutex> hold(lock);
            ++counts.arrived;
            if (gap > 0 && last_copy > 0 && now - last_copy < gap * 0.9) {
                ++counts.skipped;
                return;
            }
        }
        CVImageBufferRef image = CMSampleBufferGetImageBuffer(sample);
        if (!image) return;
        if (CVPixelBufferLockBaseAddress(image, kCVPixelBufferLock_ReadOnly) != kCVReturnSuccess) return;
        const OSType type = CVPixelBufferGetPixelFormatType(image);
        const int w = static_cast<int>(CVPixelBufferGetWidth(image)), h = static_cast<int>(CVPixelBufferGetHeight(image));
        Layout layout = Layout::nv12;
        int stride = 0;
        size_t bytes = 0;
        const bool planar = CVPixelBufferIsPlanar(image);
        if (type == kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange || type == kCVPixelFormatType_420YpCbCr8BiPlanarFullRange) {
            stride = (w + 63) / 64 * 64;
            bytes = static_cast<size_t>(stride) * h * 3 / 2;
        } else if (type == kCVPixelFormatType_422YpCbCr8 || type == kCVPixelFormatType_422YpCbCr8_yuvs) {
            layout = type == kCVPixelFormatType_422YpCbCr8 ? Layout::uyvy : Layout::yuy2;
            stride = static_cast<int>(CVPixelBufferGetBytesPerRow(image));
            bytes = static_cast<size_t>(stride) * h;
        } else if (type == kCVPixelFormatType_32BGRA) {
            layout = Layout::bgr0;
            stride = static_cast<int>(CVPixelBufferGetBytesPerRow(image));
            bytes = static_cast<size_t>(stride) * h;
        } else {
            CVPixelBufferUnlockBaseAddress(image, kCVPixelBufferLock_ReadOnly);
            std::lock_guard<std::mutex> hold(lock);
            ++counts.short_;
            return;
        }
        int slot;
        {
            std::lock_guard<std::mutex> hold(lock);
            slot = free_slot();
        }
        if (layout == Layout::nv12 && planar && hold_wanted()) {
            // One trip (next-level engine item 4): the camera's own picture is kept, not copied; next() reads it
            // where it is. At most two are held (the newest and the one being read), well inside the camera's pool.
            Colors seen = colors_of(image, type);
            CVPixelBufferUnlockBaseAddress(image, kCVPixelBufferLock_ReadOnly);
            CVPixelBufferRetain(image);
            std::lock_guard<std::mutex> hold(lock);
            if (newest >= 0) {
                ++counts.replaced;
                let_go(newest);
            }
            let_go(slot);
            held[slot] = image;
            newest = slot;
            frames[slot] = Frame{nullptr, 0, w, h, 0, layout, false};
            colors = seen;
            last_copy = now;
            ++counts.copied;
            ready.notify_one();
            return;
        }
        std::vector<uint8_t> &to = buffers[slot];
        if (to.size() < bytes) to.resize(bytes);
        if (layout == Layout::nv12 && planar) {
            for (int plane = 0; plane < 2; ++plane) {
                const uint8_t *from = static_cast<const uint8_t *>(CVPixelBufferGetBaseAddressOfPlane(image, plane));
                const size_t from_stride = CVPixelBufferGetBytesPerRowOfPlane(image, plane);
                const int rows = plane == 0 ? h : (h + 1) / 2;
                uint8_t *row = to.data() + (plane == 0 ? 0 : static_cast<size_t>(stride) * h);
                const size_t n = std::min<size_t>(from_stride, static_cast<size_t>(stride));
                for (int y = 0; y < rows && from; ++y) std::memcpy(row + static_cast<size_t>(y) * stride,
                                                                   from + static_cast<size_t>(y) * from_stride, n);
            }
        } else {
            const void *from = CVPixelBufferGetBaseAddress(image);
            if (from) std::memcpy(to.data(), from, bytes);
        }
        Colors seen = colors_of(image, type);
        CVPixelBufferUnlockBaseAddress(image, kCVPixelBufferLock_ReadOnly);
        {
            std::lock_guard<std::mutex> hold(lock);
            if (newest >= 0) {
                ++counts.replaced;
                let_go(newest);
            }
            newest = slot;
            frames[slot] = Frame{to.data(), bytes, w, h, stride, layout, false};
            colors = seen;
            last_copy = now;
            ++counts.copied;
        }
        ready.notify_one();
    }

    void ended(const std::string &why) {
        {
            std::lock_guard<std::mutex> hold(lock);
            if (gone.empty()) gone = why;
        }
        ready.notify_one();
    }

    bool next(Frame &out, double timeout_s) override {
        std::unique_lock<std::mutex> hold(lock);
        const auto until = std::chrono::steady_clock::now() + std::chrono::duration<double>(timeout_s);
        while (newest < 0 && gone.empty()) {
            if (ready.wait_until(hold, until) == std::cv_status::timeout) break;
        }
        if (newest < 0) return false;
        if (taken >= 0 && taken != newest) let_go(taken);  // the last one's memory is done with (Reader::next)
        taken = newest;
        newest = -1;
        if (CVPixelBufferRef image = held[taken]) {
            if (CVPixelBufferLockBaseAddress(image, kCVPixelBufferLock_ReadOnly) != kCVReturnSuccess) {
                let_go(taken);
                taken = -1;
                return false;
            }
            locked[taken] = true;
            Frame &f = frames[taken];
            f.data = static_cast<const uint8_t *>(CVPixelBufferGetBaseAddressOfPlane(image, 0));
            f.stride = static_cast<int>(CVPixelBufferGetBytesPerRowOfPlane(image, 0));
            f.chroma = static_cast<const uint8_t *>(CVPixelBufferGetBaseAddressOfPlane(image, 1));
            f.chroma_stride = static_cast<int>(CVPixelBufferGetBytesPerRowOfPlane(image, 1));
            f.size = static_cast<size_t>(f.stride) * f.height + static_cast<size_t>(f.chroma_stride) * ((f.height + 1) / 2);
            if (!f.data || !f.chroma) {
                let_go(taken);
                taken = -1;
                return false;
            }
        }
        out = frames[taken];
        ++counts.taken;
        return true;
    }

    std::string lost() override {
        std::lock_guard<std::mutex> hold(lock);
        return gone;
    }

    Tally tally() override {
        std::lock_guard<std::mutex> hold(lock);
        return counts;
    }

    AVCaptureSession *session = nil;
    AVCaptureVideoDataOutput *video = nil;
    SCCameraOutput *output = nil;
    dispatch_queue_t queue = nil;
    id stopped_note = nil;
    double gap = 0;

private:
    static Colors colors_of(CVImageBufferRef image, OSType type) {
        Colors c;
        CFTypeRef m = CVBufferCopyAttachment(image, kCVImageBufferYCbCrMatrixKey, nullptr);
        if (m && CFEqual(m, kCVImageBufferYCbCrMatrix_ITU_R_709_2)) c.matrix = 709;
        else if (m && CFEqual(m, kCVImageBufferYCbCrMatrix_ITU_R_601_4)) c.matrix = 601;
        else if (m && CFEqual(m, kCVImageBufferYCbCrMatrix_ITU_R_2020)) c.matrix = 2020;
        if (m) CFRelease(m);
        CFTypeRef t = CVBufferCopyAttachment(image, kCVImageBufferTransferFunctionKey, nullptr);
        if (t && CFEqual(t, kCVImageBufferTransferFunction_SMPTE_ST_2084_PQ)) c.transfer = 2;
        else if (t && CFEqual(t, kCVImageBufferTransferFunction_ITU_R_2100_HLG)) c.transfer = 3;
        else if (t) c.transfer = 1;
        if (t) CFRelease(t);
        if (type == kCVPixelFormatType_420YpCbCr8BiPlanarFullRange) c.range = 1;
        else if (type != kCVPixelFormatType_32BGRA) c.range = 2;
        return c;
    }

    // SPRIGCAST_NO_CAMERA_HOLD=1: each picture is copied into the reader's own memory, as before.
    static bool hold_wanted() {
        static const bool on = [] {
            const char *off = std::getenv("SPRIGCAST_NO_CAMERA_HOLD");
            return !(off && *off && *off != '0');
        }();
        return on;
    }

    // A slot's kept camera picture let go (with `lock` held, or once nothing else runs).
    void let_go(int slot) {
        if (slot < 0 || !held[slot]) return;
        if (locked[slot]) CVPixelBufferUnlockBaseAddress(held[slot], kCVPixelBufferLock_ReadOnly);
        CVPixelBufferRelease(held[slot]);
        held[slot] = nullptr;
        locked[slot] = false;
    }

    // A buffer neither waiting to be taken nor taken.
    int free_slot() const {
        for (int i = 0; i < 3; ++i)
            if (i != newest && i != taken) return i;
        return 0;
    }

    std::mutex lock;
    std::condition_variable ready;
    std::vector<uint8_t> buffers[3];
    CVPixelBufferRef held[3] = {nullptr, nullptr, nullptr};  // the camera's own pictures, kept (hold_wanted)
    bool locked[3] = {false, false, false};
    Frame frames[3];
    int newest = -1, taken = -1;
    double last_copy = 0;
    std::string gone;
    Tally counts;
};

bool reader_takes(const std::string &name, const std::string &options) {
    if (name.empty()) return false;
    Want want;
    std::string why;
    return parse_options(options, want, why);
}

std::unique_ptr<Reader> open_reader(const std::string &name, const std::string &options, double gap, Outcome &outcome,
                                    std::string &why) {
    @autoreleasepool {
        Want want;
        if (!parse_options(options, want, why)) {
            outcome = Outcome::not_raw;
            return nullptr;
        }
        if ([AVCaptureDevice authorizationStatusForMediaType:AVMediaTypeVideo] != AVAuthorizationStatusAuthorized) {
            outcome = Outcome::busy;  // FFmpeg's open asks macOS, as before
            why = "macOS hasn't allowed the camera yet";
            return nullptr;
        }
        AVCaptureDevice *device = find_camera(device_name(name));
        if (!device) {
            outcome = Outcome::refused;
            why = "not found";  // a phone's screen (muxed) isn't listed here either: FFmpeg's
            return nullptr;
        }
        CMTime duration = kCMTimeInvalid;
        AVCaptureDeviceFormat *format = choose_format(device, want, duration);
        if (!format) {
            outcome = Outcome::refused;
            why = "the camera has no such mode";
            return nullptr;
        }
        auto reader = std::make_unique<MacReader>();
        reader->gap = gap;
        NSError *error = nil;
        AVCaptureDeviceInput *input = [AVCaptureDeviceInput deviceInputWithDevice:device error:&error];
        if (!input) {
            outcome = Outcome::busy;
            why = std::string("it wouldn't open (") + (error ? error.localizedDescription.UTF8String : "no reason") + ")";
            return nullptr;
        }
        AVCaptureSession *session = [[AVCaptureSession alloc] init];
        [session beginConfiguration];
        if (![session canAddInput:input]) {
            [session commitConfiguration];
            outcome = Outcome::busy;
            why = "it wouldn't join a capture session (in use?)";
            return nullptr;
        }
        [session addInput:input];
        AVCaptureVideoDataOutput *video = [[AVCaptureVideoDataOutput alloc] init];
        video.alwaysDiscardsLateVideoFrames = YES;
        const FourCharCode own = CMFormatDescriptionGetMediaSubType(format.formatDescription);
        OSType pixels = kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange;
        if (!want.nv12 && (own == kCVPixelFormatType_420YpCbCr8BiPlanarFullRange || own == kCVPixelFormatType_422YpCbCr8 ||
                           own == kCVPixelFormatType_422YpCbCr8_yuvs))
            pixels = own;
        video.videoSettings = @{(id)kCVPixelBufferPixelFormatTypeKey : @(pixels)};
        if (![session canAddOutput:video]) {
            [session commitConfiguration];
            outcome = Outcome::broken;
            why = "the capture session refused a picture output";
            return nullptr;
        }
        [session addOutput:video];
        if (![device lockForConfiguration:&error]) {
            [session commitConfiguration];
            outcome = Outcome::busy;
            why = std::string("its settings are held (") + (error ? error.localizedDescription.UTF8String : "no reason") + ")";
            return nullptr;
        }
        device.activeFormat = format;
        if (CMTIME_IS_VALID(duration)) {
            device.activeVideoMinFrameDuration = duration;
            device.activeVideoMaxFrameDuration = duration;
        }
        [session commitConfiguration];
        [device unlockForConfiguration];

        SCCameraOutput *output = [[SCCameraOutput alloc] init];
        output.reader = reader.get();
        dispatch_queue_t queue = dispatch_queue_create("sprigcast.camera", DISPATCH_QUEUE_SERIAL);
        [video setSampleBufferDelegate:output queue:queue];
        reader->session = session;
        reader->video = video;
        reader->output = output;
        reader->queue = queue;
        MacReader *raw = reader.get();
        reader->stopped_note = [[NSNotificationCenter defaultCenter]
            addObserverForName:AVCaptureSessionRuntimeErrorNotification
                        object:session
                         queue:nil
                    usingBlock:^(NSNotification *note) {
                      NSError *e = note.userInfo[AVCaptureSessionErrorKey];
                      raw->ended(std::string("the camera stopped (") +
                                 (e ? e.localizedDescription.UTF8String : "no reason") + ")");
                    }];

        // startRunning blocks until the camera starts; one that never answers mustn't hold the player: started on
        // a queue of its own and waited for a few seconds.
        auto started = std::make_shared<std::pair<std::mutex, std::condition_variable>>();
        auto done = std::make_shared<bool>(false);
        auto abandoned = std::make_shared<bool>(false);
        dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
          [session startRunning];
          bool stop_it;
          {
              std::lock_guard<std::mutex> hold(started->first);
              *done = true;
              stop_it = *abandoned;
              started->second.notify_all();
          }
          if (stop_it) [session stopRunning];  // it answered after all, too late: the camera is let go
        });
        {
            std::unique_lock<std::mutex> hold(started->first);
            started->second.wait_for(hold, std::chrono::duration<double>(START_WAIT_S), [&] { return *done; });
            if (!*done) {
                // Left to finish (or not) on its own, and stopped if it ever does; its pictures go nowhere.
                *abandoned = true;
                reader->session = nil;  // (its stopRunning would wait on the stuck start)
                reader.reset();
                outcome = Outcome::busy;
                why = "the camera isn't answering";
                return nullptr;
            }
        }
        if (!session.running) {
            outcome = Outcome::busy;
            why = "it didn't start (in use by another app?)";
            return nullptr;
        }
        const CMVideoDimensions size = CMVideoFormatDescriptionGetDimensions(format.formatDescription);
        reader->width = size.width;
        reader->height = size.height;
        reader->fps = CMTIME_IS_VALID(duration) && duration.value ? static_cast<double>(duration.timescale) / duration.value : 0;
        reader->format = pixels == kCVPixelFormatType_422YpCbCr8   ? "uyvy422"
                         : pixels == kCVPixelFormatType_422YpCbCr8_yuvs ? "yuyv422"
                                                                         : "nv12";
        outcome = Outcome::opened;
        return reader;
    }
}

}  // namespace sc::cam

@implementation SCCameraOutput
- (void)captureOutput:(AVCaptureOutput *)output
    didOutputSampleBuffer:(CMSampleBufferRef)sample
           fromConnection:(AVCaptureConnection *)connection {
    (void)output;
    (void)connection;
    if (sc::cam::MacReader *r = self.reader) r->picture(sample);
}
@end

#endif  // __APPLE__
