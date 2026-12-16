// The Mac's Chromium helper processes (pages, graphics, network): CEF wants them as apps of their own inside
// SprigCastPages.app (SprigCastPages Helper*.app), each starting Chromium's sandbox, then loading the CEF framework
// at run time (as the sandbox needs).
#include "include/cef_app.h"
#include "include/wrapper/cef_library_loader.h"
#if defined(CEF_USE_SANDBOX)
#include "include/cef_sandbox_mac.h"
#endif

int main(int argc, char* argv[]) {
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
