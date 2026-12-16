// SprigCastPages on the Mac: Chromium wants an NSApplication that tells it when it is inside sendEvent, loaded the
// CEF framework at run time from inside the app bundle, then the same program as on Windows and Linux (main.cpp).
// It is a background-only app (LSUIElement): no Dock icon, no menu, no window; pages are drawn off screen.
#import <Cocoa/Cocoa.h>

#include "include/cef_app.h"
#include "include/cef_application_mac.h"
#include "include/cef_command_line.h"
#include "include/wrapper/cef_library_loader.h"

#include <mach-o/dyld.h>
#include <limits.h>
#include <stdlib.h>

#include <string>

int SprigCastPagesRun(const CefMainArgs& args, CefRefPtr<CefCommandLine> line);
extern std::string g_mac_bundle;  // main.cpp: SprigCastPages.app's own folder, for CefSettings.main_bundle_path

// SprigCastPages.app ships inside SprigCast.app, so Chromium would take the OUTER app as its main bundle and not find
// its framework or helpers (Maple, build 15: it ended 0.2 s after each start). Our own bundle is three folders up
// from this program: SprigCastPages.app/Contents/MacOS/SprigCastPages.
static std::string OwnBundle() {
  char raw[PATH_MAX * 2];
  uint32_t size = sizeof raw;
  if (_NSGetExecutablePath(raw, &size) != 0) return {};
  char real[PATH_MAX];
  std::string path = realpath(raw, real) ? real : raw;
  for (int up = 0; up < 3; ++up) {
    size_t cut = path.rfind('/');
    if (cut == std::string::npos || cut == 0) return {};
    path.resize(cut);
  }
  return path.size() > 4 && path.compare(path.size() - 4, 4, ".app") == 0 ? path : std::string();
}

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
  g_mac_bundle = OwnBundle();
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
