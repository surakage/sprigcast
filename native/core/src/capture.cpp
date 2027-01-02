// Sound capture (sc_capture_*, docs/native-engine.md "Sound"): a microphone or desktop sound read with WASAPI on a
// thread of the engine's own and pushed straight into the mixer, so a sound card's samples never pass through
// Python. Converted to 48 kHz stereo float by Windows itself (AUTOCONVERTPCM) or, if the driver refuses, here
// (front left and right kept, a linear resampler).
//
// It finds its device again by itself: unplugged or reset devices are retried every 2 s, and a sound following the
// Windows default moves to the new default when it changes. A device it can't find says so in its stats; SprigCast
// then captures in Python instead (audio/native_mixer.py).
//
// The device name "sprigcast-test-tone" makes a 440 Hz tone with no sound card, on any system (checks).
//
// loopback 2: everything the PC plays except SprigCast's own sound (Windows' process loopback, 10 2004 and newer),
// the desktop sound that leaves SprigCast out. Python read it packet by packet before, and on a 4 GB PC that reader
// took 60-75% of a core whenever a pop-up opened while live (Mikedog151, 2026-12-04, report SC-2MHNVN).
//
// loopback 3: the sound of a few apps (App Sound): one process-loopback client per app (its process tree), read on
// this one thread and added together before the push. sc_capture_set_apps says which apps, and changes them while
// it runs. Python had a reader thread per app: six on a 4 GB PC, one of them busy through its freezes (Mikedog151,
// build 48).
#include "base.h"
#include "capture_drift.h"
#include "capture_pause.h"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cerrno>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <cwchar>
#include <iterator>
#include <map>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#include "asio_host.h"
#include "sound_devices.h"

#ifdef _WIN32
using Microsoft::WRL::ComPtr;
#elif defined(__linux__)
#include <dlfcn.h>
#elif defined(__APPLE__)
#include <AudioToolbox/AudioToolbox.h>
#include <CoreAudio/CoreAudio.h>
#endif
#ifndef _WIN32
#include <fcntl.h>
#include <poll.h>
#include <spawn.h>
#include <sys/wait.h>
#include <unistd.h>
extern char **environ;
#endif

namespace {

constexpr int RATE = 48000;
[[maybe_unused]] constexpr auto RETRY = std::chrono::seconds(2);
// Opening "everything but SprigCast" while Python's reader of it still closes: up to 15 tries 200 ms apart (3 s).
[[maybe_unused]] constexpr auto HANDOVER_RETRY = std::chrono::milliseconds(200);
[[maybe_unused]] constexpr auto DEFAULT_CHECK = std::chrono::seconds(2);
const std::wstring TEST_TONE = L"sprigcast-test-tone";

// "Stop Windows turning other apps down when a mic opens" (sc_audio_windows_ducking): on by default.
std::atomic<int> no_windows_ducking{1};

using sc::sound::narrow;

// Interleaved frames of any channel count and rate -> 48 kHz stereo (front left and right; mono doubled).
struct Converter {
    int channels = 2, rate = RATE;
    double ratio = 1.0;        // how fast the device really delivers against its rate (capture_drift.h)
    double position = 0.0;     // where the next output sample falls (see run)
    float last[2] = {0, 0};    // the previous input frame (stereo)
    bool primed = false;

    void reset(int c, int r) {
        channels = std::max(1, c);
        rate = std::max(1, r);
        position = 0.0;
        primed = false;
    }

    void run(const float *in, size_t frames, std::vector<float> &out) {
        out.clear();
        if (!frames) return;
        auto at = [&](size_t i, int side) {
            const float *f = in + i * static_cast<size_t>(channels);
            return channels == 1 ? f[0] : f[side];
        };
        if (rate == RATE && ratio == 1.0) {
            out.resize(frames * 2);
            for (size_t i = 0; i < frames; ++i) {
                out[2 * i] = at(i, 0);
                out[2 * i + 1] = at(i, 1);
            }
            return;
        }
        if (!primed) {
            last[0] = at(0, 0);
            last[1] = at(0, 1);
            primed = true;
        }
        const double step = static_cast<double>(rate) * ratio / RATE;
        // Frame 0 is `last` (the previous call's final frame), frame k is in[k - 1]; `position` is where the next
        // output sample falls on that scale.
        auto frame = [&](size_t k, int side) { return k == 0 ? last[side] : at(k - 1, side); };
        while (position < static_cast<double>(frames)) {
            const size_t k = static_cast<size_t>(position);
            const float t = static_cast<float>(position - static_cast<double>(k));
            for (int side = 0; side < 2; ++side) {
                const float a = frame(k, side), b = frame(k + 1, side);
                out.push_back(a + (b - a) * t);
            }
            position += step;
        }
        position -= static_cast<double>(frames);
        last[0] = at(frames - 1, 0);
        last[1] = at(frames - 1, 1);
    }
};

}  // namespace

extern "C" void sc_playback_give(sc_playback *playback, const float *frames, size_t count, float gain);  // playback.cpp

struct sc_capture {
    sc_mixer *mixer = nullptr;
    int source = 0;
    std::wstring device;  // empty: the Windows default
    bool loopback = false;
    bool others = false;  // loopback 2: every process's sound but this one's
    bool apps = false;    // loopback 3: the sound of the apps sc_capture_set_apps names
    std::mutex apps_lock;
    std::vector<uint32_t> apps_wanted;  // their process ids (each with what it started)
    bool apps_changed = false;
    int handover_tries = 15;    // quiet quick retries while Python's reader hands "everything but SprigCast" over
    bool quick_retry = false;   // the last others_session() asked for one of them
    std::atomic<bool> stop{false};
    std::thread thread;
    std::mutex lock;  // guards the stats below
    sc_capture_stats stats{};
    Converter converter;
    std::vector<float> converted;
    sc::sound::DriftMeter drift;  // evens out a device whose clock runs slow or fast (capture_drift.h)
    sc::sound::PauseMeter pause;  // the reading thread's own; `paused` is what it last found, under `lock`
    sc::sound::PauseMeter::Pause paused;
    int64_t position = -1;        // the device's number of the samples push() is given next (Windows tells it)
    std::string drift_name;       // the device, for the log line when that starts
    std::mutex direct_lock;            // guards direct (a playback being closed waits for the push in hand)
    sc_playback *direct = nullptr;     // low delay: also handed straight to this playback (sc_capture_direct)
    float direct_gain = 1.0f;
    std::atomic<bool> has_direct{false};  // direct is set (read without the lock by the reading thread)
#ifdef _WIN32
    std::wstring short_failed_for;        // a device that couldn't open with short periods (not asked again)
    bool wants_short_period() const { return has_direct.load() && sc::sound::short_period_allowed(); }
#endif
    double drift_said = 1.0;      // the evening-out last put in the log
    static constexpr double DRIFT_SAY_STEP = 0.005;

    void set_state(int state, const std::string &error = "", const std::wstring &name = L"") {
        std::lock_guard<std::mutex> hold(lock);
        const bool changed = stats.state != state;
        stats.state = state;
        std::snprintf(stats.error, sizeof(stats.error), "%s", error.c_str());
        if (!name.empty()) {
            const size_t n = std::min(name.size(), std::size(stats.device) - 1);
            std::wmemcpy(stats.device, name.c_str(), n);
            stats.device[n] = 0;
        }
        if (changed && state == SC_CAPTURE_CAPTURING)
            sc::log_line(SC_LOG_INFO, "sound capture: capturing " + narrow(name) + " in the engine");
        else if (changed && !error.empty())
            sc::log_line(SC_LOG_WARNING, "sound capture: " + error);
    }

    static double seconds_now() {
        return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
    }

    void push(const float *frames, size_t count, int channels, int rate) {
        if (converter.channels != channels || converter.rate != rate) {
            converter.reset(channels, rate);
            drift.reset();
        }
        const double now = seconds_now();
        const bool after_pause = pause.came(now, static_cast<int64_t>(count), rate, position);
        position = -1;
        // Said when it starts, ends or moves by 0.5% or more since last said: a clock wandering by 0.1-0.3% (a
        // virtual machine's) logged a line every 20 s per device (L1-Ubuntu 0.6-5: 63 lines).
        const bool moved = drift.feed(count, rate, now);
        if (moved) converter.ratio = drift.ratio;
        if (moved && (std::fabs(drift.ratio - drift_said) >= DRIFT_SAY_STEP ||
                      (drift.ratio == 1.0) != (drift_said == 1.0))) {
            drift_said = drift.ratio;
            sc::log_line(SC_LOG_INFO, "sound capture: " + (drift_name.empty() ? std::string("a device") : drift_name)
                                          + (drift.ratio == 1.0 ? " keeps time again, played as it comes"
                                                                : " delivers " + std::to_string(static_cast<int>(
                                                                      std::lround(rate * drift.ratio)))
                                                                      + " a second of " + std::to_string(rate)
                                                                      + ": evened out to " + std::to_string(RATE)));
        }
        converter.run(frames, count, converted);
        const int n = static_cast<int>(converted.size() / 2);
        if (n) sc_mixer_source_push(mixer, source, converted.data(), n);
        if (n) {
            std::lock_guard<std::mutex> hold(direct_lock);
            if (direct) sc_playback_give(direct, converted.data(), static_cast<size_t>(n), direct_gain);
        }
        std::lock_guard<std::mutex> hold(lock);
        stats.frames += static_cast<uint64_t>(n);
        stats.channels = channels;
        stats.rate = rate;
        if (after_pause) paused = pause.last;
    }

    void wait(std::chrono::milliseconds how_long) {
        const auto until = std::chrono::steady_clock::now() + how_long;
        while (!stop && std::chrono::steady_clock::now() < until) std::this_thread::sleep_for(std::chrono::milliseconds(20));
    }

    void tone() {
        set_state(SC_CAPTURE_CAPTURING, "", TEST_TONE);
        std::vector<float> block(480 * 2);
        double phase = 0.0;
        auto next = std::chrono::steady_clock::now();
        while (!stop) {
            for (int i = 0; i < 480; ++i) {
                const float v = 0.25f * static_cast<float>(std::sin(phase));
                block[2 * i] = block[2 * i + 1] = v;
                phase += 2.0 * 3.14159265358979 * 440.0 / RATE;
            }
            push(block.data(), 480, 2, RATE);
            next += std::chrono::milliseconds(10);
            std::this_thread::sleep_until(next);
        }
    }

#ifndef _WIN32
    // A Mac's desktop sound without SprigCast (loopback 2): SprigCast's helper (packaging/unix/mac_desktop_audio.m)
    // taps what the Mac plays, leaving SprigCast and what it started out, and writes 32-bit float stereo to its
    // stdout after one "format <rate> <channels>" line on stderr. Python ran it and copied every 21 ms piece
    // through a reader thread, numpy and soxr into a buffer the mixer read with its own cushion; here the engine
    // runs it and its sound goes straight into the mix. The device text: "helper", then the helper's path and its
    // arguments, separated by tabs (sources/mac_desktop_sound.engine_device). Its exit codes: 2 no taps on this
    // macOS, 3 macOS refused, 9 something left out started playing (started again at once). Closing its stdin
    // ends it. Any POSIX system runs it (the checks run a stand-in on Linux).
    static constexpr const wchar_t *HELPER_PREFIX = L"helper\t";
    static constexpr int HELPER_NO_TAPS = 2, HELPER_REFUSED = 3, HELPER_AGAIN = 9;
    static constexpr int HELPER_SILENT_SAY_S = 20;
    bool is_helper() const { return device.rfind(HELPER_PREFIX, 0) == 0; }
    bool helper_never_again = false;  // no taps on this macOS: retrying won't change that

    static int parse_helper_rate(const std::string &line) {
        int rate = 0, channels = 0;
        if (std::sscanf(line.c_str(), "format %d %d", &rate, &channels) == 2 && rate > 0 && channels > 0) return rate;
        return 0;
    }

    // One run of the helper. True: start it again at once (code 9); false: wait before trying again.
    bool helper_session() {
        std::vector<std::string> args;
        {
            const std::string all = narrow(device.substr(std::wcslen(HELPER_PREFIX)));
            size_t at = 0;
            while (at <= all.size()) {
                const size_t tab = all.find('\t', at);
                args.push_back(all.substr(at, tab == std::string::npos ? std::string::npos : tab - at));
                if (tab == std::string::npos) break;
                at = tab + 1;
            }
        }
        const std::wstring name = L"the Mac's sound without SprigCast";
        if (args.empty() || args[0].empty()) {
            set_state(SC_CAPTURE_FAILED, "the desktop sound helper wasn't given");
            return false;
        }
        int in[2] = {-1, -1}, out[2] = {-1, -1}, err[2] = {-1, -1};
        auto close_all = [](int (&p)[2]) {
            for (int &fd : p)
                if (fd >= 0) close(fd), fd = -1;
        };
        if (pipe(in) || pipe(out) || pipe(err)) {
            close_all(in), close_all(out), close_all(err);
            set_state(SC_CAPTURE_FAILED, "the desktop sound helper didn't start (no pipes)", name);
            return false;
        }
        for (int fd : {in[1], out[0], err[0]}) fcntl(fd, F_SETFD, FD_CLOEXEC);
        posix_spawn_file_actions_t acts;
        posix_spawn_file_actions_init(&acts);
        posix_spawn_file_actions_adddup2(&acts, in[0], 0);
        posix_spawn_file_actions_adddup2(&acts, out[1], 1);
        posix_spawn_file_actions_adddup2(&acts, err[1], 2);
        std::vector<char *> argv;
        for (auto &a : args) argv.push_back(a.data());
        argv.push_back(nullptr);
        posix_spawnattr_t attr;
        posix_spawnattr_init(&attr);
#ifdef __APPLE__
        posix_spawnattr_setflags(&attr, POSIX_SPAWN_CLOEXEC_DEFAULT);  // only its three pipes, none of SprigCast's
#endif
        pid_t pid = -1;
        const int spawned = posix_spawn(&pid, args[0].c_str(), &acts, &attr, argv.data(), environ);
        posix_spawn_file_actions_destroy(&acts);
        posix_spawnattr_destroy(&attr);
        close(in[0]), close(out[1]), close(err[1]);
        in[0] = out[1] = err[1] = -1;
        if (spawned != 0) {
            close_all(in), close_all(out), close_all(err);
            set_state(SC_CAPTURE_FAILED, "the desktop sound helper didn't start (" + std::string(std::strerror(spawned))
                                             + ")", name);
            return false;
        }
        int rate = 0;
        std::string line_buf, left;
        std::vector<float> block;
        bool heard = false;
        const auto started = std::chrono::steady_clock::now();
        bool said_silent = false;
        auto said_lines = std::vector<std::string>();
        auto read_err = [&]() {
            char text[512];
            const ssize_t n = read(err[0], text, sizeof text);
            if (n <= 0) {
                close(err[0]);
                err[0] = -1;
                return;
            }
            line_buf.append(text, static_cast<size_t>(n));
            for (size_t nl; (nl = line_buf.find('\n')) != std::string::npos;) {
                std::string line = line_buf.substr(0, nl);
                line_buf.erase(0, nl + 1);
                while (!line.empty() && (line.back() == '\r' || line.back() == ' ')) line.pop_back();
                if (line.empty()) continue;
                const int found = parse_helper_rate(line);
                if (found && !rate) {
                    rate = found;
                    sc::log_line(SC_LOG_INFO, "sound capture: the Mac's sound at " + std::to_string(rate) +
                                                  " Hz, leaving SprigCast out, read by the engine");
                } else if (line.rfind("again:", 0) == 0) {
                    sc::log_line(SC_LOG_INFO, "sound capture: desktop sound:" + line.substr(6));
                } else if (std::find(said_lines.begin(), said_lines.end(), line) == said_lines.end()) {
                    said_lines.push_back(line);
                    sc::log_line(SC_LOG_INFO, "sound capture: desktop sound helper: " + line);
                }
            }
        };
        bool capturing = false;
        while (!stop && out[0] >= 0) {
            pollfd fds[2] = {{out[0], POLLIN, 0}, {err[0], POLLIN, 0}};
            const int ready = poll(fds, err[0] >= 0 ? 2 : 1, 100);
            if (ready < 0 && errno != EINTR) break;
            if (err[0] >= 0 && (fds[1].revents & (POLLIN | POLLHUP))) read_err();
            if (!(fds[0].revents & (POLLIN | POLLHUP))) {
                if (!rate && std::chrono::steady_clock::now() - started > std::chrono::seconds(10)) break;
                continue;
            }
            char data[4096 * 8];
            const ssize_t n = read(out[0], data, sizeof data);
            if (n <= 0) break;  // the helper ended
            if (!rate) {  // sound before its format line: its stderr first
                while (err[0] >= 0 && !rate) {
                    pollfd e{err[0], POLLIN, 0};
                    if (poll(&e, 1, 500) <= 0) break;
                    read_err();
                }
                if (!rate) rate = RATE;
            }
            if (!capturing) {
                capturing = true;
                drift.reset();
                converter.ratio = 1.0;
                drift_name = narrow(name);
                set_state(SC_CAPTURE_CAPTURING, "", name);
            }
            left.append(data, static_cast<size_t>(n));
            const size_t whole = left.size() / 8 * 8;
            if (!whole) continue;
            block.resize(whole / 4);
            std::memcpy(block.data(), left.data(), whole);
            left.erase(0, whole);
            for (float &v : block)  // anything that isn't sound is silence
                if (!std::isfinite(v) || v > 8.0f || v < -8.0f) v = 0.0f;
            if (!heard) {
                heard = std::any_of(block.begin(), block.end(), [](float v) { return std::fabs(v) > 1e-4f; });
                if (!heard && !said_silent &&
                    std::chrono::steady_clock::now() - started > std::chrono::seconds(HELPER_SILENT_SAY_S)) {
                    said_silent = true;
                    sc::log_line(SC_LOG_INFO, "sound capture: desktop sound: only silence for " +
                                                  std::to_string(HELPER_SILENT_SAY_S) + " s (nothing playing, or "
                                                  "macOS hasn't allowed recording the Mac's sound)");
                } else if (heard) {
                    sc::log_line(SC_LOG_INFO, "sound capture: desktop sound: hearing the Mac's sound");
                }
            }
            push(block.data(), block.size() / 2, 2, rate);
        }
        close_all(in);  // the helper ends when its stdin closes
        int status = 0;
        bool ended = false;
        for (int i = 0; i < 100 && !ended; ++i) {  // 2 s
            const pid_t got = waitpid(pid, &status, WNOHANG);
            if (got == pid || got < 0) ended = true;
            else std::this_thread::sleep_for(std::chrono::milliseconds(20));
        }
        if (!ended) {
            kill(pid, SIGKILL);
            waitpid(pid, &status, 0);
        }
        while (err[0] >= 0) read_err();  // its last words
        close_all(out), close_all(err);
        if (stop) return false;
        const int code = WIFEXITED(status) ? WEXITSTATUS(status) : -1;
        if (code == HELPER_AGAIN) return true;
        if (code == HELPER_NO_TAPS) {
            helper_never_again = true;
            set_state(SC_CAPTURE_FAILED, "desktop sound needs macOS 14.2 or newer", name);
        } else if (code == HELPER_REFUSED) {
            set_state(SC_CAPTURE_FAILED, "macOS refused to share what the Mac plays", name);
        } else {
            set_state(SC_CAPTURE_LOST, "the desktop sound helper stopped (" + std::to_string(code) + "), retrying",
                      name);
        }
        return false;
    }

    void helper_capture() {
        while (!stop && !helper_never_again) {
            if (!helper_session()) wait(RETRY);
        }
    }
#endif

#ifdef _WIN32
    // The device to read: by name (the friendly name PortAudio lists), or the default. A desktop sound set to a
    // sound mixer app's mix (a recording device) is read as a recording device. Sets *as_loopback.
    ComPtr<IMMDevice> find(IMMDeviceEnumerator *devices, bool *as_loopback, std::wstring *name, std::wstring *id) {
        ComPtr<IMMDevice> found;
        *as_loopback = loopback;
        if (device.empty()) {
            if (FAILED(devices->GetDefaultAudioEndpoint(loopback ? eRender : eCapture, eConsole, &found))) return {};
        } else {
            for (int pass = 0; pass < 2 && !found; ++pass) {
                const bool render = pass == 0 ? loopback : false;
                if (pass == 1 && !loopback) break;  // a microphone is only ever a recording device
                ComPtr<IMMDeviceCollection> all;
                if (FAILED(devices->EnumAudioEndpoints(render ? eRender : eCapture, DEVICE_STATE_ACTIVE, &all)))
                    continue;
                UINT count = 0;
                all->GetCount(&count);
                for (UINT i = 0; i < count && !found; ++i) {
                    ComPtr<IMMDevice> one;
                    if (FAILED(all->Item(i, &one))) continue;
                    if (friendly(one.Get()) == device) {
                        found = one;
                        *as_loopback = render;
                    }
                }
                // Windows can bring a USB device back as "Microphone (2- fifine Microphone)" after a hiccup: the
                // same device by its name without that number (Mikedog151's mic, build 19, gone 2 min 50 s).
                for (UINT i = 0; i < count && !found; ++i) {
                    ComPtr<IMMDevice> one;
                    if (FAILED(all->Item(i, &one))) continue;
                    if (unnumbered(friendly(one.Get())) == unnumbered(device)) {
                        found = one;
                        *as_loopback = render;
                    }
                }
            }
        }
        if (!found) return {};
        *name = friendly(found.Get());
        LPWSTR raw = nullptr;
        if (SUCCEEDED(found->GetId(&raw)) && raw) {
            *id = raw;
            CoTaskMemFree(raw);
        }
        return found;
    }

    static std::wstring friendly(IMMDevice *one) { return sc::sound::friendly(one); }

    // "Microphone (2- fifine Microphone)" -> "Microphone (fifine Microphone)": the number Windows puts before a
    // device it has seen before under that name.
    static std::wstring unnumbered(const std::wstring &name) {
        const size_t open = name.find(L'(');
        if (open == std::wstring::npos) return name;
        size_t at = open + 1;
        while (at < name.size() && name[at] >= L'0' && name[at] <= L'9') ++at;
        if (at == open + 1 || name.compare(at, 2, L"- ") != 0) return name;
        return name.substr(0, open + 1) + name.substr(at + 2);
    }

    // While a device is missing: the devices Windows has now, logged when they change, so a log shows whether it
    // came back under another name or not at all.
    void say_devices_while_missing(IMMDeviceEnumerator *devices) {
        std::wstring now;
        ComPtr<IMMDeviceCollection> all;
        if (SUCCEEDED(devices->EnumAudioEndpoints(loopback ? eRender : eCapture, DEVICE_STATE_ACTIVE, &all))) {
            UINT count = 0;
            all->GetCount(&count);
            for (UINT i = 0; i < count; ++i) {
                ComPtr<IMMDevice> one;
                if (FAILED(all->Item(i, &one))) continue;
                now += (now.empty() ? L"" : L", ") + friendly(one.Get());
            }
        }
        if (now == devices_while_missing) return;
        devices_while_missing = now;
        sc::log_line(SC_LOG_INFO, "sound capture: looking for " + narrow(device) + "; Windows has " +
                                      (now.empty() ? std::string("none") : narrow(now)));
    }
    std::wstring devices_while_missing = L"\x01";  // never a real list: the first look is always logged

    std::wstring default_id(IMMDeviceEnumerator *devices) { return sc::sound::default_id(devices, loopback); }

    // One session with one device, until it goes away, the default moves or stop. Returns false when it couldn't
    // start (then the caller waits before trying again).
    bool session(IMMDeviceEnumerator *devices) {
        bool as_loopback = loopback;
        std::wstring name, id;
        ComPtr<IMMDevice> found = find(devices, &as_loopback, &name, &id);
        if (!found) {
            set_state(SC_CAPTURE_NOT_FOUND, device.empty() ? "no default device" :
                      "no device named " + narrow(device));
            if (!device.empty()) say_devices_while_missing(devices);
            return false;
        }
        devices_while_missing = L"\x01";
        ComPtr<IAudioClient> client;
        HRESULT hr = found->Activate(__uuidof(IAudioClient), CLSCTX_ALL, nullptr,
                                     reinterpret_cast<void **>(client.GetAddressOf()));
        if (FAILED(hr)) {
            set_state(SC_CAPTURE_LOST, "opening " + narrow(name) + " failed (" + std::to_string(hr) + ")", name);
            return false;
        }
        const DWORD flags = as_loopback ? AUDCLNT_STREAMFLAGS_LOOPBACK : 0;
        // 500 ms of room in Windows' buffer. It adds no delay (whatever arrives is read every few ms), it only
        // gives the reader longer before Windows throws sound away: 100 ms ran over on a 4 GB laptop with a hard
        // drive whenever the PC stalled ("lost by Windows", Mikedog151 2026-11-24). About 190 KB a device.
        const REFERENCE_TIME buffer = 5000000;
        // First choice: Windows converts to 48 kHz stereo float itself.
        WAVEFORMATEX want{};
        want.wFormatTag = WAVE_FORMAT_IEEE_FLOAT;
        want.nChannels = 2;
        want.nSamplesPerSec = RATE;
        want.wBitsPerSample = 32;
        want.nBlockAlign = 8;
        want.nAvgBytesPerSec = RATE * 8;
        int channels = 2, rate = RATE;
        bool is_float = true;
        int bits = 32;
        // Low-delay monitoring of a mic or instrument: the device's shortest Windows sound period first.
        bool short_period = false;
        if (!as_loopback && wants_short_period() && id != short_failed_for) {
            sc::sound::Opened opened;
            if (sc::sound::open_short_period(found.Get(), 0, opened)) {
                client = opened.client;
                channels = opened.channels;
                rate = opened.rate;
                bits = opened.bits;
                is_float = opened.is_float;
                short_period = true;
                char text[300];
                std::snprintf(text, sizeof text,
                              "sound capture: %s opened with %.1f ms Windows periods for low-delay monitoring",
                              narrow(name).c_str(), 1000.0 * opened.period / std::max(1, rate));
                sc::log_line(SC_LOG_INFO, text);
            } else {
                short_failed_for = id;  // asked once per device; the usual way from here
                sc::log_line(SC_LOG_INFO, "sound capture: " + narrow(name) +
                                              " can't use short Windows periods; low-delay monitoring uses the usual "
                                              "10 ms ones");
                client.Reset();
                found->Activate(__uuidof(IAudioClient), CLSCTX_ALL, nullptr,
                                reinterpret_cast<void **>(client.GetAddressOf()));
                if (!client) {
                    set_state(SC_CAPTURE_LOST, "opening " + narrow(name) + " failed", name);
                    return false;
                }
            }
        }
        hr = short_period ? S_OK
                          : client->Initialize(AUDCLNT_SHAREMODE_SHARED,
                                               flags | AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM |
                                                   AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY,
                                               buffer, 0, &want, nullptr);
        if (FAILED(hr)) {  // the driver's own format, converted here
            client.Reset();
            found->Activate(__uuidof(IAudioClient), CLSCTX_ALL, nullptr, reinterpret_cast<void **>(client.GetAddressOf()));
            WAVEFORMATEX *mix = nullptr;
            if (!client || FAILED(client->GetMixFormat(&mix)) || !mix) {
                set_state(SC_CAPTURE_LOST, "no sound format from " + narrow(name), name);
                return false;
            }
            channels = mix->nChannels;
            rate = static_cast<int>(mix->nSamplesPerSec);
            bits = mix->wBitsPerSample;
            is_float = mix->wFormatTag == WAVE_FORMAT_IEEE_FLOAT;
            if (mix->wFormatTag == WAVE_FORMAT_EXTENSIBLE && mix->cbSize >= 22) {
                const auto *ext = reinterpret_cast<WAVEFORMATEXTENSIBLE *>(mix);
                static const GUID float_format = {0x00000003, 0x0000, 0x0010,
                                                  {0x80, 0x00, 0x00, 0xaa, 0x00, 0x38, 0x9b, 0x71}};
                is_float = IsEqualGUID(ext->SubFormat, float_format) != 0;
            }
            hr = client->Initialize(AUDCLNT_SHAREMODE_SHARED, flags, buffer, 0, mix, nullptr);
            CoTaskMemFree(mix);
            if (FAILED(hr) || (!is_float && bits != 16 && bits != 32)) {
                set_state(SC_CAPTURE_LOST, "starting " + narrow(name) + " failed (" + std::to_string(hr) + ")",
                          name);
                return false;
            }
        }
        if (!as_loopback && no_windows_ducking.load()) {
            // Windows' communications ducking: opening a mic can turn every other app down (Sound settings,
            // Communications). Opting this stream's session out keeps game and music where they are.
            ComPtr<IAudioSessionControl> session;
            ComPtr<IAudioSessionControl2> session2;
            if (SUCCEEDED(client->GetService(__uuidof(IAudioSessionControl),
                                             reinterpret_cast<void **>(session.GetAddressOf()))) &&
                SUCCEEDED(session.As(&session2)))
                session2->SetDuckingPreference(TRUE);
        }
        ComPtr<IAudioCaptureClient> reader;
        if (FAILED(client->GetService(__uuidof(IAudioCaptureClient), reinterpret_cast<void **>(reader.GetAddressOf())))
            || FAILED(client->Start())) {
            set_state(SC_CAPTURE_LOST, "starting " + narrow(name) + " failed", name);
            return false;
        }
        set_state(SC_CAPTURE_CAPTURING, "", name);
        drift.reset();  // a device opened again is measured afresh
        pause.opened();
        converter.ratio = 1.0;
        drift_name = narrow(name);
        {
            std::lock_guard<std::mutex> hold(lock);
            stats.channels = channels;
            stats.rate = rate;
        }
        std::vector<float> as_float;
        auto checked = std::chrono::steady_clock::now();
        bool going = true;
        while (!stop && going) {
            pause.looked(seconds_now());
            UINT32 waiting = 0;
            hr = reader->GetNextPacketSize(&waiting);
            while (SUCCEEDED(hr) && waiting) {
                BYTE *data = nullptr;
                UINT32 frames = 0;
                DWORD got = 0;
                UINT64 at = 0;
                hr = reader->GetBuffer(&data, &frames, &got, &at, nullptr);
                if (FAILED(hr)) break;
                const size_t samples = static_cast<size_t>(frames) * static_cast<size_t>(channels);
                as_float.assign(samples, 0.0f);
                if (!(got & AUDCLNT_BUFFERFLAGS_SILENT) && data) {
                    if (is_float && bits == 32) {
                        std::memcpy(as_float.data(), data, samples * sizeof(float));
                    } else if (bits == 16) {
                        const auto *s = reinterpret_cast<const int16_t *>(data);
                        for (size_t i = 0; i < samples; ++i) as_float[i] = static_cast<float>(s[i]) / 32768.0f;
                    } else {
                        const auto *s = reinterpret_cast<const int32_t *>(data);
                        for (size_t i = 0; i < samples; ++i) as_float[i] = static_cast<float>(s[i]) / 2147483648.0f;
                    }
                }
                if (got & AUDCLNT_BUFFERFLAGS_DATA_DISCONTINUITY) {
                    std::lock_guard<std::mutex> hold(lock);
                    ++stats.gaps;
                }
                reader->ReleaseBuffer(frames);
                position = static_cast<int64_t>(at);
                push(as_float.data(), frames, channels, rate);
                hr = reader->GetNextPacketSize(&waiting);
            }
            if (FAILED(hr)) {  // unplugged, disabled, the driver restarted, or exclusive mode taken
                set_state(SC_CAPTURE_LOST, narrow(name) + " went away (" + std::to_string(hr) + "), retrying", name);
                going = false;
                break;
            }
            const auto now = std::chrono::steady_clock::now();
            if (device.empty() && now - checked >= DEFAULT_CHECK) {
                checked = now;
                const std::wstring current = default_id(devices);
                if (!current.empty() && current != id) {
                    sc::log_line(SC_LOG_INFO, "sound capture: the Windows default changed, following it");
                    break;  // straight over to the new default
                }
            }
            // Low-delay monitoring turned on (open again with short periods) or off (give them back).
            if (!as_loopback && short_period != (wants_short_period() && id != short_failed_for)) break;
            std::this_thread::sleep_for(std::chrono::milliseconds(short_period ? 1 : 5));
        }
        client->Stop();
        return going;
    }

    // Windows hands a process-loopback client over asynchronously: this waits for it (up to 5 s). Windows keeps
    // its own reference, so a late answer after giving up is harmless.
    class Activated final : public IActivateAudioInterfaceCompletionHandler, public IAgileObject {
    public:
        Activated() : done(CreateEventW(nullptr, TRUE, FALSE, nullptr)) {}
        HANDLE done;
        HRESULT result = E_FAIL;
        ComPtr<IAudioClient> client;

        HRESULT STDMETHODCALLTYPE QueryInterface(REFIID riid, void **out) override {
            if (!out) return E_POINTER;
            if (riid == __uuidof(IUnknown) || riid == __uuidof(IActivateAudioInterfaceCompletionHandler)) {
                *out = static_cast<IActivateAudioInterfaceCompletionHandler *>(this);
            } else if (riid == __uuidof(IAgileObject)) {
                *out = static_cast<IAgileObject *>(this);
            } else {
                *out = nullptr;
                return E_NOINTERFACE;
            }
            AddRef();
            return S_OK;
        }
        ULONG STDMETHODCALLTYPE AddRef() override { return ++refs; }
        ULONG STDMETHODCALLTYPE Release() override {
            const ULONG left = --refs;
            if (left == 0) delete this;
            return left;
        }
        HRESULT STDMETHODCALLTYPE ActivateCompleted(IActivateAudioInterfaceAsyncOperation *operation) override {
            HRESULT activated = E_FAIL;
            ComPtr<IUnknown> unknown;
            const HRESULT hr = operation ? operation->GetActivateResult(&activated, unknown.GetAddressOf()) : E_POINTER;
            if (FAILED(hr)) {
                result = hr;
            } else if (FAILED(activated)) {
                result = activated;
            } else {
                result = unknown ? unknown.As(&client) : E_NOINTERFACE;
            }
            SetEvent(done);
            return S_OK;
        }

    private:
        ~Activated() {
            if (done) CloseHandle(done);
        }
        std::atomic<ULONG> refs{1};
    };

    // AUDIOCLIENT_ACTIVATION_PARAMS for process loopback, as audioclientactivationparams.h lays it out (that header
    // needs a newer Windows SDK than the rest of the engine).
    struct LoopbackParams {
        int type;     // AUDIOCLIENT_ACTIVATION_TYPE_PROCESS_LOOPBACK = 1
        DWORD pid;    // the process tree
        int mode;     // PROCESS_LOOPBACK_MODE_EXCLUDE_TARGET_PROCESS_TREE = 1
    };

    ComPtr<IAudioClient> activate_others(std::string *error) { return activate_process(GetCurrentProcessId(), true, error); }

    // A process-loopback client for one process tree's sound (exclude: every sound but that tree's).
    static ComPtr<IAudioClient> activate_process(DWORD pid, bool exclude, std::string *error) {
        using Activate = HRESULT(WINAPI *)(LPCWSTR, REFIID, PROPVARIANT *, IActivateAudioInterfaceCompletionHandler *,
                                           IActivateAudioInterfaceAsyncOperation **);
        static const Activate activate = [] {
            HMODULE dll = LoadLibraryW(L"mmdevapi.dll");  // kept loaded: Windows' sound lives there anyway
            return dll ? reinterpret_cast<Activate>(reinterpret_cast<void *>(GetProcAddress(dll, "ActivateAudioInterfaceAsync")))
                       : nullptr;
        }();
        if (!activate) {
            *error = exclude ? "this Windows can't leave SprigCast out of the desktop sound"
                             : "this Windows can't capture one app's sound";
            return {};
        }
        LoopbackParams params{1, pid, exclude ? 1 : 0};
        const std::string what = exclude ? "the desktop sound without SprigCast" : "the app's sound";
        PROPVARIANT prop{};
        prop.vt = VT_BLOB;
        prop.blob.cbSize = sizeof(params);
        prop.blob.pBlobData = reinterpret_cast<BYTE *>(&params);
        auto *handler = new Activated();
        ComPtr<IActivateAudioInterfaceAsyncOperation> operation;
        HRESULT hr = activate(L"VAD\\Process_Loopback", __uuidof(IAudioClient), &prop, handler,
                              operation.GetAddressOf());
        ComPtr<IAudioClient> client;
        if (FAILED(hr)) {
            *error = "Windows refused " + what + " (" + std::to_string(hr) + ")";
        } else if (WaitForSingleObject(handler->done, 5000) != WAIT_OBJECT_0) {
            *error = "Windows didn't hand over " + what;
        } else if (FAILED(handler->result)) {
            *error = "Windows refused " + what + " (" + std::to_string(handler->result) + ")";
        } else {
            client = handler->client;
        }
        handler->Release();
        return client;
    }

    // One session of everything but SprigCast's own sound, until it fails or stop. False when it couldn't start.
    bool others_session() {
        static const std::wstring name = L"everything but SprigCast";
        std::string error;
        ComPtr<IAudioClient> client = activate_others(&error);
        if (!client) {  // "failed": with nothing captured for a while, Python's reader takes over (native_mixer.py)
            set_state(SC_CAPTURE_FAILED, error, name);
            return false;
        }
        WAVEFORMATEX want{};
        want.wFormatTag = WAVE_FORMAT_IEEE_FLOAT;
        want.nChannels = 2;
        want.nSamplesPerSec = RATE;
        want.wBitsPerSample = 32;
        want.nBlockAlign = 8;
        want.nAvgBytesPerSec = RATE * 8;
        // A process-loopback client has no mix format to fall back to: Windows converts to this itself. 1 s of
        // room, as Python's reader had, for a PC that stalls.
        HRESULT hr = client->Initialize(AUDCLNT_SHAREMODE_SHARED,
                                        AUDCLNT_STREAMFLAGS_LOOPBACK | AUDCLNT_STREAMFLAGS_EVENTCALLBACK |
                                            AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM | AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY,
                                        10000000, 0, &want, nullptr);
        if (FAILED(hr)) {
            // Taking over from Python's reader: Windows refuses a second "everything but SprigCast" with
            // E_UNEXPECTED until Python's closes, which takes a moment on a slow PC. Try again shortly and quietly
            // instead of warning and leaving the desktop sound silent for 2 s (Mikedog151, build 48, report
            // SC-6WN4A4: the retry 2 s later worked).
            if (hr == E_UNEXPECTED && handover_tries > 0) {
                --handover_tries;
                quick_retry = true;
                return false;
            }
            set_state(SC_CAPTURE_FAILED,
                      "starting the desktop sound without SprigCast failed (" + std::to_string(hr) + ")", name);
            return false;
        }
        handover_tries = 0;  // started once: a later refusal is a real one
        HANDLE ready = CreateEventW(nullptr, FALSE, FALSE, nullptr);
        ComPtr<IAudioCaptureClient> reader;
        if (!ready || FAILED(client->SetEventHandle(ready)) ||
            FAILED(client->GetService(__uuidof(IAudioCaptureClient), reinterpret_cast<void **>(reader.GetAddressOf()))) ||
            FAILED(client->Start())) {
            if (ready) CloseHandle(ready);
            set_state(SC_CAPTURE_LOST, "starting the desktop sound without SprigCast failed", name);
            return false;
        }
        set_state(SC_CAPTURE_CAPTURING, "", name);
        drift.reset();
        converter.ratio = 1.0;
        drift_name = narrow(name);
        {
            std::lock_guard<std::mutex> hold(lock);
            stats.channels = 2;
            stats.rate = RATE;
        }
        std::vector<float> block;
        bool going = true;
        while (!stop && going) {
            WaitForSingleObject(ready, 100);
            UINT32 waiting = 0;
            hr = reader->GetNextPacketSize(&waiting);
            while (SUCCEEDED(hr) && waiting && !stop) {
                BYTE *data = nullptr;
                UINT32 frames = 0;
                DWORD got = 0;
                hr = reader->GetBuffer(&data, &frames, &got, nullptr, nullptr);
                if (FAILED(hr)) break;
                block.assign(static_cast<size_t>(frames) * 2, 0.0f);
                if (!(got & AUDCLNT_BUFFERFLAGS_SILENT) && data)
                    std::memcpy(block.data(), data, block.size() * sizeof(float));
                if (got & AUDCLNT_BUFFERFLAGS_DATA_DISCONTINUITY) {
                    std::lock_guard<std::mutex> hold(lock);
                    ++stats.gaps;
                }
                reader->ReleaseBuffer(frames);
                push(block.data(), frames, 2, RATE);
                hr = reader->GetNextPacketSize(&waiting);
            }
            if (FAILED(hr)) {
                set_state(SC_CAPTURE_LOST, "the desktop sound without SprigCast stopped (" + std::to_string(hr) +
                                               "), retrying", name);
                going = false;
            }
        }
        client->Stop();
        CloseHandle(ready);
        return going;
    }

    // One app's process-loopback client and what it delivered that isn't mixed yet.
    struct Lane {
        ComPtr<IAudioClient> client;
        ComPtr<IAudioCaptureClient> reader;
        std::vector<float> waiting;  // stereo frames read, not pushed yet
        std::chrono::steady_clock::time_point heard{}, retry{};
        std::chrono::milliseconds wait{1000};
        bool said = false;  // its refusal was logged
        void close() {
            if (client) client->Stop();
            reader.Reset();
            client.Reset();
            waiting.clear();
        }
    };

    static bool open_lane(DWORD pid, Lane &lane, std::string *error) {
        ComPtr<IAudioClient> client = activate_process(pid, false, error);
        if (!client) return false;
        WAVEFORMATEX want{};
        want.wFormatTag = WAVE_FORMAT_IEEE_FLOAT;
        want.nChannels = 2;
        want.nSamplesPerSec = RATE;
        want.wBitsPerSample = 32;
        want.nBlockAlign = 8;
        want.nAvgBytesPerSec = RATE * 8;
        HRESULT hr = client->Initialize(AUDCLNT_SHAREMODE_SHARED,
                                        AUDCLNT_STREAMFLAGS_LOOPBACK | AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM |
                                            AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY,
                                        10000000, 0, &want, nullptr);  // 1 s of room for a PC that stalls
        ComPtr<IAudioCaptureClient> reader;
        if (SUCCEEDED(hr))
            hr = client->GetService(__uuidof(IAudioCaptureClient), reinterpret_cast<void **>(reader.GetAddressOf()));
        if (SUCCEEDED(hr)) hr = client->Start();
        if (FAILED(hr)) {
            *error = "starting its sound failed (" + std::to_string(hr) + ")";
            return false;
        }
        lane.client = client;
        lane.reader = reader;
        lane.waiting.clear();
        lane.heard = std::chrono::steady_clock::now();
        return true;
    }

    // Everything waiting in one lane's client into lane.waiting. False when the stream ended (the app closed).
    static bool read_lane(Lane &lane) {
        UINT32 waiting = 0;
        HRESULT hr = lane.reader->GetNextPacketSize(&waiting);
        while (SUCCEEDED(hr) && waiting) {
            BYTE *data = nullptr;
            UINT32 frames = 0;
            DWORD got = 0;
            hr = lane.reader->GetBuffer(&data, &frames, &got, nullptr, nullptr);
            if (FAILED(hr)) break;
            const size_t at = lane.waiting.size();
            lane.waiting.resize(at + static_cast<size_t>(frames) * 2, 0.0f);
            if (!(got & AUDCLNT_BUFFERFLAGS_SILENT) && data && frames)
                std::memcpy(lane.waiting.data() + at, data, static_cast<size_t>(frames) * 2 * sizeof(float));
            lane.reader->ReleaseBuffer(frames);
            if (frames) lane.heard = std::chrono::steady_clock::now();
            hr = lane.reader->GetNextPacketSize(&waiting);
        }
        constexpr size_t MOST = RATE * 2;  // 1 s: an app nobody mixes for that long loses its oldest
        if (lane.waiting.size() > MOST)
            lane.waiting.erase(lane.waiting.begin(),
                               lane.waiting.begin() + static_cast<std::ptrdiff_t>(lane.waiting.size() - MOST));
        return SUCCEEDED(hr);
    }

    void apps_loop() {
        using clock = std::chrono::steady_clock;
        constexpr auto QUIET = std::chrono::milliseconds(100);  // a lane with nothing for this long counts as silent
        static const std::wstring name = L"app sound";
        std::map<uint32_t, Lane> lanes;
        std::vector<float> mixed;
        int shown = -1;  // lanes open when the state was last set
        {
            std::lock_guard<std::mutex> hold(lock);
            stats.channels = 2;
            stats.rate = RATE;
        }
        drift_name = narrow(name);
        while (!stop) {
            std::vector<uint32_t> wanted;
            bool changed = false;
            {
                std::lock_guard<std::mutex> hold(apps_lock);
                if (apps_changed) {
                    wanted = apps_wanted;
                    apps_changed = false;
                    changed = true;
                }
            }
            if (changed) {
                for (auto it = lanes.begin(); it != lanes.end();) {
                    if (std::find(wanted.begin(), wanted.end(), it->first) == wanted.end()) {
                        it->second.close();
                        it = lanes.erase(it);
                    } else {
                        ++it;
                    }
                }
                for (uint32_t pid : wanted) lanes.try_emplace(pid);
            }
            const auto now = clock::now();
            int open = 0;
            for (auto &[pid, lane] : lanes) {
                if (!lane.client && now >= lane.retry) {
                    std::string error;
                    if (open_lane(static_cast<DWORD>(pid), lane, &error)) {
                        lane.wait = std::chrono::milliseconds(1000);
                        lane.said = false;
                    } else {
                        lane.retry = now + lane.wait;
                        lane.wait = std::min(lane.wait * 2, std::chrono::milliseconds(30000));
                        if (!lane.said) {
                            lane.said = true;
                            sc::log_line(SC_LOG_INFO, "sound capture: app " + std::to_string(pid) + ": " + error +
                                                          ", trying again");
                        }
                        continue;
                    }
                }
                if (!lane.client) continue;
                if (!read_lane(lane)) {  // the app closed or Windows reset its stream: asked again in a second
                    lane.close();
                    lane.retry = now + std::chrono::milliseconds(1000);
                    continue;
                }
                ++open;
            }
            // Add the apps together: as far as every app still playing has delivered; one gone quiet is silence.
            size_t n = SIZE_MAX;
            for (auto &[pid, lane] : lanes)
                if (lane.client && now - lane.heard < QUIET) n = std::min(n, lane.waiting.size() / 2);
            if (n == SIZE_MAX) {  // none playing: what the quiet ones left goes out as it is
                n = 0;
                for (auto &[pid, lane] : lanes) n = std::max(n, lane.waiting.size() / 2);
            }
            if (n) {
                mixed.assign(n * 2, 0.0f);
                for (auto &[pid, lane] : lanes) {
                    const size_t take = std::min(n * 2, lane.waiting.size());
                    for (size_t i = 0; i < take; ++i) mixed[i] += lane.waiting[i];
                    lane.waiting.erase(lane.waiting.begin(), lane.waiting.begin() + static_cast<std::ptrdiff_t>(take));
                }
                push(mixed.data(), n, 2, RATE);
            }
            if (open != shown) {
                shown = open;
                // Capturing even with no app open yet: an app that isn't running is ordinary, not a lost device.
                set_state(SC_CAPTURE_CAPTURING, "", name);
            }
            std::this_thread::sleep_for(std::chrono::milliseconds(5));
        }
        for (auto &[pid, lane] : lanes) lane.close();
    }

    // An audio interface's inputs through its own ASIO driver (asio_host.h): "asio", the driver, the first input
    // and how many. The driver's thread hands each buffer (a few ms) straight to push(); this thread only watches.
    void asio_capture(const sc::asio::Where &where) {
        const std::wstring name = where.driver + L" In " + std::to_wstring(where.first + 1) +
                                  (where.count == 2 ? L"+" + std::to_wstring(where.first + 2) : L"");
        drift_name = narrow(name);
        while (!stop) {
            std::string error;
            const int id = sc::asio::add_input(
                where, [this](const float *frames, size_t count, int channels, int rate) {
                    push(frames, count, channels, rate);
                }, &error);
            if (id < 0) {
                set_state(SC_CAPTURE_LOST, error + ", retrying", name);
                wait(RETRY);
                continue;
            }
            set_state(SC_CAPTURE_CAPTURING, "", name);
            while (!stop && sc::asio::running(id)) wait(std::chrono::milliseconds(200));
            sc::asio::remove(id);
            if (!stop) set_state(SC_CAPTURE_LOST, "the ASIO driver stopped, retrying", name);
        }
    }

    void capture() {
        sc::asio::Where where;
        if (!loopback && sc::asio::parse(device, where)) {
            asio_capture(where);
            return;
        }
        const HRESULT com = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
        if (apps) {
            apps_loop();
        } else if (others) {
            while (!stop) {
                quick_retry = false;
                if (!others_session()) wait(quick_retry ? HANDOVER_RETRY : RETRY);
            }
        } else {
            ComPtr<IMMDeviceEnumerator> devices;
            if (FAILED(CoCreateInstance(__uuidof(MMDeviceEnumerator), nullptr, CLSCTX_ALL,
                                        __uuidof(IMMDeviceEnumerator),
                                        reinterpret_cast<void **>(devices.GetAddressOf())))) {
                set_state(SC_CAPTURE_FAILED, "Windows sound isn't running");
            } else {
                while (!stop) {
                    if (!session(devices.Get())) wait(RETRY);
                }
            }
        }
        if (SUCCEEDED(com)) CoUninitialize();
    }
#elif defined(__linux__)
    // Linux: PulseAudio's simple API (libpulse-simple, loaded at run time; PipeWire serves it too through
    // pipewire-pulse). The device is a source's name as sources/pulse.py finds it ("" = the default microphone,
    // or the default output's sound with loopback). Python read these through a parec or pw-record process and a
    // reader thread of its own per device.
    struct PaSpec {
        int format;  // PA_SAMPLE_FLOAT32LE = 5
        uint32_t rate;
        uint8_t channels;
    };
    struct PaAttr {
        uint32_t maxlength, tlength, prebuf, minreq, fragsize;
    };
    struct Pulse {
        using New = void *(*)(const char *, const char *, int, const char *, const char *, const PaSpec *,
                              const void *, const PaAttr *, int *);
        using Read = int (*)(void *, void *, size_t, int *);
        using Free = void (*)(void *);
        using Text = const char *(*)(int);
        New open = nullptr;
        Read read = nullptr;
        Free free = nullptr;
        Text text = nullptr;
    };
    static const Pulse &pulse() {
        static const Pulse loaded = [] {
            Pulse p;
            void *lib = dlopen("libpulse-simple.so.0", RTLD_NOW | RTLD_LOCAL);
            void *core = lib ? dlopen("libpulse.so.0", RTLD_NOW | RTLD_LOCAL) : nullptr;  // pa_strerror is here
            if (!lib || !core) return p;
            p.open = reinterpret_cast<Pulse::New>(dlsym(lib, "pa_simple_new"));
            p.read = reinterpret_cast<Pulse::Read>(dlsym(lib, "pa_simple_read"));
            p.free = reinterpret_cast<Pulse::Free>(dlsym(lib, "pa_simple_free"));
            p.text = reinterpret_cast<Pulse::Text>(dlsym(core, "pa_strerror"));
            return p;
        }();
        return loaded;
    }

    // Desktop sound reopened after the server went away can land on a stand-in (the "Dummy Output" PipeWire offers
    // while the real output isn't back yet): open, but silent for good (L1-Ubuntu, 2026-12-09: 1 of 15 restarts gave
    // no sound for 18 s+ while capturing). A reopened desktop sound that gives nothing but zeros this long is opened
    // again, at most this many times per loss (a desktop that really is silent costs just that).
    static constexpr int PULSE_SILENT_REOPEN_S = 4;
    static constexpr int PULSE_SILENT_REOPENS = 2;
    int pulse_retries_left = 0;  // set after a loss: reopens left for a stand-in

    // One session on the device, until it fails or stop. False when it couldn't start.
    bool pulse_session() {
        const Pulse &pa = pulse();
        if (!pa.open || !pa.read || !pa.free) {
            set_state(SC_CAPTURE_FAILED, "PulseAudio's library (libpulse-simple) isn't on this system");
            return false;
        }
        const std::string wanted = narrow(device);
        const std::string source = !wanted.empty() ? wanted : loopback ? "@DEFAULT_MONITOR@" : "";
        const std::wstring name = device.empty() ? (loopback ? L"the default output" : L"the default microphone")
                                                 : device;
        const PaSpec spec{5, static_cast<uint32_t>(RATE), 2};
        constexpr uint32_t BLOCK = RATE / 50;  // 20 ms a read
        const PaAttr attr{static_cast<uint32_t>(-1), static_cast<uint32_t>(-1), static_cast<uint32_t>(-1),
                          static_cast<uint32_t>(-1), BLOCK * 8};
        int error = 0;
        void *stream = pa.open(nullptr, "SprigCast", 2 /* PA_STREAM_RECORD */, source.empty() ? nullptr : source.c_str(),
                               loopback ? "desktop sound" : "microphone", &spec, nullptr, &attr, &error);
        if (!stream) {
            const std::string why = pa.text ? pa.text(error) : std::to_string(error);
            // "No such entity": unplugged or renamed (Python's list may know it by another name)
            set_state(error == 5 ? SC_CAPTURE_NOT_FOUND : SC_CAPTURE_FAILED,
                      narrow(name) + " didn't open (" + why + ")", name);
            return false;
        }
        set_state(SC_CAPTURE_CAPTURING, "", name);
        drift.reset();
        converter.ratio = 1.0;
        drift_name = narrow(name);
        {
            std::lock_guard<std::mutex> hold(lock);
            stats.channels = 2;
            stats.rate = RATE;
        }
        std::vector<float> block(static_cast<size_t>(BLOCK) * 2);
        bool going = true;
        const bool check_stand_in = loopback && pulse_retries_left > 0;
        int zero_blocks = 0;  // in a row, from the start
        bool heard = false;
        while (!stop) {
            if (pa.read(stream, block.data(), block.size() * sizeof(float), &error) < 0) {
                set_state(SC_CAPTURE_LOST, narrow(name) + " went away (" +
                                               (pa.text ? std::string(pa.text(error)) : std::to_string(error)) +
                                               "), retrying", name);
                pulse_retries_left = PULSE_SILENT_REOPENS;
                going = false;
                break;
            }
            for (float &v : block)  // anything that isn't sound is silence (a restarting server, row 1316)
                if (!std::isfinite(v) || v > 8.0f || v < -8.0f) v = 0.0f;
            push(block.data(), BLOCK, 2, RATE);
            if (check_stand_in && !heard) {
                heard = std::any_of(block.begin(), block.end(), [](float v) { return v != 0.0f; });
                if (heard) {
                    pulse_retries_left = 0;
                } else if (++zero_blocks >= PULSE_SILENT_REOPEN_S * 50) {
                    --pulse_retries_left;
                    sc::log_line(SC_LOG_INFO, "sound capture: " + narrow(name) + " gave only silence for " +
                                                  std::to_string(PULSE_SILENT_REOPEN_S) +
                                                  " s after coming back; opening it again (it may have opened a "
                                                  "stand-in output)");
                    break;  // going stays true: opened again at once
                }
            }
        }
        pa.free(stream);
        return going;
    }

    void capture() {
        if (others && is_helper()) {  // a stand-in helper, for the checks
            helper_capture();
            return;
        }
        if (others || apps) {
            set_state(SC_CAPTURE_FAILED, "leaving SprigCast out or one app's sound works on Windows only");
            return;
        }
        while (!stop) {
            if (!pulse_session()) wait(RETRY);
        }
    }
#elif defined(__APPLE__)
    // A Mac: a microphone through Core Audio's AudioQueue (Python read it through FFmpeg's AVFoundation input in
    // PyAV: ~9% of a core on a 2018 MacBook Pro, 2026-12-06). The device by its name as AVFoundation lists it ("" =
    // the default input). The desktop sound without SprigCast is the helper's (helper_session above).
    static std::string cf_text(CFStringRef text) {
        if (!text) return {};
        char out[512] = {};
        CFStringGetCString(text, out, sizeof out, kCFStringEncodingUTF8);
        return out;
    }

    // The input device's UID for a name, "" when no input has that name.
    static std::string mac_input_uid(const std::string &wanted) {
        AudioObjectPropertyAddress where{kAudioHardwarePropertyDevices, kAudioObjectPropertyScopeGlobal,
                                         kAudioObjectPropertyElementMain};
        UInt32 bytes = 0;
        if (AudioObjectGetPropertyDataSize(kAudioObjectSystemObject, &where, 0, nullptr, &bytes) != noErr) return {};
        std::vector<AudioObjectID> ids(bytes / sizeof(AudioObjectID));
        if (ids.empty() ||
            AudioObjectGetPropertyData(kAudioObjectSystemObject, &where, 0, nullptr, &bytes, ids.data()) != noErr)
            return {};
        for (AudioObjectID id : ids) {
            AudioObjectPropertyAddress inputs{kAudioDevicePropertyStreams, kAudioObjectPropertyScopeInput,
                                              kAudioObjectPropertyElementMain};
            UInt32 size = 0;
            if (AudioObjectGetPropertyDataSize(id, &inputs, 0, nullptr, &size) != noErr || size == 0) continue;
            CFStringRef text = nullptr;
            UInt32 n = sizeof text;
            AudioObjectPropertyAddress named{kAudioObjectPropertyName, kAudioObjectPropertyScopeGlobal,
                                             kAudioObjectPropertyElementMain};
            if (AudioObjectGetPropertyData(id, &named, 0, nullptr, &n, &text) != noErr) continue;
            const std::string got = cf_text(text);
            if (text) CFRelease(text);
            if (got != wanted) continue;
            CFStringRef uid = nullptr;
            n = sizeof uid;
            AudioObjectPropertyAddress uids{kAudioDevicePropertyDeviceUID, kAudioObjectPropertyScopeGlobal,
                                            kAudioObjectPropertyElementMain};
            if (AudioObjectGetPropertyData(id, &uids, 0, nullptr, &n, &uid) != noErr) continue;
            const std::string out = cf_text(uid);
            if (uid) CFRelease(uid);
            return out;
        }
        return {};
    }

    static void on_input(void *self, AudioQueueRef queue, AudioQueueBufferRef buffer, const AudioTimeStamp *,
                         UInt32 packets, const AudioStreamPacketDescription *) {
        auto *c = static_cast<sc_capture *>(self);
        if (packets && !c->stop) c->push(static_cast<const float *>(buffer->mAudioData), packets, 2, RATE);
        if (!c->stop) AudioQueueEnqueueBuffer(queue, buffer, 0, nullptr);
    }

    bool mac_session() {
        const std::wstring name = device.empty() ? L"the default microphone" : device;
        AudioStreamBasicDescription fmt{};
        fmt.mSampleRate = RATE;
        fmt.mFormatID = kAudioFormatLinearPCM;
        fmt.mFormatFlags = kAudioFormatFlagIsFloat | kAudioFormatFlagIsPacked;
        fmt.mFramesPerPacket = 1;
        fmt.mChannelsPerFrame = 2;
        fmt.mBitsPerChannel = 32;
        fmt.mBytesPerFrame = fmt.mBytesPerPacket = 8;
        std::string uid;
        if (!device.empty()) {
            uid = mac_input_uid(narrow(device));
            if (uid.empty()) {
                set_state(SC_CAPTURE_NOT_FOUND, narrow(name) + " isn't plugged in, retrying", name);
                return false;
            }
        }
        drift.reset();
        converter.ratio = 1.0;
        drift_name = narrow(name);
        AudioQueueRef queue = nullptr;
        OSStatus st = AudioQueueNewInput(&fmt, on_input, this, nullptr, kCFRunLoopCommonModes, 0, &queue);
        if (st == noErr && !uid.empty()) {
            CFStringRef id = CFStringCreateWithCString(nullptr, uid.c_str(), kCFStringEncodingUTF8);
            st = AudioQueueSetProperty(queue, kAudioQueueProperty_CurrentDevice, &id, sizeof id);
            CFRelease(id);
        }
        constexpr UInt32 BLOCK = RATE / 50;  // 20 ms a buffer, three of them
        for (int i = 0; st == noErr && i < 3; ++i) {
            AudioQueueBufferRef buffer = nullptr;
            st = AudioQueueAllocateBuffer(queue, BLOCK * 8, &buffer);
            if (st == noErr) st = AudioQueueEnqueueBuffer(queue, buffer, 0, nullptr);
        }
        if (st == noErr) st = AudioQueueStart(queue, nullptr);
        if (st != noErr) {
            if (queue) AudioQueueDispose(queue, true);
            set_state(SC_CAPTURE_FAILED, narrow(name) + " didn't open (" + std::to_string(st) + ")", name);
            return false;
        }
        set_state(SC_CAPTURE_CAPTURING, "", name);
        {
            std::lock_guard<std::mutex> hold(lock);
            stats.channels = 2;
            stats.rate = RATE;
        }
        bool going = true;
        while (!stop) {
            wait(std::chrono::milliseconds(250));
            UInt32 running = 0, size = sizeof running;
            if (AudioQueueGetProperty(queue, kAudioQueueProperty_IsRunning, &running, &size) == noErr && !running) {
                set_state(SC_CAPTURE_LOST, narrow(name) + " went away, retrying", name);
                going = false;
                break;
            }
        }
        AudioQueueStop(queue, true);  // waits for the callbacks: none after this
        AudioQueueDispose(queue, true);
        return going;
    }

    void capture() {
        if (others && is_helper()) {
            helper_capture();
            return;
        }
        if (loopback || others || apps) {
            set_state(SC_CAPTURE_FAILED, "a Mac's desktop and app sound are read by SprigCast's Mac sound reader");
            return;
        }
        while (!stop) {
            if (!mac_session()) wait(RETRY);
        }
    }
#else
    void capture() { set_state(SC_CAPTURE_FAILED, "sound capture needs Windows, a Mac or Linux"); }
#endif

    void run() {
        sc::name_thread(L"sprigcast-sound-capture");
        sc::sound_thread_priority();
        try {
            if (device == TEST_TONE)
                tone();
            else
                capture();
        } catch (...) {  // crash gate: this capture stops, the app and the mix go on
            set_state(SC_CAPTURE_FAILED, "the capture thread faulted");
        }
    }
};

extern "C" {

SC_API int sc_capture_open(sc_mixer *mixer, int source, const wchar_t *device, int loopback, sc_capture **out) {
    return sc::guarded("sc_capture_open", [&]() -> int {
        if (!mixer || !out) return sc::fail(SC_ERR_ARGUMENT, "sc_capture_open: no mixer");
        *out = nullptr;
        auto c = std::make_unique<sc_capture>();
        c->mixer = mixer;
        c->source = source;
        c->device = device ? device : L"";
        c->loopback = loopback != 0;
        c->others = loopback == 2;
        c->apps = loopback == 3;
        c->stats.state = SC_CAPTURE_STARTING;
        c->thread = std::thread([p = c.get()] { p->run(); });
        *out = c.release();
        return SC_OK;
    });
}

SC_API int sc_audio_windows_ducking(int opt_out) {
    no_windows_ducking.store(opt_out ? 1 : 0);  // captures opened from now on (and reopened ones) follow it
    return SC_OK;
}

SC_API int sc_capture_set_apps(sc_capture *capture, const uint32_t *pids, int count) {
    return sc::guarded("sc_capture_set_apps", [&]() -> int {
        if (!capture || count < 0 || (count && !pids))
            return sc::fail(SC_ERR_ARGUMENT, "sc_capture_set_apps: nothing given");
        std::lock_guard<std::mutex> hold(capture->apps_lock);
        capture->apps_wanted.assign(pids, pids + count);
        capture->apps_changed = true;
        return SC_OK;
    });
}

// ASIO (asio_host.h): writes text into out (cut at size, always ended), returns the length it needed.
static int copy_text(const std::wstring &text, wchar_t *out, int size) {
    if (out && size > 0) {
        const size_t n = std::min(text.size(), static_cast<size_t>(size - 1));
        std::wmemcpy(out, text.c_str(), n);
        out[n] = 0;
    }
    return static_cast<int>(text.size());
}

SC_API int sc_asio_drivers(wchar_t *out, int size) {
    return sc::guarded("sc_asio_drivers", [&]() -> int {
        std::wstring text;
        for (const std::wstring &name : sc::asio::drivers()) text += name + L"\n";
        return copy_text(text, out, size);
    });
}

SC_API int sc_asio_channels(const wchar_t *driver, wchar_t *out, int size) {
    return sc::guarded("sc_asio_channels", [&]() -> int {
        if (!driver) return sc::fail(SC_ERR_ARGUMENT, "sc_asio_channels: no driver");
        std::string error;
        const std::wstring text = sc::asio::channels(driver, &error);
        if (text.empty()) return sc::fail(SC_ERR_DEVICE, error.empty() ? "no channels" : error);
        return copy_text(text, out, size);
    });
}

SC_API int sc_capture_direct(sc_capture *capture, sc_playback *playback, float gain) {
    return sc::guarded("sc_capture_direct", [&]() -> int {
        if (!capture) return sc::fail(SC_ERR_ARGUMENT, "sc_capture_direct: no capture");
        std::lock_guard<std::mutex> hold(capture->direct_lock);
        capture->direct = playback;
        capture->direct_gain = gain;
        capture->has_direct = playback != nullptr;
        return SC_OK;
    });
}

SC_API int sc_capture_stats_get(sc_capture *capture, sc_capture_stats *out) {
    return sc::guarded("sc_capture_stats_get", [&]() -> int {
        if (!capture || !out) return sc::fail(SC_ERR_ARGUMENT, "sc_capture_stats_get: nothing given");
        std::lock_guard<std::mutex> hold(capture->lock);
        *out = capture->stats;
        return SC_OK;
    });
}

SC_API int sc_capture_pause(sc_capture *capture, double *seconds, double *late_s, double *lost_s) {
    if (!capture || !seconds || !late_s || !lost_s) return 0;
    std::lock_guard<std::mutex> hold(capture->lock);
    *seconds = capture->paused.seconds;
    *late_s = capture->paused.late_s;
    *lost_s = capture->paused.lost_s;
    return static_cast<int>(capture->paused.count);
}

SC_API void sc_capture_close(sc_capture *capture) {
    if (!capture) return;
    sc::guarded("sc_capture_close", [&]() -> int {
        capture->stop = true;
        if (capture->thread.joinable()) capture->thread.join();
        delete capture;
        return SC_OK;
    });
}

}  // extern "C"
