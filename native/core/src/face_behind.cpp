// When the picture a camera shows next came in (face_behind.h), for plugins that draw on faces.
#include "face_behind.h"

#include "compose_math.h"

#include <mutex>
#include <unordered_map>

namespace sc::face {
namespace {
std::mutex lock;
std::unordered_map<uint64_t, double> showing;
}  // namespace

bool behind_allowed() {
    static const bool allowed = !env_says_off("SPRIGCAST_NO_FACE_WAIT");
    return allowed;
}

void shows(uint64_t source, double came) {
    std::lock_guard<std::mutex> hold(lock);
    showing[source] = came;
}

void shows_forget(uint64_t source) {
    std::lock_guard<std::mutex> hold(lock);
    showing.erase(source);
}

}  // namespace sc::face

extern "C" SC_API int sc_faces_shown(uint64_t source, double *time) {
    std::lock_guard<std::mutex> hold(sc::face::lock);
    const auto found = sc::face::showing.find(source);
    if (found == sc::face::showing.end()) return 0;
    if (time) *time = found->second;
    return 1;
}
