// sc::power_now on Windows and Linux (power.h); a Mac's is in power_mac.mm.
#include "power.h"

#ifdef _WIN32
#  ifndef WIN32_LEAN_AND_MEAN
#    define WIN32_LEAN_AND_MEAN
#  endif
#  include <windows.h>
#elif defined(__linux__)
#  include <dirent.h>
#  include <fstream>
#endif

namespace sc {

#ifdef _WIN32
int power_now() {
    SYSTEM_POWER_STATUS s{};
    if (!GetSystemPowerStatus(&s)) return 0;
    return s.ACLineStatus == 0 ? POWER_BATTERY : 0;  // 1 plugged in, 255 can't tell (a desktop: no battery)
}
#elif defined(__linux__)
namespace {
std::string first_line(const std::string &path) {
    std::ifstream f(path);
    std::string line;
    std::getline(f, line);
    return line;
}
}  // namespace

// On battery: a battery that says it is discharging and no mains supply online (/sys/class/power_supply).
int power_now() {
    DIR *dir = opendir("/sys/class/power_supply");
    if (!dir) return 0;
    bool mains_on = false, draining = false;
    while (dirent *e = readdir(dir)) {
        if (e->d_name[0] == '.') continue;
        const std::string base = std::string("/sys/class/power_supply/") + e->d_name + "/";
        const std::string type = first_line(base + "type");
        if (type == "Mains" && first_line(base + "online") == "1") mains_on = true;
        if (type == "Battery" && first_line(base + "status") == "Discharging" &&
            first_line(base + "scope") != "Device")  // a mouse's or headset's battery isn't the computer's
            draining = true;
    }
    closedir(dir);
    return draining && !mains_on ? POWER_BATTERY : 0;
}
#endif

#ifdef __linux__
bool screens_asleep() {  // (a Mac's is in power_mac.mm; here only the tests' SPRIGCAST_TEST_SCREENS_ASLEEP=1 says so)
    const char *asleep = std::getenv("SPRIGCAST_TEST_SCREENS_ASLEEP");
    return asleep && *asleep == '1';
}
#elif defined(_WIN32)
bool screens_asleep() { return false; }
#endif

}  // namespace sc
