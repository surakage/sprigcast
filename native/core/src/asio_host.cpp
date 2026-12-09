// ASIO host (asio_host.h): an audio interface's own driver, opened by COM as Steinberg's ASIO SDK describes, on a
// thread of its own. Windows only, and only when built with SPRIGCAST_ASIO (CMakeLists.txt); elsewhere every call
// says ASIO isn't here. ASIO is a trademark of Steinberg Media Technologies GmbH.
//
// One driver at a time (ASIO's rule: its callbacks carry no pointer, so one set per app). Every input and the
// outputs' buffers are made when it opens, so a second user (a vocal mic on In 2 beside a guitar on In 1, or the
// monitor on Out 1+2) joins without the driver starting again. The driver's own sample rate is kept (other apps
// and the interface's panel set it); capture.cpp evens inputs out to 48 kHz and playback.cpp is asked for the
// driver's rate. A reset request from the driver (its panel changed the buffer size or rate) opens it again.
#include "asio_host.h"

#include "base.h"

#include <algorithm>
#include <cwchar>

#if defined(_WIN32) && defined(SC_HAS_ASIO)
#include <windows.h>
#include <objbase.h>

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <thread>

#include "iasiodrv.h"
#endif

namespace sc::asio {

static int number_or(const std::wstring &text, int fallback) {
    if (text.empty()) return fallback;
    wchar_t *end = nullptr;
    const long value = std::wcstol(text.c_str(), &end, 10);
    return (end && *end == 0) ? static_cast<int>(value) : fallback;
}

bool parse(const std::wstring &device, Where &out) {
    const std::wstring prefix = PREFIX;
    if (device.compare(0, prefix.size(), prefix) != 0) return false;
    std::vector<std::wstring> parts;
    size_t at = prefix.size();
    while (true) {
        const size_t tab = device.find(L'\t', at);
        parts.push_back(device.substr(at, tab == std::wstring::npos ? std::wstring::npos : tab - at));
        if (tab == std::wstring::npos) break;
        at = tab + 1;
    }
    if (parts.empty() || parts[0].empty()) return false;
    out.driver = parts[0];
    out.first = parts.size() > 1 ? std::max(0, number_or(parts[1], 0)) : 0;
    out.count = parts.size() > 2 ? std::clamp(number_or(parts[2], 2), 1, 2) : 2;
    return true;
}

#if defined(_WIN32) && defined(SC_HAS_ASIO)

static std::string narrow(const std::wstring &text) {
    std::string out;
    for (wchar_t c : text) out += (c > 0 && c < 128) ? static_cast<char>(c) : '?';
    return out;
}

namespace {

constexpr int MAX_CHANNELS = 64;  // inputs or outputs made per driver (interfaces with more: the first 64)
constexpr const wchar_t *ASIO_KEY = L"SOFTWARE\\ASIO";

bool find_clsid(const std::wstring &driver, CLSID *clsid) {
    HKEY key = nullptr;
    const std::wstring path = std::wstring(ASIO_KEY) + L"\\" + driver;
    if (RegOpenKeyExW(HKEY_LOCAL_MACHINE, path.c_str(), 0, KEY_READ, &key) != ERROR_SUCCESS) return false;
    wchar_t text[128] = {};
    DWORD size = sizeof(text) - sizeof(wchar_t), type = 0;
    const bool got = RegQueryValueExW(key, L"CLSID", nullptr, &type, reinterpret_cast<BYTE *>(text), &size) ==
                         ERROR_SUCCESS && type == REG_SZ;
    RegCloseKey(key);
    return got && CLSIDFromString(text, clsid) == S_OK;
}

// One sample of a channel's buffer as float, and back. Big-endian kinds (never on Windows) read as silence.
float read_sample(const uint8_t *buffer, ASIOSampleType type, long i) {
    switch (type) {
        case ASIOSTInt16LSB: return reinterpret_cast<const int16_t *>(buffer)[i] / 32768.0f;
        case ASIOSTInt24LSB: {
            const uint8_t *p = buffer + 3 * i;
            int32_t v = (p[0] << 8) | (p[1] << 16) | (p[2] << 24);
            return static_cast<float>(v) / 2147483648.0f;
        }
        case ASIOSTInt32LSB: return static_cast<float>(reinterpret_cast<const int32_t *>(buffer)[i]) / 2147483648.0f;
        case ASIOSTFloat32LSB: return reinterpret_cast<const float *>(buffer)[i];
        case ASIOSTFloat64LSB: return static_cast<float>(reinterpret_cast<const double *>(buffer)[i]);
        case ASIOSTInt32LSB16: return static_cast<float>(reinterpret_cast<const int32_t *>(buffer)[i]) / 32768.0f;
        case ASIOSTInt32LSB18: return static_cast<float>(reinterpret_cast<const int32_t *>(buffer)[i]) / 131072.0f;
        case ASIOSTInt32LSB20: return static_cast<float>(reinterpret_cast<const int32_t *>(buffer)[i]) / 524288.0f;
        case ASIOSTInt32LSB24: return static_cast<float>(reinterpret_cast<const int32_t *>(buffer)[i]) / 8388608.0f;
        default: return 0.0f;
    }
}

void write_sample(uint8_t *buffer, ASIOSampleType type, long i, float value) {
    const double v = std::clamp(static_cast<double>(value), -1.0, 1.0);
    auto as_int = [&](double scale) { return static_cast<int32_t>(std::lround(std::clamp(v * scale, -scale, scale - 1))); };
    switch (type) {
        case ASIOSTInt16LSB: reinterpret_cast<int16_t *>(buffer)[i] = static_cast<int16_t>(as_int(32768.0)); break;
        case ASIOSTInt24LSB: {
            const int32_t s = as_int(8388608.0);
            uint8_t *p = buffer + 3 * i;
            p[0] = static_cast<uint8_t>(s), p[1] = static_cast<uint8_t>(s >> 8), p[2] = static_cast<uint8_t>(s >> 16);
            break;
        }
        case ASIOSTInt32LSB: reinterpret_cast<int32_t *>(buffer)[i] = as_int(2147483648.0); break;
        case ASIOSTFloat32LSB: reinterpret_cast<float *>(buffer)[i] = static_cast<float>(v); break;
        case ASIOSTFloat64LSB: reinterpret_cast<double *>(buffer)[i] = v; break;
        case ASIOSTInt32LSB16: reinterpret_cast<int32_t *>(buffer)[i] = as_int(32768.0); break;
        case ASIOSTInt32LSB18: reinterpret_cast<int32_t *>(buffer)[i] = as_int(131072.0); break;
        case ASIOSTInt32LSB20: reinterpret_cast<int32_t *>(buffer)[i] = as_int(524288.0); break;
        case ASIOSTInt32LSB24: reinterpret_cast<int32_t *>(buffer)[i] = as_int(8388608.0); break;
        default: break;
    }
}

bool known_type(ASIOSampleType type) {
    return type == ASIOSTInt16LSB || type == ASIOSTInt24LSB || type == ASIOSTInt32LSB || type == ASIOSTFloat32LSB ||
           type == ASIOSTFloat64LSB || (type >= ASIOSTInt32LSB16 && type <= ASIOSTInt32LSB24);
}

struct User {
    int id = 0;
    bool input = true;
    int first = 0, count = 2;
    Input in;
    Output out;
};

// A loaded driver, on its own thread (COM single-threaded, as drivers expect, with a hidden window for init).
struct Driver {
    std::wstring name;
    IASIO *drv = nullptr;
    HWND window = nullptr;
    long inputs = 0, outputs = 0, block = 0;
    int rate = 48000;
    bool output_ready = false;
    std::vector<ASIOBufferInfo> buffers;  // inputs first, then outputs
    std::vector<ASIOSampleType> types;
    std::vector<std::string> names;       // "in\t..." / "out\t..."
    ASIOCallbacks callbacks{};
    std::mutex users_lock;                // held briefly by the driver's buffer callback
    std::vector<User> users;
    std::vector<float> scratch, out_mix;
    std::atomic<bool> stop{false}, reset{false}, alive{true};
    std::thread thread;
    std::mutex start_lock;
    std::condition_variable started;
    bool start_done = false;
    std::string start_error;
    HANDLE wake = nullptr;
    unsigned unknown_said = 0;

    bool load(std::string *error) {
        CLSID clsid{};
        if (!find_clsid(name, &clsid)) return *error = "no ASIO driver named " + narrow(name) + " is installed", false;
        // ASIO's quirk: the driver's class id is asked for as its interface too.
        if (FAILED(CoCreateInstance(clsid, nullptr, CLSCTX_INPROC_SERVER, clsid, reinterpret_cast<void **>(&drv))) ||
            !drv)
            return *error = "the ASIO driver " + narrow(name) + " couldn't be loaded", false;
        if (!drv->init(window)) {
            char said[128] = {};
            drv->getErrorMessage(said);
            *error = "the ASIO driver " + narrow(name) + " didn't start" + (said[0] ? std::string(": ") + said : "") +
                     " (another app may be using it)";
            drv->Release();
            drv = nullptr;
            return false;
        }
        return true;
    }

    void unload() {
        if (!drv) return;
        drv->stop();
        if (!buffers.empty()) drv->disposeBuffers();
        drv->Release();
        drv = nullptr;
        buffers.clear();
    }

    bool open(std::string *error) {
        if (!load(error)) return false;
        long min_size = 0, max_size = 0, preferred = 0, granularity = 0;
        ASIOSampleRate now = 0;
        if (drv->getChannels(&inputs, &outputs) != ASE_OK ||
            drv->getBufferSize(&min_size, &max_size, &preferred, &granularity) != ASE_OK || preferred <= 0 ||
            drv->getSampleRate(&now) != ASE_OK || now < 8000) {
            *error = "the ASIO driver " + narrow(name) + " didn't say its channels, buffer size or rate";
            unload();
            return false;
        }
        inputs = std::min<long>(inputs, MAX_CHANNELS);
        outputs = std::min<long>(outputs, MAX_CHANNELS);
        block = preferred;
        rate = static_cast<int>(std::lround(now));
        buffers.assign(static_cast<size_t>(inputs + outputs), ASIOBufferInfo{});
        types.assign(buffers.size(), ASIOSTInt32LSB);
        names.clear();
        for (long i = 0; i < inputs + outputs; ++i) {
            const bool is_in = i < inputs;
            buffers[i].isInput = is_in ? ASIOTrue : ASIOFalse;
            buffers[i].channelNum = is_in ? i : i - inputs;
            ASIOChannelInfo info{};
            info.channel = buffers[i].channelNum;
            info.isInput = buffers[i].isInput;
            if (drv->getChannelInfo(&info) == ASE_OK) types[i] = info.type;
            info.name[sizeof(info.name) - 1] = 0;
            names.push_back(std::string(is_in ? "in\t" : "out\t") +
                            (info.name[0] ? info.name : (is_in ? "In " : "Out ") + std::to_string(info.channel + 1)));
        }
        if (drv->createBuffers(buffers.data(), static_cast<long>(buffers.size()), block, &callbacks) != ASE_OK) {
            *error = "the ASIO driver " + narrow(name) + " couldn't make its buffers";
            buffers.clear();
            unload();
            return false;
        }
        output_ready = drv->outputReady() == ASE_OK;
        scratch.assign(static_cast<size_t>(block) * 2, 0.0f);
        out_mix.assign(static_cast<size_t>(block) * 2, 0.0f);
        if (drv->start() != ASE_OK) {
            *error = "the ASIO driver " + narrow(name) + " wouldn't start";
            unload();
            return false;
        }
        char text[300];
        std::snprintf(text, sizeof text, "sound: ASIO %s open, %ld in / %ld out, %ld frames (%.1f ms) at %d Hz",
                      narrow(name).c_str(), inputs, outputs, block, 1000.0 * block / rate, rate);
        log_line(SC_LOG_INFO, text);
        return true;
    }

    // Every buffer (the driver's thread, a few ms apart): inputs handed out, outputs filled.
    void process(long index) {
        std::unique_lock<std::mutex> hold(users_lock, std::try_to_lock);
        const size_t n = static_cast<size_t>(block);
        for (long o = 0; o < outputs; ++o) {  // silence unless someone plays there
            auto *buf = static_cast<uint8_t *>(buffers[inputs + o].buffers[index]);
            for (size_t i = 0; i < n; ++i) write_sample(buf, types[inputs + o], static_cast<long>(i), 0.0f);
        }
        if (hold.owns_lock()) {
            for (User &u : users) {
                if (u.input) {
                    if (u.first + u.count > inputs) continue;
                    for (int c = 0; c < u.count; ++c) {
                        const size_t ch = static_cast<size_t>(u.first + c);
                        const auto *buf = static_cast<const uint8_t *>(buffers[ch].buffers[index]);
                        for (size_t i = 0; i < n; ++i)
                            scratch[i * u.count + c] = read_sample(buf, types[ch], static_cast<long>(i));
                    }
                    u.in(scratch.data(), n, u.count, rate);
                } else {
                    if (u.first + 2 > outputs) continue;
                    std::fill(out_mix.begin(), out_mix.end(), 0.0f);
                    u.out(out_mix.data(), n, rate);
                    for (int c = 0; c < 2; ++c) {
                        const size_t ch = static_cast<size_t>(inputs + u.first + c);
                        auto *buf = static_cast<uint8_t *>(buffers[ch].buffers[index]);
                        for (size_t i = 0; i < n; ++i) write_sample(buf, types[ch], static_cast<long>(i), out_mix[i * 2 + c]);
                    }
                }
            }
        }
        if (output_ready) drv->outputReady();
    }

    void run();
};

std::mutex g_lock;            // guards g_driver and user ids
Driver *g_driver = nullptr;   // the open driver (its callbacks find it here)
std::atomic<Driver *> g_live{nullptr};
int g_next_id = 1;

void on_buffer(long index, ASIOBool) {
    if (Driver *d = g_live.load()) d->process(index);
}
ASIOTime *on_buffer_time(ASIOTime *, long index, ASIOBool direct) {
    on_buffer(index, direct);
    return nullptr;
}
void on_rate(ASIOSampleRate rate) {
    if (Driver *d = g_live.load()) {
        d->reset = true;  // opened again at the new rate (capture.cpp evens it out; playback asks for it)
        if (d->wake) SetEvent(d->wake);
        (void)rate;
    }
}
long on_message(long selector, long value, void *, double *) {
    Driver *d = g_live.load();
    switch (selector) {
        case kAsioSelectorSupported:
            return (value == kAsioEngineVersion || value == kAsioResetRequest || value == kAsioResyncRequest ||
                    value == kAsioLatenciesChanged || value == kAsioSupportsTimeInfo) ? 1 : 0;
        case kAsioEngineVersion: return 2;
        case kAsioResetRequest:
            if (d) {
                d->reset = true;
                if (d->wake) SetEvent(d->wake);
            }
            return 1;
        case kAsioResyncRequest: return 1;
        case kAsioLatenciesChanged: return 1;
        case kAsioSupportsTimeInfo: return 0;  // the plain buffer switch is enough
        default: return 0;
    }
}

void Driver::run() {
    name_thread(L"sprigcast-asio");
    sound_thread_priority();
    CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
    window = CreateWindowExW(0, L"STATIC", L"SprigCast ASIO", 0, 0, 0, 0, 0, HWND_MESSAGE, nullptr, nullptr, nullptr);
    callbacks.bufferSwitch = on_buffer;
    callbacks.sampleRateDidChange = on_rate;
    callbacks.asioMessage = on_message;
    callbacks.bufferSwitchTimeInfo = on_buffer_time;
    g_live = this;
    std::string error;
    const bool ok = open(&error);
    {
        std::lock_guard<std::mutex> hold(start_lock);
        start_done = true;
        start_error = ok ? "" : error;
    }
    started.notify_all();
    if (!ok) alive = false;
    while (ok && !stop) {
        MsgWaitForMultipleObjects(1, &wake, FALSE, 100, QS_ALLINPUT);
        MSG msg;
        while (PeekMessageW(&msg, nullptr, 0, 0, PM_REMOVE)) {
            TranslateMessage(&msg);
            DispatchMessageW(&msg);
        }
        if (reset.exchange(false) && !stop) {
            log_line(SC_LOG_INFO, "sound: the ASIO driver " + narrow(name) + " asked to start again (its settings "
                                  "changed); opening it again");
            unload();
            if (!open(&error)) {
                log_line(SC_LOG_WARNING, "sound: " + error);
                alive = false;
                break;
            }
        }
    }
    unload();
    g_live = nullptr;
    if (window) DestroyWindow(window);
    CoUninitialize();
}

// The driver named, open (opening it on its own thread when nothing uses ASIO yet). Under g_lock.
Driver *open_locked(const std::wstring &name, std::string *error) {
    if (g_driver && (g_driver->name != name || !g_driver->alive)) {
        if (!g_driver->alive || g_driver->users.empty()) {  // a dead or unused one is let go
            g_driver->stop = true;
            SetEvent(g_driver->wake);
            g_driver->thread.join();
            CloseHandle(g_driver->wake);
            delete g_driver;
            g_driver = nullptr;
        } else {
            *error = "ASIO runs one interface at a time, and " + narrow(g_driver->name) + " is in use";
            return nullptr;
        }
    }
    if (g_driver) return g_driver;
    auto *d = new Driver();
    d->name = name;
    d->wake = CreateEventW(nullptr, FALSE, FALSE, nullptr);
    d->thread = std::thread([d] { d->run(); });
    std::unique_lock<std::mutex> hold(d->start_lock);
    d->started.wait(hold, [d] { return d->start_done; });
    if (!d->start_error.empty()) {
        *error = d->start_error;
        hold.unlock();
        d->thread.join();
        CloseHandle(d->wake);
        delete d;
        return nullptr;
    }
    g_driver = d;
    return d;
}

int add(const Where &where, bool input, Input in, Output out, std::string *error) {
    std::lock_guard<std::mutex> hold(g_lock);
    Driver *d = open_locked(where.driver, error);
    if (!d) return -1;
    const long have = input ? d->inputs : d->outputs;
    const int count = input ? where.count : 2;
    if (where.first < 0 || where.first + count > have) {
        *error = "the ASIO driver " + narrow(where.driver) + " has " + std::to_string(have) +
                 (input ? " inputs" : " outputs") + ", not " + std::to_string(where.first + count);
        return -1;
    }
    for (int c = 0; c < count; ++c) {
        const size_t ch = static_cast<size_t>((input ? 0 : d->inputs) + where.first + c);
        if (!known_type(d->types[ch])) {
            *error = "the ASIO driver " + narrow(where.driver) + " uses a sample format SprigCast can't read (" +
                     std::to_string(d->types[ch]) + ")";
            return -1;
        }
    }
    User u;
    u.id = g_next_id++;
    u.input = input;
    u.first = where.first;
    u.count = count;
    u.in = std::move(in);
    u.out = std::move(out);
    std::lock_guard<std::mutex> users(d->users_lock);
    d->users.push_back(std::move(u));
    return d->users.back().id;
}

}  // namespace

int add_input(const Where &where, Input fn, std::string *error) { return add(where, true, std::move(fn), {}, error); }
int add_output(const Where &where, Output fn, std::string *error) { return add(where, false, {}, std::move(fn), error); }

void remove(int id) {
    std::lock_guard<std::mutex> hold(g_lock);
    Driver *d = g_driver;
    if (!d) return;
    bool empty = false;
    {
        std::lock_guard<std::mutex> users(d->users_lock);
        d->users.erase(std::remove_if(d->users.begin(), d->users.end(), [id](const User &u) { return u.id == id; }),
                       d->users.end());
        empty = d->users.empty();
    }
    if (empty) {  // nothing uses the interface: it's given back to other apps
        d->stop = true;
        SetEvent(d->wake);
        d->thread.join();
        CloseHandle(d->wake);
        delete d;
        g_driver = nullptr;
        log_line(SC_LOG_INFO, "sound: ASIO closed (nothing uses it)");
    }
}

bool running(int id) {
    std::lock_guard<std::mutex> hold(g_lock);
    if (!g_driver || !g_driver->alive) return false;
    std::lock_guard<std::mutex> users(g_driver->users_lock);
    return std::any_of(g_driver->users.begin(), g_driver->users.end(), [id](const User &u) { return u.id == id; });
}

std::vector<std::wstring> drivers() {
    std::vector<std::wstring> out;
    HKEY key = nullptr;
    if (RegOpenKeyExW(HKEY_LOCAL_MACHINE, ASIO_KEY, 0, KEY_READ, &key) != ERROR_SUCCESS) return out;
    for (DWORD i = 0;; ++i) {
        wchar_t name[256] = {};
        DWORD size = 255;
        if (RegEnumKeyExW(key, i, name, &size, nullptr, nullptr, nullptr, nullptr) != ERROR_SUCCESS) break;
        CLSID clsid{};
        if (find_clsid(name, &clsid)) out.emplace_back(name);
    }
    RegCloseKey(key);
    return out;
}

std::wstring channels(const std::wstring &driver, std::string *error) {
    std::lock_guard<std::mutex> hold(g_lock);
    // Opened for a moment when nothing uses it (and closed again), as an app's settings page does.
    const bool was_open = g_driver && g_driver->name == driver && g_driver->alive;
    Driver *d = open_locked(driver, error);
    if (!d) return L"";
    std::wstring out;
    for (const std::string &line : d->names) {
        for (char c : line) out += static_cast<wchar_t>(static_cast<unsigned char>(c));
        out += L'\n';
    }
    if (!was_open) {
        bool unused = false;
        {
            std::lock_guard<std::mutex> users(d->users_lock);
            unused = d->users.empty();
        }
        if (unused) {
            d->stop = true;
            SetEvent(d->wake);
            d->thread.join();
            CloseHandle(d->wake);
            delete d;
            g_driver = nullptr;
        }
    }
    return out;
}

#else  // no ASIO here

int add_input(const Where &, Input, std::string *error) { return *error = "ASIO is Windows only", -1; }
int add_output(const Where &, Output, std::string *error) { return *error = "ASIO is Windows only", -1; }
void remove(int) {}
bool running(int) { return false; }
std::vector<std::wstring> drivers() { return {}; }
std::wstring channels(const std::wstring &, std::string *error) { return *error = "ASIO is Windows only", L""; }

#endif

}  // namespace sc::asio
