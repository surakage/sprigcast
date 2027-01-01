// Who held everything up. When nothing of Python's runs for a moment ("everything waited N ms", core/pacing.py), the
// stacks can only be read once it is over, when the thread that held Python's lock has moved on. This looks meanwhile,
// from a thread that needs no lock: how long it was itself kept from running (then the whole of SprigCast was, by the
// PC), and how much CPU each of Python's threads used (the one that held the lock and worked). It reads the system's
// own counters, never a Python frame: reading those without the lock crashed SprigCast three times (2026-11).
#include "../include/sprigcore.h"

#include <algorithm>
#include <chrono>
#include <cstdint>
#include <mutex>
#include <thread>
#include <utility>
#include <vector>

#ifdef _WIN32
#include <windows.h>
#elif defined(__APPLE__)
#include <mach/mach.h>
#include <sys/resource.h>
#else
#include <ctime>
#include <sys/resource.h>
#endif

namespace {

constexpr double LOOK_MS = 25.0;    // how often it looks that Python still runs
constexpr double QUIET_MS = 120.0;  // no word from Python for this long: the threads' CPU is noted

struct Used {
    double all = -1.0;     // CPU ms so far (-1: not known)
    double system = -1.0;  // ...of it in the system itself (memory, files, the driver; -1: not known)
};

double now_ms() {
    return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

#ifdef _WIN32
double ms_of(const FILETIME &t) {
    return static_cast<double>((static_cast<uint64_t>(t.dwHighDateTime) << 32) | t.dwLowDateTime) / 10000.0;
}

std::vector<Used> used_by(const std::vector<uint64_t> &ids) {
    std::vector<Used> out(ids.size());
    for (size_t i = 0; i < ids.size(); ++i) {
        const HANDLE thread = OpenThread(THREAD_QUERY_LIMITED_INFORMATION, FALSE, static_cast<DWORD>(ids[i]));
        if (!thread) continue;  // it ended
        FILETIME made, ended, kernel, user;
        if (GetThreadTimes(thread, &made, &ended, &kernel, &user)) out[i] = {ms_of(kernel) + ms_of(user), ms_of(kernel)};
        CloseHandle(thread);
    }
    return out;
}

Used used_by_all() {
    FILETIME made, ended, kernel, user;
    if (!GetProcessTimes(GetCurrentProcess(), &made, &ended, &kernel, &user)) return {};
    return {ms_of(kernel) + ms_of(user), ms_of(kernel)};
}
#else
#ifdef __APPLE__
double ms_of(const time_value_t &t) { return t.seconds * 1000.0 + t.microseconds / 1000.0; }

std::vector<Used> used_by(const std::vector<uint64_t> &ids) {
    std::vector<Used> out(ids.size());
    thread_act_array_t threads = nullptr;
    mach_msg_type_number_t count = 0;
    if (task_threads(mach_task_self(), &threads, &count) != KERN_SUCCESS) return out;
    for (mach_msg_type_number_t t = 0; t < count; ++t) {
        thread_identifier_info_data_t who;
        mach_msg_type_number_t n = THREAD_IDENTIFIER_INFO_COUNT;
        if (thread_info(threads[t], THREAD_IDENTIFIER_INFO, reinterpret_cast<thread_info_t>(&who), &n) == KERN_SUCCESS) {
            const auto at = std::find(ids.begin(), ids.end(), static_cast<uint64_t>(who.thread_id));
            thread_basic_info_data_t did;
            n = THREAD_BASIC_INFO_COUNT;
            if (at != ids.end() &&
                thread_info(threads[t], THREAD_BASIC_INFO, reinterpret_cast<thread_info_t>(&did), &n) == KERN_SUCCESS)
                out[static_cast<size_t>(at - ids.begin())] = {ms_of(did.user_time) + ms_of(did.system_time),
                                                              ms_of(did.system_time)};
        }
        mach_port_deallocate(mach_task_self(), threads[t]);
    }
    vm_deallocate(mach_task_self(), reinterpret_cast<vm_address_t>(threads), count * sizeof(thread_act_t));
    return out;
}
#else
std::vector<Used> used_by(const std::vector<uint64_t> &ids) {
    std::vector<Used> out(ids.size());
    for (size_t i = 0; i < ids.size(); ++i) {
        // A thread's own CPU clock by its number, as the kernel names it (pthread_getcpuclockid does the same).
        const auto clock = static_cast<clockid_t>((~static_cast<unsigned int>(ids[i]) << 3) | 6u);
        timespec t{};
        if (clock_gettime(clock, &t) == 0)
            out[i].all = static_cast<double>(t.tv_sec) * 1000.0 + static_cast<double>(t.tv_nsec) / 1e6;
    }
    return out;
}
#endif

double ms_of(const timeval &t) { return static_cast<double>(t.tv_sec) * 1000.0 + static_cast<double>(t.tv_usec) / 1000.0; }

Used used_by_all() {
    rusage u{};
    if (getrusage(RUSAGE_SELF, &u) != 0) return {};
    return {ms_of(u.ru_utime) + ms_of(u.ru_stime), ms_of(u.ru_stime)};
}
#endif

std::mutex lock;  // never held while anything waits: a few numbers go in or out
std::vector<uint64_t> threads_now;
double beat_at = 0.0;    // Python's last word (0: none yet)
double woke_at = 0.0;    // when the look last ran
double kept_ms = 0.0;    // how long it was kept from running since that word
double noted_at = 0.0;   // when the CPU was noted since that word (0: not)
std::vector<uint64_t> noted_ids;
std::vector<Used> noted;
Used noted_all;
bool watching = false;

void look() {
    for (;;) {
        std::this_thread::sleep_for(std::chrono::duration<double, std::milli>(LOOK_MS));
        const double now = now_ms();
        std::vector<uint64_t> ids;
        double since;
        {
            std::lock_guard<std::mutex> hold(lock);
            if (now - woke_at > 2 * LOOK_MS) kept_ms += now - std::max(woke_at, beat_at) - LOOK_MS;
            woke_at = now;
            if (beat_at == 0.0 || noted_at != 0.0 || now - beat_at < QUIET_MS) continue;
            ids = threads_now;
            since = beat_at;
        }
        std::vector<Used> used = used_by(ids);
        const Used all = used_by_all();
        std::lock_guard<std::mutex> hold(lock);
        if (beat_at != since) continue;  // Python went on meanwhile
        noted_at = now_ms();
        noted_ids = std::move(ids);
        noted = std::move(used);
        noted_all = all;
    }
}

}  // namespace

extern "C" {

SC_API int sc_stall_watch(const uint64_t *threads, int count) {
    if (count < 0 || (count > 0 && !threads)) return SC_ERR_ARGUMENT;
    std::lock_guard<std::mutex> hold(lock);
    threads_now.assign(threads, threads + count);
    if (watching) return SC_OK;
    try {
        woke_at = now_ms();
        std::thread(look).detach();
    } catch (...) {
        return SC_ERR_INTERNAL;
    }
    watching = true;
    return SC_OK;
}

SC_API void sc_stall_beat(void) {
    std::lock_guard<std::mutex> hold(lock);
    beat_at = now_ms();
    kept_ms = noted_at = 0.0;
}

SC_API int sc_stall_read(double *facts, uint64_t *threads, double *cpu, double *system, int room) {
    if (!facts || room < 0 || (room > 0 && (!threads || !cpu || !system))) return SC_ERR_ARGUMENT;
    std::vector<uint64_t> ids;
    std::vector<Used> then;
    Used all_then;
    double at;
    {
        std::lock_guard<std::mutex> hold(lock);
        const double now = now_ms();
        // Everything was kept waiting and this thread came back before the look did: what it still waits counts.
        const double still = now - std::max(woke_at, beat_at) - LOOK_MS;
        facts[0] = kept_ms + (still > LOOK_MS ? still : 0.0);
        at = noted_at;
        facts[1] = at > 0.0 ? now - at : 0.0;
        facts[2] = facts[3] = -1.0;
        ids = noted_ids;
        then = noted;
        all_then = noted_all;
    }
    if (at == 0.0) return 0;
    const std::vector<Used> used = used_by(ids);
    const Used all = used_by_all();
    if (all.all >= 0.0 && all_then.all >= 0.0) {
        facts[2] = all.all - all_then.all;
        facts[3] = all.system - all_then.system;
    }
    int n = 0;
    for (size_t i = 0; i < ids.size() && n < room; ++i) {
        if (used[i].all < 0.0 || then[i].all < 0.0) continue;
        threads[n] = ids[i];
        cpu[n] = used[i].all - then[i].all;
        system[n] = used[i].system < 0.0 ? -1.0 : used[i].system - then[i].system;
        ++n;
    }
    return n;
}

}  // extern "C"
