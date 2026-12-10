// Sound playback (sc_playback_*, docs/native-engine.md "Sound"): one of the mixer's mixes, usually the monitor mix,
// played on a playback device with WASAPI on a thread of the engine's own, so monitoring never passes through
// Python. Played as 48 kHz stereo float converted by Windows itself (AUTOCONVERTPCM) or, if the driver refuses,
// here (a linear resampler; mono devices get both sides, surround ones the front left and right).
//
// The mixer's clock and the sound card's drift apart a little, so at most 120 ms waits here: older sound is dropped
// (it never falls behind), and when it runs dry the card gets silence until the mix catches up.
//
// It finds its device again by itself: unplugged or reset devices are retried every 2 s, and playing on the Windows
// default moves to the new default when it changes.
//
// The device name "sprigcast-test-sink" plays nowhere, taking sound at the real rate (checks).
//
// Low delay (sc_playback_open_direct, creator list M3): an instrument or mic heard as it is played. No mix: the
// capture hands its sound straight here (sc_capture_direct, the source's own volume), and at most DIRECT_LATENCY_S
// waits, against 120 ms plus a 50 ms card buffer plus the mix's 21 ms blocks for the monitor mix. The card is given
// DIRECT_AHEAD_S at a time.
#include "base.h"
#include "asio_host.h"
#include "sound_devices.h"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <cwchar>
#include <deque>
#include <iterator>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#ifdef _WIN32
#include <mmsystem.h>
using Microsoft::WRL::ComPtr;
#elif defined(__APPLE__)
#include <AudioToolbox/AudioToolbox.h>
#include <CoreAudio/CoreAudio.h>
#else
#include <dlfcn.h>
#endif

namespace {

constexpr int RATE = 48000;
constexpr double LATENCY_S = 0.12;
constexpr double DIRECT_LATENCY_S = 0.02;  // low delay: older sound goes (a capture's burst, the card's drift)
constexpr double DIRECT_START_S = 0.004;   // low delay: plays again once this much waits after running dry
[[maybe_unused]] constexpr double DIRECT_AHEAD_S = 0.01;    // low delay: what the card is given ahead (Windows, Linux)
[[maybe_unused]] constexpr auto RETRY = std::chrono::seconds(2);
[[maybe_unused]] constexpr auto DEFAULT_CHECK = std::chrono::seconds(2);
const std::wstring TEST_SINK = L"sprigcast-test-sink";

using sc::sound::narrow;

// 48 kHz stereo -> another rate, stereo (linear). Keeps its place between calls.
struct Resampler {
    int rate = RATE;
    double position = 0.0;  // where the next output sample falls, on the scale where frame 0 is `last`
    float last[2] = {0, 0};

    void reset(int r) {
        rate = std::max(1, r);
        position = 0.0;
        last[0] = last[1] = 0.0f;
    }

    void run(const float *in, size_t frames, std::deque<float> &out) {
        if (rate == RATE) {
            out.insert(out.end(), in, in + frames * 2);
            return;
        }
        const double step = static_cast<double>(RATE) / rate;
        auto frame = [&](size_t k, int side) { return k == 0 ? last[side] : in[(k - 1) * 2 + side]; };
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
        if (frames) {
            last[0] = in[(frames - 1) * 2];
            last[1] = in[(frames - 1) * 2 + 1];
        }
    }
};

}  // namespace

struct sc_playback {
    sc_mixer *mixer = nullptr;
    int tap = 0;
    std::wstring device;  // empty: the Windows default
    std::atomic<bool> stop{false};
    std::thread thread;
    std::mutex lock;  // guards the stats below
    sc_playback_stats stats{};
    Resampler resampler;
    std::deque<float> waiting;  // device-rate stereo frames, interleaved
    std::vector<float> block = std::vector<float>(SC_MIXER_BLOCK * 2);
    bool dry = true;  // ran out: waits for a little sound before playing again (no crackle of single blocks)
    bool direct = false;  // low delay: sound from a capture (direct_in), not the mix
    std::mutex direct_lock;
    std::vector<float> direct_in;  // 48 kHz stereo from the capture, taken by pull()

    // From a capture's thread (sc_capture_direct): its 48 kHz stereo, times its volume.
    void give(const float *frames, size_t count, float gain) {
        std::lock_guard<std::mutex> hold(direct_lock);
        const size_t most = static_cast<size_t>(RATE * DIRECT_LATENCY_S * 2) * 2;
        if (direct_in.size() > most) direct_in.clear();  // nobody took it (no card): not kept
        const size_t at = direct_in.size();
        direct_in.resize(at + count * 2);
        for (size_t i = 0; i < count * 2; ++i) direct_in[at + i] = frames[i] * gain;
    }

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
            sc::log_line(SC_LOG_INFO, "sound playback: playing on " + narrow(name) + " from the engine");
        else if (changed && !error.empty())
            sc::log_line(SC_LOG_WARNING, "sound playback: " + error);
    }

    // The mix blocks waiting in the tap, at the device's rate; never more than LATENCY_S kept.
    void pull(int rate) {
        if (resampler.rate != rate) {
            resampler.reset(rate);
            waiting.clear();
        }
        if (direct) {
            std::vector<float> got;
            {
                std::lock_guard<std::mutex> hold(direct_lock);
                got.swap(direct_in);
            }
            resampler.run(got.data(), got.size() / 2, waiting);
        } else {
            int64_t index = 0;
            uint64_t lost = 0;
            while (sc_mixer_tap_take(mixer, tap, block.data(), static_cast<int>(block.size()), &index, &lost) == 1)
                resampler.run(block.data(), SC_MIXER_BLOCK, waiting);
        }
        const size_t most = static_cast<size_t>(rate * (direct ? DIRECT_LATENCY_S : LATENCY_S)) * 2;
        if (waiting.size() > most) {
            const size_t extra = waiting.size() - most;
            waiting.erase(waiting.begin(), waiting.begin() + static_cast<std::ptrdiff_t>(extra));
            std::lock_guard<std::mutex> hold(lock);
            stats.dropped += extra / 2;
        }
    }

    // `frames` frames for a device of `channels` channels into out (float, interleaved); silence when dry.
    void fill(float *out, size_t frames, int channels, int rate) {
        const size_t start_after = static_cast<size_t>(direct ? rate * DIRECT_START_S : rate / 50) * 2;  // 4 / 20 ms
        if (dry && waiting.size() >= start_after + frames * 2) dry = false;
        size_t have = dry ? 0 : std::min(frames, waiting.size() / 2);
        std::fill(out, out + frames * static_cast<size_t>(channels), 0.0f);
        for (size_t i = 0; i < have; ++i) {
            const float l = waiting[2 * i], r = waiting[2 * i + 1];
            float *f = out + i * static_cast<size_t>(channels);
            if (channels == 1) {
                f[0] = 0.5f * (l + r);
            } else {
                f[0] = l;
                f[1] = r;
            }
        }
        waiting.erase(waiting.begin(), waiting.begin() + static_cast<std::ptrdiff_t>(have * 2));
        std::lock_guard<std::mutex> hold(lock);
        stats.frames += frames;
        if (!dry && have < frames) {
            dry = true;
            ++stats.underruns;
        }
    }

    void wait(std::chrono::milliseconds how_long) {
        const auto until = std::chrono::steady_clock::now() + how_long;
        while (!stop && std::chrono::steady_clock::now() < until)
            std::this_thread::sleep_for(std::chrono::milliseconds(20));
    }

    void sink() {
        set_state(SC_CAPTURE_CAPTURING, "", TEST_SINK);
        {
            std::lock_guard<std::mutex> hold(lock);
            stats.channels = 2;
            stats.rate = RATE;
        }
        // What's due by the clock each wake (a sleep can run long: Windows wakes about every 15.6 ms), in pieces
        // no bigger than a card would take (2 ms for low delay, 10 ms else).
        const size_t step = direct ? 96 : 480;
        std::vector<float> out(step * 2);
        const auto started = std::chrono::steady_clock::now();
        auto next = started;
        uint64_t played = 0;
        while (!stop) {
            const double since = std::chrono::duration<double>(std::chrono::steady_clock::now() - started).count();
            const auto due = static_cast<uint64_t>(since * RATE);
            pull(RATE);
            while (played + step <= due) {
                fill(out.data(), step, 2, RATE);
                played += step;
            }
            next += std::chrono::microseconds(direct ? 2000 : 10000);
            std::this_thread::sleep_until(next);
        }
    }

#ifdef _WIN32
    ComPtr<IMMDevice> find(IMMDeviceEnumerator *devices, std::wstring *name, std::wstring *id) {
        ComPtr<IMMDevice> found;
        if (device.empty()) {
            if (FAILED(devices->GetDefaultAudioEndpoint(eRender, eConsole, &found))) return {};
        } else {
            ComPtr<IMMDeviceCollection> all;
            if (FAILED(devices->EnumAudioEndpoints(eRender, DEVICE_STATE_ACTIVE, &all))) return {};
            UINT count = 0;
            all->GetCount(&count);
            for (UINT i = 0; i < count && !found; ++i) {
                ComPtr<IMMDevice> one;
                if (SUCCEEDED(all->Item(i, &one)) && sc::sound::friendly(one.Get()) == device) found = one;
            }
        }
        if (!found) return {};
        *name = sc::sound::friendly(found.Get());
        *id = sc::sound::id_of(found.Get());
        return found;
    }

    // One session with one device, until it goes away, the default moves or stop. False when it couldn't start.
    bool session(IMMDeviceEnumerator *devices) {
        std::wstring name, id;
        ComPtr<IMMDevice> found = find(devices, &name, &id);
        if (!found) {
            set_state(SC_CAPTURE_NOT_FOUND, device.empty() ? "no default playback device" :
                      narrow(device) + " isn't plugged in");
            return false;
        }
        ComPtr<IAudioClient> client;
        HRESULT hr = found->Activate(__uuidof(IAudioClient), CLSCTX_ALL, nullptr,
                                     reinterpret_cast<void **>(client.GetAddressOf()));
        if (FAILED(hr)) {
            set_state(SC_CAPTURE_LOST, "opening " + narrow(name) + " failed (" + std::to_string(hr) + ")", name);
            return false;
        }
        const REFERENCE_TIME buffer = direct ? 100000 : 500000;  // 10 ms (low delay) or 50 ms
        WAVEFORMATEX want{};
        want.wFormatTag = WAVE_FORMAT_IEEE_FLOAT;
        want.nChannels = 2;
        want.nSamplesPerSec = RATE;
        want.wBitsPerSample = 32;
        want.nBlockAlign = 8;
        want.nAvgBytesPerSec = RATE * 8;
        int channels = 2, rate = RATE, bits = 32;
        bool is_float = true;
        // Low delay: the device's shortest Windows sound period first (sound_devices.h); the card is then kept
        // two periods ahead instead of DIRECT_AHEAD_S.
        UINT32 short_period = 0;
        if (direct) {
            sc::sound::Opened opened;
            if (sc::sound::open_short_period(found.Get(), 0, opened)) {
                client = opened.client;
                channels = opened.channels;
                rate = opened.rate;
                bits = opened.bits;
                is_float = opened.is_float;
                short_period = opened.period;
                char text[300];
                std::snprintf(text, sizeof text,
                              "sound playback: %s opened with %.1f ms Windows periods for low-delay monitoring",
                              narrow(name).c_str(), 1000.0 * short_period / std::max(1, rate));
                sc::log_line(SC_LOG_INFO, text);
            } else {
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
                                               AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM |
                                                   AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY,
                                               buffer, 0, &want, nullptr);
        if (FAILED(hr)) {  // the device's own format, converted here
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
            hr = client->Initialize(AUDCLNT_SHAREMODE_SHARED, 0, buffer, 0, mix, nullptr);
            CoTaskMemFree(mix);
            if (FAILED(hr) || channels < 1 || (!is_float && bits != 16 && bits != 32) || (is_float && bits != 32)) {
                set_state(SC_CAPTURE_LOST, "starting " + narrow(name) + " failed (" + std::to_string(hr) + ")",
                          name);
                return false;
            }
        }
        UINT32 size = 0;
        ComPtr<IAudioRenderClient> writer;
        if (FAILED(client->GetBufferSize(&size)) ||
            FAILED(client->GetService(__uuidof(IAudioRenderClient), reinterpret_cast<void **>(writer.GetAddressOf())))) {
            set_state(SC_CAPTURE_LOST, "starting " + narrow(name) + " failed", name);
            return false;
        }
        {  // starts with silence, so the card has something while the first blocks come
            BYTE *data = nullptr;
            if (SUCCEEDED(writer->GetBuffer(size, &data))) writer->ReleaseBuffer(size, AUDCLNT_BUFFERFLAGS_SILENT);
        }
        if (FAILED(client->Start())) {
            set_state(SC_CAPTURE_LOST, "starting " + narrow(name) + " failed", name);
            return false;
        }
        set_state(SC_CAPTURE_CAPTURING, "", name);
        {
            std::lock_guard<std::mutex> hold(lock);
            stats.channels = channels;
            stats.rate = rate;
        }
        std::vector<float> out;
        auto checked = std::chrono::steady_clock::now();
        bool going = true;
        while (!stop) {
            pull(rate);
            UINT32 padding = 0;
            hr = client->GetCurrentPadding(&padding);
            // Low delay: the card is kept DIRECT_AHEAD_S ahead, not its whole buffer.
            const UINT32 ahead = !direct ? size
                                 : short_period ? std::min(size, std::max(2 * short_period, static_cast<UINT32>(rate / 250)))
                                                : std::min(size, static_cast<UINT32>(rate * DIRECT_AHEAD_S));
            if (SUCCEEDED(hr) && padding < ahead) {
                const UINT32 frames = ahead - padding;
                BYTE *data = nullptr;
                hr = writer->GetBuffer(frames, &data);
                if (SUCCEEDED(hr)) {
                    out.resize(static_cast<size_t>(frames) * static_cast<size_t>(channels));
                    fill(out.data(), frames, channels, rate);
                    const size_t samples = out.size();
                    if (is_float) {
                        std::memcpy(data, out.data(), samples * sizeof(float));
                    } else if (bits == 16) {
                        auto *d = reinterpret_cast<int16_t *>(data);
                        for (size_t i = 0; i < samples; ++i)
                            d[i] = static_cast<int16_t>(std::clamp(out[i], -1.0f, 1.0f) * 32767.0f);
                    } else {
                        auto *d = reinterpret_cast<int32_t *>(data);
                        for (size_t i = 0; i < samples; ++i)
                            d[i] = static_cast<int32_t>(static_cast<double>(std::clamp(out[i], -1.0f, 1.0f)) *
                                                        2147483647.0);
                    }
                    hr = writer->ReleaseBuffer(frames, 0);
                }
            }
            if (FAILED(hr)) {  // unplugged, disabled, the driver restarted, or exclusive mode taken
                set_state(SC_CAPTURE_LOST, narrow(name) + " went away (" + std::to_string(hr) + "), retrying", name);
                going = false;
                break;
            }
            const auto now = std::chrono::steady_clock::now();
            if (device.empty() && now - checked >= DEFAULT_CHECK) {
                checked = now;
                const std::wstring current = sc::sound::default_id(devices, true);
                if (!current.empty() && current != id) {
                    sc::log_line(SC_LOG_INFO, "sound playback: the Windows default changed, following it");
                    break;
                }
            }
            std::this_thread::sleep_for(std::chrono::milliseconds(direct ? 1 : 5));
        }
        client->Stop();
        return going;
    }

    // Two outputs of an audio interface through its own ASIO driver (asio_host.h): the driver's thread asks for each
    // buffer (a few ms) and gets what's waiting; with the instrument read from the same driver, its sound of that
    // very buffer is already here (asio_host.cpp hands inputs out first).
    void asio_play(const sc::asio::Where &where) {
        const std::wstring name = where.driver + L" Out " + std::to_wstring(where.first + 1) + L"+" +
                                  std::to_wstring(where.first + 2);
        while (!stop) {
            std::string error;
            const int id = sc::asio::add_output(
                where, [this](float *frames, size_t count, int rate) {
                    pull(rate);
                    fill(frames, count, 2, rate);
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

    void play() {
        sc::asio::Where where;
        if (sc::asio::parse(device, where)) {
            asio_play(where);
            return;
        }
        const HRESULT com = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
        {
            ComPtr<IMMDeviceEnumerator> devices;
            if (FAILED(CoCreateInstance(__uuidof(MMDeviceEnumerator), nullptr, CLSCTX_ALL,
                                        __uuidof(IMMDeviceEnumerator),
                                        reinterpret_cast<void **>(devices.GetAddressOf())))) {
                set_state(SC_CAPTURE_FAILED, "Windows sound isn't running");
            } else {
                while (!stop) {
                    if (!session(devices.Get())) {
                        // nothing plays meanwhile: the mix isn't kept waiting for it
                        for (auto until = std::chrono::steady_clock::now() + RETRY;
                             !stop && std::chrono::steady_clock::now() < until;) {
                            pull(resampler.rate);
                            waiting.clear();
                            std::this_thread::sleep_for(std::chrono::milliseconds(20));
                        }
                    }
                }
            }
        }
        if (SUCCEEDED(com)) CoUninitialize();
    }
#elif defined(__APPLE__)
    // A Mac: Core Audio's AudioQueue pulls 10 ms at a time on its own thread, straight from the mix (Python's
    // monitor fed PortAudio's callback from Python, and stuttered whenever the Mac got busy: Hawthorn/Maple
    // 2026-12-09). The device by its name as Core Audio lists it ("" = the default output).
    static std::string cf_text(CFStringRef text) {
        if (!text) return {};
        char out[512] = {};
        CFStringGetCString(text, out, sizeof out, kCFStringEncodingUTF8);
        return out;
    }

    // The output device's UID for a name, "" when no output has that name.
    static std::string output_uid(const std::string &wanted) {
        AudioObjectPropertyAddress where{kAudioHardwarePropertyDevices, kAudioObjectPropertyScopeGlobal,
                                         kAudioObjectPropertyElementMain};
        UInt32 bytes = 0;
        if (AudioObjectGetPropertyDataSize(kAudioObjectSystemObject, &where, 0, nullptr, &bytes) != noErr) return {};
        std::vector<AudioObjectID> ids(bytes / sizeof(AudioObjectID));
        if (ids.empty() ||
            AudioObjectGetPropertyData(kAudioObjectSystemObject, &where, 0, nullptr, &bytes, ids.data()) != noErr)
            return {};
        for (AudioObjectID id : ids) {
            AudioObjectPropertyAddress outputs{kAudioDevicePropertyStreams, kAudioObjectPropertyScopeOutput,
                                               kAudioObjectPropertyElementMain};
            UInt32 size = 0;
            if (AudioObjectGetPropertyDataSize(id, &outputs, 0, nullptr, &size) != noErr || size == 0) continue;
            CFStringRef text = nullptr;
            UInt32 n = sizeof text;
            AudioObjectPropertyAddress named{kAudioObjectPropertyName, kAudioObjectPropertyScopeGlobal,
                                             kAudioObjectPropertyElementMain};
            if (AudioObjectGetPropertyData(id, &named, 0, nullptr, &n, &text) != noErr || !text) continue;
            const std::string name = cf_text(text);
            CFRelease(text);
            if (name != wanted) continue;
            CFStringRef uid = nullptr;
            n = sizeof uid;
            AudioObjectPropertyAddress unique{kAudioDevicePropertyDeviceUID, kAudioObjectPropertyScopeGlobal,
                                              kAudioObjectPropertyElementMain};
            if (AudioObjectGetPropertyData(id, &unique, 0, nullptr, &n, &uid) != noErr || !uid) return {};
            const std::string out = cf_text(uid);
            CFRelease(uid);
            return out;
        }
        return {};
    }

    static void queue_wants(void *self, AudioQueueRef queue, AudioQueueBufferRef buffer) {
        auto *p = static_cast<sc_playback *>(self);
        const size_t frames = buffer->mAudioDataBytesCapacity / (2 * sizeof(float));
        if (!p->stop) {
            p->pull(RATE);
            p->fill(static_cast<float *>(buffer->mAudioData), frames, 2, RATE);
        } else {
            std::memset(buffer->mAudioData, 0, buffer->mAudioDataBytesCapacity);
        }
        buffer->mAudioDataByteSize = static_cast<UInt32>(frames * 2 * sizeof(float));
        if (AudioQueueEnqueueBuffer(queue, buffer, 0, nullptr) != noErr) p->queue_failed = true;
    }

    std::atomic<bool> queue_failed{false};

    // One session with the device, until it fails or stop. False when it couldn't start.
    bool mac_session() {
        const std::string wanted = narrow(device);
        const std::wstring name = device.empty() ? L"the default output" : device;
        std::string uid;
        if (!wanted.empty()) {
            uid = output_uid(wanted);
            if (uid.empty()) {
                set_state(SC_CAPTURE_NOT_FOUND, wanted + " isn't plugged in");
                return false;
            }
        }
        AudioStreamBasicDescription format{};
        format.mSampleRate = RATE;
        format.mFormatID = kAudioFormatLinearPCM;
        format.mFormatFlags = kLinearPCMFormatFlagIsFloat | kLinearPCMFormatFlagIsPacked;
        format.mBytesPerPacket = format.mBytesPerFrame = 2 * sizeof(float);
        format.mFramesPerPacket = 1;
        format.mChannelsPerFrame = 2;
        format.mBitsPerChannel = 32;
        AudioQueueRef queue = nullptr;
        OSStatus st = AudioQueueNewOutput(&format, &sc_playback::queue_wants, this, nullptr, nullptr, 0, &queue);
        if (st != noErr || !queue) {
            set_state(SC_CAPTURE_LOST, "opening " + narrow(name) + " failed (" + std::to_string(st) + ")", name);
            return false;
        }
        if (!uid.empty()) {
            CFStringRef text = CFStringCreateWithCString(nullptr, uid.c_str(), kCFStringEncodingUTF8);
            st = AudioQueueSetProperty(queue, kAudioQueueProperty_CurrentDevice, &text, sizeof text);
            CFRelease(text);
            if (st != noErr) {
                AudioQueueDispose(queue, true);
                set_state(SC_CAPTURE_LOST, "choosing " + wanted + " failed (" + std::to_string(st) + ")", name);
                return false;
            }
        }
        constexpr int BUFFERS = 3;
        const UInt32 bytes = static_cast<UInt32>(RATE / (direct ? 400 : 100) * 2 * sizeof(float));  // 2.5 / 10 ms each
        queue_failed = false;
        for (int i = 0; i < BUFFERS; ++i) {
            AudioQueueBufferRef buffer = nullptr;
            if (AudioQueueAllocateBuffer(queue, bytes, &buffer) != noErr || !buffer) continue;
            std::memset(buffer->mAudioData, 0, bytes);
            buffer->mAudioDataByteSize = bytes;
            AudioQueueEnqueueBuffer(queue, buffer, 0, nullptr);
        }
        st = AudioQueueStart(queue, nullptr);
        if (st != noErr) {
            AudioQueueDispose(queue, true);
            set_state(SC_CAPTURE_LOST, "starting " + narrow(name) + " failed (" + std::to_string(st) + ")", name);
            return false;
        }
        {
            std::lock_guard<std::mutex> hold(lock);
            stats.channels = 2;
            stats.rate = RATE;
        }
        set_state(SC_CAPTURE_CAPTURING, "", name);
        bool going = true;
        while (!stop) {
            std::this_thread::sleep_for(std::chrono::milliseconds(100));
            UInt32 running = 1, size = sizeof running;
            if (queue_failed || (AudioQueueGetProperty(queue, kAudioQueueProperty_IsRunning, &running, &size) == noErr &&
                                 !running)) {
                set_state(SC_CAPTURE_LOST, narrow(name) + " stopped playing, retrying", name);
                going = false;
                break;
            }
        }
        AudioQueueStop(queue, true);
        AudioQueueDispose(queue, true);
        return going;
    }

    void play() {
        while (!stop) {
            if (!mac_session()) {
                const auto until = std::chrono::steady_clock::now() + RETRY;
                while (!stop && std::chrono::steady_clock::now() < until)
                    std::this_thread::sleep_for(std::chrono::milliseconds(20));
            }
        }
    }
#else
    // Linux: PulseAudio's simple API (PipeWire's pulse server too), loaded when first wanted; a blocking write 10 ms
    // at a time paces it. The device by its sink name ("" = the default output).
    struct PaSpec {
        int format;
        uint32_t rate;
        uint8_t channels;
    };
    struct PaAttr {
        uint32_t maxlength, tlength, prebuf, minreq, fragsize;
    };
    struct Pulse {
        using New = void *(*)(const char *, const char *, int, const char *, const char *, const PaSpec *,
                              const void *, const PaAttr *, int *);
        using Write = int (*)(void *, const void *, size_t, int *);
        using Free = void (*)(void *);
        using Text = const char *(*)(int);
        New open = nullptr;
        Write write = nullptr;
        Free free = nullptr;
        Text text = nullptr;
    };
    static const Pulse &pulse() {
        static const Pulse loaded = [] {
            Pulse p;
            void *lib = dlopen("libpulse-simple.so.0", RTLD_NOW | RTLD_LOCAL);
            void *core = lib ? dlopen("libpulse.so.0", RTLD_NOW | RTLD_LOCAL) : nullptr;
            if (!lib || !core) return p;
            p.open = reinterpret_cast<Pulse::New>(dlsym(lib, "pa_simple_new"));
            p.write = reinterpret_cast<Pulse::Write>(dlsym(lib, "pa_simple_write"));
            p.free = reinterpret_cast<Pulse::Free>(dlsym(lib, "pa_simple_free"));
            p.text = reinterpret_cast<Pulse::Text>(dlsym(core, "pa_strerror"));
            return p;
        }();
        return loaded;
    }

    bool pulse_session() {
        const Pulse &pa = pulse();
        if (!pa.open || !pa.write || !pa.free) {
            set_state(SC_CAPTURE_FAILED, "PulseAudio's library (libpulse-simple) isn't on this system");
            return false;
        }
        const std::string sink = narrow(device);
        const std::wstring name = device.empty() ? L"the default output" : device;
        const PaSpec spec{5 /* float32le */, static_cast<uint32_t>(RATE), 2};
        const uint32_t FRAMES = direct ? RATE / 400 : RATE / 100;  // 2.5 / 10 ms a write
        const uint32_t target = static_cast<uint32_t>(RATE * (direct ? DIRECT_AHEAD_S : LATENCY_S / 3)) * 2 *
                                sizeof(float);  // 10 / ~40 ms queued
        const PaAttr attr{static_cast<uint32_t>(-1), target, static_cast<uint32_t>(-1), static_cast<uint32_t>(-1),
                          static_cast<uint32_t>(-1)};
        int error = 0;
        void *stream = pa.open(nullptr, "SprigCast", 1 /* PA_STREAM_PLAYBACK */, sink.empty() ? nullptr : sink.c_str(),
                               "Monitoring", &spec, nullptr, &attr, &error);
        if (!stream) {
            const std::string why = pa.text ? pa.text(error) : std::to_string(error);
            set_state(error == 5 ? SC_CAPTURE_NOT_FOUND : SC_CAPTURE_FAILED,
                      narrow(name) + " didn't open (" + why + ")", name);
            return false;
        }
        {
            std::lock_guard<std::mutex> hold(lock);
            stats.channels = 2;
            stats.rate = RATE;
        }
        set_state(SC_CAPTURE_CAPTURING, "", name);
        std::vector<float> out(static_cast<size_t>(FRAMES) * 2);
        bool going = true;
        while (!stop) {
            pull(RATE);
            fill(out.data(), FRAMES, 2, RATE);
            if (pa.write(stream, out.data(), out.size() * sizeof(float), &error) < 0) {
                set_state(SC_CAPTURE_LOST, narrow(name) + " went away (" +
                                               (pa.text ? std::string(pa.text(error)) : std::to_string(error)) +
                                               "), retrying", name);
                going = false;
                break;
            }
        }
        pa.free(stream);
        return going;
    }

    void play() {
        while (!stop) {
            if (!pulse_session()) {
                const auto until = std::chrono::steady_clock::now() + RETRY;
                while (!stop && std::chrono::steady_clock::now() < until)
                    std::this_thread::sleep_for(std::chrono::milliseconds(20));
            }
        }
    }
#endif

    void run() {
        sc::name_thread(L"sprigcast-sound-playback");
#ifdef _WIN32
        // Low delay: Windows' timer wakes every 15.6 ms unless asked for 1 ms, and the capture feeding it (and this
        // thread) would hand sound over in 15 ms bursts against a 20 ms ceiling. Asked for while it plays only.
        if (direct) timeBeginPeriod(1);
#endif
        try {
            if (device == TEST_SINK)
                sink();
            else
                play();
        } catch (...) {  // crash gate: this playback stops, the app and the mix go on
            set_state(SC_CAPTURE_FAILED, "the playback thread faulted");
        }
#ifdef _WIN32
        if (direct) timeEndPeriod(1);
#endif
    }
};

extern "C" {

SC_API int sc_playback_open(sc_mixer *mixer, int what, const wchar_t *device, sc_playback **out) {
    return sc::guarded("sc_playback_open", [&]() -> int {
        if (!mixer || !out) return sc::fail(SC_ERR_ARGUMENT, "sc_playback_open: no mixer");
        *out = nullptr;
        auto p = std::make_unique<sc_playback>();
        p->mixer = mixer;
        p->device = device ? device : L"";
        p->stats.state = SC_CAPTURE_STARTING;
        const int rc = sc_mixer_tap_add(mixer, &what, 1, &p->tap);
        if (rc != SC_OK) return rc;
        p->thread = std::thread([q = p.get()] { q->run(); });
        *out = p.release();
        return SC_OK;
    });
}

SC_API int sc_playback_open_direct(const wchar_t *device, sc_playback **out) {
    return sc::guarded("sc_playback_open_direct", [&]() -> int {
        if (!out) return sc::fail(SC_ERR_ARGUMENT, "sc_playback_open_direct: nowhere to put it");
        *out = nullptr;
        auto p = std::make_unique<sc_playback>();
        p->direct = true;
        p->tap = -1;
        p->device = device ? device : L"";
        p->stats.state = SC_CAPTURE_STARTING;
        p->thread = std::thread([q = p.get()] { q->run(); });
        *out = p.release();
        return SC_OK;
    });
}

void sc_playback_give(sc_playback *playback, const float *frames, size_t count, float gain) {
    if (playback && count) playback->give(frames, count, gain);
}

SC_API int sc_playback_stats_get(sc_playback *playback, sc_playback_stats *out) {
    return sc::guarded("sc_playback_stats_get", [&]() -> int {
        if (!playback || !out) return sc::fail(SC_ERR_ARGUMENT, "sc_playback_stats_get: nothing given");
        std::lock_guard<std::mutex> hold(playback->lock);
        *out = playback->stats;
        return SC_OK;
    });
}

SC_API void sc_playback_close(sc_playback *playback) {
    if (!playback) return;
    sc::guarded("sc_playback_close", [&]() -> int {
        playback->stop = true;
        if (playback->thread.joinable()) playback->thread.join();
        if (!playback->direct) sc_mixer_tap_remove(playback->mixer, playback->tap);
        delete playback;
        return SC_OK;
    });
}

}  // extern "C"
