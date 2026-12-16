// The Mac's Chromium helper processes (pages, graphics, network): CEF wants them as apps of their own inside
// SprigCastPages.app (SprigCastPages Helper*.app), each loading the CEF framework at run time.
#include "include/cef_app.h"
#include "include/wrapper/cef_library_loader.h"

int main(int argc, char* argv[]) {
  CefScopedLibraryLoader library_loader;
  if (!library_loader.LoadInHelper()) return 1;
  CefMainArgs args(argc, argv);
  return CefExecuteProcess(args, nullptr, nullptr);
}
