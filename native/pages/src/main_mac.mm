// SprigCastPages on the Mac: Chromium wants an NSApplication that tells it when it is inside sendEvent, loaded the
// CEF framework at run time from inside the app bundle, then the same program as on Windows and Linux (main.cpp).
// It is a background-only app (LSUIElement): no Dock icon, no menu, no window; pages are drawn off screen.
#import <Cocoa/Cocoa.h>

#include "include/cef_app.h"
#include "include/cef_application_mac.h"
#include "include/cef_command_line.h"
#include "include/wrapper/cef_library_loader.h"

int SprigCastPagesRun(const CefMainArgs& args, CefRefPtr<CefCommandLine> line);

@interface PagesApplication : NSApplication <CefAppProtocol> {
 @private
  BOOL handlingSendEvent_;
}
@end

@implementation PagesApplication
- (BOOL)isHandlingSendEvent {
  return handlingSendEvent_;
}
- (void)setHandlingSendEvent:(BOOL)handlingSendEvent {
  handlingSendEvent_ = handlingSendEvent;
}
- (void)sendEvent:(NSEvent*)event {
  CefScopedSendingEvent sendingEventScoper;
  [super sendEvent:event];
}
- (void)terminate:(id)sender {
  // SprigCast ends this program by closing its pipe ("quit"): nothing else may end it mid-page.
}
@end

int main(int argc, char* argv[]) {
  CefScopedLibraryLoader library_loader;
  if (!library_loader.LoadInMain()) return 1;
  CefMainArgs args(argc, argv);
  @autoreleasepool {
    [PagesApplication sharedApplication];
    [NSApp setActivationPolicy:NSApplicationActivationPolicyProhibited];
    CefRefPtr<CefCommandLine> line = CefCommandLine::CreateCommandLine();
    line->InitFromArgv(argc, argv);
    return SprigCastPagesRun(args, line);
  }
}
