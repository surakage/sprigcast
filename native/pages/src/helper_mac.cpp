// The Mac's Chromium helper processes (pages, graphics, network): CEF wants them as apps of their own inside
// SprigCastPages.app (SprigCastPages Helper*.app), each starting Chromium's sandbox, then loading the CEF framework
// at run time (as the sandbox needs).
#include <unistd.h>

#include <cstring>

#include "include/cef_app.h"
#include "include/wrapper/cef_library_loader.h"
#if defined(CEF_USE_SANDBOX)
#include "include/cef_sandbox_mac.h"
#endif

int main(int argc, char* argv[]) {
  // A helper whose page helper is already gone (its parent is launchd) has nothing to do: Chromium started it as
  // the page helper was ending, and without its parent's switches it stopped at a CHECK in CEF's start
  // (SetOverrideFrameworkBundlePath), leaving a crash report at every quit (Maple, builds 16-18: 5 reports). Same
  // for Chromium's relauncher, which SprigCast never wants (it would start the page helper again on its own).
  if (getppid() == 1) return 0;
  for (int i = 1; i < argc; ++i) {
    if (std::strcmp(argv[i], "--type=relauncher") == 0) return 0;
  }
#if defined(CEF_USE_SANDBOX)
  // (user 2026-12-16 "turn it on") a page's process can't reach the rest of the Mac
  CefScopedSandboxContext sandbox_context;
  if (!sandbox_context.Initialize(argc, argv)) return 1;
#endif
  CefScopedLibraryLoader library_loader;
  if (!library_loader.LoadInHelper()) return 1;
  CefMainArgs args(argc, argv);
  return CefExecuteProcess(args, nullptr, nullptr);
}
