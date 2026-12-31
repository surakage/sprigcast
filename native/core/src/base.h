// What every source file of the engine shares, on any system: errors, the log and the crash gate. (The parts
// that draw add Direct3D on top in internal.h; the media player builds without it, so its checks also run on
// Linux.)
#pragma once

#define SPRIGCORE_BUILD
#include "sprigcore.h"

#include <exception>
#include <functional>
#include <new>
#include <string>

namespace sc {

void log_line(int level, const std::string &message);
int fail(int code, const std::string &message);
void set_last_error(const std::string &message);
// The calling thread's name as Task Manager, a debugger and the CPU-by-thread report show it (Windows 10 1607+;
// a Mac's Instruments and Linux's top -H show it too).
void name_thread(const wchar_t *name);
// The calling thread runs ahead of SprigCast's others (Windows): sound mixing and capture.
void sound_thread_priority();
void sender_thread_priority();  // a stream's sender: above normal, so a busy PC doesn't look like a slow network

// This machine as the log names it to its owner: "PC" on Windows, "Mac" on a Mac, "computer" on Linux (as
// sprigcast.core.systems.MACHINE).
inline const char *machine_word() {
#if defined(_WIN32)
    return "PC";
#elif defined(__APPLE__)
    return "Mac";
#else
    return "computer";
#endif
}

// A writer's way in for sound from the mixer (sc_mixer_tap_writer): (track, interleaved stereo, frames) -> what
// sc_writer_audio answers. Keeps the writer's encoder alive by itself, so a writer closed first is only refused.
// *tracks: the writer's sound tracks. No samples (nullptr): that long of silence, which takes no room.
using WriterSound = std::function<int(int, const float *, int)>;
WriterSound writer_sound(sc_writer *writer, int *tracks);

// Every exported function runs inside this: no C++ exception crosses into Python. Built with /EHa, catch (...)
// also stops Windows faults (an access violation in a driver or in our own code).
template <typename F>
int guarded(const char *name, F &&body) {
    try {
        set_last_error("");
        return body();
    } catch (const std::bad_alloc &) {
        return fail(SC_ERR_OUT_OF_MEMORY, std::string(name) + ": out of memory");
    } catch (const std::exception &e) {
        return fail(SC_ERR_INTERNAL, std::string(name) + ": " + e.what());
    } catch (...) {
        return fail(SC_ERR_INTERNAL, std::string(name) + ": fault");
    }
}

}  // namespace sc
