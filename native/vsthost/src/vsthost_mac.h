// The plugin's own window on a Mac (vsthost_mac.mm): an NSWindow whose content view the plugin's NSView goes in.
// Everything here runs on the main thread, except wake().
#pragma once

#include <string>

namespace mac_window {

// A window `width` x `height` (points) titled `title`; returns its content view (an NSView *) for the plugin,
// or nullptr. on_close runs when the window's close button is pressed; on_resize when it was resized.
void *open(const std::string &title, int width, int height, bool resizable, void (*on_close)(),
           void (*on_resize)(int width, int height));
void show();
void resize(int width, int height);
void close();
bool is_open();
bool active();               // the app side is set up (a window was opened once): pump() serves it from then on
void pump(double seconds);   // window events and the plugin's timers, for up to `seconds` or until wake()
void wake();                 // any thread: a command is waiting

}  // namespace mac_window
