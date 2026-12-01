// SprigCastVst's plugin window on a Mac: see vsthost_mac.h. A plain NSWindow; the helper stays out of the Dock
// (an accessory app) and comes to the front only when the window is opened.

#import <Cocoa/Cocoa.h>

#include "vsthost_mac.h"

namespace {
NSWindow *window = nil;
id delegate = nil;
bool started = false;
void (*closed_callback)() = nullptr;
void (*resized_callback)(int, int) = nullptr;
bool closing = false;
}  // namespace

@interface SprigCastVstWindowDelegate : NSObject <NSWindowDelegate>
@end

@implementation SprigCastVstWindowDelegate
- (BOOL)windowShouldClose:(NSWindow *)sender {
    (void)sender;
    if (closed_callback && !closing) closed_callback();  // takes the plugin's view out, then mac_window::close()
    return NO;  // closed by mac_window::close() itself
}
- (void)windowDidResize:(NSNotification *)note {
    (void)note;
    if (window && resized_callback) {
        NSRect inside = [window contentRectForFrameRect:[window frame]];
        resized_callback(static_cast<int>(inside.size.width), static_cast<int>(inside.size.height));
    }
}
@end

namespace mac_window {

static void start_app() {
    if (started) return;
    [NSApplication sharedApplication];
    [NSApp setActivationPolicy:NSApplicationActivationPolicyAccessory];
    [NSApp finishLaunching];
    started = true;
}

void *open(const std::string &title, int width, int height, bool resizable, void (*on_close)(),
           void (*on_resize)(int, int)) {
    @autoreleasepool {
        start_app();
        NSWindowStyleMask style = NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable;
        if (resizable) style |= NSWindowStyleMaskResizable;
        window = [[NSWindow alloc] initWithContentRect:NSMakeRect(0, 0, width, height)
                                             styleMask:style
                                               backing:NSBackingStoreBuffered
                                                 defer:NO];
        if (!window) return nullptr;
        [window setReleasedWhenClosed:NO];
        [window setTitle:[NSString stringWithUTF8String:title.c_str()]];
        delegate = [SprigCastVstWindowDelegate new];
        [window setDelegate:delegate];
        [window center];
        closed_callback = on_close;
        resized_callback = on_resize;
        closing = false;
        return (__bridge void *)[window contentView];
    }
}

void show() {
    if (!window) return;
    [NSApp activateIgnoringOtherApps:YES];
    [window makeKeyAndOrderFront:nil];
}

void resize(int width, int height) {
    if (!window) return;
    NSRect frame = [window frameRectForContentRect:NSMakeRect(0, 0, width, height)];
    NSRect now = [window frame];
    frame.origin = NSMakePoint(now.origin.x, now.origin.y + now.size.height - frame.size.height);  // top stays put
    [window setFrame:frame display:YES];
}

void close() {
    if (!window) return;
    closing = true;
    NSWindow *gone = window;
    window = nil;
    [gone setDelegate:nil];
    [gone orderOut:nil];
    [gone close];
    delegate = nil;
    closing = false;
}

bool is_open() { return window != nil; }

bool active() { return started; }

void pump(double seconds) {
    @autoreleasepool {
        NSDate *until = [NSDate dateWithTimeIntervalSinceNow:seconds];
        NSEvent *event = [NSApp nextEventMatchingMask:NSEventMaskAny untilDate:until inMode:NSDefaultRunLoopMode
                                              dequeue:YES];
        while (event) {
            if (!([event type] == NSEventTypeApplicationDefined && [event subtype] == 1)) [NSApp sendEvent:event];
            event = [NSApp nextEventMatchingMask:NSEventMaskAny untilDate:[NSDate distantPast]
                                          inMode:NSDefaultRunLoopMode dequeue:YES];
        }
        [NSApp updateWindows];
    }
}

void wake() {
    if (!started) return;
    @autoreleasepool {
        NSEvent *event = [NSEvent otherEventWithType:NSEventTypeApplicationDefined location:NSZeroPoint modifierFlags:0
                                           timestamp:0 windowNumber:0 context:nil subtype:1 data1:0 data2:0];
        [NSApp postEvent:event atStart:NO];
    }
}

}  // namespace mac_window
