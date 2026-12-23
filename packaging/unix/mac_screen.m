// SprigCastScreen: a Mac's screens and windows for SprigCast's Display Capture and Window Capture, through Apple's
// ScreenCaptureKit (macOS 12.3+; SprigCast needs 14).
//
//   SprigCastScreen list [--own]
//       One line of JSON on stdout: {"displays":[{"id","width","height","x","y","main"}],
//       "windows":[{"id","title","app","bundle","pid","width","height"}]}. Display sizes in pixels, window
//       sizes in points. --own: SprigCast's own windows too (the parent process).
//   SprigCastScreen capture (--display ID | --window ID) [--fps N] [--cursor 0|1] [--max-height H] [--without ID,ID]
//       Pictures as 32-bit BGRA in a shared file (three slots), so they don't cross a pipe:
//       stdout: "shm <path> <slot bytes> <slots>" once, then "frame <slot> <width> <height> <stride>" per picture.
//       stderr: problems only. Exit codes: 2 not found, 3 macOS refused (Screen Recording permission), 4 failed.
//       --without: windows left out of a display's picture. "without ID,ID" on stdin changes them while it runs
//       ("without" alone: none). stdout answers "without ID,ID" with the ones that are out from now on.
//       It stops when SprigCast closes its stdin (or goes away).
//
// macOS asks the person once before an app may record the screen (System Settings > Privacy & Security >
// Screen & System Audio Recording); until they allow it, listing and capture are refused.
//
// Build: clang -fobjc-arc -O2 -mmacosx-version-min=14.0 -framework Foundation -framework ScreenCaptureKit \
//        -framework CoreMedia -framework CoreVideo -framework CoreGraphics -framework AppKit \
//        -o SprigCastScreen mac_screen.m
// (packaging/build_unix.sh; SprigCast's own code on Apple's documented APIs, not OBS's.)

#import <AppKit/AppKit.h>
#import <CoreMedia/CoreMedia.h>
#import <CoreVideo/CoreVideo.h>
#import <Foundation/Foundation.h>
#import <ScreenCaptureKit/ScreenCaptureKit.h>
#include <fcntl.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

enum { SLOTS = 3 };

static void say(NSString *text) {
    fprintf(stderr, "%s\n", text.UTF8String);
    fflush(stderr);
}

// The shareable content, waited for (the call answers on another queue). nil and *refused when macOS said no.
static SCShareableContent *shareable(BOOL *refused) {
    __block SCShareableContent *got = nil;
    __block NSError *failed = nil;
    dispatch_semaphore_t done = dispatch_semaphore_create(0);
    // Not only what's on this Space: Safari full screen (its own Space) or on another desktop was missing from
    // the list (Mac build 32, row 195). Windows off screen are listed only with a title of their own (list()).
    [SCShareableContent getShareableContentExcludingDesktopWindows:YES
                                               onScreenWindowsOnly:NO
                                                 completionHandler:^(SCShareableContent *content, NSError *error) {
        got = content;
        failed = error;
        dispatch_semaphore_signal(done);
    }];
    if (dispatch_semaphore_wait(done, dispatch_time(DISPATCH_TIME_NOW, 10 * NSEC_PER_SEC)) != 0) {
        say(@"listing timed out");
        return nil;
    }
    if (got == nil) {
        if (refused) *refused = YES;
        say([NSString stringWithFormat:@"refused: %@", failed.localizedDescription ?: @"no reason given"]);
    }
    return got;
}

static double display_scale(CGDirectDisplayID display) {
    CGDisplayModeRef mode = CGDisplayCopyDisplayMode(display);
    if (mode == NULL) return 1.0;
    size_t pixels = CGDisplayModeGetPixelWidth(mode), points = CGDisplayModeGetWidth(mode);
    CGDisplayModeRelease(mode);
    return points > 0 ? (double)pixels / (double)points : 1.0;
}

static int list(BOOL own) {
    BOOL refused = NO;
    SCShareableContent *content = shareable(&refused);
    if (content == nil) return refused ? 3 : 4;
    pid_t parent = getppid();
    NSMutableArray *displays = [NSMutableArray array];
    CGDirectDisplayID main_id = CGMainDisplayID();
    for (SCDisplay *d in content.displays) {
        double scale = display_scale(d.displayID);
        [displays addObject:@{@"id": @(d.displayID), @"width": @((long)lround(d.width * scale)),
                              @"height": @((long)lround(d.height * scale)), @"x": @((long)d.frame.origin.x),
                              @"y": @((long)d.frame.origin.y), @"main": @(d.displayID == main_id)}];
    }
    NSMutableArray *windows = [NSMutableArray array];
    for (SCWindow *w in content.windows) {
        if (w.windowLayer != 0 || w.frame.size.width < 40 || w.frame.size.height < 40) continue;  // menus, docks
        SCRunningApplication *app = w.owningApplication;
        if (app == nil || (app.processID == parent && !own)) continue;  // SprigCast's own: only with --own
        NSString *title = w.title ?: @"";
        if (!w.onScreen && (title.length == 0 || app.bundleIdentifier.length == 0)) continue;  // hidden helpers
        if (title.length == 0) title = app.applicationName ?: @"";
        if (title.length == 0) continue;
        [windows addObject:@{@"id": @(w.windowID), @"title": title, @"app": app.applicationName ?: @"",
                             @"bundle": app.bundleIdentifier ?: @"", @"pid": @(app.processID),
                             @"width": @((long)w.frame.size.width), @"height": @((long)w.frame.size.height)}];
    }
    NSData *json = [NSJSONSerialization dataWithJSONObject:@{@"displays": displays, @"windows": windows}
                                                   options:0 error:nil];
    fwrite(json.bytes, 1, json.length, stdout);
    fputc('\n', stdout);
    fflush(stdout);
    return 0;
}

@interface Taker : NSObject <SCStreamOutput, SCStreamDelegate>
@property(nonatomic) uint8_t *shared;
@property(nonatomic) size_t slotBytes;
@property(nonatomic) int next;
@end

@implementation Taker
- (void)stream:(SCStream *)stream didOutputSampleBuffer:(CMSampleBufferRef)buffer ofType:(SCStreamOutputType)type {
    if (type != SCStreamOutputTypeScreen || !CMSampleBufferIsValid(buffer)) return;
    CFArrayRef attachments = CMSampleBufferGetSampleAttachmentsArray(buffer, false);
    if (attachments != NULL && CFArrayGetCount(attachments) > 0) {
        NSDictionary *first = (__bridge NSDictionary *)CFArrayGetValueAtIndex(attachments, 0);
        NSNumber *status = first[SCStreamFrameInfoStatus];
        if (status != nil && status.integerValue != SCFrameStatusComplete) return;  // idle: no new picture
    }
    CVImageBufferRef image = CMSampleBufferGetImageBuffer(buffer);
    if (image == NULL) return;
    CVPixelBufferLockBaseAddress(image, kCVPixelBufferLock_ReadOnly);
    size_t width = CVPixelBufferGetWidth(image), height = CVPixelBufferGetHeight(image);
    size_t stride = CVPixelBufferGetBytesPerRow(image);
    const uint8_t *base = CVPixelBufferGetBaseAddress(image);
    if (base != NULL && stride * height <= self.slotBytes) {
        int slot = self.next;
        self.next = (slot + 1) % SLOTS;
        memcpy(self.shared + (size_t)slot * self.slotBytes, base, stride * height);
        printf("frame %d %zu %zu %zu\n", slot, width, height, stride);
        fflush(stdout);
    }
    CVPixelBufferUnlockBaseAddress(image, kCVPixelBufferLock_ReadOnly);
}

- (void)stream:(SCStream *)stream didStopWithError:(NSError *)error {
    say([NSString stringWithFormat:@"stopped: %@", error.localizedDescription ?: @"no reason given"]);
    exit(error.code == SCStreamErrorUserDeclined ? 3 : 4);
}
@end

static long arg_long(NSArray<NSString *> *args, NSString *name, long fallback) {
    NSUInteger at = [args indexOfObject:name];
    return (at != NSNotFound && at + 1 < args.count) ? args[at + 1].longLongValue : fallback;
}

// "12,34" -> the window ids.
static NSSet<NSNumber *> *window_ids(NSString *text) {
    NSMutableSet *ids = [NSMutableSet set];
    for (NSString *part in [text componentsSeparatedByString:@","])
        if (part.longLongValue > 0) [ids addObject:@(part.longLongValue)];
    return ids;
}

// The windows with those ids. A window only just shown isn't always listed yet, so a missing one is looked for again
// for up to a second; one that never turns up isn't in the answer.
static NSArray<SCWindow *> *windows_for(NSSet<NSNumber *> *ids, SCShareableContent *content) {
    NSMutableArray<SCWindow *> *found = [NSMutableArray array];
    for (int look = 0; ids.count > 0 && look < 5; ++look) {
        if (content == nil) {
            usleep(200 * 1000);
            content = shareable(NULL);
        }
        [found removeAllObjects];
        for (SCWindow *w in content.windows)
            if ([ids containsObject:@(w.windowID)]) [found addObject:w];
        if (found.count == ids.count) break;
        content = nil;
    }
    return found;
}

static void say_without(NSArray<SCWindow *> *windows) {
    NSMutableArray<NSString *> *ids = [NSMutableArray array];
    for (SCWindow *w in windows) [ids addObject:[NSString stringWithFormat:@"%u", w.windowID]];
    printf("without %s\n", [ids componentsJoinedByString:@","].UTF8String);
    fflush(stdout);
}

static int capture(NSArray<NSString *> *args) {
    long display_id = arg_long(args, @"--display", -1), window_id = arg_long(args, @"--window", -1);
    long fps = MAX(1, MIN(120, arg_long(args, @"--fps", 30)));
    long max_height = arg_long(args, @"--max-height", 0);
    BOOL cursor = arg_long(args, @"--cursor", 1) != 0;
    BOOL refused = NO;
    SCShareableContent *content = shareable(&refused);
    if (content == nil) return refused ? 3 : 4;

    SCContentFilter *filter = nil;
    SCDisplay *display = nil;
    NSUInteger without_at = [args indexOfObject:@"--without"];
    NSArray<SCWindow *> *without = @[];
    if (window_id >= 0) {
        for (SCWindow *w in content.windows)
            if (w.windowID == (CGWindowID)window_id) filter = [[SCContentFilter alloc] initWithDesktopIndependentWindow:w];
    } else {
        for (SCDisplay *d in content.displays)
            if (display_id < 0 || d.displayID == (CGDirectDisplayID)display_id) {
                display = d;
                if (without_at != NSNotFound && without_at + 1 < args.count)
                    without = windows_for(window_ids(args[without_at + 1]), content);
                filter = [[SCContentFilter alloc] initWithDisplay:d excludingWindows:without];
                break;
            }
    }
    if (filter == nil) {
        say(@"not found");
        return 2;
    }
    double scale = filter.pointPixelScale > 0 ? filter.pointPixelScale : 1.0;
    size_t width = (size_t)lround(filter.contentRect.size.width * scale);
    size_t height = (size_t)lround(filter.contentRect.size.height * scale);
    if (max_height > 0 && height > (size_t)max_height) {  // shrunk on the card, not after: less to copy
        width = (size_t)lround((double)width * max_height / height);
        height = (size_t)max_height;
    }
    width = MAX((size_t)2, width & ~(size_t)1);
    height = MAX((size_t)2, height & ~(size_t)1);

    // Room for a picture with padded rows: 64 bytes of padding per row is plenty for Core Video.
    size_t slot_bytes = (width * 4 + 64) * height;
    NSString *where = [NSTemporaryDirectory() stringByAppendingPathComponent:@"sprigcast-screen-XXXXXX"];
    char *made = strdup(where.fileSystemRepresentation);
    int fd = mkstemp(made);
    if (fd < 0 || ftruncate(fd, (off_t)(slot_bytes * SLOTS)) != 0) {
        say(@"no room for the shared pictures");
        return 4;
    }
    uint8_t *shared = mmap(NULL, slot_bytes * SLOTS, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    close(fd);
    if (shared == MAP_FAILED) {
        say(@"the shared pictures couldn't be mapped");
        return 4;
    }
    printf("shm %s %zu %d\n", made, slot_bytes, SLOTS);
    fflush(stdout);

    SCStreamConfiguration *config = [[SCStreamConfiguration alloc] init];
    config.width = width;
    config.height = height;
    config.minimumFrameInterval = CMTimeMake(1, (int32_t)fps);
    config.pixelFormat = kCVPixelFormatType_32BGRA;
    config.showsCursor = cursor;
    config.queueDepth = 4;
    config.scalesToFit = YES;

    Taker *taker = [[Taker alloc] init];
    taker.shared = shared;
    taker.slotBytes = slot_bytes;
    SCStream *stream = [[SCStream alloc] initWithFilter:filter configuration:config delegate:taker];
    NSError *added = nil;
    dispatch_queue_t queue = dispatch_queue_create("sprigcast.screen", DISPATCH_QUEUE_SERIAL);
    if (![stream addStreamOutput:taker type:SCStreamOutputTypeScreen sampleHandlerQueue:queue error:&added]) {
        say([NSString stringWithFormat:@"failed: %@", added.localizedDescription]);
        return 4;
    }
    __block int started = -1;
    dispatch_semaphore_t done = dispatch_semaphore_create(0);
    [stream startCaptureWithCompletionHandler:^(NSError *error) {
        if (error != nil) say([NSString stringWithFormat:@"refused: %@", error.localizedDescription]);
        started = error == nil ? 0 : (error.code == SCStreamErrorUserDeclined ? 3 : 4);
        dispatch_semaphore_signal(done);
    }];
    dispatch_semaphore_wait(done, DISPATCH_TIME_FOREVER);
    if (started != 0) return started;

    if (display != nil && without_at != NSNotFound) say_without(without);

    // Until SprigCast closes our stdin (or goes away).
    char line[512];
    while (fgets(line, sizeof line, stdin) != NULL) {
        @autoreleasepool {
            NSString *said = [@(line) stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
            if (display == nil || ![said hasPrefix:@"without"]) continue;
            NSArray<SCWindow *> *left = windows_for(window_ids([said substringFromIndex:7]), shareable(NULL));
            SCContentFilter *now = [[SCContentFilter alloc] initWithDisplay:display excludingWindows:left];
            __block BOOL changed = NO;
            dispatch_semaphore_t answered = dispatch_semaphore_create(0);
            [stream updateContentFilter:now completionHandler:^(NSError *error) {
                if (error != nil) say([NSString stringWithFormat:@"windows not left out: %@", error.localizedDescription]);
                changed = error == nil;
                dispatch_semaphore_signal(answered);
            }];
            if (dispatch_semaphore_wait(answered, dispatch_time(DISPATCH_TIME_NOW, 5 * NSEC_PER_SEC)) == 0 && changed)
                say_without(left);
        }
    }
    dispatch_semaphore_t stopped = dispatch_semaphore_create(0);
    [stream stopCaptureWithCompletionHandler:^(NSError *error) { dispatch_semaphore_signal(stopped); }];
    dispatch_semaphore_wait(stopped, dispatch_time(DISPATCH_TIME_NOW, 2 * NSEC_PER_SEC));
    unlink(made);
    return 0;
}

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        [NSApplication sharedApplication];  // ScreenCaptureKit wants a connection to the window server
        // ... but no Dock icon of its own: each Window capture leaf added another SprigCast to the Dock (Mac build
        // 32, row 196).
        [NSApp setActivationPolicy:NSApplicationActivationPolicyProhibited];
        NSMutableArray<NSString *> *args = [NSMutableArray array];
        for (int i = 1; i < argc; ++i) [args addObject:@(argv[i])];
        if (args.count > 0 && [args[0] isEqualToString:@"list"]) return list([args containsObject:@"--own"]);
        if (args.count > 0 && [args[0] isEqualToString:@"capture"]) {
            // Who this is, for the log (row 196: which process owns an extra Dock icon). 0 regular, 1 accessory,
            // 2 prohibited; LSUIElement as this helper's own bundle says it.
            id ui = [NSBundle.mainBundle objectForInfoDictionaryKey:@"LSUIElement"];
            printf("hello %d %ld %s %s\n", getpid(), (long)NSApp.activationPolicy, [ui boolValue] ? "1" : "0",
                   NSBundle.mainBundle.bundlePath.UTF8String);
            fflush(stdout);
            return capture(args);
        }
        say(@"usage: SprigCastScreen list [--own] | capture (--display ID | --window ID) [--fps N] [--cursor 0|1] [--max-height H] [--without ID,ID]");
        return 1;
    }
}
