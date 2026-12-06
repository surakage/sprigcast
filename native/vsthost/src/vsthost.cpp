// SprigCastVst: one VST3 plugin as a sound filter, in a program of its own (src/sprigcast/core/vst.py).
//
// SprigCast starts one for each VST filter on a sound. The sound comes and goes through shared memory, one block at
// a time: SprigCast writes block N and takes back block N-1 already filtered, so it never waits on the plugin (one
// block, about 21 ms, later). If this program is late, hangs or crashes, SprigCast passes the sound on unfiltered.
//
//   SprigCastVst --shm <shared memory name> [--event <Windows event name>]
//
// Commands, one a line on stdin (tab between the parts):  load <path>, state <saved>, editor, save, quit.
// Answers, one a line on stdout: ready <name> <latency in samples> <1 if it has a window>, state <saved>,
// problem <text>, closed (its window), latency <samples>.
// <saved> is the plugin's own settings, base64: "<component>.<controller>".

#include "public.sdk/source/common/memorystream.h"
#include "public.sdk/source/vst/hosting/hostclasses.h"
#include "public.sdk/source/vst/hosting/module.h"
#include "public.sdk/source/vst/hosting/parameterchanges.h"
#include "public.sdk/source/vst/hosting/plugprovider.h"
#include "public.sdk/source/vst/hosting/processdata.h"
#include "pluginterfaces/base/funknownimpl.h"
#include "pluginterfaces/gui/iplugview.h"
#include "pluginterfaces/vst/ivstaudioprocessor.h"
#include "pluginterfaces/vst/ivstcomponent.h"
#include "pluginterfaces/vst/ivsteditcontroller.h"
#include "pluginterfaces/vst/ivstprocesscontext.h"
#include "pluginterfaces/vst/vstspeaker.h"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <deque>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <utility>
#include <vector>

#if defined(_WIN32)
#include <windows.h>
#else
#include <fcntl.h>
#include <sys/mman.h>
#include <unistd.h>
#endif
#if defined(__APPLE__)
#include "vsthost_mac.h"
#elif !defined(_WIN32)
#include <X11/Xatom.h>
#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <dlfcn.h>
#include <poll.h>

#include <type_traits>
#endif

using namespace Steinberg;
using namespace Steinberg::Vst;

namespace {

constexpr uint32_t MAGIC = 0x53435653;  // "SCVS"
constexpr uint32_t VERSION = 1;
constexpr uint32_t MAX_FRAMES = 4096;
constexpr double RATE = 48000.0;

// The shared memory, as core/vst.py lays it out. A block's slot is its number % 2.
struct Shared {
    uint32_t magic;
    uint32_t version;
    uint64_t in_seq;   // SprigCast: the newest block it wrote
    uint64_t out_seq;  // here: the newest block filtered
    uint32_t in_frames[2];
    uint32_t out_frames[2];
    float in[2][MAX_FRAMES * 2];  // stereo, interleaved
    float out[2][MAX_FRAMES * 2];
};
static_assert(offsetof(Shared, in) == 40, "core/vst.py reads the blocks from byte 40");

std::atomic<uint64_t> &atomic_at(uint64_t &value) { return *reinterpret_cast<std::atomic<uint64_t> *>(&value); }

double now_s() {
    return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

// Lines out ------------------------------------------------------------------------------------------------

std::mutex out_lock;

void say(const std::string &line) {
    std::lock_guard<std::mutex> lock(out_lock);
    const std::string text = line + "\n";
#if defined(_WIN32)
    DWORD written = 0;
    WriteFile(GetStdHandle(STD_OUTPUT_HANDLE), text.data(), static_cast<DWORD>(text.size()), &written, nullptr);
#else
    size_t at = 0;
    while (at < text.size()) {
        const ssize_t n = ::write(1, text.data() + at, text.size() - at);
        if (n <= 0) break;
        at += static_cast<size_t>(n);
    }
#endif
}

std::string clean(std::string text) {  // one line: no tabs or line breaks inside a part
    for (char &c : text)
        if (c == '\t' || c == '\n' || c == '\r') c = ' ';
    return text;
}

void problem(const std::string &text) { say("problem\t" + clean(text)); }

// Base64 ---------------------------------------------------------------------------------------------------

const char *B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

std::string to_b64(const char *data, size_t size) {
    std::string out;
    out.reserve((size + 2) / 3 * 4);
    for (size_t i = 0; i < size; i += 3) {
        uint32_t v = static_cast<uint8_t>(data[i]) << 16;
        if (i + 1 < size) v |= static_cast<uint8_t>(data[i + 1]) << 8;
        if (i + 2 < size) v |= static_cast<uint8_t>(data[i + 2]);
        out += B64[(v >> 18) & 63];
        out += B64[(v >> 12) & 63];
        out += i + 1 < size ? B64[(v >> 6) & 63] : '=';
        out += i + 2 < size ? B64[v & 63] : '=';
    }
    return out;
}

std::string from_b64(const std::string &text) {
    std::string out;
    uint32_t v = 0;
    int bits = 0;
    for (char c : text) {
        const char *at = std::strchr(B64, c);
        if (c == '=' || !at || !c) continue;
        v = (v << 6) | static_cast<uint32_t>(at - B64);
        bits += 6;
        if (bits >= 8) {
            bits -= 8;
            out += static_cast<char>((v >> bits) & 0xFF);
        }
    }
    return out;
}

// The plugin -----------------------------------------------------------------------------------------------

// Knob turns in the plugin's window, handed to its sound side with the next block.
class Handler : public U::Implements<U::Directly<IComponentHandler>> {
public:
    std::mutex lock;
    std::vector<std::pair<ParamID, ParamValue>> pending;
    std::atomic<double> edited{0.0};
    std::atomic<bool> latency_changed{false};

    tresult PLUGIN_API beginEdit(ParamID) override { return kResultOk; }
    tresult PLUGIN_API endEdit(ParamID) override {
        edited = now_s();
        return kResultOk;
    }
    tresult PLUGIN_API performEdit(ParamID id, ParamValue value) override {
        {
            std::lock_guard<std::mutex> hold(lock);
            pending.emplace_back(id, value);
        }
        edited = now_s();
        return kResultOk;
    }
    tresult PLUGIN_API restartComponent(int32 flags) override {
        if (flags & kLatencyChanged) latency_changed = true;
        edited = now_s();
        return kResultOk;
    }
};

struct Plugin {
    VST3::Hosting::Module::Ptr module;
    IPtr<PlugProvider> provider;
    IPtr<IComponent> component;
    IPtr<IEditController> controller;
    IPtr<IAudioProcessor> processor;
    IPtr<Handler> handler;
    HostProcessData data;
    ParameterChanges changes;
    ProcessContext context{};
    std::string name;
    int32 in_channels = 2, out_channels = 2;

    ~Plugin() {
        if (processor) processor->setProcessing(false);
        if (component) component->setActive(false);
        if (controller) controller->setComponentHandler(nullptr);
        data.unprepare();
        processor = nullptr;
        controller = nullptr;
        component = nullptr;
        provider = nullptr;  // releases the plugin
        module = nullptr;    // and then its library
    }

    int32 latency() const { return processor ? static_cast<int32>(processor->getLatencySamples()) : 0; }

    bool has_editor() const {
        if (!controller) return false;
        IPtr<IPlugView> view = owned(controller->createView(ViewType::kEditor));
        return view != nullptr;
    }

    // The audio thread: one block, interleaved stereo in and out.
    void process(const float *in, float *out, uint32_t frames) {
        {
            std::unique_lock<std::mutex> hold(handler->lock, std::try_to_lock);
            if (hold.owns_lock() && !handler->pending.empty()) {
                for (const auto &[id, value] : handler->pending) {
                    int32 index = 0;
                    if (IParamValueQueue *queue = changes.addParameterData(id, index)) queue->addPoint(0, value, index);
                }
                handler->pending.clear();
            }
        }
        AudioBusBuffers &src = data.inputs[0], &dst = data.outputs[0];
        for (int32 ch = 0; ch < src.numChannels; ++ch) {
            float *to = src.channelBuffers32[ch];
            if (src.numChannels == 1) {
                for (uint32_t i = 0; i < frames; ++i) to[i] = 0.5f * (in[2 * i] + in[2 * i + 1]);
            } else {
                const int32 side = std::min<int32>(ch, 1);
                for (uint32_t i = 0; i < frames; ++i) to[i] = in[2 * i + side];
            }
        }
        data.numSamples = static_cast<int32>(frames);
        context.sampleRate = RATE;
        context.state = ProcessContext::kPlaying;
        const bool ok = processor->process(data) == kResultOk;
        context.projectTimeSamples += frames;
        context.continousTimeSamples += frames;
        changes.clearQueue();
        if (!ok || dst.numChannels < 1) {
            std::memcpy(out, in, frames * 2 * sizeof(float));
            return;
        }
        const float *left = dst.channelBuffers32[0];
        const float *right = dst.channelBuffers32[std::min<int32>(1, dst.numChannels - 1)];
        for (uint32_t i = 0; i < frames; ++i) {
            out[2 * i] = left[i];
            out[2 * i + 1] = right[i];
        }
    }

    // The settings the plugin keeps, to save with the filter.
    std::string saved() const {
        MemoryStream comp, ctrl;
        if (component) component->getState(&comp);
        if (controller) controller->getState(&ctrl);
        return to_b64(comp.getData(), static_cast<size_t>(comp.getSize())) + "." +
               to_b64(ctrl.getData(), static_cast<size_t>(ctrl.getSize()));
    }

    void restore(const std::string &text) {
        const size_t dot = text.find('.');
        std::string comp = from_b64(text.substr(0, dot)), ctrl = dot == std::string::npos ? "" : from_b64(text.substr(dot + 1));
        if (!comp.empty()) {
            MemoryStream stream(comp.data(), static_cast<TSize>(comp.size()));
            component->setState(&stream);
            if (controller) {
                MemoryStream again(comp.data(), static_cast<TSize>(comp.size()));
                controller->setComponentState(&again);
            }
        }
        if (!ctrl.empty() && controller) {
            MemoryStream stream(ctrl.data(), static_cast<TSize>(ctrl.size()));
            controller->setState(&stream);
        }
    }
};

std::unique_ptr<Plugin> open_plugin(const std::string &path, std::string &why) {
    auto plugin = std::make_unique<Plugin>();
    plugin->module = VST3::Hosting::Module::create(path, why);
    if (!plugin->module) {
        why = "SprigCast couldn't open this plugin (" + why + ")";
        return nullptr;
    }
    for (auto &info : plugin->module->getFactory().classInfos()) {
        if (info.category() != kVstAudioEffectClass) continue;
        plugin->provider = owned(new PlugProvider(plugin->module->getFactory(), info, true));
        if (!plugin->provider->initialize()) {
            plugin->provider = nullptr;
            continue;
        }
        plugin->name = info.name();
        break;
    }
    if (!plugin->provider) {
        why = "This file has no sound plugin in it";
        return nullptr;
    }
    plugin->component = plugin->provider->getComponentPtr();
    plugin->controller = plugin->provider->getControllerPtr();
    plugin->processor = U::cast<IAudioProcessor>(plugin->component);
    if (!plugin->component || !plugin->processor) {
        why = "This plugin can't change sound";
        return nullptr;
    }
    if (plugin->component->getBusCount(kAudio, kInput) < 1 || plugin->component->getBusCount(kAudio, kOutput) < 1) {
        why = "This plugin makes sound of its own instead of changing a sound (an instrument)";
        return nullptr;
    }
    // Stereo in and out; a plugin that won't take that keeps its own (mono is mixed down and copied back to both).
    SpeakerArrangement stereo = SpeakerArr::kStereo;
    SpeakerArrangement ins[1] = {stereo}, outs[1] = {stereo};
    plugin->processor->setBusArrangements(ins, 1, outs, 1);
    plugin->component->activateBus(kAudio, kInput, 0, true);
    plugin->component->activateBus(kAudio, kOutput, 0, true);
    ProcessSetup setup{kRealtime, kSample32, static_cast<int32>(MAX_FRAMES), RATE};
    if (plugin->processor->setupProcessing(setup) != kResultOk) {
        why = "This plugin doesn't work at 48 kHz";
        return nullptr;
    }
    if (!plugin->data.prepare(*plugin->component, static_cast<int32>(MAX_FRAMES), kSample32) ||
        plugin->data.numInputs < 1 || plugin->data.numOutputs < 1) {
        why = "This plugin's sound connections couldn't be set up";
        return nullptr;
    }
    plugin->changes.setMaxParameters(512);
    plugin->data.inputParameterChanges = &plugin->changes;
    plugin->data.processContext = &plugin->context;
    plugin->handler = owned(new Handler);
    if (plugin->controller) plugin->controller->setComponentHandler(plugin->handler);
    if (plugin->component->setActive(true) != kResultOk) {
        why = "This plugin wouldn't start";
        return nullptr;
    }
    plugin->processor->setProcessing(true);
    return plugin;
}

// Everything the threads share -----------------------------------------------------------------------------

Shared *shared = nullptr;
std::atomic<bool> quitting{false};
std::mutex plugin_lock;  // held by the audio thread for a block, and here while the plugin is swapped
std::unique_ptr<Plugin> plugin;
std::mutex command_lock;
std::condition_variable command_ready;
std::deque<std::string> commands;
std::atomic<double> state_sent{0.0};

#if defined(_WIN32)
HANDLE wake_event = nullptr;
DWORD main_thread = 0;
#endif

void audio_loop() {
    uint64_t done = atomic_at(shared->in_seq).load(std::memory_order_acquire);
    while (!quitting) {
#if defined(_WIN32)
        if (wake_event)
            WaitForSingleObject(wake_event, 5);
        else
            Sleep(1);
#else
        usleep(1000);
#endif
        const uint64_t seq = atomic_at(shared->in_seq).load(std::memory_order_acquire);
        if (seq == done) continue;
        done = seq;  // fallen behind: only the newest block matters
        const int slot = static_cast<int>(seq & 1);
        const uint32_t frames = std::min(shared->in_frames[slot], MAX_FRAMES);
        {
            std::lock_guard<std::mutex> hold(plugin_lock);
            if (plugin)
                plugin->process(shared->in[slot], shared->out[slot], frames);
            else
                std::memcpy(shared->out[slot], shared->in[slot], frames * 2 * sizeof(float));
        }
        shared->out_frames[slot] = frames;
        atomic_at(shared->out_seq).store(seq, std::memory_order_release);
    }
}

void wake();  // the main thread, when a command came in (below, with each system's window)

void read_loop() {
    std::string buffer;
    char chunk[4096];
    while (!quitting) {
#if defined(_WIN32)
        DWORD n = 0;
        if (!ReadFile(GetStdHandle(STD_INPUT_HANDLE), chunk, sizeof chunk, &n, nullptr) || n == 0) break;
#else
        const ssize_t n = ::read(0, chunk, sizeof chunk);
        if (n <= 0) break;
#endif
        buffer.append(chunk, static_cast<size_t>(n));
        size_t end;
        while ((end = buffer.find('\n')) != std::string::npos) {
            std::string line = buffer.substr(0, end);
            buffer.erase(0, end + 1);
            if (!line.empty() && line.back() == '\r') line.pop_back();
            std::lock_guard<std::mutex> hold(command_lock);
            commands.push_back(std::move(line));
        }
        command_ready.notify_one();
        wake();
    }
    {
        std::lock_guard<std::mutex> hold(command_lock);
        commands.push_back("quit");  // SprigCast closed our input: it's gone, so are we
    }
    command_ready.notify_one();
    wake();
}

void send_state() {
    std::string text;
    {
        std::lock_guard<std::mutex> hold(plugin_lock);
        if (!plugin) return;
        text = plugin->saved();
    }
    state_sent = now_s();
    say("state\t" + text);
}

// The plugin's window: its own on Windows (HWND), on a Mac (NSView, vsthost_mac.mm) and on Linux (an X11 window,
// on X11 or through XWayland). It lives on the main thread, which also runs the plugin's run loop on Linux.

#if defined(_WIN32)
HWND window = nullptr;
IPtr<IPlugView> view;

class Frame : public U::Implements<U::Directly<IPlugFrame>> {
public:
    tresult PLUGIN_API resizeView(IPlugView *v, ViewRect *size) override {
        if (!window || !size) return kInvalidArgument;
        RECT r{0, 0, size->getWidth(), size->getHeight()};
        AdjustWindowRectEx(&r, GetWindowLongW(window, GWL_STYLE), FALSE, GetWindowLongW(window, GWL_EXSTYLE));
        SetWindowPos(window, nullptr, 0, 0, r.right - r.left, r.bottom - r.top, SWP_NOMOVE | SWP_NOZORDER);
        if (v) v->onSize(size);
        return kResultOk;
    }
};
IPtr<Frame> frame;

void close_editor() {
    if (!window) return;
    if (view) {
        view->setFrame(nullptr);
        view->removed();
        view = nullptr;
    }
    HWND gone = window;
    window = nullptr;
    DestroyWindow(gone);
    send_state();
    say("closed");
}

LRESULT CALLBACK window_proc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
    switch (msg) {
    case WM_CLOSE:
        close_editor();
        return 0;
    case WM_SIZE:
        if (view && view->canResize() == kResultTrue) {
            RECT r;
            GetClientRect(hwnd, &r);
            ViewRect size(0, 0, r.right, r.bottom);
            view->onSize(&size);
        }
        return 0;
    }
    return DefWindowProcW(hwnd, msg, wp, lp);
}

void open_editor() {
    if (window) {
        ShowWindow(window, SW_SHOWNORMAL);
        SetForegroundWindow(window);
        return;
    }
    if (!plugin || !plugin->controller) {
        problem("This plugin has no window of its own");
        return;
    }
    view = owned(plugin->controller->createView(ViewType::kEditor));
    if (!view || view->isPlatformTypeSupported(kPlatformTypeHWND) != kResultTrue) {
        view = nullptr;
        problem("This plugin has no window of its own");
        return;
    }
    static bool registered = false;
    if (!registered) {
        WNDCLASSEXW wc{sizeof wc};
        wc.lpfnWndProc = window_proc;
        wc.hInstance = GetModuleHandleW(nullptr);
        wc.hCursor = LoadCursorW(nullptr, IDC_ARROW);
        wc.lpszClassName = L"SprigCastVstWindow";
        RegisterClassExW(&wc);
        registered = true;
    }
    ViewRect size;
    if (view->getSize(&size) != kResultOk || size.getWidth() < 1) size = ViewRect(0, 0, 640, 400);
    const DWORD style = WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX |
                        (view->canResize() == kResultTrue ? (WS_THICKFRAME | WS_MAXIMIZEBOX) : 0);
    RECT r{0, 0, size.getWidth(), size.getHeight()};
    AdjustWindowRectEx(&r, style, FALSE, 0);
    const std::string title = plugin->name + "  \xC2\xB7  SprigCast";
    std::wstring wide(MultiByteToWideChar(CP_UTF8, 0, title.c_str(), -1, nullptr, 0), L'\0');
    MultiByteToWideChar(CP_UTF8, 0, title.c_str(), -1, wide.data(), static_cast<int>(wide.size()));
    window = CreateWindowExW(0, L"SprigCastVstWindow", wide.c_str(), style, CW_USEDEFAULT, CW_USEDEFAULT,
                             r.right - r.left, r.bottom - r.top, nullptr, nullptr, GetModuleHandleW(nullptr), nullptr);
    if (!window) {
        view = nullptr;
        problem("The plugin's window couldn't be made");
        return;
    }
    frame = owned(new Frame);
    view->setFrame(frame);
    if (view->attached(window, kPlatformTypeHWND) != kResultOk) {
        view->setFrame(nullptr);
        view = nullptr;
        DestroyWindow(window);
        window = nullptr;
        problem("The plugin's window couldn't be shown");
        return;
    }
    ShowWindow(window, SW_SHOWNORMAL);
    SetForegroundWindow(window);
}
#elif defined(__APPLE__)
IPtr<IPlugView> view;

class Frame : public U::Implements<U::Directly<IPlugFrame>> {
public:
    tresult PLUGIN_API resizeView(IPlugView *v, ViewRect *size) override {
        if (!mac_window::is_open() || !size) return kInvalidArgument;
        mac_window::resize(size->getWidth(), size->getHeight());
        if (v) v->onSize(size);
        return kResultOk;
    }
};
IPtr<Frame> frame;

void close_editor() {
    if (!mac_window::is_open()) return;
    if (view) {
        view->setFrame(nullptr);
        view->removed();
        view = nullptr;
    }
    mac_window::close();
    send_state();
    say("closed");
}

void on_window_resized(int width, int height) {
    if (!view || view->canResize() != kResultTrue) return;
    ViewRect size(0, 0, width, height);
    view->onSize(&size);
}

void open_editor() {
    if (mac_window::is_open()) {
        mac_window::show();
        return;
    }
    if (!plugin || !plugin->controller) {
        problem("This plugin has no window of its own");
        return;
    }
    view = owned(plugin->controller->createView(ViewType::kEditor));
    if (!view || view->isPlatformTypeSupported(kPlatformTypeNSView) != kResultTrue) {
        view = nullptr;
        problem("This plugin has no window of its own");
        return;
    }
    ViewRect size;
    if (view->getSize(&size) != kResultOk || size.getWidth() < 1) size = ViewRect(0, 0, 640, 400);
    void *content = mac_window::open(plugin->name + "  \xC2\xB7  SprigCast", size.getWidth(), size.getHeight(),
                                     view->canResize() == kResultTrue, close_editor, on_window_resized);
    if (!content) {
        view = nullptr;
        problem("The plugin's window couldn't be made");
        return;
    }
    frame = owned(new Frame);
    view->setFrame(frame);
    if (view->attached(content, kPlatformTypeNSView) != kResultOk) {
        view->setFrame(nullptr);
        view = nullptr;
        mac_window::close();
        problem("The plugin's window couldn't be shown");
        return;
    }
    mac_window::show();
}
#else
// Linux: an X11 window the plugin's view is put in (X11EmbedWindowID), and the run loop the plugin asks its frame
// for (Linux::IRunLoop): its own file descriptors and timers are served by the main thread's poll().
// libX11 is loaded when a window is first asked for, not linked: a desktop without it (no X11, no XWayland)
// still runs the plugin, only without its window.
struct X11Calls {
#define X11_CALL(name) decltype(&::X##name) name = nullptr;
    X11_CALL(AllocSizeHints) X11_CALL(ChangeProperty) X11_CALL(CreateSimpleWindow) X11_CALL(DestroyWindow)
    X11_CALL(Flush) X11_CALL(Free) X11_CALL(InternAtom) X11_CALL(MapRaised) X11_CALL(NextEvent) X11_CALL(OpenDisplay)
    X11_CALL(Pending) X11_CALL(ResizeWindow) X11_CALL(SelectInput) X11_CALL(SetWMNormalHints) X11_CALL(SetWMProtocols)
    X11_CALL(StoreName)
#undef X11_CALL
    bool loaded = false;

    bool load() {
        if (loaded) return true;
        void *lib = dlopen("libX11.so.6", RTLD_NOW | RTLD_LOCAL);
        if (!lib) return false;
        bool all = true;
        auto get = [&](auto &call, const char *symbol) {
            call = reinterpret_cast<std::remove_reference_t<decltype(call)>>(dlsym(lib, symbol));
            all = all && call != nullptr;
        };
        get(AllocSizeHints, "XAllocSizeHints"); get(ChangeProperty, "XChangeProperty");
        get(CreateSimpleWindow, "XCreateSimpleWindow"); get(DestroyWindow, "XDestroyWindow"); get(Flush, "XFlush");
        get(Free, "XFree"); get(InternAtom, "XInternAtom"); get(MapRaised, "XMapRaised"); get(NextEvent, "XNextEvent");
        get(OpenDisplay, "XOpenDisplay"); get(Pending, "XPending"); get(ResizeWindow, "XResizeWindow");
        get(SelectInput, "XSelectInput"); get(SetWMNormalHints, "XSetWMNormalHints");
        get(SetWMProtocols, "XSetWMProtocols"); get(StoreName, "XStoreName");
        loaded = all;
        return all;
    }
} x11;

Display *x_display = nullptr;
::Window x_window = 0;
Atom wm_delete = 0;
IPtr<IPlugView> view;

struct LoopTimer {
    Linux::ITimerHandler *handler;
    double every;
    double next;
};
std::vector<std::pair<Linux::IEventHandler *, int>> loop_fds;
std::vector<LoopTimer> loop_timers;

class Frame : public U::Implements<U::Directly<IPlugFrame, Linux::IRunLoop>> {
public:
    tresult PLUGIN_API resizeView(IPlugView *v, ViewRect *size) override {
        if (!x_window || !size || size->getWidth() < 1 || size->getHeight() < 1) return kInvalidArgument;
        x11.ResizeWindow(x_display, x_window, static_cast<unsigned>(size->getWidth()),
                      static_cast<unsigned>(size->getHeight()));
        x11.Flush(x_display);
        if (v) v->onSize(size);
        return kResultOk;
    }
    tresult PLUGIN_API registerEventHandler(Linux::IEventHandler *handler, Linux::FileDescriptor fd) override {
        if (!handler || fd < 0) return kInvalidArgument;
        loop_fds.emplace_back(handler, fd);
        return kResultOk;
    }
    tresult PLUGIN_API unregisterEventHandler(Linux::IEventHandler *handler) override {
        const auto before = loop_fds.size();
        loop_fds.erase(std::remove_if(loop_fds.begin(), loop_fds.end(),
                                      [handler](const auto &entry) { return entry.first == handler; }),
                       loop_fds.end());
        return loop_fds.size() == before ? kInvalidArgument : kResultOk;
    }
    tresult PLUGIN_API registerTimer(Linux::ITimerHandler *handler, Linux::TimerInterval ms) override {
        if (!handler) return kInvalidArgument;
        const double every = std::max<double>(static_cast<double>(ms), 1.0) / 1000.0;
        loop_timers.push_back({handler, every, now_s() + every});
        return kResultOk;
    }
    tresult PLUGIN_API unregisterTimer(Linux::ITimerHandler *handler) override {
        const auto before = loop_timers.size();
        loop_timers.erase(std::remove_if(loop_timers.begin(), loop_timers.end(),
                                         [handler](const LoopTimer &t) { return t.handler == handler; }),
                          loop_timers.end());
        return loop_timers.size() == before ? kInvalidArgument : kResultOk;
    }
};
IPtr<Frame> frame;

void close_editor() {
    if (!x_window) return;
    if (view) {
        view->setFrame(nullptr);
        view->removed();
        view = nullptr;
    }
    loop_fds.clear();  // (a plugin unregisters its own in removed(); none may outlive its window)
    loop_timers.clear();
    const ::Window gone = x_window;
    x_window = 0;
    x11.DestroyWindow(x_display, gone);
    x11.Flush(x_display);
    send_state();
    say("closed");
}

void open_editor() {
    if (x_window) {
        x11.MapRaised(x_display, x_window);
        x11.Flush(x_display);
        return;
    }
    if (!plugin || !plugin->controller) {
        problem("This plugin has no window of its own");
        return;
    }
    view = owned(plugin->controller->createView(ViewType::kEditor));
    if (!view || view->isPlatformTypeSupported(kPlatformTypeX11EmbedWindowID) != kResultTrue) {
        view = nullptr;
        problem("This plugin has no window of its own");
        return;
    }
    if (!x_display) {
        if (!x11.load()) {
            view = nullptr;
            problem("Plugin windows need X11 or XWayland on this desktop (libX11)");
            return;
        }
        x_display = x11.OpenDisplay(nullptr);  // X11, or XWayland on a Wayland desktop
        if (!x_display) {
            view = nullptr;
            problem("Plugin windows need X11 or XWayland on this desktop");
            return;
        }
        wm_delete = x11.InternAtom(x_display, "WM_DELETE_WINDOW", False);
    }
    ViewRect size;
    if (view->getSize(&size) != kResultOk || size.getWidth() < 1) size = ViewRect(0, 0, 640, 400);
    const int screen = DefaultScreen(x_display);
    x_window = x11.CreateSimpleWindow(x_display, RootWindow(x_display, screen), 0, 0,
                                   static_cast<unsigned>(size.getWidth()), static_cast<unsigned>(size.getHeight()), 0,
                                   BlackPixel(x_display, screen), BlackPixel(x_display, screen));
    if (!x_window) {
        view = nullptr;
        problem("The plugin's window couldn't be made");
        return;
    }
    const std::string title = plugin->name + "  \xC2\xB7  SprigCast";
    x11.StoreName(x_display, x_window, title.c_str());
    x11.ChangeProperty(x_display, x_window, x11.InternAtom(x_display, "_NET_WM_NAME", False),
                    x11.InternAtom(x_display, "UTF8_STRING", False), 8, PropModeReplace,
                    reinterpret_cast<const unsigned char *>(title.data()), static_cast<int>(title.size()));
    x11.SetWMProtocols(x_display, x_window, &wm_delete, 1);
    // WM_CLASS "sprigcast": the desktop files the window under SprigCast's own dock icon (its entry's
    // StartupWMClass) instead of a second, plain one (Ubuntu test PC, Dew row 208). Two NUL-ended strings.
    static const char wm_class[] = "sprigcast\0sprigcast";
    x11.ChangeProperty(x_display, x_window, x11.InternAtom(x_display, "WM_CLASS", False),
                    x11.InternAtom(x_display, "STRING", False), 8, PropModeReplace,
                    reinterpret_cast<const unsigned char *>(wm_class), static_cast<int>(sizeof(wm_class)));
    if (view->canResize() != kResultTrue) {  // a fixed-size plugin: the window manager keeps it that size
        XSizeHints *hints = x11.AllocSizeHints();
        if (hints) {
            hints->flags = PMinSize | PMaxSize;
            hints->min_width = hints->max_width = size.getWidth();
            hints->min_height = hints->max_height = size.getHeight();
            x11.SetWMNormalHints(x_display, x_window, hints);
            x11.Free(hints);
        }
    }
    x11.SelectInput(x_display, x_window, StructureNotifyMask);
    x11.MapRaised(x_display, x_window);
    x11.Flush(x_display);
    frame = owned(new Frame);
    view->setFrame(frame);
    if (view->attached(reinterpret_cast<void *>(static_cast<uintptr_t>(x_window)), kPlatformTypeX11EmbedWindowID) !=
        kResultOk) {
        view->setFrame(nullptr);
        view = nullptr;
        x11.DestroyWindow(x_display, x_window);
        x_window = 0;
        x11.Flush(x_display);
        problem("The plugin's window couldn't be shown");
        return;
    }
    x11.Flush(x_display);
}

void x_events() {
    while (x_display && x11.Pending(x_display) > 0) {
        XEvent event;
        x11.NextEvent(x_display, &event);
        if (!x_window || event.xany.window != x_window) continue;
        if (event.type == ClientMessage && static_cast<Atom>(event.xclient.data.l[0]) == wm_delete) {
            close_editor();
        } else if (event.type == ConfigureNotify && view && view->canResize() == kResultTrue) {
            ViewRect size(0, 0, event.xconfigure.width, event.xconfigure.height);
            ViewRect now;
            if (view->getSize(&now) != kResultOk || now.getWidth() != size.getWidth() ||
                now.getHeight() != size.getHeight())
                view->onSize(&size);
        }
    }
}

// Waits up to `ms` for a command, an X event or one of the plugin's own; serves the plugin's timers and fds.
int command_pipe[2] = {-1, -1};

void wait_for_work(int ms) {
    std::vector<pollfd> fds;
    fds.push_back({command_pipe[0], POLLIN, 0});
    if (x_display) fds.push_back({ConnectionNumber(x_display), POLLIN, 0});
    const size_t first_plugin = fds.size();
    const auto handlers = loop_fds;  // (a handler may unregister itself while being served)
    for (const auto &entry : handlers) fds.push_back({entry.second, POLLIN, 0});
    double wait = ms / 1000.0;
    const double now = now_s();
    for (const auto &t : loop_timers) wait = std::min(wait, std::max(0.0, t.next - now));
    if (::poll(fds.data(), fds.size(), static_cast<int>(wait * 1000.0)) > 0) {
        if (fds[0].revents & POLLIN) {
            char drain[64];
            while (::read(command_pipe[0], drain, sizeof drain) == static_cast<ssize_t>(sizeof drain)) {
            }
        }
        for (size_t i = first_plugin; i < fds.size(); ++i) {
            if (!(fds[i].revents & (POLLIN | POLLHUP | POLLERR))) continue;
            auto *handler = handlers[i - first_plugin].first;
            const bool still = std::any_of(loop_fds.begin(), loop_fds.end(),
                                           [handler](const auto &entry) { return entry.first == handler; });
            if (still) handler->onFDIsSet(fds[i].fd);
        }
    }
    x_events();
    const double later = now_s();
    const auto timers = loop_timers;
    for (const auto &t : timers) {
        if (t.next > later) continue;
        auto found = std::find_if(loop_timers.begin(), loop_timers.end(),
                                  [&t](const LoopTimer &mine) { return mine.handler == t.handler; });
        if (found == loop_timers.end()) continue;
        found->next = later + found->every;
        t.handler->onTimer();
    }
}

void wake_main() {
    if (command_pipe[1] >= 0) {
        const char one = 1;
        (void)!::write(command_pipe[1], &one, 1);
    }
}
#endif

void wake() {
#if defined(_WIN32)
    PostThreadMessageW(main_thread, WM_APP, 0, 0);
#elif defined(__APPLE__)
    mac_window::wake();
#else
    wake_main();
#endif
}

// Commands, on the main thread (a plugin's controller and window belong to it).
void run(const std::string &line) {
    const size_t tab = line.find('\t');
    const std::string what = line.substr(0, tab), rest = tab == std::string::npos ? "" : line.substr(tab + 1);
    if (what == "quit") {
        quitting = true;
    } else if (what == "load") {
        close_editor();
        std::string why;
        std::unique_ptr<Plugin> made = open_plugin(rest, why);
        std::unique_ptr<Plugin> old;
        {
            std::lock_guard<std::mutex> hold(plugin_lock);
            old = std::move(plugin);
            plugin = std::move(made);
        }
        old.reset();  // released outside the lock: the audio thread passes sound on meanwhile
        if (!plugin) {
            problem(why);
            return;
        }
        say("ready\t" + clean(plugin->name) + "\t" + std::to_string(plugin->latency()) + "\t" +
            (plugin->has_editor() ? "1" : "0"));
    } else if (what == "state") {
        std::lock_guard<std::mutex> hold(plugin_lock);
        if (plugin) plugin->restore(rest);
    } else if (what == "editor") {
        open_editor();
    } else if (what == "save") {
        send_state();
    }
}

// Knobs turned in the window: the plugin's settings are sent once it has been still a moment.
void tick() {
    Handler *handler = nullptr;
    {
        std::lock_guard<std::mutex> hold(plugin_lock);
        if (plugin) handler = plugin->handler.get();
        if (handler && handler->latency_changed.exchange(false)) say("latency\t" + std::to_string(plugin->latency()));
    }
    if (handler) {
        const double edited = handler->edited.load();
        if (edited > state_sent.load() && now_s() - edited > 0.8) send_state();
    }
}

bool take(std::string &line) {
    std::lock_guard<std::mutex> hold(command_lock);
    if (commands.empty()) return false;
    line = std::move(commands.front());
    commands.pop_front();
    return true;
}

void* open_shared(const std::string &name) {
    const size_t size = sizeof(Shared);
#if defined(_WIN32)
    std::wstring wide(name.begin(), name.end());
    HANDLE mapping = OpenFileMappingW(FILE_MAP_ALL_ACCESS, FALSE, wide.c_str());
    if (!mapping) return nullptr;
    return MapViewOfFile(mapping, FILE_MAP_ALL_ACCESS, 0, 0, size);
#else
    const int fd = shm_open(("/" + name).c_str(), O_RDWR, 0600);
    if (fd < 0) return nullptr;
    void *at = mmap(nullptr, size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    ::close(fd);
    return at == MAP_FAILED ? nullptr : at;
#endif
}

int start(const std::vector<std::string> &args) {
    std::string shm, event;
    for (size_t i = 0; i + 1 < args.size(); ++i) {
        if (args[i] == "--shm") shm = args[i + 1];
        if (args[i] == "--event") event = args[i + 1];
    }
    shared = static_cast<Shared *>(shm.empty() ? nullptr : open_shared(shm));
    if (!shared || shared->magic != MAGIC || shared->version != VERSION) {
        problem("SprigCast's sound link couldn't be opened");
        return 2;
    }
#if defined(_WIN32)
    main_thread = GetCurrentThreadId();
    if (!event.empty()) wake_event = OpenEventW(SYNCHRONIZE, FALSE, std::wstring(event.begin(), event.end()).c_str());
    MSG msg;
    PeekMessageW(&msg, nullptr, WM_USER, WM_USER, PM_NOREMOVE);  // this thread's queue, before PostThreadMessage
    SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_NORMAL);
#endif
    HostApplication context;
    PluginContextFactory::instance().setPluginContext(&context);
    std::thread audio(audio_loop);
#if defined(_WIN32)
    SetThreadPriority(audio.native_handle(), THREAD_PRIORITY_TIME_CRITICAL);
#endif
    std::thread reader(read_loop);
    reader.detach();  // blocked on stdin until SprigCast goes: never joined
#if defined(_WIN32)
    SetTimer(nullptr, 0, 250, nullptr);
    while (!quitting && GetMessageW(&msg, nullptr, 0, 0) > 0) {
        if (msg.message == WM_TIMER && msg.hwnd == nullptr) tick();
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
        std::string line;
        while (!quitting && take(line)) run(line);
    }
#elif defined(__APPLE__)
    while (!quitting) {
        if (mac_window::active()) {
            mac_window::pump(0.25);  // the window's events and the plugin's timers; a command wakes it
        } else {
            std::unique_lock<std::mutex> hold(command_lock);
            command_ready.wait_for(hold, std::chrono::milliseconds(250), [] { return !commands.empty(); });
        }
        std::string line;
        while (!quitting && take(line)) run(line);
        tick();
    }
#else
    if (::pipe(command_pipe) == 0) {
        ::fcntl(command_pipe[0], F_SETFL, O_NONBLOCK);
        ::fcntl(command_pipe[1], F_SETFL, O_NONBLOCK);
    }
    while (!quitting) {
        wait_for_work(250);
        std::string line;
        while (!quitting && take(line)) run(line);
        tick();
    }
#endif
    quitting = true;
    close_editor();
    audio.join();
    {
        std::lock_guard<std::mutex> hold(plugin_lock);
        plugin.reset();
    }
    PluginContextFactory::instance().setPluginContext(nullptr);
    return 0;
}

}  // namespace

#if defined(_WIN32)
int wmain(int argc, wchar_t *argv[]) {
    std::vector<std::string> args;
    for (int i = 1; i < argc; ++i) {
        const int n = WideCharToMultiByte(CP_UTF8, 0, argv[i], -1, nullptr, 0, nullptr, nullptr);
        std::string text(n > 0 ? n - 1 : 0, '\0');
        WideCharToMultiByte(CP_UTF8, 0, argv[i], -1, text.data(), n, nullptr, nullptr);
        args.push_back(text);
    }
    return start(args);
}
#else
int main(int argc, char *argv[]) { return start(std::vector<std::string>(argv + 1, argv + argc)); }
#endif
