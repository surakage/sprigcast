// Next-level engine item 11: a memory cap for small PCs (4 GB, like Mike's E2-7110, where the graphics chip shares
// that memory too). On a PC with at most SMALL_MEMORY_GB of memory the engine keeps less in hand: fewer spare
// picture buffers, fewer pictures decoded ahead of a video, a held-back camera kept to 64 MB, and fewer pictures
// kept through a look. Nothing shown changes. SPRIGCAST_SMALL_MEMORY=1 turns it on anywhere (the checks, a PC that
// is short for other reasons); SPRIGCAST_NO_MEMORY_CAP=1 turns it off.
#pragma once

#include <cstdint>
#include <cstdlib>

namespace sc {

inline constexpr double SMALL_MEMORY_GB = 6.0;  // "4 GB" PCs report 3.4-3.9 GB; 6 also takes in 4 GB + a little

// The PC's memory in bytes (0 when it can't tell; memory_cap.cpp).
uint64_t memory_total();

inline bool env_set(const char *name) {
#ifdef _MSC_VER  // getenv is a C4996 warning there (an error in our build)
    char *value = nullptr;
    size_t n = 0;
    const bool set = _dupenv_s(&value, &n, name) == 0 && value && *value && *value != '0';
    std::free(value);
    return set;
#else
    const char *value = std::getenv(name);
    return value && *value && *value != '0';
#endif
}

// Whether the engine keeps less in hand (decided once).
inline bool small_memory() {
    static const bool small = [] {
        if (env_set("SPRIGCAST_NO_MEMORY_CAP")) return false;
        if (env_set("SPRIGCAST_SMALL_MEMORY")) return true;
        const uint64_t total = memory_total();
        return total > 0 && static_cast<double>(total) <= SMALL_MEMORY_GB * 1024.0 * 1024.0 * 1024.0;
    }();
    return small;
}

}  // namespace sc
