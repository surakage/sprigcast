// What capture.cpp and playback.cpp share about Windows sound devices.
#pragma once

#include <string>

#ifdef _WIN32
#include <windows.h>
#include <objbase.h>
#include <propidl.h>
#include <audioclient.h>
#include <audiopolicy.h>
#include <mmdeviceapi.h>
#include <wrl/client.h>
#endif

namespace sc::sound {

inline std::string narrow(const std::wstring &text) {
    std::string out;
    for (wchar_t c : text) out += (c > 0 && c < 128) ? static_cast<char>(c) : '?';
    return out;
}

#ifdef _WIN32
// A device's friendly name (the one PortAudio lists). PKEY_Device_FriendlyName, spelled out so no header has to
// define it here.
inline std::wstring friendly(IMMDevice *one) {
    static const PROPERTYKEY key = {{0xa45c254e, 0xdf1c, 0x4efd, {0x80, 0x20, 0x67, 0xd1, 0x46, 0xa8, 0x50, 0xe0}}, 14};
    Microsoft::WRL::ComPtr<IPropertyStore> store;
    if (FAILED(one->OpenPropertyStore(STGM_READ, &store))) return L"";
    PROPVARIANT value;
    PropVariantInit(&value);
    std::wstring out;
    if (SUCCEEDED(store->GetValue(key, &value)) && value.vt == VT_LPWSTR && value.pwszVal) out = value.pwszVal;
    PropVariantClear(&value);
    return out;
}

inline std::wstring id_of(IMMDevice *one) {
    LPWSTR raw = nullptr;
    std::wstring out;
    if (one && SUCCEEDED(one->GetId(&raw)) && raw) {
        out = raw;
        CoTaskMemFree(raw);
    }
    return out;
}

// The Windows default's id for playback (render) or recording, "" if none.
inline std::wstring default_id(IMMDeviceEnumerator *devices, bool render) {
    Microsoft::WRL::ComPtr<IMMDevice> now;
    if (FAILED(devices->GetDefaultAudioEndpoint(render ? eRender : eCapture, eConsole, &now))) return L"";
    return id_of(now.Get());
}

// A device opened in its own mix format, and how to read that format.
struct Opened {
    Microsoft::WRL::ComPtr<IAudioClient> client;
    int channels = 2, rate = 48000, bits = 32;
    bool is_float = true;
    UINT32 period = 0;  // frames per Windows sound period (short-period opens only)
};

inline bool read_format(const WAVEFORMATEX *mix, Opened &out) {
    out.channels = mix->nChannels;
    out.rate = static_cast<int>(mix->nSamplesPerSec);
    out.bits = mix->wBitsPerSample;
    out.is_float = mix->wFormatTag == WAVE_FORMAT_IEEE_FLOAT;
    if (mix->wFormatTag == WAVE_FORMAT_EXTENSIBLE && mix->cbSize >= 22) {
        const auto *ext = reinterpret_cast<const WAVEFORMATEXTENSIBLE *>(mix);
        static const GUID float_format = {0x00000003, 0x0000, 0x0010, {0x80, 0x00, 0x00, 0xaa, 0x00, 0x38, 0x9b, 0x71}};
        out.is_float = IsEqualGUID(ext->SubFormat, float_format) != 0;
    }
    return out.channels >= 1 && (out.is_float ? out.bits == 32 : (out.bits == 16 || out.bits == 32));
}

// Low-latency shared mode (IAudioClient3, Windows 10 1607+): the device's smallest Windows sound period (often
// 2.5-3 ms on an audio interface instead of 10 ms), in the device's own mix format, which this mode needs. Other
// apps keep sharing the device. Used only for low-delay monitoring; false when the device or its driver can't
// (the caller opens it the usual way) or SPRIGCAST_NO_LOW_LATENCY_WASAPI=1. The short period lasts while it's
// open and costs a little CPU, so it's never the default.
inline bool short_period_allowed() {
    wchar_t off[8] = {};
    const DWORD n = GetEnvironmentVariableW(L"SPRIGCAST_NO_LOW_LATENCY_WASAPI", off, 8);
    return n == 0 || (n == 1 && off[0] == L'0');  // unset or "0"
}

inline bool open_short_period(IMMDevice *device, DWORD flags, Opened &out) {
    if (!device || !short_period_allowed()) return false;
    Microsoft::WRL::ComPtr<IAudioClient3> client;
    if (FAILED(device->Activate(__uuidof(IAudioClient3), CLSCTX_ALL, nullptr,
                                reinterpret_cast<void **>(client.GetAddressOf()))) || !client)
        return false;
    WAVEFORMATEX *mix = nullptr;
    if (FAILED(client->GetMixFormat(&mix)) || !mix) return false;
    UINT32 standard = 0, step = 0, shortest = 0, longest = 0;
    bool ok = read_format(mix, out) &&
              SUCCEEDED(client->GetSharedModeEnginePeriod(mix, &standard, &step, &shortest, &longest)) &&
              shortest > 0 && shortest < standard &&
              SUCCEEDED(client->InitializeSharedAudioStream(flags, shortest, mix, nullptr));
    CoTaskMemFree(mix);
    if (!ok) return false;
    out.period = shortest;
    out.client = client;
    return true;
}
#endif

}  // namespace sc::sound
