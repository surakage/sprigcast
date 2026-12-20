// A new bitrate for FFmpeg's VideoToolbox encoder mid-stream (writer.cpp). FFmpeg hands VideoToolbox its bitrate
// only when the encoder opens, so a stream's auto-pilot stepping down on a Mac changed nothing: Twitch got about
// 2,490 kbps while it said 1200 (Maple's Mac 24/7 run on build 21). The session's own properties take it at once.
#include "ffmpeg.h"

#include <VideoToolbox/VideoToolbox.h>

#include <cstdint>
#include <cstring>

namespace sc {

namespace {
// The start of FFmpeg's VTEncContext (libavcodec/videotoolboxenc.c), the same since FFmpeg 4: checked by its
// AVClass before the session is used, so another layout is left alone rather than misread.
struct VtHead {
    const AVClass *cls;
    enum AVCodecID codec_id;
    VTCompressionSessionRef session;
};

bool set_number(VTCompressionSessionRef session, CFStringRef key, int64_t value) {
    CFNumberRef number = CFNumberCreate(kCFAllocatorDefault, kCFNumberSInt64Type, &value);
    if (!number) return false;
    const OSStatus status = VTSessionSetProperty(session, key, number);
    CFRelease(number);
    return status == noErr;
}
}  // namespace

bool vt_set_bitrate(AVCodecContext *venc, int kbps, int max_kbps) {
    if (!venc || !venc->codec || !venc->codec->name || !std::strstr(venc->codec->name, "videotoolbox")) return false;
    const auto *head = static_cast<const VtHead *>(venc->priv_data);
    if (!head || !venc->codec->priv_class || head->cls != venc->codec->priv_class || !head->session) return false;
    if (!set_number(head->session, kVTCompressionPropertyKey_AverageBitRate, static_cast<int64_t>(kbps) * 1000))
        return false;
    if (max_kbps > 0 && venc->codec_id == AV_CODEC_ID_H264) {  // as FFmpeg sets it: bytes in one second
        int64_t bytes = static_cast<int64_t>(max_kbps) * 1000 / 8, seconds = 1;
        CFNumberRef a = CFNumberCreate(kCFAllocatorDefault, kCFNumberSInt64Type, &bytes);
        CFNumberRef b = CFNumberCreate(kCFAllocatorDefault, kCFNumberSInt64Type, &seconds);
        if (a && b) {
            const void *pair[] = {a, b};
            CFArrayRef limits = CFArrayCreate(kCFAllocatorDefault, pair, 2, &kCFTypeArrayCallBacks);
            if (limits) {
                VTSessionSetProperty(head->session, kVTCompressionPropertyKey_DataRateLimits, limits);
                CFRelease(limits);
            }
        }
        if (a) CFRelease(a);
        if (b) CFRelease(b);
    }
    return true;
}

}  // namespace sc
