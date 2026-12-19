// The Mac's Chromium helper processes (pages, graphics, network): CEF wants them as apps of their own inside
// SprigCastPages.app (SprigCastPages Helper*.app), each starting Chromium's sandbox, then loading the CEF framework
// at run time (as the sandbox needs).
#include <mach-o/dyld.h>
#include <unistd.h>

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <string>

#include "include/cef_app.h"
#include "include/wrapper/cef_library_loader.h"
#if defined(CEF_USE_SANDBOX)
#include "include/cef_sandbox_mac.h"
#endif

namespace {

bool HasSwitch(int argc, char* argv[], const char* name) {
  size_t n = std::strlen(name);
  for (int i = 1; i < argc; ++i) {
    if (std::strncmp(argv[i], name, n) == 0 && (argv[i][n] == '=' || argv[i][n] == 0)) return true;
  }
  return false;
}

// True when CEF, left to itself, would look for its framework in the wrong app: SprigCastPages.app sits inside
// SprigCast.app, and without --main-bundle-path CEF takes the outermost .app in this helper's path.
bool InsideAnotherApp() {
  char self[4096];
  uint32_t size = sizeof self;
  if (_NSGetExecutablePath(self, &size) != 0) return false;
  std::string path(self);
  size_t first = path.find(".app/");
  size_t own = path.find(".app/Contents/Frameworks/");
  return first != std::string::npos && own != std::string::npos && first < own;
}

// One line per stray helper in ~/Library/Logs/SprigCast/page-helper-strays.log, to learn what Chromium started.
void NoteStray(int argc, char* argv[]) {
  const char* home = std::getenv("HOME");
  if (!home) return;
  std::string folder = std::string(home) + "/Library/Logs/SprigCast";
  FILE* file = std::fopen((folder + "/page-helper-strays.log").c_str(), "a");
  if (!file) return;
  std::fprintf(file, "%ld ppid %d:", static_cast<long>(std::time(nullptr)), static_cast<int>(getppid()));
  for (int i = 1; i < argc; ++i) {
    if (std::strncmp(argv[i], "--type=", 7) == 0 || std::strncmp(argv[i], "--utility-sub-type=", 19) == 0 ||
        std::strncmp(argv[i], "--service-sandbox-type=", 23) == 0 || std::strncmp(argv[i], "--", 2) != 0) {
      std::fprintf(file, " %s", argv[i]);
    } else {  // switch names only: values can hold this Mac's paths
      const char* eq = std::strchr(argv[i], '=');
      std::fprintf(file, " %.*s", eq ? static_cast<int>(eq - argv[i]) : static_cast<int>(std::strlen(argv[i])),
                   argv[i]);
    }
  }
  std::fprintf(file, "\n");
  std::fclose(file);
}

}  // namespace

int main(int argc, char* argv[]) {
  // A helper Chromium starts as the page helper ends comes without its parent's switches; CEF then looks for its
  // framework in SprigCast.app (the outer app), has none, and stops at a CHECK (SetOverrideFrameworkBundlePath),
  // leaving a crash report at every quit (Maple, builds 16-19). Every helper the running page helper starts has
  // --main-bundle-path (CefSettings.main_bundle_path), so one without it, inside SprigCast.app, has nothing to do.
  // Chromium's relauncher would start the page helper again on its own, which SprigCast never wants.
  if (getppid() == 1 || HasSwitch(argc, argv, "--type=relauncher") ||
      (!HasSwitch(argc, argv, "--main-bundle-path") && !HasSwitch(argc, argv, "--framework-dir-path") &&
       InsideAnotherApp())) {
    NoteStray(argc, argv);
    return 0;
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
