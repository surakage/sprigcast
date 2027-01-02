// Draws the Face tab's looks on a picture with the iPhone's own code (Runner/Fx/PhoneFaces.mm), in the iOS simulator,
// without a phone or a camera. run.sh builds and runs it (GitHub's Macs have a simulator).
//   face_check <picture> <assets/face> <out folder>
#import <CoreVideo/CoreVideo.h>
#import <UIKit/UIKit.h>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <thread>
#include <vector>

#import "PhoneFaces.h"

static int g_bad = 0;
static void check(bool ok, const char *what) {
    printf("%s %s\n", ok ? "ok  " : "BAD ", what);
    if (!ok) ++g_bad;
}

static CGContextRef canvas(void *at, size_t w, size_t h, size_t row, uint32_t how) {
    CGColorSpaceRef space = CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
    CGContextRef c = CGBitmapContextCreate(at, w, h, 8, row, space, how);
    CGColorSpaceRelease(space);
    return c;
}
static const uint32_t BGRA = (uint32_t)kCGImageAlphaPremultipliedFirst | (uint32_t)kCGBitmapByteOrder32Little;

static CVPixelBufferRef camera(CGImageRef image) {
    // (half size: the simulator draws without a graphics chip, and a face not looked at for a moment fades)
    const size_t w = CGImageGetWidth(image) / 2 & ~1, h = CGImageGetHeight(image) / 2 & ~1;
    CVPixelBufferRef out = nullptr;
    NSDictionary *want = @{(id)kCVPixelBufferIOSurfacePropertiesKey : @{}, (id)kCVPixelBufferOpenGLESCompatibilityKey : @YES};
    CVPixelBufferCreate(nullptr, w, h, kCVPixelFormatType_32BGRA, (__bridge CFDictionaryRef)want, &out);
    CVPixelBufferLockBaseAddress(out, 0);
    CGContextRef c = canvas(CVPixelBufferGetBaseAddress(out), w, h, CVPixelBufferGetBytesPerRow(out), BGRA);
    CGContextDrawImage(c, CGRectMake(0, 0, w, h), image);
    CGContextRelease(c);
    CVPixelBufferUnlockBaseAddress(out, 0);
    return out;
}

static void save(CVPixelBufferRef p, NSString *path) {
    CVPixelBufferLockBaseAddress(p, kCVPixelBufferLock_ReadOnly);
    CGContextRef c = canvas(CVPixelBufferGetBaseAddress(p), CVPixelBufferGetWidth(p), CVPixelBufferGetHeight(p),
                            CVPixelBufferGetBytesPerRow(p), BGRA);
    CGImageRef image = CGBitmapContextCreateImage(c);
    [UIImagePNGRepresentation([UIImage imageWithCGImage:image]) writeToFile:path atomically:YES];
    CGImageRelease(image);
    CGContextRelease(c);
    CVPixelBufferUnlockBaseAddress(p, kCVPixelBufferLock_ReadOnly);
}

// The share of pixels more than 6 steps apart, in the picture's part (0..1).
static double apart(CVPixelBufferRef a, CVPixelBufferRef b, CGRect part) {
    CVPixelBufferLockBaseAddress(a, kCVPixelBufferLock_ReadOnly);
    CVPixelBufferLockBaseAddress(b, kCVPixelBufferLock_ReadOnly);
    const size_t w = CVPixelBufferGetWidth(a), h = CVPixelBufferGetHeight(a);
    auto *pa = (const uint8_t *)CVPixelBufferGetBaseAddress(a), *pb = (const uint8_t *)CVPixelBufferGetBaseAddress(b);
    size_t far = 0, all = 0;
    for (size_t y = h * part.origin.y; y < h * CGRectGetMaxY(part); ++y)
        for (size_t x = w * part.origin.x; x < w * CGRectGetMaxX(part); ++x, ++all)
            for (int i = 0; i < 3; ++i)
                if (abs(pa[y * CVPixelBufferGetBytesPerRow(a) + x * 4 + i] - pb[y * CVPixelBufferGetBytesPerRow(b) + x * 4 + i]) > 6) {
                    ++far;
                    break;
                }
    CVPixelBufferUnlockBaseAddress(a, kCVPixelBufferLock_ReadOnly);
    CVPixelBufferUnlockBaseAddress(b, kCVPixelBufferLock_ReadOnly);
    return all ? (double)far / all : 0;
}

static CGContextRef pixels(NSString *path) {
    UIImage *opened = [UIImage imageWithContentsOfFile:path];
    CGImageRef image = opened.CGImage;
    if (!image) return check(false, path.UTF8String), nullptr;
    const size_t w = CGImageGetWidth(image), h = CGImageGetHeight(image);
    CGContextRef c = canvas(nullptr, w, h, w * 4, (uint32_t)kCGImageAlphaPremultipliedLast);
    CGContextDrawImage(c, CGRectMake(0, 0, w, h), image);
    return c;
}

static void wear(sc_faces *f, int slot, NSString *path) {
    if (!path) return sc_faces_picture(f, slot, 0, nullptr, 0, 0);
    CGContextRef c = pixels(path);
    if (!c) return;
    sc_faces_picture(f, slot, 0, (const uint8_t *)CGBitmapContextGetData(c), (int)CGBitmapContextGetWidth(c),
                     (int)CGBitmapContextGetHeight(c));
    CGContextRelease(c);
}

// The camera's clock: another one than the drawing's own, so a mix-up of the two shows.
static double camera_time() {
    return 50000 + std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

static int lines_shown = 0, lines_on = 0, lines_off = 0;
static double last_at = 0;
static bool went_up = true;

// One picture through the drawing, at `time`. nullptr: none to show (`did` says why).
static CVPixelBufferRef frame(sc_faces *f, CVPixelBufferRef cam, double time, double *at = nullptr, int *did = nullptr) {
    CVPixelBufferRef out = nullptr;
    double when = 0;
    const int is = sc_faces_frame(f, cam, time, &out, &when);
    if (did) *did = is;
    if (is != SC_FACES_DONE) return nullptr;
    if (when <= last_at || when > time) went_up = false;
    last_at = when;
    if (at) *at = when;
    return out;
}

static bool nothing(sc_faces *f, CVPixelBufferRef cam) {
    int did = -1;
    CVPixelBufferRef out = frame(f, cam, camera_time(), nullptr, &did);
    if (out) CVPixelBufferRelease(out);
    return did == SC_FACES_NONE;
}

// Up to 60 pictures from the camera: the one with the most drawn on it (the face comes in over a quarter second).
static CVPixelBufferRef second(sc_faces *f, CVPixelBufferRef cam, double *ms) {
    CVPixelBufferRef best = nullptr;
    double spent = 0, most = -1;
    for (int i = 0; i < 60; ++i) {
        const auto from = std::chrono::steady_clock::now();
        int did = 0;
        CVPixelBufferRef out = frame(f, cam, camera_time(), nullptr, &did);
        spent += std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - from).count();
        if (did == SC_FACES_NONE) return best;
        if (!out) {  // (the first few are kept)
            std::this_thread::sleep_for(std::chrono::milliseconds(10));
            continue;
        }
        const double much = apart(cam, out, CGRectMake(0, 0, 1, 1));
        if (much > most) {
            most = much;
            std::swap(best, out);
        }
        if (out) CVPixelBufferRelease(out);
        std::this_thread::sleep_for(std::chrono::milliseconds(10));
    }
    if (ms) *ms = spent / 60;
    return best;
}

// `of`, moved `by` pixels to the right.
static CVPixelBufferRef moved(CVPixelBufferRef of, int by) {
    const int w = (int)CVPixelBufferGetWidth(of), h = (int)CVPixelBufferGetHeight(of);
    CVPixelBufferRef out = nullptr;
    NSDictionary *want = @{(id)kCVPixelBufferIOSurfacePropertiesKey : @{}, (id)kCVPixelBufferOpenGLESCompatibilityKey : @YES};
    CVPixelBufferCreate(nullptr, w, h, kCVPixelFormatType_32BGRA, (__bridge CFDictionaryRef)want, &out);
    CVPixelBufferLockBaseAddress(of, kCVPixelBufferLock_ReadOnly);
    CVPixelBufferLockBaseAddress(out, 0);
    for (int y = 0; y < h; ++y) {
        auto *a = (const uint32_t *)((const uint8_t *)CVPixelBufferGetBaseAddress(of) + y * CVPixelBufferGetBytesPerRow(of));
        auto *b = (uint32_t *)((uint8_t *)CVPixelBufferGetBaseAddress(out) + y * CVPixelBufferGetBytesPerRow(out));
        for (int x = 0; x < w; ++x) b[x] = a[std::clamp(x - by, 0, w - 1)];
    }
    CVPixelBufferUnlockBaseAddress(out, 0);
    CVPixelBufferUnlockBaseAddress(of, kCVPixelBufferLock_ReadOnly);
    return out;
}

// Where what was drawn sits across: the middle of the pixels that differ from the camera's picture, or -1.
static double drawn_at(CVPixelBufferRef plain, CVPixelBufferRef done) {
    CVPixelBufferLockBaseAddress(plain, kCVPixelBufferLock_ReadOnly);
    CVPixelBufferLockBaseAddress(done, kCVPixelBufferLock_ReadOnly);
    const size_t w = CVPixelBufferGetWidth(plain), h = CVPixelBufferGetHeight(plain);
    double sum = 0;
    size_t count = 0;
    for (size_t y = 0; y < h; ++y) {
        auto *a = (const uint8_t *)CVPixelBufferGetBaseAddress(plain) + y * CVPixelBufferGetBytesPerRow(plain);
        auto *b = (const uint8_t *)CVPixelBufferGetBaseAddress(done) + y * CVPixelBufferGetBytesPerRow(done);
        for (size_t x = 0; x < w; ++x)
            if (abs(a[x * 4 + 1] - b[x * 4 + 1]) > 24) sum += x, ++count;
    }
    CVPixelBufferUnlockBaseAddress(done, kCVPixelBufferLock_ReadOnly);
    CVPixelBufferUnlockBaseAddress(plain, kCVPixelBufferLock_ReadOnly);
    return count > 50 ? sum / count : -1;
}

// The stand-in's head, ear to ear, in shares of the picture's width.
constexpr double HEAD = 0.19;

// A head moving from side to side, 30 pictures a second (one that comes too late is left out, as a camera does): how far
// what's drawn slips from it, in shares of the head's width. Each is checked against the very picture it says it is.
static void moving(sc_faces *f, CVPixelBufferRef cam, NSString *save_at) {
    constexpr int ROUND = 48, PICTURES = 150;  // pictures from side to side and back, and in all
    const double wide = CVPixelBufferGetWidth(cam), reach = wide * 0.08;
    struct Way { CVPixelBufferRef picture; int by; };
    std::vector<Way> way;
    for (int i = 0; i < ROUND; ++i) {
        const int by = (int)std::lround(reach * std::sin(2 * M_PI * i / ROUND));
        way.push_back({moved(cam, by), by});
    }
    struct Back { CVPixelBufferRef picture; double at; };
    std::vector<Back> back;
    const double from = camera_time();
    int waits = 0, sent = 0;
    double spent = 0;
    for (int i = 0; i < PICTURES; ++i) {
        const double due = from + i / 30.0, wait = due - camera_time();
        if (wait < -1 / 30.0) continue;
        if (wait > 0) std::this_thread::sleep_for(std::chrono::duration<double>(wait));
        double at = 0;
        int did = 0;
        const double began = camera_time();
        CVPixelBufferRef out = frame(f, way[i % ROUND].picture, due, &at, &did);
        spent += camera_time() - began;
        ++sent;
        waits += did == SC_FACES_WAIT;
        if (out) back.push_back({out, at});
    }
    std::vector<double> x;  // where it's drawn, less the move
    int wrong = 0, later = 0;
    for (const Back &b : back) {
        const int i = (int)std::lround((b.at - from) * 30);
        if (i < 0 || apart(way[i % ROUND].picture, b.picture, CGRectMake(0, 0, 0.1, 0.1)) > 0) {
            ++wrong;
        } else if (i >= 30) {
            ++later;
            const double spot = drawn_at(way[i % ROUND].picture, b.picture);
            if (spot >= 0) x.push_back(spot - way[i % ROUND].by);
            if (later == 20) save(b.picture, save_at);
        }
    }
    for (const Back &b : back) CVPixelBufferRelease(b.picture);
    for (const Way &w : way) CVPixelBufferRelease(w.picture);
    sc_faces_fresh(f);
    check(wrong == 0, "     each picture comes back with its own time");
    check(waits >= 1 && waits <= 4, "     only the first few are kept back");
    check(later > 30 && (int)x.size() >= later * 9 / 10, "     a moving face stays found");
    if (x.empty()) return;
    std::sort(x.begin(), x.end());
    const double middle = x[x.size() / 2];
    std::vector<double> off;
    for (double v : x) off.push_back(std::abs(v - middle) / wide / HEAD);
    std::sort(off.begin(), off.end());
    printf("     moving: slips %.1f%% of the head's width (middle), %.1f%% (one in twenty is worse), %.1f ms a picture, "
           "drawn on %d of %d, %d of %d pictures came in time\n",
           off[off.size() / 2] * 100, off[off.size() * 95 / 100] * 100, spent / sent * 1000, (int)x.size(), later, sent,
           PICTURES);
    check(off[off.size() / 2] < 0.03 && off[off.size() * 95 / 100] < 0.1, "     it stays on the head");
}

int main(int argc, char **argv) {
    @autoreleasepool {
        setvbuf(stdout, nullptr, _IONBF, 0);
        if (argc < 4) return 2;
        NSString *art = @(argv[2]), *out = @(argv[3]);
        sc_faces_log_to([](const char *words) { 
            printf("log: %s\n", words);
            const std::string line = words;
            lines_shown += line.find("pictures back") != std::string::npos;
            lines_on += line.find("on the face after") != std::string::npos;
            lines_off += line.find("let go") != std::string::npos;
        });
        check(sc_faces_can() == 1, "OpenGL ES 3 here");
        UIImage *opened = [UIImage imageWithContentsOfFile:@(argv[1])];
        CGImageRef image = opened.CGImage;
        if (!image) return check(false, "the picture opens"), 1;
        CVPixelBufferRef cam = camera(image);
        save(cam, [out stringByAppendingPathComponent:@"plain.png"]);
        sc_faces *f = sc_faces_new();
        static int found_times = 0;
        sc_faces_on_seen(f, [](void *, int found) { found_times += found; }, nullptr);
        check(nothing(f, cam), "nothing on: the camera's own picture");
        const CGRect corner = CGRectMake(0, 0, 0.1, 0.1), whole = CGRectMake(0, 0, 1, 1);
        double ms = 0;
        const auto look = [&](const char *name, double least) {
            CVPixelBufferRef p = second(f, cam, &ms);
            check(p != nullptr, name);
            if (!p) return;
            const double changed = apart(cam, p, whole);
            printf("     %s: %.1f%% of the picture changed, %.1f ms a picture\n", name, changed * 100, ms);
            check(changed > least && changed < 0.5, "     drawn on the face only");
            check(apart(cam, p, corner) == 0, "     the corner is the camera's own, the right way up");
            save(p, [out stringByAppendingPathComponent:[NSString stringWithFormat:@"%s.png", name]]);
            CVPixelBufferRelease(p);
        };
        const auto paint = [&](const char *name) {
            return [art stringByAppendingPathComponent:[NSString stringWithFormat:@"paint-%s.webp", name]];
        };
        for (const char *name : {"skull", "glasses", "stache"}) {
            wear(f, 1, paint(name));
            look(name, 0.002);
        }
        sc_faces_fresh(f);
        wear(f, 1, paint("glasses"));
        moving(f, cam, [out stringByAppendingPathComponent:@"moving.png"]);
        NSDictionary *all = [NSJSONSerialization
            JSONObjectWithData:[NSData dataWithContentsOfFile:[art stringByAppendingPathComponent:@"faces.json"]]
                       options:0 error:nil];
        const auto n = [](id v) { return [v floatValue]; };
        const auto art_file = [&](NSDictionary *of) {  // (without "assets/face/")
            return pixels([art stringByAppendingPathComponent:[of[@"file"] substringFromIndex:12]]);
        };
        for (const char *name : {"sloth", "bunny", "bear", "fox", "cat", "lion"}) {
            NSDictionary *r = nil;
            for (NSDictionary *one in all[@"filters"])
                if ([one[@"id"] isEqual:@(name)]) r = one[@"critter"];
            check(r != nil, "     a critter in faces.json");
            wear(f, 1, paint(name));
            sc_faces_critter(f, n(r[@"bounce"]), [r[@"flick"] boolValue]);
            for (NSDictionary *e in r[@"ears"]) {
                CGContextRef c = art_file(e);
                if (!c) continue;
                const float about[9] = {n(e[@"w"]), n(e[@"h"]), n(e[@"pivot"][0]), n(e[@"pivot"][1]), n(e[@"boxH"]),
                                        n(e[@"side"]), n(e[@"size"]), n(e[@"spread"]), n(e[@"lift"])};
                sc_faces_critter_ear(f, (const uint8_t *)CGBitmapContextGetData(c), (int)CGBitmapContextGetWidth(c),
                                     (int)CGBitmapContextGetHeight(c), about);
                CGContextRelease(c);
            }
            if (NSDictionary *m = r[@"mane"]) {
                CGContextRef c = art_file(m);
                const float about[6] = {n(m[@"w"]), n(m[@"h"]), n(m[@"eyes"][0]), n(m[@"eyes"][1]), n(m[@"gap"]),
                                        n(m[@"snug"])};
                if (c)
                    sc_faces_critter_mane(f, (const uint8_t *)CGBitmapContextGetData(c),
                                          (int)CGBitmapContextGetWidth(c), (int)CGBitmapContextGetHeight(c), about);
                if (c) CGContextRelease(c);
            }
            sc_faces_critter_use(f, 1);
            look(name, 0.01);
        }
        sc_faces_critter_use(f, 0);
        wear(f, 1, nil);
        for (NSString *name in @[ @"banana", @"pineapple" ]) {
            NSDictionary *r = nil;
            for (NSDictionary *one in all[@"filters"])
                if ([one[@"id"] isEqual:name]) r = one[@"fruit"];
            check(r != nil, name.UTF8String);
            unsigned skin = 0;
            [[NSScanner scannerWithString:[r[@"skin"] substringFromIndex:1]] scanHexInt:&skin];
            const float about[11] = {n(r[@"box"][0]), n(r[@"box"][1]), n(r[@"fit"]), n(r[@"tall"]), n(r[@"face"][0]),
                                     n(r[@"face"][1]), n(r[@"body"]), (skin >> 16 & 255) / 255.f,
                                     (skin >> 8 & 255) / 255.f, (skin & 255) / 255.f, n(r[@"turnMost"])};
            sc_faces_fruit(f, about);
            for (NSDictionary *p in r[@"pictures"]) {
                CGContextRef c = art_file(p);
                if (!c) continue;
                NSArray *row = p[@"row"];
                sc_faces_fruit_picture(f, (const uint8_t *)CGBitmapContextGetData(c), (int)CGBitmapContextGetWidth(c),
                                       (int)CGBitmapContextGetHeight(c), [p[@"yaw"] intValue], [p[@"nod"] intValue],
                                       row ? n(row[0]) : -1, row ? n(row[1]) : -1);
                CGContextRelease(c);
            }
            sc_faces_fruit_use(f, 1);
            CVPixelBufferRef p = second(f, cam, &ms);
            check(p && apart(cam, p, whole) > 0.5, "     covers the camera");
            if (p) save(p, [out stringByAppendingPathComponent:[name stringByAppendingString:@".png"]]);
            if (p) CVPixelBufferRelease(p);
        }
        check(found_times > 0, "said the face was found");
        sc_faces_fruit_use(f, 0);
        sc_faces_touch(f, 1, 1, 1, 1);
        wear(f, 0, paint("glam"));
        look("glam", 0.002);
        wear(f, 0, nil);
        look("fresh", 0.001);
        sc_faces_rest(f, 1);
        check(nothing(f, cam), "off the screen: nothing drawn");
        sc_faces_rest(f, 0);
        look("fresh-again", 0.001);
        sc_faces_touch(f, 0, 0, 0, 0);
        check(nothing(f, cam), "all off again");
        check(went_up, "every time handed back is later than the one before");
        check(lines_shown > 0 && lines_on > 0 && lines_off == 2, "the log says it: pictures back, on the face, let go twice");
        sc_faces_free(f);
        CVPixelBufferRelease(cam);
        printf(g_bad ? "%d BAD\n" : "ALL GOOD\n", g_bad);
    }
    return g_bad ? 1 : 0;
}
