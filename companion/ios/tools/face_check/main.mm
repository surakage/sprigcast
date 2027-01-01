// Draws the Face tab's looks on a picture with the iPhone's own code (Runner/Fx/PhoneFaces.mm), in the iOS simulator,
// without a phone or a camera. run.sh builds and runs it (GitHub's Macs have a simulator).
//   face_check <picture> <assets/face> <out folder>
#import <CoreVideo/CoreVideo.h>
#import <UIKit/UIKit.h>

#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <thread>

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

// Up to 60 pictures from the camera: the one with the most drawn on it (the face comes in over a quarter second).
static CVPixelBufferRef second(sc_faces *f, CVPixelBufferRef cam, double *ms) {
    CVPixelBufferRef best = nullptr;
    double spent = 0, most = -1;
    for (int i = 0; i < 60; ++i) {
        const auto from = std::chrono::steady_clock::now();
        CVPixelBufferRef out = sc_faces_frame(f, cam);
        spent += std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - from).count();
        if (!out) return best;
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

int main(int argc, char **argv) {
    @autoreleasepool {
        setvbuf(stdout, nullptr, _IONBF, 0);
        if (argc < 4) return 2;
        NSString *art = @(argv[2]), *out = @(argv[3]);
        sc_faces_log_to([](const char *words) { printf("log: %s\n", words); });
        check(sc_faces_can() == 1, "OpenGL ES 3 here");
        UIImage *opened = [UIImage imageWithContentsOfFile:@(argv[1])];
        CGImageRef image = opened.CGImage;
        if (!image) return check(false, "the picture opens"), 1;
        CVPixelBufferRef cam = camera(image);
        save(cam, [out stringByAppendingPathComponent:@"plain.png"]);
        sc_faces *f = sc_faces_new();
        static int found_times = 0;
        sc_faces_on_seen(f, [](void *, int found) { found_times += found; }, nullptr);
        check(sc_faces_frame(f, cam) == nullptr, "nothing on: the camera's own picture");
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
        check(sc_faces_frame(f, cam) == nullptr, "off the screen: nothing drawn");
        sc_faces_rest(f, 0);
        look("fresh-again", 0.001);
        sc_faces_touch(f, 0, 0, 0, 0);
        check(sc_faces_frame(f, cam) == nullptr, "all off again");
        sc_faces_free(f);
        CVPixelBufferRelease(cam);
        printf(g_bad ? "%d BAD\n" : "ALL GOOD\n", g_bad);
    }
    return g_bad ? 1 : 0;
}
