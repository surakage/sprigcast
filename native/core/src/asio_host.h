// ASIO (Windows only): an audio interface's own low-delay driver, for instruments and mics (asio_host.cpp).
// capture.cpp reads interface inputs through it and playback.cpp plays the monitor to its outputs. The driver is
// opened while anything uses it and closed when nothing does. ASIO is a trademark of Steinberg Media
// Technologies GmbH; the SDK headers (GPLv3 option) are in native/third_party/asiosdk.
#pragma once

#include <functional>
#include <string>
#include <vector>

namespace sc::asio {

// The device text capture.cpp and playback.cpp are given: "asio", the driver's name, the first channel (from 0)
// and how many (1 or 2), separated by tabs (sources/asio.py writes it).
constexpr const wchar_t *PREFIX = L"asio\t";

struct Where {
    std::wstring driver;
    int first = 0;
    int count = 2;
};
bool parse(const std::wstring &device, Where &out);

// What an interface's inputs gave: interleaved float, count channels, at the driver's rate.
using Input = std::function<void(const float *frames, size_t count, int channels, int rate)>;
// What to play on two outputs: fills interleaved stereo float, count frames, at the driver's rate.
using Output = std::function<void(float *frames, size_t count, int rate)>;

// Starts using the driver (opening it when it's the first user) and returns an id, or -1 with *error said: the
// driver isn't installed or won't start, its channels don't exist, or another driver is open already (ASIO runs
// one driver per app). The functions run on the driver's own thread, every buffer (a few ms).
int add_input(const Where &where, Input fn, std::string *error);
int add_output(const Where &where, Output fn, std::string *error);
void remove(int id);
// True while the driver for id runs (false after it stopped for good: unplugged, or taken by another app).
bool running(int id);

// Installed ASIO drivers by name (the registry; nothing is loaded).
std::vector<std::wstring> drivers();
// A driver's channel names, "in\t<name>" and "out\t<name>" lines (it's opened for a moment when not open).
std::wstring channels(const std::wstring &driver, std::string *error);

}  // namespace sc::asio
