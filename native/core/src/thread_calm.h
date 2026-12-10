// Next-level item 13: a native thread whose work can wait (shaders made ahead, an old encoder finishing) runs
// calm: below normal priority, and on PCs and Macs with efficient cores, there (Windows EcoQoS; macOS the utility
// QoS class). Linux: a nicer thread. The frame, sound and writer threads are never calmed. Only native threads:
// a Python thread holds Python's lock, and a calm one holding it would hold up the window and the stream.
// Off: SPRIGCAST_NO_CALM_THREADS=1.
#pragma once

#include <cstdlib>
#include <string>

#if defined(_WIN32)
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#elif defined(__APPLE__)
#include <pthread/qos.h>
#else
#include <sys/resource.h>
#include <sys/syscall.h>
#include <unistd.h>
#endif

namespace sc {

inline bool calm_threads_on() {
#if defined(_WIN32)
    char value[16];
    const DWORD n = GetEnvironmentVariableA("SPRIGCAST_NO_CALM_THREADS", value, sizeof value);
    return !(n > 0 && n < sizeof value && !(n == 1 && value[0] == '0'));
#else
    const char *off = std::getenv("SPRIGCAST_NO_CALM_THREADS");
    return !(off && *off && std::string(off) != "0");
#endif
}

// Calms the calling thread. True if the system took it.
inline bool calm_this_thread() {
    if (!calm_threads_on()) return false;
#if defined(_WIN32)
    bool took = SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_BELOW_NORMAL) != 0;
    // THREAD_POWER_THROTTLING_STATE (Windows 10 1709+): EcoQoS for this thread only, the rest of SprigCast stays
    // out of it (app/priority.py). Looked up by name: older Windows just keeps the lower priority.
    struct PowerThrottling {
        ULONG Version, ControlMask, StateMask;
    } state{1, 0x1, 0x1};  // THREAD_POWER_THROTTLING_EXECUTION_SPEED on
    using SetInfo = BOOL(WINAPI *)(HANDLE, int, LPVOID, DWORD);
    static const FARPROC found = GetProcAddress(GetModuleHandleW(L"kernel32.dll"), "SetThreadInformation");
    const auto set_info = found ? reinterpret_cast<SetInfo>(reinterpret_cast<void (*)()>(found)) : nullptr;
    constexpr int THREAD_POWER_THROTTLING = 3;  // THREAD_INFORMATION_CLASS ThreadPowerThrottling
    if (set_info) took = set_info(GetCurrentThread(), THREAD_POWER_THROTTLING, &state, sizeof state) != 0 || took;
    return took;
#elif defined(__APPLE__)
    return pthread_set_qos_class_self_np(QOS_CLASS_UTILITY, 0) == 0;
#else
    return setpriority(PRIO_PROCESS, static_cast<id_t>(syscall(SYS_gettid)), 10) == 0;
#endif
}

}  // namespace sc
