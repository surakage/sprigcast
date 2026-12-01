/* SprigCastCameraFeed: feeds SprigCast's frames to SprigCast Camera on a Mac (output/mac_camera.py runs it).
 *
 *   SprigCastCameraFeed --check        exit 0 when macOS lists SprigCast Camera (the extension is on), else 1
 *   SprigCastCameraFeed <frames file>  feed frames until stdin closes
 *
 * The frames file holds SLOTS NV12 pictures of 1920x1080, one after another; SprigCast writes one, then sends
 * "frame <slot> <width> <height>" on stdin. Each is copied into a pixel buffer and put on the camera's feed stream
 * (mac_camera_extension.m), which hands it to the apps watching. Lines out, on stdout:
 *   ready               the feed stream is running (SprigCast may remove the frames file's name)
 *   done <slot>         that slot was read and may be written again
 *   watching <0|1>      whether an app watches the camera now (each change)
 * Exit codes: 1 bad arguments or frames file, 2 no SprigCast Camera, 3 macOS refused the feed stream. */
#import <CoreMedia/CoreMedia.h>
#import <CoreMediaIO/CMIOHardware.h>
#import <CoreVideo/CoreVideo.h>
#import <Foundation/Foundation.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

/* Shared with mac_camera_extension.m. */
#define DEVICE_UID "5C6A2E4D-7B1F-4E38-9A0C-3D8F61B2C7E5"
#define NAME "SprigCast Camera"
#define FEED_NAME "SprigCast Feed"
#define WATCHED_SELECTOR 'wtch'
#define MAX_W 1920
#define MAX_H 1080

static pthread_mutex_t out_lock = PTHREAD_MUTEX_INITIALIZER;

static void say(const char *format, ...) {
    va_list args;
    va_start(args, format);
    pthread_mutex_lock(&out_lock);
    vprintf(format, args);
    printf("\n");
    fflush(stdout);
    pthread_mutex_unlock(&out_lock);
    va_end(args);
}

static BOOL text_is(CMIOObjectID object, CMIOObjectPropertySelector selector, const char *want) {
    CMIOObjectPropertyAddress a = {selector, kCMIOObjectPropertyScopeGlobal, kCMIOObjectPropertyElementMain};
    CFStringRef text = NULL;
    UInt32 used = 0;
    if (!CMIOObjectHasProperty(object, &a) ||
        CMIOObjectGetPropertyData(object, &a, 0, NULL, sizeof text, &used, &text) != kCMIOHardwareNoError || !text) {
        return NO;
    }
    char buf[128] = {0};
    BOOL same = CFStringGetCString(text, buf, sizeof buf, kCFStringEncodingUTF8) && strcmp(buf, want) == 0;
    CFRelease(text);
    return same;
}

/* The object ids a property lists (devices of the system, streams of a device). */
static UInt32 ids(CMIOObjectID object, CMIOObjectPropertySelector selector, CMIOObjectID *out, UInt32 most) {
    CMIOObjectPropertyAddress a = {selector, kCMIOObjectPropertyScopeGlobal, kCMIOObjectPropertyElementMain};
    UInt32 used = 0;
    if (CMIOObjectGetPropertyData(object, &a, 0, NULL, most * sizeof *out, &used, out) != kCMIOHardwareNoError) return 0;
    return used / sizeof *out;
}

static CMIOObjectID find_device(void) {
    CMIOObjectID devices[64];
    /* Core Media I/O lists camera extensions a moment after a process first asks. */
    for (int attempt = 0; attempt < 15; attempt++) {
        UInt32 n = ids(kCMIOObjectSystemObject, kCMIOHardwarePropertyDevices, devices, 64);
        for (UInt32 i = 0; i < n; i++) {
            if (text_is(devices[i], kCMIODevicePropertyDeviceUID, DEVICE_UID) ||
                text_is(devices[i], kCMIOObjectPropertyName, NAME)) {
                return devices[i];
            }
        }
        usleep(100 * 1000);
    }
    return kCMIOObjectUnknown;
}

/* The feed stream: the one named FEED_NAME, else the second (the extension adds it second). */
static CMIOStreamID find_feed(CMIOObjectID device) {
    CMIOStreamID streams[8];
    UInt32 n = ids(device, kCMIODevicePropertyStreams, streams, 8);
    for (UInt32 i = 0; i < n; i++) {
        if (text_is(streams[i], kCMIOObjectPropertyName, FEED_NAME)) return streams[i];
    }
    return n >= 2 ? streams[1] : kCMIOObjectUnknown;
}

static void queue_changed(CMIOStreamID stream, void *token, void *refcon) {
}

static CMIOStreamID feed = kCMIOObjectUnknown;

/* Every half second: whether an app watches. A camera that can't say counts as watched, so it is always fed. */
static void *watch(void *unused) {
    CMIOObjectPropertyAddress a = {WATCHED_SELECTOR, kCMIOObjectPropertyScopeGlobal, kCMIOObjectPropertyElementMain};
    int last = -1;
    for (;;) {
        int now = 1;
        if (CMIOObjectHasProperty(feed, &a)) now = text_is(feed, WATCHED_SELECTOR, "1") ? 1 : 0;
        if (now != last) say("watching %d", now);
        last = now;
        usleep(500 * 1000);
    }
    return NULL;
}

static NSDictionary *colors(void) {
    return @{(__bridge NSString *)kCVImageBufferColorPrimariesKey: (__bridge NSString *)kCVImageBufferColorPrimaries_ITU_R_709_2,
             (__bridge NSString *)kCVImageBufferTransferFunctionKey: (__bridge NSString *)kCVImageBufferTransferFunction_ITU_R_709_2,
             (__bridge NSString *)kCVImageBufferYCbCrMatrixKey: (__bridge NSString *)kCVImageBufferYCbCrMatrix_ITU_R_709_2};
}

static CVPixelBufferPoolRef pool_for(int width, int height) {
    static CVPixelBufferPoolRef pool = NULL;
    static int pw = 0, ph = 0;
    if (pool && pw == width && ph == height) return pool;
    if (pool) CVPixelBufferPoolRelease(pool);
    pool = NULL;
    NSDictionary *attrs = @{(__bridge NSString *)kCVPixelBufferPixelFormatTypeKey: @(kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange),
                            (__bridge NSString *)kCVPixelBufferWidthKey: @(width),
                            (__bridge NSString *)kCVPixelBufferHeightKey: @(height),
                            (__bridge NSString *)kCVPixelBufferIOSurfacePropertiesKey: @{}};
    CVPixelBufferPoolCreate(kCFAllocatorDefault, NULL, (__bridge CFDictionaryRef)attrs, &pool);
    pw = width;
    ph = height;
    return pool;
}

/* One NV12 picture from the frames file onto the feed stream's queue. A full queue drops it (the camera is
 * behind): the next picture is newer anyway. */
static void send_frame(CMSimpleQueueRef queue, const uint8_t *src, int width, int height) {
    CVPixelBufferPoolRef pool = pool_for(width, height);
    CVPixelBufferRef pixels = NULL;
    if (!pool || CVPixelBufferPoolCreatePixelBuffer(kCFAllocatorDefault, pool, &pixels) != kCVReturnSuccess) return;
    CVPixelBufferLockBaseAddress(pixels, 0);
    const uint8_t *from = src;
    for (size_t plane = 0; plane < 2; plane++) {
        uint8_t *to = CVPixelBufferGetBaseAddressOfPlane(pixels, plane);
        size_t stride = CVPixelBufferGetBytesPerRowOfPlane(pixels, plane);
        size_t rows = plane ? (size_t)height / 2 : (size_t)height;
        for (size_t y = 0; y < rows; y++) memcpy(to + y * stride, from + y * (size_t)width, (size_t)width);
        from += rows * (size_t)width;
    }
    CVPixelBufferUnlockBaseAddress(pixels, 0);
    CVBufferSetAttachments(pixels, (__bridge CFDictionaryRef)colors(), kCVAttachmentMode_ShouldPropagate);

    CMVideoFormatDescriptionRef description = NULL;
    CMSampleBufferRef buffer = NULL;
    CMSampleTimingInfo timing = {kCMTimeInvalid, CMClockGetTime(CMClockGetHostTimeClock()), kCMTimeInvalid};
    if (CMVideoFormatDescriptionCreateForImageBuffer(kCFAllocatorDefault, pixels, &description) == noErr &&
        CMSampleBufferCreateReadyWithImageBuffer(kCFAllocatorDefault, pixels, description, &timing, &buffer) == noErr) {
        /* The queue takes this reference: Core Media I/O releases the buffer once the camera took it. */
        if (CMSimpleQueueGetCount(queue) >= CMSimpleQueueGetCapacity(queue) ||
            CMSimpleQueueEnqueue(queue, buffer) != noErr) {
            CFRelease(buffer);
        }
    }
    if (description) CFRelease(description);
    CVPixelBufferRelease(pixels);
}

int main(int argc, char **argv) {
    @autoreleasepool {
        if (argc != 2) {
            fprintf(stderr, "SprigCastCameraFeed --check | <frames file>\n");
            return 1;
        }
        CMIOObjectID device = find_device();
        if (strcmp(argv[1], "--check") == 0) {
            say(device != kCMIOObjectUnknown ? "camera" : "no camera");
            return device != kCMIOObjectUnknown ? 0 : 1;
        }
        int fd = open(argv[1], O_RDONLY);
        struct stat st;
        if (fd < 0 || fstat(fd, &st) != 0 || st.st_size <= 0) {
            fprintf(stderr, "SprigCastCameraFeed: can't open the frames file\n");
            return 1;
        }
        size_t size = (size_t)st.st_size;
        const uint8_t *frames = mmap(NULL, size, PROT_READ, MAP_SHARED, fd, 0);
        close(fd);
        if (frames == MAP_FAILED) return 1;
        if (device == kCMIOObjectUnknown) {
            fprintf(stderr, "SprigCastCameraFeed: SprigCast Camera isn't on\n");
            return 2;
        }
        feed = find_feed(device);
        CMSimpleQueueRef queue = NULL;
        if (feed == kCMIOObjectUnknown ||
            CMIOStreamCopyBufferQueue(feed, queue_changed, NULL, &queue) != kCMIOHardwareNoError || !queue ||
            CMIODeviceStartStream(device, feed) != kCMIOHardwareNoError) {
            fprintf(stderr, "SprigCastCameraFeed: the camera's feed stream refused\n");
            return 3;
        }
        say("ready");
        pthread_t watcher;
        pthread_create(&watcher, NULL, watch, NULL);
        pthread_detach(watcher);

        char line[128];
        while (fgets(line, sizeof line, stdin)) {
            int slot = -1, width = 0, height = 0;
            if (sscanf(line, "frame %d %d %d", &slot, &width, &height) != 3) continue;
            size_t slot_size = (size_t)MAX_W * MAX_H * 3 / 2;
            if (slot >= 0 && width > 0 && height > 0 && width <= MAX_W && height <= MAX_H && width % 2 == 0 &&
                height % 2 == 0 && (size_t)(slot + 1) * slot_size <= size) {
                @autoreleasepool {
                    send_frame(queue, frames + (size_t)slot * slot_size, width, height);
                }
            }
            say("done %d", slot);
        }
        CMIODeviceStopStream(device, feed);
        CFRelease(queue);
        munmap((void *)frames, size);
    }
    return 0;
}
